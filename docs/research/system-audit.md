# AgentPredictMMA — Legacy (v1) System Audit and Quantitative Baseline

**Audit date:** 2026-12-05, 23:05–23:50 CST (2026-12-06 05:05–05:50 UTC).
**Scope:** the seven production containers (`ap-pm ap-mma ap-engine ap-rag ap-gateway ap-dash ap-tunnel`) serving https://agentpredictmma.com, the repo at `/home/samad/AgentPredict` (branch `samad`), and the host (Fedora 43, rootless podman 5.8.4).
**Deployed code:** image label `org.agentpredict.git-sha=d4c807f` (images built 2026-08-27, containers created 2026-10-01, last started 2026-12-04 17:13 CST by a host reboot). `git diff d4c807f..HEAD` touches only `dashboard/.dockerignore` inside the runtime directories, so production equals the repo for all runtime code.
**Method:** read-only. Nothing in production was stopped, restarted, rebuilt or reconfigured; no repo source or git state was changed (this file is the only write, left uncommitted). Tests ran in the existing `.venv-test`, in throwaway containers, or on a temp copy. Two read-only calls used the owner's keys from inside running containers (one BallDontLie `/events`, one Pinecone `describe_index_stats`); no secret values were printed. All times are America/Chicago.

Evidence labels used below: **[M]** measured in this audit, **[L]** derived from journald logs, **[C]** read from code/config, **[W]** looked up on the web on the audit date, **[E]** estimate with stated assumptions.

---

## 1. Summary table of baseline numbers

| Area | Metric | Baseline | Basis |
|---|---|---|---|
| **Availability** | Site reachable, 2026-08-30 → 2026-12-05 (97.6 days of retained logs) | **78.2 %** (509 h down in 2 outages of 11.5 d and 9.8 d) | L |
| | AI explanations produced | **0 for 62.8 days** (last success 2026-10-04 03:12:32 CDT; first "prepayment credits are depleted" 03:47:46 CDT) | L |
| | Live fight stats (BallDontLie paid endpoints) | **dead since 2026-10-06/09** (last stat event Oct 6; HTTP 401 since Oct 9; key is on the Free tier today) | L, M |
| | `/health` during all of the above | `200 {"status":"ok"}` except ~2–3 % of seconds, when it flaps to 503 for an unrelated reason | M |
| **Tests** | Python unit (agents + rag + gateway) | **112 collected: 111 pass, 1 fail**, 2.4 s (handoff claims 109 green) | M |
| | Dashboard vitest / `tsc --noEmit` | **51 / 51 pass** (6 files, 1.5 s); tsc clean (handoff claims 42) | M |
| | C++ engine GTest | **47 / 47 pass**, 0.63 s | M |
| | CI, integration, end-to-end, load tests | none | C |
| **Code size** | Runtime source (non-test, non-generated) | **5,948 lines** (engine 772, agents 1,619, rag 1,025, gateway 616, dashboard 1,768, proto 148) | M |
| | Test code | 3,013 lines | M |
| **Runtime** | Containers / images | 7 containers; images 582 + 408 + 394 + 394 + 50 + 65 MB | M |
| | Memory / CPU | **≈ 400 MB RSS total; 2.85 % of one core** (host: 16 threads, 62 GB) | M |
| | Persistent state | **none** (0 volumes, no database); only external state is 7,210 Pinecone vectors | M |
| **Web performance** | TTFB `/` (3 runs) | 121–209 ms (median 132 ms) | M |
| | First load | **5 requests, 76 KB transferred** (HTML 1.4 KB, JS 58.6 KB, CSS 5.2 KB, Cloudflare beacon 10.5 KB + RUM ping) + 1 WebSocket | M |
| | JS bundle | 175.8 KB raw / **55.2 KB gzip**; CSS 19.3 KB / 4.5 KB gzip | M |
| | Time to first data over WebSocket | open 175 ms, first message 179 ms, full replay (203 msgs, 280 KB) done at ≈ 1.0 s | M |
| | Lighthouse 12.8.2 mobile (median of 3) | **Perf 89 · A11y 94 · Best-practices 100 · SEO 91**; FCP 1.94 s, LCP 2.35 s, TBT 208 ms, CLS 0.125 | M |
| | Lighthouse desktop (median of 3) | **Perf 75 · A11y 94 · BP 100 · SEO 91**; FCP 0.60 s, LCP 0.60 s, TBT 10 ms, **CLS 1.10** | M |
| **SEO** | Content visible without JavaScript | **none** (`<div id="root"></div>`); 1 URL; no robots.txt, sitemap, canonical, Open Graph, Twitter card or JSON-LD | M |
| **WebSocket** | Messages per minute per client | **8.7 msgs/min, 11.7 KB/min** (≈ 12,600 msgs and 16.9 MB per client-day) | M |
| | Events carrying a non-zero change | **0 of 160 market events (0 %)** in a 10-minute capture; the other 130 messages were schedule sentinels | M |
| **External APIs** | Polymarket requests/day | **≈ 19,000** (≈ 16,000 list polls + 280 cache refreshes + 2,880 history calls at 10 markets) | C, M |
| | Polymarket bytes downloaded | **7.30 GB in 30.1 h ≈ 5.8 GB/day**; the list endpoint is CDN-cached for 300 s, so ≥ 98 % of polls return byte-identical data | M |
| | BallDontLie requests/day | ≈ 3,170 on normal days, ≈ 5,300–6,050 on event days (limit on this key: 5 req/min) | C, L, M |
| **Logs** | User journal size | **3.8 GB** (at the journald cap); 91 % written during the 9.8-day outage | M |
| | Log growth/day | normal ≈ 9,600 lines ≈ 0.95 MB text ≈ 5 MB on disk; outage ≈ 688,000 lines ≈ 51 MB text ≈ **390 MB on disk** | L |
| **Traffic** | Real browser sessions (WebSocket upgrades from external IPs) | **121 in 79 active days ≈ 1.5/day**, 102 distinct IPs | L |
| | All HTTP requests | 48,634 (median 303/day); 10,205 distinct paths, i.e. mostly vulnerability scanners | L |
| **Cost** | Current cash cost | **≈ $0.90/month** (domain only); every paid feature has lapsed | W, M |
| | Cost as designed, when working | ≈ $45–62/month (BallDontLie GOAT $39.99 + Gemini ≈ $3–21 + domain) | W, E |
| | Gemini cost per AI explanation | **≈ $0.003** (range $0.0008–$0.006, dominated by unmeasurable thinking tokens) | C, W, E |

---

## 2. Headline findings

1. **The product's three differentiators are all down, and nothing noticed.** AI explanations stopped 2026-10-04, paid fight stats stopped by 2026-10-09, and the whole site was unreachable for 9.8 days in late November. `/health` was hit 41 times in 98 days, so no monitor exists.
2. **"Real-time" odds are a 5-minute CDN cache polled every 5 seconds.** The Gamma endpoint returns `cache-control: public, max-age=300`; six polls over 61 s returned the same SHA-256. The agent downloads 5.8 GB/day to learn at most 288 new facts.
3. **The RAG layer has no knowledge source.** Pinecone holds only strings the system wrote itself ("Polymarket UFC 335 A vs. B: outcome 'A' probability 0.2400 delta +0.0200"). The prompt's "recent context" is 20 zero-delta re-baselines plus 20 schedule sentinels. The model is asked why odds moved and given no news, injuries, weigh-ins or fight data.
4. **Availability was 78 %,** from two operational causes: no user lingering (containers died when an SSH session ended) and a Wi-Fi drop that rootless networking never recovered from.
5. **Usage is about 1.5 real sessions per day.** The architecture (C++ engine, gRPC, seven containers) is sized for a load roughly five orders of magnitude above the 0.15 events/s it carries.

