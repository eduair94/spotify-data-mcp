# Spotify Data MCP Server

<!-- mcp-name: cc.checkleaked/spotify-data -->

[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/eduair94/spotify-data-mcp/blob/main/LICENSE)

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants (Claude Desktop,
Claude Code, Cursor, VS Code and other MCP clients) look up Spotify data: **track play
counts, artist monthly listeners, world rank and top cities, Top 200 and viral charts by
country, albums and playlists with per-track play counts, search, ISRC lookup, and genres,
moods and BPM**.

It is hosted, so there is nothing to install, or it runs on your machine. Either way it calls the
[CheckLeaked Spotify Data API](https://spotify.checkleaked.cc) with **your own API key**.
A free trial key needs no card. Step-by-step guide:
[spotify.checkleaked.cc/spotify-mcp-server](https://spotify.checkleaked.cc/spotify-mcp-server).

```bash
# hosted, nothing to install
claude mcp add --transport http spotify-data https://spotify-proxy.checkleaked.cc/mcp --header "Authorization: Bearer your-api-key"
# on your machine, with uv
uvx checkleaked-spotify-mcp
# on your machine, with Node.js
npx -y @checkleaked/spotify-api mcp
# on your machine, with Docker
docker run -i --rm -e SPOTIFY_API_KEY=your-api-key ghcr.io/eduair94/spotify-data-mcp
```

> Unofficial. Not affiliated with, endorsed by or sponsored by Spotify.
> Spotify is a trademark of Spotify AB.

## Ask things like

- "What are the monthly listeners of Bad Bunny and Karol G?"
- "Give me the play counts of every track on this album:
  https://open.spotify.com/album/3RQQmkQEvNCY4prGKE6oc5"
- "Show today's Top 200 in Brazil, top 20 only."
- "Which cities listen to Taylor Swift the most?"
- "Compare the streams of Blinding Lights and Bohemian Rhapsody."
- "List the first 30 tracks of Today's Top Hits with their play counts, sorted by plays."
- "What genres, moods and BPM does The Weeknd's music have?"
- "Which Spotify track has the ISRC USUG11904206?"
- "Who are the artists related to Rosalía, and how many monthly listeners does each have?"

## 1. Get an API key

Every user needs their own key. Pick one:

| Option | Cost | Where | `SPOTIFY_API_PROVIDER` |
| --- | --- | --- | --- |
| **Free trial**: 500 requests over 7 days, no card | Free | [spotify.checkleaked.cc/pricing#trial](https://spotify.checkleaked.cc/pricing#trial) | `direct` (detected automatically) |
| **RapidAPI** listing `spotify81` | Free Basic plan, paid tiers | [rapidapi.com/airaudoeduardo/api/spotify81](https://rapidapi.com/airaudoeduardo/api/spotify81) | `rapidapi` (default) |
| **Direct paid key** | From the pricing page | [spotify.checkleaked.cc/pricing](https://spotify.checkleaked.cc/pricing) | `direct` (detected automatically) |

Keys issued by spotify.checkleaked.cc (they start with `sapi_`) are sent to the direct API
automatically; any other key is treated as a RapidAPI key. Set `SPOTIFY_API_PROVIDER` only
to override that.

**Or let the assistant do it.** Add the server with no key and ask for something: it can start the free trial for you (you
give it your email and the code you receive) or open an order that you pay on a web page.

## 2. Add it to your MCP client

The local server runs with [`uvx`](https://docs.astral.sh/uv/) (part of `uv`; see the
[uv install guide](https://docs.astral.sh/uv/getting-started/installation/)), which takes
[`checkleaked-spotify-mcp`](https://pypi.org/project/checkleaked-spotify-mcp/) from PyPI and keeps it in
an isolated environment. Replace `your-api-key` with your key in the snippets below.

### No install: the hosted server (Claude.ai, ChatGPT, any remote MCP client)

The same 18 tools, plus a `fetch` tool for ChatGPT and two daily-history tools, are also hosted at `https://spotify-proxy.checkleaked.cc/mcp` (Streamable
HTTP). It takes any of the keys above: keys from spotify.checkleaked.cc (they start with `sapi_`)
are spent on the direct API, and any other key on RapidAPI's spotify81 listing, so a RapidAPI
subscription works too. Add `&provider=direct` or `&provider=rapidapi` to the URL to choose.

- **Claude.ai** (Settings → Connectors → Add custom connector) and **ChatGPT** (Settings →
  Connectors; also usable in deep research, which calls its `search` and `fetch` tools) cannot
  send custom headers, so put the key in the URL:
  `https://spotify-proxy.checkleaked.cc/mcp?key=your-api-key`. Treat that URL like a password.
- Clients that can send headers use `https://spotify-proxy.checkleaked.cc/mcp` with
  `Authorization: Bearer your-api-key`. With Claude Code:

  ```bash
  claude mcp add --transport http spotify-data https://spotify-proxy.checkleaked.cc/mcp --header "Authorization: Bearer your-api-key"
  ```

Each tool call spends one request of your key, as a direct API call would.

#### No key at all: pay per call with x402

AI agents that carry a wallet can use the hosted server without a key. A `tools/call` sent
with no key answers with an [x402](https://www.x402.org) payment request: **$0.005 in USDC on
Base** (`eip155:8453`) per tool call, valid for two minutes. The client signs the transfer and
repeats the call with it in `params._meta["x402/payment"]`; clients built on `@x402/mcp` do
that step for you. The payment settles only if the tool succeeds, and the receipt comes back in
`result._meta["x402/payment-response"]`. `initialize` and `tools/list` need neither a key nor
a payment. For steady use a key costs less (a 20,000-request pack is $9).

### Claude Desktop

Edit `claude_desktop_config.json` (Settings > Developer > Edit Config; macOS:
`~/Library/Application Support/Claude/claude_desktop_config.json`, Windows:
`%APPDATA%\Claude\claude_desktop_config.json`) and restart Claude Desktop:

```json
{
  "mcpServers": {
    "spotify-data": {
      "command": "uvx",
      "args": ["checkleaked-spotify-mcp"],
      "env": {
        "SPOTIFY_API_KEY": "your-api-key"
      }
    }
  }
}
```

If Claude Desktop cannot find `uvx`, put its full path in `command` (run `which uvx` on
macOS / Linux or `where uvx` on Windows).

### Claude Code

```bash
claude mcp add spotify-data -s user -e SPOTIFY_API_KEY=your-api-key -- uvx checkleaked-spotify-mcp
```

### Cursor

Add to `~/.cursor/mcp.json` (all projects) or `.cursor/mcp.json` (one project):

```json
{
  "mcpServers": {
    "spotify-data": {
      "command": "uvx",
      "args": ["checkleaked-spotify-mcp"],
      "env": {
        "SPOTIFY_API_KEY": "your-api-key"
      }
    }
  }
}
```

### VS Code (GitHub Copilot agent mode)

Add to `.vscode/mcp.json`. VS Code asks for the key once and stores it securely:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "spotify-api-key",
      "description": "Spotify Data API key",
      "password": true
    }
  ],
  "servers": {
    "spotify-data": {
      "type": "stdio",
      "command": "uvx",
      "args": ["checkleaked-spotify-mcp"],
      "env": {
        "SPOTIFY_API_KEY": "${input:spotify-api-key}"
      }
    }
  }
}
```

### Any other MCP client

Run `uvx checkleaked-spotify-mcp`
(stdio transport) with `SPOTIFY_API_KEY` in its environment. Without `uvx`:
`pip install checkleaked-spotify-mcp`, then run
`checkleaked-spotify-mcp` (or `python -m checkleaked_spotify_mcp`).

With Node.js instead of Python, run `npx -y @checkleaked/spotify-api mcp` with the same variable. It connects your app to
the hosted server, so it always has the newest tools.

### Docker

The same server is published as a container image (linux/amd64 and linux/arm64):

```bash
docker run -i --rm -e SPOTIFY_API_KEY=your-api-key ghcr.io/eduair94/spotify-data-mcp
```

In a client config, use `"command": "docker"` with
`"args": ["run", "-i", "--rm", "-e", "SPOTIFY_API_KEY", "ghcr.io/eduair94/spotify-data-mcp"]`
and `SPOTIFY_API_KEY` under `env`. Keep `-i`: the server speaks MCP over stdin and stdout.

### Gemini CLI

```bash
gemini extensions install https://github.com/eduair94/spotify-data-mcp
```

It asks for your key and starts the local server with `uvx`.

## Agent Skill

[`skills/spotify-data`](skills/spotify-data) teaches an assistant which tool answers which question and how to report the
numbers. It is instructions plus one Python file without dependencies, and it reads your key from `SPOTIFY_API_KEY`.

| Where | How |
| --- | --- |
| Claude Code | `/plugin install spotify-data --marketplace eduair94/spotify-data-mcp` |
| Codex, Cursor, Gemini CLI, Copilot | `npx skills add eduair94/spotify-data-mcp` |
| Claude apps | Upload [spotify-data-skill.zip](https://github.com/eduair94/spotify-data-mcp/releases/download/skill/spotify-data-skill.zip) and allow the host `spotify-proxy.checkleaked.cc` |
| A terminal | `python3 skills/spotify-data/scripts/spotify-data.py call get_chart country=br` |

## Configuration

| Variable | Required | Description |
| --- | --- | --- |
| `SPOTIFY_API_KEY` | yes | Your API key (see above). |
| `SPOTIFY_API_PROVIDER` | no | `rapidapi` (RapidAPI `spotify81.p.rapidapi.com`) or `direct` (`https://spotify-proxy.checkleaked.cc/spotify-data`). Default: detected from the key. |
| `SPOTIFY_API_BASE` | no | Override the base URL of the chosen provider. |

Without a key the server still starts, and every data tool answers with an error that says how
to get a free key, from inside your chat too. A key obtained in the chat is used until the server
stops: set the one from the mail as `SPOTIFY_API_KEY` to keep it.

## Tools

The data tools are read-only. Every id parameter accepts a bare id, a `spotify:` URI or an
`open.spotify.com` URL (with or without `/intl-xx/` and `?si=`).

| Tool | What it returns | Batch | Requests |
| --- | --- | --- | --- |
| `search` | Tracks, artists, albums or playlists matching a query, with ids and URLs (optionally play counts for tracks) | up to 20 hits | 1 |
| `get_tracks` | Track details: artists, album, release date, duration, ISRC, popularity, play count; optional genres / moods / BPM / credits | 50 tracks | 1 |
| `get_track_play_count` | Lifetime play counts with name, artists, release date | 50 tracks | 1 |
| `get_track_insights` | Genres, moods, activities (with weights), BPM, credits, lyrics flag, languages | 50 tracks | 1 |
| `get_artists_stats` | Monthly listeners, followers, world rank, popularity, genres, top 5 cities | 50 artists | 1 |
| `get_artist_overview` | Profile with stats, top tracks with play counts, latest release, discography counts, related artists, biography, links | 1 artist | 1 |
| `get_artist_insights` | Genre, mood and tempo profile from the artist's top tracks | 20 artists | 1 |
| `get_related_artists` | "Fans also like" artists | 1 artist | 1 |
| `get_album` | Album details and every track with its play count, plus the album total | 1 album | 1 |
| `get_playlist` | Name, owner, followers, description and up to 100 tracks per page with play counts | 100 tracks | 2 on the first page, then 1 |
| `get_chart` | Top 200, viral, top artists or top albums for a country (daily or weekly, latest or by date), optional play counts | up to 200 entries | 1 |
| `isrc_lookup` | Spotify tracks for an ISRC | 1 ISRC | 1 |
| `get_usage` | Requests left on your key, when it ends, how long the balance lasts, requests per day and endpoint | - | free |

With no key, or when its requests run out, these get you going again. They need no key and spend no request:

| Tool | What it does |
| --- | --- |
| `start_trial` | Mails you a trial key (500 requests, 7 days, no card) and a 6-digit code |
| `confirm_trial` | Takes the code; the other tools then run on the trial |
| `list_plans` | Request packs and prices |
| `buy_requests` | Opens an order and returns the page where you pay. Nothing is charged until you pay there |
| `purchase_status` | Whether it is paid; the other tools then use what you bought |

**Hosted server only** (not in this package yet): two daily-history tools over the API's
`/history` endpoints, collected once a day since 2026-11-26 for every track and artist on the
Spotify charts of any market ([guide](https://spotify.checkleaked.cc/spotify-stream-history-api)):

| Tool | What it returns | Batch | Requests |
| --- | --- | --- | --- |
| `get_play_count_history` | Daily lifetime play counts and the streams gained each day, over the last 1-366 days | 10 tracks | 1 |
| `get_artist_history` | Daily monthly listeners, followers and world rank with the day-over-day change | 10 artists | 1 |

Outputs are compact JSON: ids, names, numbers and `open.spotify.com` URLs, with lists capped,
so they fit in the model's context. Notes:

- Spotify shows a play count of **0** for tracks with fewer than 1,000 plays.
- Play counts are lifetime plays; chart `streams` are the plays in that chart's day or week.
- Results may be cached by the API for a while (play counts about an hour).
- Lyrics, audio downloads, webhooks, tracking and AI endpoints of the API are deliberately
  not exposed.

## Privacy

The server only talks to the API you configure (RapidAPI's `spotify81.p.rapidapi.com` or
`spotify-proxy.checkleaked.cc`) and, only for the trial and purchase tools, to the key checkout
(`spotify-sub.checkleaked.com`), which gets your email and, for a top-up, your direct key; never a RapidAPI key. It sends your key in the `x-rapidapi-key` header, stores
nothing on disk and has no telemetry. Requests carry a `checkleaked-spotify-mcp/<version>`
user agent.

The hosted server passes each tool call to the same API with your key and keeps no
conversation data. A key sent in the URL can appear in request logs like any URL, so prefer
the `Authorization` header where your client supports it.

A call paid with x402 carries a signed USDC transfer from your wallet: the facilitator
(PayAI) sees it to verify and settle it, and once settled it is public on Base like any
on-chain transfer.

## Development

```bash
git clone https://github.com/eduair94/spotify-data-mcp
cd spotify-data-mcp
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                                          # offline tests (recorded API answers)
SPOTIFY_MCP_LIVE=1 SPOTIFY_API_KEY=... pytest -m live   # optional live smoke test
```

Built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
and the [`checkleaked-spotify-api`](https://pypi.org/project/checkleaked-spotify-api/) SDK.
API reference: [spotify-proxy.checkleaked.cc/docs](https://spotify-proxy.checkleaked.cc/docs).
Service status: [spotify.checkleaked.cc/status](https://spotify.checkleaked.cc/status).

## License

[MIT](https://github.com/eduair94/spotify-data-mcp/blob/main/LICENSE)
