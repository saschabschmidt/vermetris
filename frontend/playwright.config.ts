// Browser-Ende-zu-Ende-Test (Plan-Schritt 2.5). Startet das Backend mit einer
// frischen temporären Datenbank und das gebaute Frontend.
// Lokal: npm run build && npx playwright install chromium && npm run e2e
// (Port 8000 muss frei sein).
import { defineConfig, devices } from "@playwright/test";
import { testLogin, testPasswort } from "./e2e/test-zugang";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // Immer eine eigene, frische Datenbank und Ablage – nie die Entwicklungsdaten.
      command: "cd .. && python -m frontend.e2e.backend",
      env: {
        // Derselbe Kalendertag im Browser und in den fachlichen Backend-Abfragen.
        TZ: "Europe/Berlin",
        VERMETRIS_TEST_LOGIN: testLogin,
        VERMETRIS_TEST_PASSWORT: testPasswort,
      },
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npm run preview -- --host 127.0.0.1 --port 4173 --strictPort",
      url: "http://127.0.0.1:4173",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
