# Changelog

## 0.3.0 - 2026-12-30

- A free trial from the conversation: `start_trial` mails the user a key and a 6-digit code, and `confirm_trial` takes the
  code. The other tools then work at once, without a restart.
- Buying from the conversation: `list_plans`, `buy_requests` and `purchase_status`. The user only pays, on a web page. With
  a key from spotify.checkleaked.cc the requests are added to it.
- The errors for a missing, expired or used-up key say so. The hosted server has the same tools.

## 0.2.0 - 2026-12-27

- `get_usage`: requests left, when the key ends, how long the balance lasts and the requests per day and endpoint. It is
  free. For keys from spotify.checkleaked.cc; RapidAPI shows the usage of its own keys.
- The server also runs with Node.js: `npx -y @checkleaked/spotify-api mcp`.

## 0.1.2 - 2026-12-22

- First release on PyPI: `uvx checkleaked-spotify-mcp` or `pip install checkleaked-spotify-mcp`. The server and its tools
  are the same as in 0.1.1.

## Documentation, 2026-12-22

- Fixed: the install commands named a PyPI package that was never published. The local server now installs from this
  repository's release tag, or runs with Docker.
- An Agent Skill, a Claude Code plugin and a Gemini CLI extension.

## Hosted server, 2026-11-26

- Two hosted-only tools, `get_play_count_history` and `get_artist_history`: daily series from
  the API's `/history` endpoints (collected since 2026-11-26). The package itself is unchanged.

## Hosted server, 2026-11-25

- The hosted server at `https://spotify-proxy.checkleaked.cc/mcp` also takes tool calls with
  no key, paid per call over [x402](https://www.x402.org): $0.005 in USDC on Base, settled only
  when the tool succeeds. The package itself is unchanged.

## 0.1.1 - 2026-11-01

- A hosted remote server at `https://spotify-proxy.checkleaked.cc/mcp` (Streamable HTTP) for
  Claude.ai, ChatGPT and other remote MCP clients: the same 12 tools, keys from
  spotify.checkleaked.cc by `Authorization: Bearer` or `?key=`. Listed in `server.json`.

## 0.1.0 - 2026-11-01

First release.

- 12 read-only tools over the CheckLeaked Spotify Data API: `search`, `get_tracks`,
  `get_track_play_count`, `get_track_insights`, `get_artists_stats`, `get_artist_overview`,
  `get_artist_insights`, `get_related_artists`, `get_album`, `get_playlist`, `get_chart`,
  `isrc_lookup`.
- Ids, `spotify:` URIs and `open.spotify.com` URLs accepted everywhere; bad input is
  rejected before a request is spent.
- RapidAPI (`spotify81`) and direct keys; direct keys are detected from their format.
- Readable errors for a missing or invalid key, trial limits, rate limits, exhausted quotas
  and outages.
- Also published as a container image, `ghcr.io/eduair94/spotify-data-mcp` (linux/amd64 and
  linux/arm64).
