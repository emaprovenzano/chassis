import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const backendPort = process.env.CHASSIS_PORT || "8765";
const backendTarget = `http://127.0.0.1:${backendPort}`;

// The backend validates Host and Origin against its own address: changeOrigin
// fixes Host, while the Origin header has to be rewritten explicitly.
export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  css: {
    preprocessorOptions: {
      scss: {
        // Mixins injected in every stylesheet, so components need no @use of their own.
        // The global styles folder is skipped: it defines the mixins.
        additionalData: (source: string, filename: string) =>
          filename.includes("/styles/")
            ? source
            : `@use "@/globals/styles/mixins" as *;\n${source}`,
      },
    },
  },
  test: {
    setupFiles: ["./src/testing/setup.ts"],
    // The icon package is thousands of small modules: loaded once per test file, it was a third of the run.
    // `client` serves the jsdom tests, `ssr` the ones in Node.
    deps: {
      optimizer: {
        client: { enabled: true, include: ["@phosphor-icons/react"] },
        ssr: { enabled: true, include: ["@phosphor-icons/react"] },
      },
    },
    // Layout tests read the real stylesheet; Vitest blanks CSS imports by default.
    css: {
      include: [
        /styles\/.*\.scss/,
        /listRow\/ListRow\.scss/,
        /centerPanel\/CenterPanel\.scss/,
        /localOnlyLine\/LocalOnlyLine\.scss/,
      ],
    },
    // The Playwright specs in e2e/ run in a real browser (`npm run e2e`), not in jsdom.
    exclude: ["e2e/**", "node_modules/**", "dist/**", "test-results/**"],
  },
  server: {
    proxy: {
      "/api": {
        target: backendTarget,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on("proxyReq", (proxyRequest) => {
            proxyRequest.setHeader("origin", backendTarget);
          });
        },
      },
      "/ws": {
        target: backendTarget,
        changeOrigin: true,
        ws: true,
        configure: (proxy) => {
          proxy.on("proxyReqWs", (proxyRequest) => {
            proxyRequest.setHeader("origin", backendTarget);
          });
        },
      },
    },
  },
});
