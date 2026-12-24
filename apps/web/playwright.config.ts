import { defineConfig } from "@playwright/test";
import path from "node:path";

// Own ports and the test database, so a running development setup is left alone.
// The test database is rebuilt on each run: tests change what they find.
const API = "http://127.0.0.1:8010";
const WEB = "http://127.0.0.1:3010";
const env = {
  DATABASE_URL: "postgresql+psycopg://logistics_app:app_dev@127.0.0.1:5433/logistics_test",
  MIGRATION_DATABASE_URL:
    "postgresql+psycopg://logistics_owner:owner_dev@127.0.0.1:5433/logistics_test",
  WORKER_DATABASE_URL:
    "postgresql+psycopg://logistics_worker:worker_dev@127.0.0.1:5433/logistics_test",
  DOCUMENT_STORAGE_DIR: path.join(__dirname, "../../var/e2e-documents"),
  DOCUMENT_RETRY_DELAYS: "[1,1]",
  ENV: "test",
};

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  use: { baseURL: WEB, trace: "retain-on-failure" },
  webServer: [
    {
      command:
        "uv run alembic downgrade base && uv run alembic upgrade head && uv run python -m app.demo.seed && uv run python -m app.devserver --port 8010",
      cwd: "../api",
      env,
      url: `${API}/api/v1/ready`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "pnpm build && pnpm start -p 3010",
      env: { API_URL: API },
      url: `${WEB}/login`,
      reuseExistingServer: false,
      timeout: 300_000,
    },
  ],
});
