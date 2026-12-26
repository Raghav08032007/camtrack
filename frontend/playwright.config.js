// Browser end-to-end tests. Needs: the MediaMTX test camera relay on 127.0.0.1:18554
// (see scripts/phase1/mediamtx_auth.yml) and the repo's Python venv.
import { defineConfig } from "@playwright/test";
import path from "node:path";

const root = path.resolve(process.cwd(), "..");
const py = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");

export default defineConfig({
  testDir: "./e2e",
  timeout: 240_000,
  expect: { timeout: 20_000 },
  retries: 0,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:5173", trace: "retain-on-failure", screenshot: "only-on-failure" },
  webServer: [
    { command: `"${py}" "${path.join(root, "scripts", "e2e_backend.py")}"`, url: "http://127.0.0.1:5050/api/health", timeout: 60_000, reuseExistingServer: false },
    { command: "npx vite --host 127.0.0.1 --port 5173 --strictPort", url: "http://127.0.0.1:5173", timeout: 60_000, reuseExistingServer: false },
  ],
});
