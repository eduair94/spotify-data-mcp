"""The MCP server: tool definitions and the ``checkleaked-spotify-mcp`` entry point."""

# No `from __future__ import annotations`: the tool signatures are read at runtime.
import argparse
import functools
import json
import logging
import re
import sys
import threading
from typing import Annotated, Any, Callable, List, Literal, Optional, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from spotify_api_sdk import SpotifyApiClient, SpotifyApiError
from spotify_api_sdk import __version__ as sdk_version

from . import __version__, shape
from .checkout import MAX_WAIT_SECONDS, POLL_SECONDS, Checkout
from .config import RAPIDAPI_USAGE_URL, Settings, load_settings, looks_like_direct_key
from .errors import to_tool_error
from .ids import parse_country, parse_id, parse_ids, parse_isrc

logger = logging.getLogger("checkleaked_spotify_mcp")

ISSUES_URL = "https://github.com/eduair94/spotify-data-mcp/issues"
USER_AGENT = (
    f"checkleaked-spotify-mcp/{__version__} (+https://github.com/eduair94/spotify-data-mcp) "
    f"checkleaked-spotify-api/{sdk_version}"
)

INSTRUCTIONS = """\
Read-only Spotify catalog data from the CheckLeaked Spotify Data API: track play counts, \
artist monthly listeners, followers, world rank and top cities, Top 200 and viral charts, \
search, albums, playlists, ISRC lookup, and genres / moods / BPM.

- Every tool accepts Spotify ids, spotify: URIs and open.spotify.com URLs. With only a \
name, call `search` first to get the id.
- Each call spends one request of the user's API key (get_playlist spends two on its first \
page; get_usage is free), so pass up to 50 ids in one call instead of one call per item.
- Spotify shows a play count of 0 for tracks with fewer than 1,000 plays.
- With no key, you can start a free trial for the user: ask for their email, `start_trial`, then \
`confirm_trial` with the code they receive.
- With no key, or when its requests ran out, you can buy for the user, who only pays: `list_plans` \
(free), agree on a pack and its price with them, `buy_requests` for the payment link, then `purchase_status`.
- Unofficial: not affiliated with or endorsed by Spotify."""

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

#: They open or confirm something, so a client may ask its user first.
WRITES = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

KEEP_THE_KEY = (
    "For later sessions, the user sets the key from the mail as SPOTIFY_API_KEY in this server's env: "
    "until then it is lost when the server restarts, and `purchase_status` with the same `purchase` brings it back."
)
_PURCHASE_HELP = "The `purchase` value from {tool}."

T = TypeVar("T")

_ID_HELP = "Spotify {kind} id, spotify:{kind}:<id> URI or open.spotify.com/{kind}/<id> URL."
_IDS_HELP = "Spotify {kind} ids, spotify:{kind}:<id> URIs or open.spotify.com/{kind}/<id> URLs (1-{max})."


