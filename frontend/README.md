# Chassis — frontend

Workbench UI for Chassis. React + TypeScript + Vite, SCSS, no UI framework.

## Development

From the project root, start the backend and log the browser in (the server keeps only the hash of
its token and nothing prints it, so `?token=` no longer logs anyone in; `chassis` logs in with a
one-time code):

```sh
chassis start
```

Then, in this folder:

```sh
npm install
npm run dev
```

and open `http://chassis.localhost:5173/` (Vite's port) in the same browser that `chassis start`
opened. The dev server proxies `/api` and `/ws` to `http://127.0.0.1:8765` (override with
`CHASSIS_PORT`).

Why it works: the login is a cookie, `chassis_token_<backend port>`, that the server sets on
`chassis.localhost` when the one-time code is redeemed, and cookies are shared between ports of one
host. Opening Vite on `127.0.0.1` or `localhost` would be another host with no cookie. If the page
says you are not signed in, or `/api` answers `401`, run `chassis open` for a new login. The login
lasts 7 days, or until `chassis token --reset`.

## Scripts

- `npm run dev` — dev server
- `npm run build` — type-check and production build
- `npm run lint` — ESLint
- `npm test` — Vitest (unit tests)
- `npm run e2e` — Playwright end-to-end tests (`e2e/`; they start their own backend from `../backend`)