---

## 3. Baseline metrics (with commands)

### 3.1 Test suites

| Suite | Result | Command |
|---|---|---|
| Python unit | 111 passed, 1 failed, 6,663 warnings, 2.35 s. Per component: agents 38, rag 48, gateway 26 | `PINECONE_API_KEY=fake GOOGLE_API_KEY=fake PINECONE_INDEX_NAME=agentpredict .venv-test/bin/pytest agents/tests/unit rag/tests/unit gateway/tests/unit -q -p no:cacheprovider` |
| Dashboard | 51 passed (6 files), `tsc` exit 0, `vite build` 1.76 s | see below |
| C++ engine | 47/47 passed, 0.63 s | `podman run --rm --network none localhost/agentpredict-engine:prod bash -lc 'cd /app/engine/build && ctest'` |

Dashboard command (temp copy, repo untouched):

```bash
T=$(mktemp -d) && cp -r dashboard/. "$T"/ && rm -rf "$T"/node_modules "$T"/dist
podman run --rm -v "$T":/app:Z -w /app docker.io/library/node:20-slim bash -c \
  'npm install --no-audit --no-fund >/dev/null 2>&1; npx vitest run; npx tsc --noEmit; echo tsc=$?; npx vite build'
```

Notes:

- **The one Python failure is a date-dependent defect:** `agents/tests/unit/test_mma_agent.py::test_poll_upcoming_emits_only_ufc_in_window` asserts 1 emitted card and gets 2. `MMAAgent._refresh_upcoming` (`agents/mma/agent.py:215-224`) queries two years whenever the month is ≥ 11; the mock returns the same list for both and the agent does not de-duplicate by event id. The test fails every November and December.
- **C++ tests were not run with the RUNBOOK command.** That command runs `cmake --build` and `ctest` inside the live `ap-engine` container, which writes to the production container. The test binary is already baked into the image, so an ephemeral, network-less container from the same image gives the same result without touching production.
- The `agents/tests/api` and `rag/tests/api` suites need live keys and were not run.
- The built bundle hash (`index-Cng3lPAE.js`) matches the file served in production.
- The 6,663 warnings are Python 3.14 `asyncio` deprecations from `pytest-asyncio` 0.23/Starlette.

### 3.2 Lines of code

Command: `git ls-files -- <paths> | xargs cat | wc -l` (lock file and PNGs excluded).

| Component | Lines | Non-blank |
|---|---:|---:|
| engine/src (C++20) | 772 | 635 |
| engine/tests | 459 | 385 |
| engine CMake + Dockerfile | 116 | 95 |
| agents (polymarket, mma, shared; includes mock clients) | 1,619 | 1,360 |
| agents/generated (protobuf stubs) | 369 | 318 |
| agents/tests | 731 | 549 |
| rag | 1,025 | 846 |
| rag/tests | 821 | 632 |
| gateway | 616 | 499 |
| gateway/tests | 376 | 273 |
| dashboard/src (no tests) | 1,768 | 1,594 |
| dashboard/src/tests | 626 | 564 |
| dashboard config (html, nginx, Dockerfiles, package.json, ts/js config) | 266 | 243 |
| proto | 148 | 121 |
| scripts | 513 | 453 |
| compose files + Makefile | 354 | 320 |
| docs (handoff, agentdocs, humandocs, README) | 1,367 | 1,121 |

Repo history: 62 commits, 2026-03-01 → 2026-12-05, 5 author identities (46/7/4/4/1 commits).

### 3.3 Containers, images, resources

Commands: `podman ps -a`, `podman images`, `podman system df`, `podman stats --no-stream` (5 samples averaged), `podman inspect <c>`.

| Container | Image (size) | Mem (avg) | CPU (avg since start) | Net in / out since 12-04 17:13 |
|---|---|---:|---:|---|
| ap-pm | agentpredict-agents:prod (394 MB) | 67.6 MB | 1.65 % | **7.30 GB** / 44 MB |
| ap-mma | agentpredict-agents:prod (394 MB) | 37.9 MB | 0.24 % | 33.7 MB / 17.3 MB |
| ap-engine | agentpredict-engine:prod (582 MB) | 58.1 MB | 0.16 % | 26.2 MB / 40.1 MB |
| ap-rag | agentpredict-rag:prod (394 MB) | 111.2 MB | 0.26 % | 18.8 MB / 4.3 MB |
| ap-gateway | agentpredict-gateway:prod (408 MB) | 71.4 MB | 0.26 % | 17.8 MB / 4.1 MB |
| ap-dash | agentpredict-dashboard:prod (49.9 MB) | 22.0 MB | 0.00 % | 0.4 MB / 1.5 MB |
| ap-tunnel | cloudflare/cloudflared:latest (64.7 MB, v2026.7.0) | 40.1 MB | 0.28 % | 42 MB / 72 MB |
| **Total** | | **≈ 408 MB** | **2.85 % of one core** | |

- Image store: 72 images, 3.06 GB, 98 % reclaimable (dev tags and dangling layers). Volumes: 0.
- Every container: `--restart=always`, log driver journald, no memory or CPU limit, default pids limit 2048, no `--read-only`, no `--cap-drop`, `NoNewPrivs: 0`, no active healthcheck (the Dockerfile `HEALTHCHECK` is dropped because the images are OCI format; `podman inspect` shows `Healthcheck=<nil>`).
- All Python containers and nginx's master run as uid 0 inside the rootless user namespace; only cloudflared runs as 65532.
- Host: i7-5960X (8C/16T), 62 GB RAM (59 GB available), 100 GB root at 32 %, Quadro M4000. Linger is enabled and `podman-restart.service` is enabled.

### 3.4 Public-site performance (manual)

```bash
curl -s -o /dev/null -w 'dns=%{time_namelookup} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download}\n' https://agentpredictmma.com/
curl -s -H 'Accept-Encoding: gzip' -o /dev/null -w '%{size_download}\n' https://agentpredictmma.com/assets/index-Cng3lPAE.js
```

| Item | Value |
|---|---|
| TTFB `/` | 132, 121, 209 ms (HTTP/2, Cloudflare; `cf-cache-status: DYNAMIC`, `cache-control: no-cache`) |
| TTFB `/health` | 135 ms |
| HTML | 963 B at origin (1,330 B after Cloudflare injects its analytics beacon) |
| JS `index-Cng3lPAE.js` | 175,767 B raw; 55,233 B gzip; 56,544 B br; `immutable, max-age=31536000` |
| CSS `index-CBa3qW9X.css` | 19,292 B raw; 4,478 B gzip |
| Requests on first load | 5 HTTP (document, script, stylesheet, Cloudflare `beacon.min.js`, RUM ping) + 1 WebSocket |
| Transfer on first load | 76.2 KB HTTP + 280 KB WebSocket replay |
| Origin compression | none. nginx has no `gzip` directive; Cloudflare compresses at the edge |

Caveat: the measuring host is the origin host, so the path is host → Cloudflare edge → tunnel → same host. Latency figures are a best case for a US visitor.

### 3.5 Lighthouse

Ran Lighthouse 12.8.2 with Debian Chromium 156 inside a throwaway `node:20-slim` container, 3 runs per form factor, default simulated throttling.

