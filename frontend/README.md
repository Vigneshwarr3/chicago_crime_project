# Chicago crime forecast — frontend

React 18 + TypeScript + Vite 5, with Leaflet for the map and Recharts for the trend chart.
Styled to match the Chicago Crime chat site (`sql_chatbot/web`): Inter (self-hosted via
`@fontsource-variable/inter`), near-black background, white type, red brand, green for
model predictions.

## Run it

Needs Node 22 (installed user-local at `~/.local/node`, on PATH via `~/.bashrc`) and the
backend container on port 8000 (`docker compose up -d` in `../backend`).

```bash
npm install
npm run dev      # http://localhost:5173 — /api is proxied to the backend
npm run lint
npm run build    # production bundle in dist/
```

## Where things live

| What | File |
|---|---|
| Header, hero, filters, layout, shared state | `src/App.tsx` |
| Colors, spacing, all styling | `src/index.css` (design tokens at the top) |
| API endpoints and response types | `src/api.ts` |
| Weather-style forecast cards | `src/components/ForecastStrip.tsx`, `src/forecast.ts` |
| Choropleth map + legend | `src/components/CrimeMap.tsx`, `src/bins.ts` |
| Actual vs. predicted chart | `src/components/TrendChart.tsx` |
| Per-crime-type table (gold_ml) | `src/components/CrimeTypeTable.tsx` |
| Date and number formatting | `src/format.ts` |

The number of forecast days shown is not set here: the page shows every prediction
dated after today (Chicago time), and how far ahead those go comes from
`forecast_days_ahead` in `backend/src/chicago_crime_backend/core/config.py`.

## Deploying

Served at **https://chicagocrimeproject.vigneshwarr.com** through the existing
`vscode-tunnel` cloudflared tunnel (the same one serving `text2sql.vigneshwarr.com`).

Production runs as an nginx container — `Dockerfile` builds the bundle and serves it,
`nginx.conf` handles the SPA fallback (needed for `/analytics` to survive a hard reload)
and proxies `/api` to the backend so the browser only ever talks to one origin.

```bash
# from ../backend — builds the bundle and restarts the container
docker compose build frontend && docker compose up -d --no-deps frontend
```

That's the whole deploy loop. The container listens on 127.0.0.1:9534; cloudflared picks
it up from there. Nothing else needs to change on a normal code deploy — DNS and the
tunnel's ingress rule are already in place.

### Adding the RAG chatbot later

`nginx.conf` has a commented `location /chat/` block ready. Start the chatbot service on
`data-infra-network`, uncomment that block, rebuild this image. It's a path on this same
domain rather than its own subdomain so the chatbot can be embedded in the dashboard
without CORS — and so no DNS or tunnel change (i.e. no root access) is needed.
