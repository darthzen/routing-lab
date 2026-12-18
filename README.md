# routing-lab

A live demo page for OpenRouter routing. One prompt runs against up to four
"lanes" side by side. Each lane is its own routing configuration: a model
router (Auto, Auto Code, Pareto, Fusion, Free) or a fixed model, plus provider
routing (sort, only/ignore/order, fallbacks, ZDR, data collection, price caps,
throughput and latency floors, quantizations) and reasoning effort.

Each lane shows the served model, the host, cost, time to first token, total
time and tokens/sec, plus a Routing tab built from `openrouter_metadata`
(candidates considered, attempts, the Auto Router's reasoning and candidate
list) and a live table of every host for the served model with price,
latency, throughput and uptime. A comparison table ranks the lanes.

## Layout

- `app/server.py`: stdlib Python proxy. Adds the API key, sends
  `X-OpenRouter-Metadata: enabled`, streams SSE back, caches `/models`,
  `/providers` and endpoint lookups for 10 minutes. No prompt logging; one
  `META` line per request (requested model, served model, provider, cost).
- `app/static/index.html`: the whole UI, no build step.
- `Dockerfile`: SUSE BCI Python 3.13, runs as UID 10001.

## Configuration

| Env | Default | Meaning |
|---|---|---|
| `OPENROUTER_API_KEY_FILE` | unset | Path to a file holding the key (preferred) |
| `OPENROUTER_API_KEY` | unset | Key in the environment (fallback) |
| `ROUTING_LAB_BASIC_AUTH_FILE` | unset | File holding `user:password`; every path except `/healthz` then needs HTTP Basic auth. Unreadable file = all requests refused |
| `ROUTING_LAB_PORT` | 8080 | Listen port |
| `ROUTING_LAB_MAX_TOKENS_CAP` | 8192 | Hard cap on `max_tokens` per request |
| `ROUTING_LAB_TITLE` / `ROUTING_LAB_REFERER` | | Sent as app attribution headers |
| `OPENROUTER_BASE` | `https://openrouter.ai/api/v1` | Upstream (tests point this at a mock) |

## Local run

    OPENROUTER_API_KEY=... python3 app/server.py   # http://localhost:8080

`tests/mock_upstream.py` serves OpenRouter-shaped responses on :9911 for
offline UI work: `OPENROUTER_BASE=http://127.0.0.1:9911 OPENROUTER_API_KEY=test-key`.

## Deployment

lab-fleet bundle `33-routing-lab` (namespace `routing-lab`), LAN-only at
`https://routing-lab.ash4d.com` through Traefik.