```bash
podman run --rm -v "$OUT":/out:Z docker.io/library/node:20-slim bash -c '
  apt-get update -qq && apt-get install -y -qq --no-install-recommends chromium ca-certificates >/dev/null
  export CHROME_PATH=$(which chromium); npm install -g lighthouse >/dev/null 2>&1
  F="--headless=new --no-sandbox --disable-dev-shm-usage"
  for i in 1 2 3; do
    lighthouse https://agentpredictmma.com/ --quiet --chrome-flags="$F" --output=json --output-path=/out/mobile-$i.json
    lighthouse https://agentpredictmma.com/ --quiet --preset=desktop --chrome-flags="$F" --output=json --output-path=/out/desktop-$i.json
  done'
```

| Metric | Mobile (runs) | Mobile median | Desktop (runs) | Desktop median |
|---|---|---:|---|---:|
| Performance | 92, 88, 89 | **89** | 75, 79, 75 | **75** |
| Accessibility | 94, 94, 94 | **94** | 94, 94, 94 | **94** |
| Best practices | 100 ×3 | **100** | 100 ×3 | **100** |
| SEO | 91 ×3 | **91** | 91 ×3 | **91** |
| FCP | 1.76, 2.02, 1.94 s | 1.94 s | 0.72, 0.60, 0.56 s | 0.60 s |
| LCP | 1.76, 2.35, 2.41 s | 2.35 s | 0.72, 0.60, 0.57 s | 0.60 s |
| TBT | 189, 331, 208 ms | 208 ms | 20, 0, 10 ms | 10 ms |
| CLS | 0.125, 0.057, 0.125 | 0.125 | 1.197, 0.467, 1.097 | **1.097** |
| Speed Index | 1.76, 2.02, 1.94 s | 1.94 s | 0.72, 0.63, 0.59 s | 0.63 s |

- The desktop performance score is held down entirely by layout shift: feed rows and cards are inserted as WebSocket replay arrives (shifting nodes are the feed rows and `<main>`). "Good" CLS is ≤ 0.1.
- Other flags: 22 KiB unused JavaScript, render-blocking CSS (350 ms mobile), DOM of 1,563 elements.
- The SEO score of 91 is misleading: Lighthouse executes JavaScript. Its only SEO failure is `robots.txt is not valid — 22 errors`, because `/robots.txt` returns the HTML shell.

### 3.6 SEO state

Command: `curl -s https://agentpredictmma.com/` plus probes of `/robots.txt`, `/sitemap.xml`, `/nonexistent-page`.

| Check | State |
|---|---|
| What a non-JS crawler sees | `<title>`, one meta description, an empty `<div id="root">`. No headings, text or links |
| Title | "AgentPredict MMA — Live Odds & AI Fight Analysis" (48 chars) |
| Meta description | present (99 chars) |
| Indexable URLs | 1. No routes, no fighter, event or fight pages |
| robots.txt / sitemap.xml | absent. Both return **HTTP 200 with the SPA shell** (`try_files … /index.html`) |
| Status codes | every unknown path returns 200 (soft 404), including `/.env` and `/.git/config` |
| Canonical / `www` | no canonical tag; `www.` serves a duplicate with 200 instead of redirecting |
| Open Graph / Twitter card | none, so shared links have no preview |
| Structured data (JSON-LD) | none |
| Favicon | inline SVG data URI; no apple-touch-icon or web manifest |
| `<h1>` | none in the app (8 `<h2>`, 0 `<h1>` in `dashboard/src`) |
| Crawler interest [L] | Googlebot 474 requests, Bingbot 363, GPTBot 218, ClaudeBot 974 in 79 days, all receiving an empty shell |

### 3.7 Accessibility quick checks

- Lighthouse accessibility 94. The one failing audit is **color contrast: 49 nodes (mobile), 53 (desktop)**. Examples: `text-slate-600` `#475569` on `#0a1022` = **2.49:1** at 11–12 px; `text-slate-500` `#64748b` = 3.97–4.23:1; the blue "PM" badge 3.89:1. WCAG AA needs 4.5:1.
- Body text as small as 11 px.
- Landmarks: one `<header>`, one `<main>`; no `<nav>`, no `<footer>`, no skip link, no `<h1>`.
- Live regions: none. Feed updates are not announced (`aria-live` appears nowhere); there is 1 `aria-label` and 1 `aria-hidden` in the whole app.
- Charts are bare SVG sparklines with no text alternative.
- Not checked: keyboard order, screen-reader pass, reduced-motion handling.

### 3.8 WebSocket stream

A 600-second capture of `wss://agentpredictmma.com/ws` with the script in Appendix A (`.venv-test/bin/python ws_probe.py 600`).

| Metric | Value |
|---|---|
| Handshake → open | 175 ms |
| First message | 179 ms |
| Replay burst on connect | **203 messages, 280,215 bytes in 0.85 s** |
| Distinct things described by the replay | 10 markets + 2 schedule cards (12 entities) |
| Live messages after replay | 87 in 597 s = **8.74/min**; 116,477 B = **11.7 KB/min** |
| Per-minute pattern | 10, 5, 13, 5, 13, 5, 13, 5, 13, 5 (4 sentinels/min + 10 market re-baselines every 120 s) |
| Message types | 160 market events, 130 `FIGHT_UPCOMING` sentinels, 0 predictions |
| **Market events with delta ≠ 0** | **0 / 160 (0.00 %)** |
| Message size | median 731 B, mean 1,368 B, max 2,487 B (each market event repeats a 34-point history) |
| Per connected client per day | ≈ 12,600 messages, ≈ 16.9 MB |

The capture was taken on a quiet Saturday night a week before UFC 335, with $0–$11.4 K volume per market. Fight-week and live figures will be higher; this audit did not observe a live card.

### 3.9 External API call volume

**Polymarket (no key).** [C] `agents/polymarket/agent.py` polls every 5 s; each poll calls `get_markets()` (300 s cache) and then `get_prices()`, which calls `_fetch_current()` unconditionally (`client.py:330`), so the 2.54 MB list is fetched on every poll.

| Call | Frequency | Per day |
|---|---|---:|
| `GET gamma-api…/events/pagination?tag_slug=ufc&closed=false&limit=100` from `get_prices` | every 5 s + ≈ 0.4 s latency | ≈ 16,000 |
| Same, from `get_markets` cache refresh | every ≈ 305 s (283/day logged) | ≈ 283 |
| `GET clob…/prices-history` | once per market per 300 s | 2,880 at 10 markets (8,640 at the 30-market cap) |
| `GET gamma-api…/markets` fallback | every poll when no fight is listed (2026-11-21 → 11-24) | +16,000 on such days |
| **Total** | | **≈ 19,000/day today; ≈ 25,000 with a full slate** |

[M] Payload: 2,540,453 B uncompressed, 262,782 B gzip; 47 events with 697 embedded markets, of which 10 are fights. Response headers: `cache-control: public, max-age=300`, served by CloudFront with an incrementing `age`. Six fetches over 61 s were byte-identical. At most 288 distinct responses per day are possible, so ≥ 98.2 % of the ≈ 16,000 daily polls are redundant. Measured cost: `ap-pm` received 7.30 GB in 30.1 h (5.8 GB/day, ≈ 175 GB/month on a residential line).

**BallDontLie.** [C] `agents/mma/agent.py` polls every 30 s.

