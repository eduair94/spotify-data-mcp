---
name: spotify-data
description: Get Spotify numbers that the Spotify Web API does not give, through the unofficial Spotify Data API (spotify.checkleaked.cc) - lifetime play counts of tracks and albums, monthly listeners, world rank and top cities of artists, Top 200 and viral charts by country, daily stream history, playlists with play counts, genres, moods, BPM and ISRC lookup. Use when the user asks "how many streams does this song have?", "monthly listeners of X", "compare these artists", "what is number one in Brazil today?", "streams per day of my track", gives an open.spotify.com link and wants its numbers, or needs Spotify data in a script. Also for "cuántas reproducciones tiene", "oyentes mensuales", "quantos streams tem", "ouvintes mensais". Needs an API key; the free trial needs no card.
license: MIT
compatibility: Needs Python 3.8+ (standard library only), outbound HTTPS to spotify-proxy.checkleaked.cc and the SPOTIFY_API_KEY environment variable.
metadata:
  author: spotify.checkleaked.cc
  version: "1.0.0"
  homepage: https://spotify.checkleaked.cc
  docs: https://spotify-proxy.checkleaked.cc/docs
---

# Spotify data

Unofficial. Not affiliated with, endorsed by or sponsored by Spotify.

Every request goes through `scripts/spotify-data.py`. It prints JSON and exits 0 when it was answered, 2 when the service
refused the call (wrong key, quota used, unknown id) and 1 on a usage or network error. Run it with `python3` (`python` or
`py` on Windows).

```bash
python3 scripts/spotify-data.py tools
python3 scripts/spotify-data.py call get_track_play_count tracks=0VjIjW4GlUZAMYd2vXMi3b
```

`tools` is free and needs no key. It lists every tool with its arguments.

## 1. Pick the tool

Ids, `spotify:` URIs and `open.spotify.com` links all work. Lists are comma separated.

| The user wants | Call |
| --- | --- |
| The id of something they named | `search query="Bad Bunny" type=artists` |
| Streams of up to 50 songs | `get_track_play_count tracks=ID1,ID2` |
| Song details with ISRC, album and date | `get_tracks tracks=ID1,ID2` |
| Genres, moods, BPM and credits | `get_track_insights tracks=ID` |
| Monthly listeners, followers, rank and top cities of up to 50 artists | `get_artists_stats artists=ID1,ID2` |
| One artist in full, with top songs | `get_artist_overview artist=ID` |
| Similar artists | `get_related_artists artist=ID` |
| Every song of an album with its streams | `get_album album=ID` |
| A playlist with streams | `get_playlist playlist=ID limit=100` |
| Charts | `get_chart chart=top_tracks country=br period=daily` |
| Streams gained per day | `get_play_count_history tracks=ID days=30` |
| Monthly listeners per day | `get_artist_history artists=ID days=30` |
| The Spotify song of an ISRC | `isrc_lookup isrc=USUG11904206` |
| Requests left on the key and its usage (free) | `get_usage days=30` |

## 2. Key and cost

The script reads `SPOTIFY_API_KEY`. If it is missing, tell the user to get a free trial key (500 requests, 7 days, no card)
at <https://spotify.checkleaked.cc/pricing#trial> and to set it in the environment. A RapidAPI key subscribed to `spotify81`
works too. Do not ask for the key in the chat, print it or write it into a file.

A call uses one request of the key, however many ids it carries, so put up to 50 ids in one call instead of making 50 calls.
The first page of a playlist uses two. Before a job of more than about 20 calls, say how many it takes and ask. Run calls one
after another, and on a limit wait instead of trying again in a loop.

## 3. Rules for results

- **Play count 0** means fewer than 1,000 plays. Spotify does not show smaller numbers.
- **Lifetime or period.** Play counts are lifetime. `streams` in a chart belongs to that chart's day or week. Say which one.
- **History starts on 2026-11-26** and covers artists and songs that were on a Spotify chart, or that a key watches. An empty
  history does not mean there were no streams.
- **No money figures.** Streams do not say what an artist earned. If asked, give a range, name its source and call it an estimate.
- **Same name, other artist.** Check followers or a known song before using a search hit, and say which one you used.

## 4. Report back

1. The number that answers the question, with its date.
2. A table when there are two or more songs or artists.
3. The `open.spotify.com` link of each item.
4. Source: "Spotify Data API, read on <date>".

## 5. When the script cannot run

- `Could not reach spotify-proxy.checkleaked.cc`: the sandbox blocks the network. On Claude.ai, add that host to the allowed
  domains, or connect the MCP server `https://spotify-proxy.checkleaked.cc/mcp`, which has the same tools.
- No Python: the REST API and its `curl` examples are at <https://spotify-proxy.checkleaked.cc/docs>.
