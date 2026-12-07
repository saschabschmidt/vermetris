// Eigentümer-Menü: kein „Einstellungen“ in Fußzeile und Handy-Leiste,
// dafür „Änderungen“ und „Mein Konto“ auch auf dem Handy erreichbar.
import { expect, test } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

// Eigene IP, damit die Anmelde-Drosselung (pro IP) der übrigen Specs nicht greift.
const quelle = { "X-Real-IP": "192.0.2.54" };
test.use({ extraHTTPHeaders: quelle });

test("Eigentümer sieht kein Einstellungen, aber die Fußzeilen-Seiten auch mobil", async ({ page, playwright, baseURL }) => {
  const admin = await playwright.request.newContext({ baseURL, extraHTTPHeaders: quelle });
  const benutzername = "TEST-Menue-Eigentuemer";
  const passwort = "TEST-Menue-Passwort-lang-genug";
  try {
    const login = await admin.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
    expect(login.ok()).toBeTruthy();
    const headers = { "X-Vermetris-CSRF": (await login.json()).csrf_token, Origin: new URL(baseURL!).origin };
    const konto = await admin.post("/api/benutzer", { data: { login: benutzername, anzeigename: benutzername, rolle: "eigentuemer" }, headers });
    expect(konto.status()).toBe(201);
    const reset = await page.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: headers.Origin }, data: { token: (await konto.json()).token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);
  } finally {
    await admin.dispose();
  }

  await page.goto("/");
  await page.getByLabel("Benutzername").fill(benutzername);
  await page.getByLabel("Passwort").fill(passwort);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.getByRole("heading", { name: "Objekte", exact: true })).toBeVisible();

  // Desktop: Fußzeile ohne „Einstellungen“, dafür „Änderungen“ und „Mein Konto“
  const leiste = page.locator("aside");
  await expect(leiste.getByRole("link", { name: /^Änderungen(\s|$)/ })).toBeVisible();
  await expect(leiste.getByRole("link", { name: "Mein Konto", exact: true })).toBeVisible();
  await expect(leiste.getByRole("link", { name: "Einstellungen", exact: true })).toHaveCount(0);

  // Handy: waagerechte Leiste enthält die Fußzeilen-Seiten ebenfalls (ohne „Einstellungen“)
  await page.setViewportSize({ width: 390, height: 844 });
  const nav = page.getByRole("navigation", { name: "Hauptnavigation" });
  await expect(nav.getByRole("link", { name: /^Änderungen(\s|$)/ })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Mein Konto", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Einstellungen", exact: true })).toHaveCount(0);
  await nav.getByRole("link", { name: "Mein Konto", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Mein Konto", level: 1 })).toBeVisible();
});