| Call | Frequency | Per day |
|---|---|---:|
| `GET /events?date=<today UTC>` | every 30 s | 2,880 |
| `GET /events?year=Y` | every 600 s, two years in Nov–Dec | 288 (144 otherwise) |
| `GET /fights?event_ids[]=…` | every 30 s while an event is scheduled today; **HTTP 401** since Oct 9 | ≈ 2,130–2,850 on event days [L] |
| `GET /fight_stats` | never reached (401 upstream) | 0 |
| **Total** | | **≈ 3,170 normal; ≈ 5,300–6,050 event days** |

[M] The key's response header is `x-ratelimit-limit: 5` per minute (Free tier); one audit call saw `x-ratelimit-remaining: 1`. [L] 28,389 requests have returned 401 since 2026-10-09 across 10 event days; zero 429s were logged.

**Gemini.** [L] 2,929 explanations were emitted between 2026-08-30 and 2026-10-04 (mean 115/day over the 22 full working days, range 19–383). Each cycle is 2 `embed_content` calls plus 1 `generate_content`. Since Oct 4: 4,154 failed cycles (median 64/day, max 306), each one a rejected embedding call.

**Pinecone.** [M] Index `agentpredict`: serverless, aws us-east-1, 768-dim cosine, **7,210 vectors** (7,104 `market_events`, 106 `fight_events`), ≈ 25 MB. Each cycle is 2 queries + 1 upsert; currently 0 because cycles fail before reaching Pinecone. A second index named `1` (1,024-dim) exists in the same Pinecone project and does not belong to this code.

### 3.10 Logs

Commands: `journalctl --user --disk-usage`; `ls -la /var/log/journal/*/user-1000*`; a full scan with `journalctl --user -o json --output-fields=CONTAINER_NAME,SYSLOG_IDENTIFIER,MESSAGE,__REALTIME_TIMESTAMP` bucketed by day and container (7,494,982 entries, 4 min 34 s).

| Period | Lines/day | Message text/day | Journal on disk/day |
|---|---:|---:|---:|
| Normal (2026-10-05 → 11-20, 47 days, median) | 9,605 | 0.95 MB | ≈ 5 MB |
| Outage (2026-11-25 → 12-03, median) | 687,736 | 50.9 MB | ≈ 390 MB (one 96 MB file every 5 h 55 m) |
| Since reboot (30 h) | — | — | 24 MB |

- Total: 3.8 GB in 47 files; `/var/log/journal` is 4.1 GB, at journald's default cap, so the oldest entries are being evicted (retention starts 2026-08-30).
- 36 of the 47 files (≈ 3.46 GB, 91 %) were written between 11-25 and 12-04.
- Outage-day sources: `ap-pm` 455 K lines, `ap-mma` 165 K, `pasta` 46 K, `ap-tunnel` 18 K. Cause: a full Python traceback for every failed poll, with retries, and no backoff in the agent loop.
- Normal-day composition: `ap-gateway` ≈ 2,800 lines (29 %), of which ≈ 2,400 are the keepalive reconnect loop (6 lines × 398/day).

### 3.11 Availability and traffic timeline (from journald)

| When | What happened | Evidence |
|---|---|---|
| 2026-08-30 11:20 | Earliest retained log; stack running in real mode | first journal entry |
| 2026-09-01 | 56 RAG cycles failed with `429 Quota exceeded … embed_content_requests_per_minute` | ap-rag |
| 2026-09-22 13:00 → 10-04 00:00 | **Outage 1, 11.5 days.** Host rebooted 13:20; stack redeployed 13:32; user systemd session exited 13:34:34 and took every container with it. Same again after a relaunch on 10-01 01:06. Fixed by commit `1e5f2a2` (linger + `podman-restart.service`) | `Reached target exit.target`; engine start lines |
| 2026-10-04 03:12 → 03:47 | **Gemini prepaid credits depleted**, 3 h 47 m after the stack came back; only 8 explanations were produced that night | ap-rag |
| 2026-10-06 18:34 | Last live fight-stat event from BallDontLie | ap-mma |
| 2026-10-09 19:00 | First `HTTP 401` from BallDontLie `/fights` | ap-mma |
| 2026-11-21 15:12 → 11-24 22:57 | No UFC fight markets listed; agent logged "no on-theme markets" 57,236 times | ap-pm |
| 2026-11-24 22:54:57 → 12-04 17:13 | **Outage 2, 9.8 days.** Wi-Fi beacon loss on `wlp9s0`; the host re-associated but rootless `pasta` networking never recovered ("Dropping datagram with no flow"), so every container lost DNS and egress and the tunnel could not connect. 0 public requests 11-25 → 12-03. Ended by a manual reboot | wpa_supplicant, pasta, ap-tunnel, ap-dash |
| 2026-12-05 | Running; Gemini 429s continue (239 failed cycles); 2,131 BallDontLie 401s | |

Availability: 2,341 h in the window; down 275 h + 234 h = 509 h → **78.2 %**. Before 2026-08-30 is unknown: boot records show the host up 07-10 → 07-15 and then 08-30 onward.

Traffic, 79 active days of nginx access logs (IP addresses hashed, none recorded here):

| Metric | Value |
|---|---|
| Requests | 48,634 total; median 303/day; 100 MB of bodies served |
| Status codes | 200: 44,112 · 405: 2,115 · 304: 1,489 · 206: 600 · 404: 169 · 101: 139 |
| Distinct paths requested | 10,205 (the SPA has one). Top probes: `/wp-admin/install.php` 986, `/.env` 487, `/.env.local` 339, `/wp-login.php` 282, `/.git/config` 196 — all answered 200 |
| `GET /` | 3,818 (median 37/day) |
| JS bundle fetches | 260; 197 distinct external IPs |
| **WebSocket sessions (JS actually ran)** | **139 total, 121 external, 102 distinct IPs; ≈ 1.5/day; 60 of 79 days had at least one** |
| Median WebSocket session transfer | 49.7 KB |
| Referrers | own domain, port-scan artifacts, `www.google.com` 228 |

---

## 4. Cost audit

### 4.1 Dependencies, implied tier, list prices

| Dependency | Used for | Tier implied by code, logs and measurement | List price (2026-12-05) | Current monthly cost |
|---|---|---|---|---:|
| **Google Gemini API** (AI Studio key) | `gemini-2.5-flash` generation; `gemini-embedding-001` embeddings (768-dim) | Paid tier on **prepaid credits, depleted since 2026-10-04**. `gemini-2.5-flash` is deprecated and requests auto-route to `gemini-3.5-flash-lite` | 3.5 Flash-Lite: $0.30 / 1M input, $2.50 / 1M output incl. thinking. Embedding-001: $0.15 / 1M (shutdown 2028-05-14). Both list a free tier | **$0** (every call returns 429) |
| **Pinecone** | Vector store, serverless aws us-east-1 | Consistent with **Starter (free)**: 25 MB of 2 GB, one region | Starter $0 (2 GB, 1M read units, 2M write units/month). Standard: $50/month minimum, $0.33/GB, $16–18/M reads, $4–4.50/M writes | **$0** if Starter; $50 if Standard (not determinable) |
| **BallDontLie MMA API** | Schedule; live stats (dead) | Config says GOAT (`BALLDONTLIE_GOAT_TIER=1`). The key is on **Free** now (`x-ratelimit-limit: 5`). GOAT-only data flowed until 2026-10-06 | Free $0 (5 req/min; events and fighters only). ALL-STAR $9.99/month. GOAT $39.99/month or $383.90/year. Per league | **$0** now; was $39.99/month while live stats worked |
| **Polymarket Gamma + CLOB** | Odds and 1-week price history | Public and unauthenticated; the client sends a spoofed desktop-Chrome User-Agent because the edge rejects default clients | Free | $0 |
| **Cloudflare** | DNS, CDN/TLS, Tunnel, Web Analytics beacon | Free-plan features only are in evidence | Free plan $0 | $0 (plan not confirmable) |
| **Domain** `agentpredictmma.com` | — | Cloudflare Registrar; created 2026-07-09, expires 2027-07-09 | .com at cost: $10.44–$11.17/year across sources; a Verisign increase of ≈ $0.71 took effect 2026-11-01 | **≈ $0.90** |
| **Hosting** | Owner's home server on residential Wi-Fi | Shared with other projects on the host | Electricity only. If the X99 workstation idles at 80–120 W, that is 58–88 kWh/month ≈ $9–$13 at $0.15/kWh for the whole machine; AgentPredict uses < 0.2 % of its CPU | sunk / shared [E] |
| Tailscale, GitHub, Docker Hub, Google Trust Services cert | Admin access, source, base images, TLS | Free tiers | $0 | $0 |

