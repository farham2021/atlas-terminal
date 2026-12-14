# Independent ATLAS observer

This Worker adds public price/news observation without changing production Pages,
the JEV strategy, journals, laboratory runs, GitHub credentials or order routing.

- Quotes: 22 explicitly listed cryptocurrencies and two explicitly identified OKX
  perpetual metals proxies. Every two minutes; source data timestamp required.
- Primary: two OKX bulk ticker requests. Spot fallbacks: Coinbase Exchange (explicit USD) then Binance public market data (USDT).
  Venue/market/quote changes reset the comparison baseline. Metals never fall back
  to a fabricated spot instrument.
- News: seven public source/status feeds, every 15 minutes. Headlines remain
  unassessed; no fabricated direction, probability, consensus or trading levels.
- A maximum of one KV write per scheduled invocation: 720 + 96 = 816 per UTC day.
  This is below the documented free allowance of 1000/day. No plan upgrades or
  external paid APIs. Request and CPU limits still apply and are not uptime guarantees.
- Storage: separate KV namespace `ATLAS_OBSERVATORY_MONITOR_V1`; latest snapshots,
  bounded movement/source events and bounded news receipts. Not a full market archive.
- Public API: GET `/health`, `/api/quotes`, `/api/news`. An entirely empty store is
  initialized on first data retrieval; this does not count as a scheduled run.
  No user data. Temporary
  bootstrap route requires a secret binding and is disabled when that binding is removed.
- No push delivery is implied. Events remain visible through the site and API.
  Trading scenarios continue to require valid original JEV data and its original gates.
- `last_cron_at` and `cron_runs` are updated only by `scheduled()`, not by page loads
  or manual startup tests. Timeouts, absent sources and stale observations remain explicit.

Tests: `node --test tests/atlas-continuous-monitor.test.mjs tests/atlas-observatory.test.cjs`

Deployment: upload `observatory-monitor.mjs` as the ES main module; bind
`OBSERVATORY` to the dedicated namespace. Set the two cron expressions exported
by the module. The isolated preview reads its public API; production source files
and production deployment are unchanged.

Operational limitation: Cron and upstream APIs can fail or be delayed. Treat a quote
cycle older than six minutes as stale. This observer does not repair or replace
the original analysis engine; its health stays separately visible.
