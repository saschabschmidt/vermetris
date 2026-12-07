// Sicherheits-E2E: eigenes frisches Datenverzeichnis, Authentifizierung AN.
// Zugangsdaten sind ausschließlich synthetische CI-Testwerte.
import { defineConfig, devices } from "@playwright/test";
import { testLogin, testPasswort } from "./e2e/test-zugang";

// Eigene Ports erlauben den gleichzeitigen Lauf mit playwright.config.ts.
const backendPort = "8001";
const previewPort = "4174";
const baseURL = `http://127.0.0.1:${previewPort}`;

export default defineConfig({
  testDir: "./e2e-auth",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: "test-results-auth",
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report-auth" }]],
  use: {
    baseURL,
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "cd .. && python -m frontend.e2e.backend",
      env: {
        // Derselbe Kalendertag im Browser und in den fachlichen Backend-Abfragen.
        TZ: "Europe/Berlin",
        VERMETRIS_E2E_BACKEND_PORT: backendPort,
        VERMETRIS_TEST_LOGIN: testLogin,
        VERMETRIS_TEST_PASSWORT: testPasswort,
        VERMETRIS_SITZUNG_LEERLAUF_MINUTEN: "5",
        VERMETRIS_GEHEIM_SCHLUESSEL: "TEST-Nur-fuer-isolierte-TOTP-Browsertests",
        // Der isolierte Testserver wertet synthetische Quellen für getrennte Login-Szenarien aus.
        VERMETRIS_TRUST_NGINX_REAL_IP: "true",
      },
      url: `http://127.0.0.1:${backendPort}/health`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run preview -- --host 127.0.0.1 --port ${previewPort} --strictPort`,
      env: { VERMETRIS_E2E_BACKEND_PORT: backendPort },
      url: baseURL,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