Sources: [Gemini API pricing](https://aistudio.google.com/docs/pricing), [Gemini deprecations](https://ai.google.dev/gemini-api/docs/deprecations), [Pinecone pricing](https://www.pinecone.io/pricing/), BallDontLie MMA docs (saved at `data/samples/balldontlie/mma_docs.html`), and for the domain [domaindetails.com](https://domaindetails.com/registrars/cheapest), [PriceWorld](https://priceworld.com/domains/cloudflare/), [LeanOps](https://leanopstech.com/blog/domain-renewal-price-comparison/).

### 4.2 Monthly cost

| Scenario | Monthly |
|---|---:|
| **Today, as running** (all paid features lapsed) | **≈ $0.90** + shared electricity |
| As designed and fully working (GOAT + Gemini at observed volume + domain) | ≈ $45–62 |
| Same with Pinecone on Standard | add $50 |

At the observed ≈ 46 real sessions per month, the as-designed stack cost about **$1.00–$1.35 per visitor session**.

### 4.3 Cost per AI explanation (when it worked)

Token counts come from running the repo's own prompt builders (`rag/context_builder.py`, `rag/inference.py::describe_trigger`, `rag/retriever.py::_event_to_text`) over the captured live stream.

| Component | Size | Price | Cost |
|---|---|---|---:|
| System prompt | 677 chars ≈ 169 tokens | $0.30/M | |
| User prompt (trigger + 40 context lines + 5 evidence lines) | 5,574 chars ≈ 1,394 tokens | $0.30/M | |
| **Generation input** | **≈ 1,560 tokens (chars/4) to 2,080 (chars/3; the text is digit-heavy)** | $0.30/M | $0.00047–$0.00062 |
| Visible output (2–3 sentences + `CONFIDENCE:` line) | ≈ 60–90 tokens | $2.50/M | $0.00015–$0.00023 |
| Thinking tokens (on by default for 2.5 Flash; the legacy SDK call does not cap them) | unknown, assume 0–2,000 | $2.50/M | $0–$0.0050 |
| 2 embedding calls (query 154 chars, document 105 chars) | ≈ 64–90 tokens | $0.15/M | ≈ $0.00001 |
| Pinecone (2 queries + 1 upsert) | a few read/write units | Starter: free | $0 (≈ $0.00005 at Standard rates) |
| **Total per explanation** | | | **floor ≈ $0.0008; central ≈ $0.003; ceiling ≈ $0.006** |

At the observed mean of 115 explanations/day (≈ 3,450/month): **≈ $3/month (floor), ≈ $10 (central), ≈ $21 (ceiling)**. Actual token usage cannot be measured while the API rejects calls, and no usage metadata was ever logged.

### 4.4 What cannot be determined without the owner's dashboards

- **Gemini:** how much credit was prepaid, when, and what consumed it. The balance hit zero 3 h 47 m after a 12-day outage, having funded only 8 explanations that night, which suggests it was already near zero or that another project shares the billing account. Whether auto-reload is off.
- **BallDontLie:** whether GOAT was a paid subscription that failed or was cancelled around Oct 6–9, or a trial. It lapsed in the same week as Gemini, which is consistent with a single payment-method problem but proves nothing.
- **Pinecone:** Starter vs Standard, and who owns the second index `1`.
- **Cloudflare:** plan and add-ons; exact registrar renewal price.
- **Electricity** rate and the machine's real draw.

---

## 5. Engineering audit

Severity: **S1** product-breaking, data-losing or exposing; **S2** high; **S3** medium; **S4** low.

### 5.1 Bugs and root causes

| # | Sev | Finding | Root cause (file:line) and evidence |
|---|---|---|---|
| B1 | **S1** | **No AI explanations for 62.8 days; UI and health say all is well** | Gemini returns `429 Your prepayment credits are depleted` on the first call of every cycle (`rag/retriever.py:85`, reached from `orchestrator.py:355`). `_cycle_wrapper` catches and logs (`orchestrator.py:337-338`). There is no failure counter, circuit breaker, alert or startup credential check. The `finally` block still resets the cooldown and `_ref_prob` (`:340-344`), so the drift that triggered the cycle is discarded. The UI shows "AI analysis appears when a fight's odds make a real move" |
| B2 | **S1** | **`/health` is green while RAG is failing** | `gateway/server.py:91-113` checks three things: engine subscriber connected, engine stream not silent > 180 s, RAG subscriber "connected". RAG exposes no health endpoint or metric; its only output is the prediction stream, and silence is treated as normal by design (comment at `:102-103`). The flag is also optimistic: `SubscriberHealth.on_connect()` is called before any RPC succeeds (`rag_subscriber.py:54`). The docs call this health check "honest" |
| B3 | **S1** | **Odds are polled every 5 s from an endpoint cached for 300 s** | `get_prices()` calls `_fetch_current()` on every poll (`agents/polymarket/client.py:330`), bypassing the 300 s cache in `get_markets()`. The endpoint itself is CDN-cached (`max-age=300`). Result: ≈ 16,000 polls/day, ≤ 288 distinct answers, 5.8 GB/day, and data up to 5 minutes old presented as live |
| B4 | **S1** | **The RAG "evidence" is the system's own output** | `Retriever.upsert` stores `_event_to_text(event)` — a one-line restatement of an odds move (`retriever.py:40-55, 93-107`). Nothing else is ever indexed. `ContextBuilder` holds the last 20 events per source, which in practice are zero-delta re-baselines and sentinels. `Verifier` only checks that a name token appears and that the model's self-reported confidence is ≥ 0.5 (`verifier.py:61-117`); it cannot detect a wrong explanation |
| B5 | **S2** | **gRPC `too_many_pings` reconnect loop, gateway ↔ RAG, every ≈ 217 s** | The gateway pings every 30 s with `keepalive_permit_without_calls` (`gateway/grpc_health.py:20-25`). The Python RAG server sets keepalive time/timeout but **not** `grpc.http2.min_recv_ping_interval_without_data_ms` (default 300,000 ms) or `grpc.http2.max_ping_strikes` (default 2) (`rag/orchestrator.py:236-245`). The stream carries no data frames while no predictions flow, so pings count as strikes and the server sends GOAWAY `ENHANCE_YOUR_CALM`. The identical bug was fixed for the C++ engine in commit `91305ae` (`engine/src/grpc_server.cpp:166-168`) and never ported. [L] 34,071 reconnects since 08-30, median 398/day, present even while predictions were flowing. Effects: `/health` returns 503 during each 5 s back-off ([M] 420 one-second samples of `/health` at the origin: 415 × 200 and one unbroken run of 5 × 503 starting 23:38:34, the same second the gateway logged the stream error; 5 s per ≈ 217 s cycle ≈ 2.3 % of the day, ≈ 33 min); any prediction emitted in that window is dropped because `RagStreamServiceImpl.broadcast` has no subscriber queue and no buffer; ≈ 2,400 log lines/day |
| B6 | **S2** | **Stale "Adesanya vs Kopylov — starting now" card** | Three defects compound. (1) `MMAAgent._refresh_upcoming.keep()` keeps any card that started within the last 24 h whatever its status (`agents/mma/agent.py:228-234`); BallDontLie reports this event `completed`, and the agent emits it as a `FIGHT_UPCOMING` sentinel with `phase="final"` [M, in the WebSocket capture]. (2) `buildUpcomingFights` lists every `FIGHT_UPCOMING` sentinel and never filters `final` or past (`dashboard/src/lib/fights.ts:57-91`). (3) `formatCountdown` returns "starting now" for any start time ≤ now, however old (`marketSeries.ts:170-172`). The card persists up to 24 h 10 m after start, under "odds not yet listed" |
| B7 | **S2** | **Error-path log flood fills the journal** | Every failed poll logs a full traceback via `logger.exception` plus per-attempt retry warnings, and the loops retry on a fixed 5 s / 30 s cadence with no backoff (`polymarket/agent.py:102-104`, `mma/agent.py:170-172`, `shared/retry.py`). 688 K lines and 390 MB/day for 9.8 days; journald hit its cap and evicted history |
| B8 | **S2** | **Paid-tier polling continues against a Free-tier key** | `BALLDONTLIE_GOAT_TIER=1` is static config. `_get_list` maps 401 to `[]` and the agent retries every 30 s indefinitely (`mma/client.py:70-75`). 28,389 wasted calls; on event days the agent runs at ≈ 4.2 of the 5 req/min allowed |
| B9 | **S3** | **Two start times for one card** | BallDontLie supplies the main-card time (2026-12-12 20:00 CST), Polymarket the first-bout time (15:00 CST). The merged card prefers BallDontLie's (`fights.ts:87`), so "Oliveira vs. Lopes" shows "in 6d 20h" beside nine fights showing "in 6d 15h" (`docs/screenshots/before/home-desktop.png`). Every fight on a Polymarket card also shares one start time, so all flip to `live` together at the first prelim |
| B10 | **S3** | **"Live Events" feed is 100 % non-events** | Re-baselines (delta 0, every 120 s per market) and sentinels (every 30 s per card) are the mechanism for late joiners, and the feed renders each as an event: 112 rows of "+0.00 %" in the screenshot |
| B11 | **S3** | **Desktop CLS 1.10** | Rows are prepended to feeds and cards mount as the replay arrives; no space is reserved |
| B12 | **S3** | **Explanations triggered by noise** | Threshold is a 0.01 absolute cumulative drift (`orchestrator.py:53`) regardless of liquidity; today's markets have $0–$11.4 K total volume, where one small order moves the price a cent |
| B13 | **S3** | **Date-dependent test failure; no de-duplication across years** | See 3.1 |
| B14 | **S3** | **Every unknown URL returns 200 with the shell** | `location / { try_files $uri $uri/ /index.html; }` (`dashboard/nginx.conf.template:35-38`). Breaks robots.txt, produces soft 404s, and rewards scanners |
| B15 | **S4** | BallDontLie pagination is ignored | `per_page=100`, `meta.next_cursor` never followed (`mma/client.py:64-82`). 2026 has more than 100 events (`next_cursor` returned). It works only because results arrive newest-first |
| B16 | **S4** | "No markets" path logs at INFO every 5 s and fires a second, deprecated `/markets` request per poll | `polymarket/agent.py:118-120`, `client.py:272-278`. 57,236 lines in 3.3 days |
| B17 | **S4** | Fighter matching by any shared token longer than 3 characters | `sameMatchup` and `findFightForOutcome` (`fights.ts:40-48`, `marketSeries.ts:275-283`). Two fighters named Silva on one card would cross-link |
| B18 | **S4** | History cache expiry is all-or-nothing and keyed on the last fetch time | `client.py:326-337` |
| B19 | **S4** | Model name in code no longer exists as written | `_MODEL_NAME = "gemini-2.5-flash"` is deprecated and silently served by `gemini-3.5-flash-lite`; the SDK prints "All support for the `google.generativeai` package has ended" on import |
| B20 | **S4** | Documentation drift | Handoff says 109 Python and 42 dashboard tests (actual 112 and 51); README says no BallDontLie upgrade while DEPLOY says GOAT is "active and verified"; "odds updating every few seconds" does not hold |

### 5.2 Security review

Fifteen findings, none above severity S2. They are kept out of the public repository while the legacy system is still live; the owner has the full list.

### 5.3 Reliability gaps

| Sev | Gap |
|---|---|
| **S1** | **Single home machine on Wi-Fi** (`wlp9s0`; both Ethernet ports are down). One beacon loss caused 9.8 days of downtime because rootless `pasta` networking does not follow host network changes and nothing detects or repairs it |
| **S1** | **No monitoring or alerting.** `/health` was requested 41 times in 98 days. Two multi-day outages and two lapsed subscriptions went unnoticed |
| **S1** | **No persistence.** Engine ring (16,384 slots ≈ 31 h at the current rate), gateway buffers (200 + 200), RAG drift references and cooldowns, and agent price caches are all in memory. The 2,929 explanations ever produced were never stored. A restart leaves the site empty until the next poll, with predictions gone for good. A track record cannot be computed |
| S2 | No container healthchecks are active, so `--restart=always` reacts only to process exit, not to a wedged process or dead network |
| S2 | RAG has no fallback or degraded mode, and nothing tells the user the feature is down |
| S2 | Third-party terms are unmanaged: no rate budget for Polymarket, and BallDontLie usage sits at 80 % of the limit |
| S3 | Deploys take the site down for 30–60 s and replace all seven containers; rollback means rebuilding an old commit |
| S3 | No backups (nothing to back up except `.env`, which exists in one place) |
| S3 | A predictable recurrence: when journald reaches its cap, the oldest evidence is deleted first |

### 5.4 Observability gaps

- **No metrics at all:** no counters for polls, events, explanations, failures, token usage or cost; no latency measurements; no Prometheus endpoint.
- **Logs are unstructured** (`logging.basicConfig(level=INFO)`), carry no correlation id from poll to prediction, and mix info with error volume that swamps the journal.
- **No per-dependency health:** Polymarket, BallDontLie, Gemini and Pinecone status is visible only by reading logs.
- **No uptime or synthetic check, no alert channel.**
- **No product analytics beyond the Cloudflare beacon;** no record of what users saw or clicked.
- **Gemini usage metadata is discarded** (`inference.py:116-124` keeps only the text), so cost per call was never observable.
- This audit needed a 4.5-minute scan of 7.5 M journal entries to answer "since when is the AI down?".

### 5.5 Dead code and unused capability

| Item | Evidence |
|---|---|
| `EventEmitter.emit_stream` / engine `IngestStream` RPC | no production caller |
| Engine cursor replay (`ResolveStartCursor`, `GetSince` from a cursor) | both subscribers attach at the live tail (`engine_subscriber.py:56`, `orchestrator.py:259`) |
| Engine `source_filter`; gateway per-client `{"action":"filter"}` protocol and `_SOURCE_ALIASES` | the dashboard never sends a control frame |
| `RagSubscribeRequest.min_confidence` | always 0.0 |
| Engine gRPC health service | nothing probes it |
| `nlohmann_json` in the engine | linked (`CMakeLists.txt:12,60`), not used in `engine/src` |
| `MMAClient.get_fighters` / `get_fighter` | only an API test uses them |
| `FIGHT_DISCOVERED` path and all live-stat code (`_poll_fight_stats`, Live Fight Tracker UI, `statLabels.ts`) | unreachable in production since the key lost paid access |
| `dashboard/src/components/layout/TwoColumnLayout.tsx`; `upcomingFights()` in `marketSeries.ts` | never imported by the app (the latter by a test only) |
| `ContextBuilder.clear`, `DEBUG_DUMP` dump path, `GATEWAY_WS_URL` env, `POLYMARKET_FALLBACK_ALL` path | unused or off in production |
| `docker-compose*.yml` (3 files, 281 lines) | the host has no compose; production is started by `scripts/run-stack.sh`. The files can drift unnoticed (one still carries a TODO for a file that exists) |
| `asyncio==3.4.3`, `python-dotenv`, `pytest*`, `grpcio-tools` in the single shared `requirements.txt` | installed into every production image; `asyncio` is an obsolete PyPI backport of a stdlib module |
| Mock mode (`mock_client.py` ×2, `mock_components.py`; 348 lines) | used by tests and demos only; legitimately useful, but a second code path to maintain |

### 5.6 Over-engineering relative to actual load

Measured load: 10 markets, 2 schedule cards, **8.7 messages/min (0.145/s, ≈ 12,600/day)**, 0–2 concurrent viewers, ≈ 1.5 sessions/day.

**What the C++ engine and its gRPC hops actually do** (`engine/src`, 772 lines): check that `source` is set, the id is non-empty, probability is in [0,1] and the timestamp is within 60 s; stamp a UUID and `ingested_at`; append to a ring; wake two subscribers. In-process Python does the same in about 30 lines (a `deque` plus `asyncio.Queue` fan-out).

**What it costs:**

- The largest image (582 MB, with compiler toolchain), 58 MB RSS and 34 threads to move one event every 7 seconds.
- Two extra network hops (agent → engine → gateway/RAG) and a third (RAG → gateway), each with its own keepalive and reconnect logic. That logic has failed twice: the engine GOAWAY loop (fixed in `91305ae`) and the RAG one (B5, still live).
- A protobuf contract regenerated three ways (Python checked in, C++ at build, TypeScript by hand), plus the documented int64-as-string coercion and `MessageToDict` incident.
- The 60 s clock-skew guard, which forced price history to be re-shipped as a 34-point snapshot inside every event (median 731 B per message, 280 KB per page load).
- A second language, build system and test framework (459 lines of GTest) for one stateless component.
- None of its distinctive capability is used: cursor replay, source filtering and stream ingest are all dead (5.5), and its ring is lost on restart.

**What it buys:** nothing measurable at this load. A lock-free-style ring and gRPC streaming would matter at ≥ 10⁴ events/s with many consumers; a single asyncio process handles that order of magnitude anyway. Headroom is not the constraint — the upstream data changes at most once per 300 s.

The same reasoning applies to the rest of the pipeline:

- **Seven containers and four Python images** for what is one poller, one LLM call and one fan-out. Each boundary added a failure mode seen in the logs.
- **Stateless re-broadcasting instead of state.** Because nothing holds current state, agents re-emit everything on a timer so late joiners see it, the gateway keeps a 200-slot buffer, and the browser de-duplicates and rebuilds the view from an event log. A snapshot (`GET /api/state`) plus deltas would replace sentinels, re-baselines, the replay buffer and the client-side folding.
- **A push WebSocket for data that changes every 5 minutes.** A cached JSON response or server-rendered page would serve it and be crawlable.
- **A vector database for 7,210 short rows of the system's own output.** There is nothing to retrieve semantically; a SQL table with a `WHERE market_id = …` would return better "evidence".

### 5.7 Dependency freshness

| Dependency | In production | Latest (2026-12-05) | Note |
|---|---|---|---|
| Python | 3.11.15 | — | supported until 2027-10 |
| grpcio / grpcio-tools | 1.65.1 (2024-07) | 1.86.0 | 21 minor releases behind |
| protobuf | 5.27.2 | 7.36.2 | two majors behind; 2 advisories |
| aiohttp | 3.9.5 (2024-04) | 3.14.5 | 51 advisories |
| fastapi / starlette | 0.111.1 / 0.37.2 (2024-07) | 0.165.2 / 1.10.0 | 7 Starlette advisories |
| uvicorn | 0.30.3 | 0.55.0 | |
| websockets | 12.0 | 17.4 | |
| pydantic | 2.8.2 | 2.14.4 | |
| **google-generativeai** | 0.8.6 | 0.8.6, status **"Inactive"** | end of life; successor is `google-genai` 3.7.0 |
| pinecone | 9.0.1 | 10.3.0 | one major behind |
| pytest / pytest-asyncio | 8.3.1 / 0.23.7 | 9.2.0 / 1.5.0 | |
| React | 18.3.1 | 19.3.1 | |
| Vite / Vitest | 5.4.21 / 2.1.9 | 8.4.1 / 4.1.12 | advisories fixed only in newer majors |
| Tailwind / TypeScript | 3.4.19 / 5.9.3 | 4.3.5 / 7.0.2 | |
| nginx | 1.27.5 (alpine 3.21.3) | — | unsupported mainline branch; base image 19 months old |
| Engine toolchain | Ubuntu 24.04, gRPC 1.51.1, protobuf 3.21.12, g++ 13.2 | — | distro packages from 2022–2023 |
| cloudflared | 2026.7.0 | — | `:latest` tag, 5 months old |
| Gemini models | `gemini-2.5-flash`, `gemini-embedding-001` | — | first is deprecated and rerouted; second shuts down 2028-05-14 |

Commands: `podman exec ap-gateway pip freeze`; `curl -s https://pypi.org/pypi/<pkg>/json`; `npm outdated --json` and `npm audit --json` in the node container; `pip-audit -r <freeze> --no-deps --disable-pip -s osv` in a `python:3.11-slim` container.

---

## 6. What is worth preserving, and what to retire

### Preserve

| What | Why |
|---|---|
| **Polymarket discovery and parsing knowledge** (`agents/polymarket/client.py`: events-by-tag via `/events/pagination`, the fight-title regex, moneyline selection, futures rejection, stale-listing rule, CLOB `prices-history` with `fidelity`) and its 16 tests | Hard-won, verified against real API drift. Port the logic; change the cadence to match the 300 s cache and store every snapshot |
| **The idea of fusing market odds with a schedule and explaining movement** | It is the product's reason to exist. It needs a real evidence source and a stored history to be true |
| **Cost and safety gates in the RAG orchestrator** (per-market cooldown, single-flight, cumulative-drift trigger, hourly write budget, safety-block handling, percent-confidence parsing) and their 20 tests | The control logic is sound and reusable around any LLM call. Add a liquidity condition and a circuit breaker |
| **Broadcaster design** (`gateway/broadcaster.py`: serialize once, concurrent sends with timeout, exactly-once replay on connect, dead-socket eviction) and its 17 tests | Correct and well tested, if a live push channel is still wanted for fight nights |
| **Dashboard view-model functions and visual language** (`marketSeries.ts`, `fights.ts`, `time.ts` timezone handling, sparkline and card components; 51 tests) | Clean pure functions and a coherent dark UI at only 55 KB gzip. Reuse as components inside a server-rendered site |
| **Operational scaffolding** (`scripts/deploy.sh` gate with git-SHA image labels, dev/prod isolation, linger + `podman-restart.service`, Cloudflare Tunnel with no inbound ports, nginx per-request upstream re-resolution) | Each encodes a real incident. Keep the pattern; pin versions and add healthchecks |
| **`handoff/ARCHITECTURE.md` "hard constraints" as a record** | A candid log of what went wrong and why; useful as requirements for the replacement |
| **Mock mode** | Offline demo and test data with matched fighter names |
| **Domain, Cloudflare zone, tunnel, and the existing Pinecone and API accounts** | Already set up and currently free |
| **This baseline** | So improvement can be measured |

### Retire

| What | Why |
|---|---|
| **The C++ engine, the gRPC mesh and `proto/`** | No measurable benefit at 0.15 events/s; the source of two keepalive incidents, three-way codegen, the largest image and a second toolchain (5.6) |
| **Event-log-as-state** (sentinel re-emission, 120 s re-baselines, gateway replay buffer, client-side folding, the 60 s skew guard) | Replace with a database and a state snapshot. This also removes B6, B10 and B11 |
| **5-second polling** | The source updates every 300 s. Poll at the cache period, or use Polymarket's own WebSocket for live cards |
| **Self-referential Pinecone RAG and the token-match "verifier"** | Retrieval over its own output adds no information (B4). Use SQL for structured history and ground explanations in real documents with citations |
| **`google-generativeai` and the hard-coded `gemini-2.5-flash`** | SDK is end-of-life and the model is deprecated |
| **BallDontLie as a paid dependency in its current role** | $39.99/month bought live stats that were used on a handful of event days by almost no one, then lapsed unnoticed. Re-evaluate the source rather than renew |
| **Client-only SPA as the sole surface** | Invisible to crawlers, one URL, soft 404s. Server-render content pages; keep interactivity where it earns its place |
| **The current `/health`** | It reports plumbing, not function. Replace with per-dependency status plus an external monitor and alerts |
| **Home Wi-Fi as the only production path, with no watchdog** | 21.8 % downtime. At minimum use wired Ethernet and a connectivity watchdog; consider static hosting for the public pages |
| **Seven containers, four near-identical Python images, one shared `requirements.txt`, unused compose files** | Collapse to one application service plus a proxy, with per-service minimal dependencies and secrets |
| **Dead code listed in 5.5** | Unused capability that still has to be read, tested and secured |

**Verdict.** Preserve the domain knowledge, the control logic, the UI components and the deployment lessons — roughly a third of the code and most of the tests that go with it. Retire the transport architecture and the present form of the AI feature. The valuable parts are the ones that encode facts about the outside world; the parts being retired are the ones that move data between boxes.

---

## 7. Open items that need the owner

1. Gemini: prepaid amount, what consumed it, whether another project shares the billing account.
2. BallDontLie: was GOAT paid, and did it fail or was it cancelled around Oct 6–9?
3. Pinecone: plan, and the owner of the second index `1`.
4. Whether the server can be moved to wired Ethernet.

---

## Appendix A — re-runnable scripts

WebSocket probe (run with `.venv-test/bin/python ws_probe.py 600`; writes `ws_capture.json`):

```python
import asyncio, json, sys, time
import websockets
URL = "wss://agentpredictmma.com/ws"
DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 300
async def main():
    t0 = time.monotonic()
    ws = await websockets.connect(URL, max_size=None, open_timeout=20)
    t_open = time.monotonic() - t0
    msgs, first, deadline = [], None, time.monotonic() + DUR
    while (rem := deadline - time.monotonic()) > 0:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=rem)
        except Exception:
            break
        t = time.monotonic() - t0
        first = first or t
        msgs.append((t, raw))
    await ws.close()
    json.dump({"t_open": t_open, "t_first": first, "msgs": msgs}, open("ws_capture.json", "w"))
asyncio.run(main())
```

Derived figures: replay = messages within 3 s of the first; live rate = the rest ÷ 597 s; non-zero share = `market_event.delta != 0` over all market events.

Journal queries (fast, indexed by container):

```bash
# Last successful explanation and first depletion error
journalctl --user CONTAINER_NAME=ap-rag -o short-iso --no-pager -g 'prediction emitted' | tail -1
journalctl --user CONTAINER_NAME=ap-rag -o short-iso --no-pager -g 'prepayment credits are depleted' | head -1
# Keepalive reconnects per day
journalctl --user CONTAINER_NAME=ap-gateway -o short-iso --no-pager -g 'rag-sub\] stream error' | cut -c1-10 | uniq -c
# BallDontLie 401s per day
journalctl --user CONTAINER_NAME=ap-mma -o short-iso --no-pager -g 'HTTP 40[13]' | cut -c1-10 | uniq -c
# Lines per day per container (full scan, ~5 min)
journalctl --user -o json --output-fields=CONTAINER_NAME,__REALTIME_TIMESTAMP | python3 -c "
import sys,json,collections,datetime
c=collections.Counter()
for l in sys.stdin:
    d=json.loads(l); day=datetime.datetime.fromtimestamp(int(d['__REALTIME_TIMESTAMP'])/1e6).strftime('%F')
    c[(day,d.get('CONTAINER_NAME','other'))]+=1
for k in sorted(c): print(*k,c[k])"
# Outage boundaries
journalctl --user CONTAINER_NAME=ap-dash -o short-iso --no-pager | awk '{print substr($1,1,10)}' | uniq -c
```

Other one-liners:

```bash
# Polymarket cache check: same sha and a rising age mean the CDN is answering
for i in 1 2 3; do curl -s -A 'Mozilla/5.0' -H 'Accept-Encoding: gzip' -D /dev/stderr -o - \
  'https://gamma-api.polymarket.com/events/pagination?tag_slug=ufc&closed=false&limit=100' 2> >(grep -iE '^(age|cache-control)') | sha256sum; sleep 12; done
# Health flap: sample once a second for 7 minutes
for i in $(seq 420); do curl -s -o /dev/null -m 2 -w '%{http_code}\n' http://127.0.0.1:8080/health; sleep 1; done | sort | uniq -c
# WebSocket origin enforcement
curl -s -o /dev/null --http1.1 -w '%{http_code}\n' -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' -H 'Origin: https://evil.example' https://agentpredictmma.com/ws
# Env var NAMES per container (never values)
podman inspect ap-gateway --format '{{range .Config.Env}}{{println .}}{{end}}' | sed 's/=.*//' | sort
# Container traffic counters
podman stats --no-stream --format '{{.Name}} {{.NetIO}} {{.MemUsage}} {{.CPUPerc}}'
```

## Appendix B — limits of this audit

- No live fight card was observed; live-night message rates, explanation rates and gateway behaviour under real concurrency are unmeasured.
- No load or abuse testing was done against production.
- Thinking-token usage, and therefore the exact Gemini cost, cannot be measured while the API rejects calls.
- Journald retention begins 2026-08-30; anything earlier is from documentation and git history only.
- Network timings were taken from the origin host itself and are a best case.