class Backend:
    """Builds the SDK client on first use and maps its errors."""

    def __init__(self, settings: Settings, session: Any = None) -> None:
        self.settings = settings
        self._session = session
        self._client: Optional[SpotifyApiClient] = None
        self._lock = threading.Lock()
        # The user's own setting, which nothing of the conversation replaces.
        self.configured_key = self.own_key()

    def client(self) -> SpotifyApiClient:
        if self.settings.error:
            raise ToolError(self.settings.error)
        with self._lock:
            if self._client is None:
                options: dict = {
                    "provider": self.settings.sdk_provider,
                    # A tool call should answer within a minute: one retry, short waits.
                    "timeout": 45.0,
                    "retries": 1,
                    "max_retry_delay": 5.0,
                    "user_agent": USER_AGENT,
                }
                if self.settings.base_url:
                    options["base_url"] = self.settings.base_url
                if self._session is not None:
                    options["session"] = self._session
                self._client = SpotifyApiClient(self.settings.api_key, **options)
            return self._client

    def own_key(self) -> Optional[str]:
        """The spotify.checkleaked.cc key in use, which a purchase adds to; never a RapidAPI one."""

        key = self.settings.api_key
        return key if key and self.settings.provider == "direct" and looks_like_direct_key(key) else None

    def use_key(self, api_key: str) -> None:
        """Work with this key from now on: a trial or a purchase of this conversation."""

        env = {"SPOTIFY_API_KEY": api_key, "SPOTIFY_API_PROVIDER": "direct"}
        if self.settings.provider == "direct" and self.settings.base_url:
            env["SPOTIFY_API_BASE"] = self.settings.base_url
        with self._lock:
            self.settings = load_settings(env)
            self._client = None

    def call(self, fn: Callable[[SpotifyApiClient], T], not_found: Optional[str] = None) -> T:
        """Run ``fn`` with the client; ``not_found`` replaces the message of an HTTP 404."""

        client = self.client()
        try:
            return fn(client)
        except SpotifyApiError as error:
            # RapidAPI answers 404 "Endpoint ... does not exist" for unlisted routes: keep that one.
            if not_found and error.status == 404 and "does not exist" not in str(error).lower():
                raise ToolError(not_found) from error
            raise to_tool_error(error, self.settings) from error


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _guard(fn: Callable[..., Any]) -> Callable[..., str]:
    """Return compact JSON; turn an unexpected failure into a readable tool error."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return _dump(fn(*args, **kwargs))
        except ToolError:
            raise
        except Exception as error:  # noqa: BLE001 - reported to the model, logged in full
            logger.exception("Tool %s failed", fn.__name__)
            raise ToolError(
                f"Unexpected error in {fn.__name__}: {type(error).__name__}: {error}. "
                f"If it persists, report it at {ISSUES_URL}"
            ) from error

    return wrapper


def create_server(settings: Optional[Settings] = None, *, session: Any = None, poll_seconds: float = POLL_SECONDS) -> MCPServer:
    """Build the MCP server. ``session`` replaces every ``requests.Session`` (tests)."""

    backend = Backend(settings or load_settings(), session=session)
    checkout = Checkout(USER_AGENT, session=session, poll_seconds=poll_seconds)
    mcp = MCPServer(
        name="spotify-data",
        title="Spotify Data (CheckLeaked)",
        description="Spotify play counts, monthly listeners, charts and catalog data.",
        instructions=INSTRUCTIONS,
        website_url="https://spotify.checkleaked.cc",
        version=__version__,
        log_level="WARNING",
    )

    def tool(name: str, title: str, description: str, annotations: ToolAnnotations = READ_ONLY) -> Callable[[Callable[..., Any]], Any]:
        def register(fn: Callable[..., Any]) -> Any:
            mcp.add_tool(
                _guard(fn),
                name=name,
                title=title,
                description=description,
                annotations=annotations,
                structured_output=False,
            )
            return fn

        return register

    # ─── search ──────────────────────────────────────────────────────────────

    @tool(
        "search",
        "Search Spotify",
        "Search the Spotify catalog by name to find ids for the other tools. `type` picks what "
        "to search: tracks, artists, albums or playlists. Returns up to `limit` hits (max 20) "
        "with id, name, key fields and open.spotify.com URL. For track searches, "
        "include_play_counts adds each hit's lifetime play count.",
    )
    def search(
        query: Annotated[str, Field(min_length=1, max_length=300, description="Search text, e.g. 'Bad Bunny' or 'blinding lights the weeknd'.")],
        type: Annotated[Literal["tracks", "artists", "albums", "playlists"], Field(description="What to search for.")] = "tracks",
        limit: Annotated[int, Field(ge=1, le=20, description="Number of results (1-20).")] = 10,
        include_play_counts: Annotated[bool, Field(description="Track searches only: add lifetime play counts (slightly slower).")] = False,
    ) -> Any:
        text = query.strip()
        if not text:
            raise ToolError("The search query is empty.")
        include = ["playcount"] if include_play_counts and type == "tracks" else None
        payload = backend.call(lambda c: c.search.search(text, type=type, limit=limit, include=include))
        return shape.search(payload, type, limit)

    # ─── tracks ──────────────────────────────────────────────────────────────

    @tool(
        "get_tracks",
        "Get tracks",
        "Track details for up to 50 tracks in one call: name, artists, album, release date, "
        "duration, explicit flag, popularity, ISRC and (by default) lifetime play count. "
        "include_insights adds genres, moods, activities, BPM, credits, lyrics flag and "
        "languages. A play count of 0 means fewer than 1,000 plays.",
    )
    def get_tracks(
        tracks: Annotated[List[str], Field(min_length=1, max_length=50, description=_IDS_HELP.format(kind="track", max=50))],
        include_play_counts: Annotated[bool, Field(description="Add each track's lifetime play count.")] = True,
        include_insights: Annotated[bool, Field(description="Add genres, moods, BPM, credits and languages (slower).")] = False,
    ) -> Any:
        ids = parse_ids(tracks, "track", 50)
        include = (["playcount"] if include_play_counts else []) + (["insights"] if include_insights else [])
        payload = backend.call(lambda c: c.tracks.get(ids, include=include or None))
        return shape.tracks(payload, with_insights=include_insights)

    @tool(
        "get_track_play_count",
        "Track play counts",
        "Lifetime Spotify play counts (streams) for up to 50 tracks in one call, with track "
        "name, artists and release date. The fastest way to compare streams. A play count of "
        "0 means fewer than 1,000 plays.",
    )
    def get_track_play_count(
        tracks: Annotated[List[str], Field(min_length=1, max_length=50, description=_IDS_HELP.format(kind="track", max=50))],
    ) -> Any:
        ids = parse_ids(tracks, "track", 50)
        payload = backend.call(lambda c: c.tracks.counts(ids))
        return shape.play_counts(payload)

    @tool(
        "get_track_insights",
        "Track genres, moods and BPM",
        "Genres, moods and activities (with Spotify's 0-1 weights), tempo in BPM, credits "
        "(writers, producers), lyrics flag and vocal languages for up to 50 tracks.",
    )
    def get_track_insights(
        tracks: Annotated[List[str], Field(min_length=1, max_length=50, description=_IDS_HELP.format(kind="track", max=50))],
    ) -> Any:
        ids = parse_ids(tracks, "track", 50)
        payload = backend.call(lambda c: c.tracks.get(ids, include=["insights"]))
        return shape.insights_only(payload)

    # ─── artists ─────────────────────────────────────────────────────────────

    @tool(
        "get_artists_stats",
        "Artist monthly listeners and stats",
        "Monthly listeners, followers, world rank, popularity, genres and top 5 cities (with "
        "listener counts) for up to 50 artists in one call.",
    )
    def get_artists_stats(
        artists: Annotated[List[str], Field(min_length=1, max_length=50, description=_IDS_HELP.format(kind="artist", max=50))],
    ) -> Any:
        ids = parse_ids(artists, "artist", 50)
        payload = backend.call(lambda c: c.artists.get(ids, include=["stats"]))
        return shape.artist_stats(payload)

    @tool(
        "get_artist_overview",
        "Artist overview",
        "One artist's profile: monthly listeners, followers, world rank, top cities, top "
        "tracks with play counts, latest release, discography counts, related artists, "
        "biography and social links.",
    )
    def get_artist_overview(
        artist: Annotated[str, Field(min_length=1, description=_ID_HELP.format(kind="artist"))],
        top_tracks: Annotated[int, Field(ge=1, le=10, description="How many top tracks to return (1-10).")] = 10,
    ) -> Any:
        ident = parse_id(artist, "artist")
        payload = backend.call(lambda c: c.artists.overview(ident, slim=True), not_found=f"Spotify has no artist with id {ident}.")
        result = shape.artist_overview(payload, top_tracks_limit=top_tracks)
        if result is None:
            raise ToolError(f"Spotify has no artist with id {ident}.")
        return result

    @tool(
        "get_artist_insights",
        "Artist genres, moods and BPM",
        "An artist's sound profile from their top tracks: genres, moods and activities with "
        "0-1 weights, and tempo (average, min, max BPM). Up to 20 artists per call.",
    )
    def get_artist_insights(
        artists: Annotated[List[str], Field(min_length=1, max_length=20, description=_IDS_HELP.format(kind="artist", max=20))],
    ) -> Any:
        ids = parse_ids(artists, "artist", 20)
        payload = backend.call(lambda c: c.artists.get(ids, include=["insights"]))
        return shape.artist_insights(payload)

    @tool(
        "get_related_artists",
        "Related artists",
        "Artists Spotify lists as related to (\"Fans also like\") the given artist.",
    )
    def get_related_artists(
        artist: Annotated[str, Field(min_length=1, description=_ID_HELP.format(kind="artist"))],
        limit: Annotated[int, Field(ge=1, le=20, description="How many related artists to return (1-20).")] = 20,
    ) -> Any:
        ident = parse_id(artist, "artist")
        payload = backend.call(lambda c: c.artists.related(ident), not_found=f"Spotify has no artist with id {ident}.")
        result = shape.related_artists(payload, limit)
        if result is None:
            raise ToolError(f"Spotify has no artist with id {ident}.")
        return result

    # ─── albums and playlists ────────────────────────────────────────────────

    @tool(
        "get_album",
        "Get album",
        "An album with its track list and (by default) every track's lifetime play count, "
        "plus the album total, release date, label, UPC and popularity.",
    )
    def get_album(
        album: Annotated[str, Field(min_length=1, description=_ID_HELP.format(kind="album"))],
        include_play_counts: Annotated[bool, Field(description="Add each track's lifetime play count and the album total.")] = True,
    ) -> Any:
        ident = parse_id(album, "album")
        include = ["playcounts"] if include_play_counts else None
        payload = backend.call(lambda c: c.albums.get([ident], include=include), not_found=f"Spotify has no album with id {ident}.")
        result = shape.album(payload)
        if result is None:
            raise ToolError(f"Spotify has no album with id {ident}.")
        return result

    @tool(
        "get_playlist",
        "Get playlist",
        "A playlist's name, owner, followers and description, plus `limit` tracks (max 100) "
        "from `offset` with lifetime play counts. Use next_offset from the answer to page "
        "through long playlists (later pages skip the metadata and cost one request).",
    )
    def get_playlist(
        playlist: Annotated[str, Field(min_length=1, description=_ID_HELP.format(kind="playlist"))],
        limit: Annotated[int, Field(ge=1, le=100, description="Tracks to return (1-100).")] = 50,
        offset: Annotated[int, Field(ge=0, description="Index of the first track (0 = start).")] = 0,
        include_play_counts: Annotated[bool, Field(description="Add each track's lifetime play count.")] = True,
    ) -> Any:
        ident = parse_id(playlist, "playlist")
        include = ["playcount"] if include_play_counts else None
        missing = f"Spotify has no public playlist with id {ident}."
        result: dict = {}
        if offset == 0:
            meta = backend.call(lambda c: c.playlists.get(ident), not_found=missing)
            result.update(shape.playlist_meta(meta))
        page = backend.call(
            lambda c: c.playlists.tracks(ident, offset=offset, limit=limit, include=include),
            not_found=missing,
        )
        result.update(shape.playlist_tracks(page))
        return result

    # ─── charts and lookups ──────────────────────────────────────────────────

    @tool(
        "get_chart",
        "Spotify charts",
        "Spotify Charts by country: top_tracks (Top 200), viral_tracks (Viral 50, daily "
        "only), top_artists or top_albums. Each entry has rank, previous and peak rank, days "
        "(or weeks) on the chart, movement and, for top_tracks, the streams in that period. "
        "Defaults to the latest published daily chart.",
    )
    def get_chart(
        chart: Annotated[
            Literal["top_tracks", "viral_tracks", "top_artists", "top_albums"],
            Field(description="Which chart."),
        ] = "top_tracks",
        country: Annotated[str, Field(description="'global' or a 2-letter country code, e.g. 'us', 'br', 'mx'.")] = "global",
        period: Annotated[Literal["daily", "weekly"], Field(description="Daily or weekly chart (viral_tracks is daily only).")] = "daily",
        date: Annotated[Optional[str], Field(description="Chart date YYYY-MM-DD; omit for the latest published chart.")] = None,
        limit: Annotated[int, Field(ge=1, le=200, description="Entries to return (1-200).")] = 50,
        include_play_counts: Annotated[bool, Field(description="top_tracks / viral_tracks: add each track's lifetime play count (slower).")] = False,
    ) -> Any:
        market = parse_country(country)
        if date is not None:
            date = date.strip() or None
        if date and not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ToolError(f"{date!r} is not a date: use YYYY-MM-DD, or omit it for the latest chart.")
        if chart == "viral_tracks" and period == "weekly":
            raise ToolError("The viral chart is published daily only: use period='daily'.")
        include = ["playcount"] if include_play_counts and chart in ("top_tracks", "viral_tracks") else None

        def fetch(c: SpotifyApiClient) -> Any:
            if chart == "top_tracks":
                return c.charts.top200_tracks(period=period, country=market, date=date, include=include)
            if chart == "viral_tracks":
                return c.charts.viral_tracks(country=market, date=date, include=include)
            if chart == "top_artists":
                return c.charts.top_artists(period=period, country=market, date=date)
            return c.charts.top_albums(period=period, country=market, date=date)

        if chart == "viral_tracks":
            period = "daily"
        result = shape.chart(backend.call(fetch), chart, limit, period)
        return {"chart": chart, "country": market, "period": period, **result}

    @tool(
        "isrc_lookup",
        "Find tracks by ISRC",
        "Find the Spotify track(s) for an ISRC (International Standard Recording Code), "
        "e.g. USUG11904206. Returns ids, names, artists, album and release date.",
    )
    def isrc_lookup(
        isrc: Annotated[str, Field(min_length=12, max_length=20, description="12-character ISRC; spaces and dashes are ignored.")],
    ) -> Any:
        code = parse_isrc(isrc)
        missing = f"No Spotify track has the ISRC {code}."
        payload = backend.call(lambda c: c.lookups.isrc(code), not_found=missing)
        result = shape.isrc_lookup(payload)
        if not result.get("tracks"):
            raise ToolError(missing)
        return {"isrc": code, **result}

    # ─── your key ────────────────────────────────────────────────────────────

    @tool(
        "get_usage",
        "Balance and usage of your key",
        "Free: it takes nothing from the balance. Requests left, when the key ends, how long the "
        "balance lasts at the present pace, and the requests per day and endpoint. It also answers "
        "for a key that ended or is used up. Use it before a large job, or when the user asks how "
        "much of the plan is left.",
    )
    def get_usage(
        days: Annotated[Literal[7, 30, 90], Field(description="Days of usage to show, today included.")] = 30,
    ) -> Any:
        if backend.settings.provider == "rapidapi" and not backend.settings.error:
            raise ToolError(f"This key is from RapidAPI, which shows its usage: {RAPIDAPI_USAGE_URL}")
        return backend.call(lambda c: c.account.usage(days=days))

    # ─── a trial or a purchase (checkout.py) ─────────────────────────────────

    def start_using(answer: dict, include_key: bool) -> dict:
        """A confirmed trial or a paid order: the other tools run on its key from now on."""

        own_key = backend.own_key()
        # Never in place of the key the user configured, only of one that came with this
        # conversation: a purchase takes over from the trial, and no trial from a purchase.
        switch = own_key in (None, answer["apiKey"]) or (
            backend.configured_key is None and answer.get("status") == "paid"
        )
        if switch:
            backend.use_key(answer["apiKey"])
        return {
            "status": answer.get("status"),
            "key_request_limit": answer.get("requests"),
            "key_expires_at": answer.get("expiresAt"),
            "next": (
                "The other tools now use this key: go on with the task." + ("" if answer.get("topUp") else " " + KEEP_THE_KEY)
                if switch
                else "This server already works with another key and keeps it. To use this one, the user sets the key from the "
                "mail as SPOTIFY_API_KEY in this server's env and restarts it."
            ),
            **({"api_key": answer["apiKey"]} if include_key else {}),
        }

    @tool(
        "list_plans",
        "Plans and prices",
        "Free, needs no key. The prepaid request packs and their prices in USD (PayPal or "
        "crypto), and the free trial. Call it before proposing a purchase to the user.",
    )
    def list_plans() -> Any:
        guide = checkout.guide()
        own_key = backend.own_key()
        plans = {name: guide.get(name) for name in ("currency", "payment", "packs", "otherAmounts", "links")}
        trial = guide.get("freeTrial")
        if own_key:
            plans["topUpPrices"] = guide.get("topUpPrices")
            plans["next"] = (
                "Tell the user the amount and price; when they agree, call buy_requests. "
                "The requests are added to the key of this server."
            )
        else:
            if isinstance(trial, dict):
                # Its HTTP calls are not for this conversation, which has start_trial.
                plans["freeTrial"] = {k: v for k, v in trial.items() if k != "howTo"}
                plans["freeTrial"]["how"] = "Ask the user for their email and call start_trial."
            plans["next"] = (
                "Tell the user which pack the task needs and its price; when they agree, ask for "
                "their email and call buy_requests."
            )
        return plans

    @tool(
        "buy_requests",
        "Buy requests",
        "Opens an order for API requests and returns a payment link for the user. Nothing is "
        "charged until the user pays on that page. Call it only after the user agreed to the "
        "amount and price (see list_plans). The requests are added to the spotify.checkleaked.cc "
        "key of this server; without one a new key is bought, which the other tools use once "
        "purchase_status says it is paid.",
        WRITES,
    )
    def buy_requests(
        requests: Annotated[int, Field(ge=1, description="Amount to buy, one of the packs of list_plans (e.g. 100000).")],
        email: Annotated[
            Optional[str],
            Field(
                max_length=254,
                description="The user's own email, asked from them, never guessed: the key is also sent there. "
                "Required unless this server has its own spotify.checkleaked.cc key.",
            ),
        ] = None,
        pay_with: Annotated[Literal["paypal", "crypto"], Field(description="How the user wants to pay.")] = "paypal",
    ) -> Any:
        own_key = backend.own_key()
        if not email and not own_key:
            raise ToolError("Ask the user for their email and pass it as `email`: the key and the receipt are sent there.")
        order = {"requests": requests, "payWith": pay_with}
        if email:
            order["email"] = email
        if own_key:
            order["apiKey"] = own_key
        purchase, answer = checkout.open(order)
        return {
            "purchase": purchase,
            **{name: answer.get(name) for name in ("payUrl", "amount", "currency", "priceNote", "requests", "validDays", "payWith") if answer.get(name) is not None},
            "next": [
                "If amount is not the price the user agreed to, ask them again first. Then show them the amount and "
                "payUrl, and ask them to pay there. Never ask for card, PayPal or wallet details.",
                "Then call purchase_status with `purchase` until it is paid. PayPal takes seconds, crypto a few minutes.",
                "Keep `purchase` private: it gives access to the key.",
            ],
        }

    @tool(
        "purchase_status",
        "Purchase status",
        "Free, needs no key. Whether an order of buy_requests is paid, waiting a little for the "
        "payment to arrive. Once it is, the other tools use the requests bought.",
        # Not read-only: a paid order changes the key this server works with.
        WRITES,
    )
    def purchase_status(
        purchase: Annotated[str, Field(max_length=200, description=_PURCHASE_HELP.format(tool="buy_requests"))],
        wait_seconds: Annotated[int, Field(ge=0, le=MAX_WAIT_SECONDS, description="How long to wait for the payment before answering.")] = 25,
        include_key: Annotated[bool, Field(description="Also return the API key, only when the user wants to use it outside this conversation.")] = False,
    ) -> Any:
        answer = checkout.status(purchase, wait_seconds)
        if answer.get("apiKey"):
            return start_using(answer, include_key)
        return {name: answer.get(name) for name in ("status", "note", "payUrl") if answer.get(name) is not None}

    @tool(
        "start_trial",
        "Start a free trial",
        "Free, needs no key, no card. For a user without an API key: mails them a trial key and "
        "a 6-digit code. Then ask the user for the code and call confirm_trial. One trial per person.",
        WRITES,
    )
    def start_trial(
        email: Annotated[
            str,
            Field(min_length=3, max_length=254, description="The user's own email, asked from them, never guessed: the code and the key are sent there."),
        ],
    ) -> Any:
        if backend.own_key():
            raise ToolError(
                "This server already has a key, so it needs no trial. get_usage says what is left on it, "
                "and list_plans what more requests cost."
            )
        return {
            "status": "awaiting_code",
            "purchase": checkout.open_trial(email),
            "next": [
                "Ask the user for the 6-digit code in the mail just sent to them, then call confirm_trial with `purchase` and the code.",
                "No mail after a few minutes, also not in spam: that address may already have had its trial. "
                "Do not start another one; offer a pack (list_plans).",
                "Keep `purchase` private: it gives access to the key.",
            ],
        }

    @tool(
        "confirm_trial",
        "Confirm a free trial",
        "Free, needs no key. Takes the 6-digit code the user received by mail after start_trial; "
        "from then on the other tools run on the trial.",
        WRITES,
    )
    def confirm_trial(
        purchase: Annotated[str, Field(max_length=200, description=_PURCHASE_HELP.format(tool="start_trial"))],
        code: Annotated[str, Field(max_length=20, description="The 6-digit code from the mail, as the user tells it.")],
    ) -> Any:
        return start_using(checkout.confirm_trial(purchase, code), include_key=False)

    return mcp


def main(argv: Optional[List[str]] = None) -> None:
    """Console entry point: run the server over stdio."""

    parser = argparse.ArgumentParser(
        prog="checkleaked-spotify-mcp",
        description=(
            "MCP server (stdio) for the CheckLeaked Spotify Data API. Configure it with "
            "SPOTIFY_API_KEY, and optionally SPOTIFY_API_PROVIDER (rapidapi | direct) and "
            "SPOTIFY_API_BASE."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.parse_args(argv)

    settings = load_settings()
    if settings.error:
        # stderr only: stdout carries the MCP protocol.
        print(f"[checkleaked-spotify-mcp] {settings.error}", file=sys.stderr, flush=True)
    create_server(settings).run("stdio")


if __name__ == "__main__":
    main()
