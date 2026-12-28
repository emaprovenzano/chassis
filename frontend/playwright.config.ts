import { defineConfig } from '@playwright/test'

/**
 * The real-browser loop. It talks to its own chassis server on port 8899 with
 * `e2e/.tmp` as XDG dirs and three synthetic projects: never the real state, never 8765.
 *
 * The server is started by the `server` fixture (`e2e/fixtures.ts`), not by `webServer`, because
 * a test stops and starts it (the backend dot must notice). Chromium 1248 comes from the local
 * Playwright cache; nothing is downloaded here.
 *
 * `npm run e2e` — not part of the lint + build + vitest gate.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  // The isolation check of a whole run: refuse a leaking environment before the server,
  // then fail if anything outside e2e/.tmp changed.
  globalSetup: './e2e/leakSetup.ts',
  globalTeardown: './e2e/leakTeardown.ts',
  use: {
    baseURL: 'http://chassis.localhost:8899', // the canonical address: the cookie lives there
    // The UI is it/en: the browser says English and `login` saves the same app setting.
    locale: 'en-US',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
})
