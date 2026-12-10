import { defineConfig } from "@playwright/test";

// Uses the system Google Chrome. Starts its own API (:8101, own runtime dir) and Vite (:5181): never touches a developer's servers.
export default defineConfig({
  testDir: "./e2e",
  timeout: 40_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5181", channel: "chrome", headless: true, screenshot: "only-on-failure" },
  outputDir: "./e2e/.results",
  webServer: [
    {
      command: "bash -c 'cd .. && .venv/bin/python -m backend.graph.seed .e2e-seed/foodgraph.rl >/dev/null && FOODGRAPH_SEED=.e2e-seed/foodgraph.rl FOODGRAPH_RUN_DIR=.e2e-run FOODGRAPH_SESSIONS_PER_MINUTE=200 .venv/bin/uvicorn backend.api:app --port 8101'",
      url: "http://127.0.0.1:8101/health", reuseExistingServer: false, timeout: 60_000,
    },
    { command: "FOODGRAPH_API=http://127.0.0.1:8101 npx vite --port 5181 --strictPort", url: "http://localhost:5181", reuseExistingServer: false, timeout: 60_000 },
  ],
});
