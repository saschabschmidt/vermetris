import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const testQuelle = { "X-Real-IP": "192.0.2.51" };
test.use({ extraHTTPHeaders: testQuelle });

async function anmelden(page: Page, name: string, passwort: string) {
  await page.getByLabel("Benutzername").fill(name);
  await page.getByLabel("Passwort", { exact: true }).fill(passwort);
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
}

test("Mein Konto schützt fremde Sitzungen und meldet nach dem Passwortwechsel überall ab", async ({ page, browser, baseURL }) => {
  test.slow();
  const origin = new URL(baseURL!).origin;
  await page.goto("/");
  await anmelden(page, testLogin, testPasswort);
  await expect(page.getByRole("link", { name: "Mein Konto", exact: true })).toBeVisible();
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "Befehlspalette" });
  const suche = palette.getByRole("textbox", { name: "Suche" });
  await expect(suche).toBeFocused();
  await suche.fill("Mein Konto");
  await expect(palette.getByRole("option", { name: "Mein Konto Seite", exact: true })).toHaveAttribute("aria-selected", "true");
  await suche.press("Enter");
  await expect(page.locator('[data-theme="hell"]').getByRole("heading", { name: "Mein Konto", exact: true })).toBeVisible();
  // Thema wechseln über die Befehlspalette (Fußzeilen-Knopf entfällt beim Menü-Aufräumen)
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: /Dunkles Design/ }).click();
  const dunkel = page.locator('[data-theme="dunkel"]');
  await expect(dunkel.getByText("Diese Sitzung", { exact: true })).toBeVisible();
  await page.reload();
  await expect(dunkel.getByText("Diese Sitzung", { exact: true })).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: /Helles Design/ }).click();
  await expect(page.locator('[data-theme="hell"]').getByText("Diese Sitzung", { exact: true })).toBeVisible();

  const adminStatus = await page.request.get("/api/auth/status");
  expect(adminStatus.ok()).toBeTruthy();
  const adminSitzungen = await page.request.get("/api/auth/sitzungen");
  expect(adminSitzungen.ok()).toBeTruthy();
  const adminReferenz = (await adminSitzungen.json()).find((sitzung: { aktuell: boolean }) => sitzung.aktuell).referenz;
  const login = "TEST-Mein-Konto";
  const vorher = "TEST-Bisheriges-Passwort-lang-genug";
  const nachher = "TEST-Neues-Passwort-lang-genug";
  const konto = await page.request.post("/api/benutzer", {
    headers: { "X-Vermetris-CSRF": (await adminStatus.json()).csrf_token, Origin: origin },
    data: { login, anzeigename: "TEST-Eigenes-Konto", rolle: "eigentuemer" },
  });
  expect(konto.status()).toBe(201);

  const mobil = await browser.newContext({ baseURL, extraHTTPHeaders: testQuelle, viewport: { width: 390, height: 844 } });
  const firefox = await browser.newContext({ baseURL, extraHTTPHeaders: testQuelle, userAgent: "TEST Firefox/124.0" });
  const edge = await browser.newContext({ baseURL, extraHTTPHeaders: testQuelle, userAgent: "TEST Edg/124.0" });
  try {
    const start = await mobil.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: origin }, data: { token: (await konto.json()).token, neues_passwort: vorher },
    });
    expect(start.status()).toBe(204);
    const eigentuemer = await mobil.newPage();
    const andere = await firefox.newPage();
    const weitere = await edge.newPage();
    for (const seite of [eigentuemer, andere, weitere]) {
      await seite.goto("/");
      await anmelden(seite, login, vorher);
      await expect(seite.getByRole("heading", { name: "Objekte", exact: true })).toBeVisible();
    }

    // Auf dem Handy (390px) liegt „Mein Konto“ in der waagerechten Leiste
    await eigentuemer.getByRole("link", { name: "Mein Konto", exact: true }).click();
    await expect(eigentuemer.getByRole("heading", { name: "Mein Konto", exact: true })).toBeVisible();
    await expect(eigentuemer.getByText(login, { exact: true })).toBeVisible();
    const tabelle = eigentuemer.getByRole("table");
    await expect(tabelle.getByText("Diese Sitzung", { exact: true })).toHaveCount(1);
    await expect(tabelle.getByText("Firefox", { exact: true })).toBeVisible();
    await expect(tabelle.getByText("Edge", { exact: true })).toBeVisible();

    const liste = await eigentuemer.request.get("/api/auth/sitzungen");
    expect(liste.headers()["cache-control"]).toBe("no-store");
    const eigene = await liste.json();
    expect(eigene).toHaveLength(3);
    expect(eigene.map((s: { referenz: string }) => s.referenz)).not.toContain(adminReferenz);
    const status = await eigentuemer.request.get("/api/auth/status");
    const csrf = (await status.json()).csrf_token;
    const fremd = await eigentuemer.request.delete(`/api/auth/sitzungen/${adminReferenz}`, {
      headers: { "X-Vermetris-CSRF": csrf, Origin: origin },
    });
    expect(fremd.status()).toBe(404);

    const firefoxZeile = tabelle.getByRole("row").filter({ hasText: "Firefox" });
    await firefoxZeile.getByRole("button", { name: "Sitzung beenden", exact: true }).click();
    await eigentuemer.getByRole("dialog", { name: "Sitzung beenden", exact: true }).getByRole("button", { name: "Beenden", exact: true }).click();
    await expect(firefoxZeile).toHaveCount(0);
    expect((await andere.request.get("/api/auth/status")).status()).toBe(401);
    expect((await weitere.request.get("/api/auth/status")).status()).toBe(200);

    const formular = eigentuemer.getByRole("form", { name: "Passwort ändern" });
    await formular.getByLabel("Bisheriges Passwort").fill("TEST-Falsches-Passwort");
    await formular.getByLabel("Neues Passwort", { exact: true }).fill(nachher);
    await formular.getByLabel("Neues Passwort wiederholen").fill(vorher);
    await formular.getByRole("button", { name: "Passwort ändern", exact: true }).click();
    await expect(formular.getByText("Die Passwörter stimmen nicht überein.")).toBeVisible();

    await formular.getByLabel("Neues Passwort wiederholen").fill(nachher);
    await formular.getByRole("button", { name: "Passwort ändern", exact: true }).click();
    await expect(formular.getByText("Das bisherige Passwort stimmt nicht.")).toBeVisible();
    expect((await weitere.request.get("/api/auth/status")).status()).toBe(200);

    await formular.getByLabel("Bisheriges Passwort").fill(vorher);
    await formular.getByRole("button", { name: "Passwort ändern", exact: true }).click();
    await expect(eigentuemer.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
    await expect(eigentuemer.getByText(/Das Passwort wurde gespeichert/)).toBeVisible();
    expect((await eigentuemer.request.get("/api/auth/status")).status()).toBe(401);
    expect((await weitere.request.get("/api/auth/status")).status()).toBe(401);
    expect((await page.request.get("/api/auth/status")).status()).toBe(200);

    await anmelden(eigentuemer, login, vorher);
    await expect(eigentuemer.getByText("Anmeldung fehlgeschlagen.")).toBeVisible();
    await anmelden(eigentuemer, login, nachher);
    await expect(eigentuemer.getByRole("heading", { name: "Mein Konto", exact: true })).toBeVisible();
    await expect(tabelle.getByRole("row")).toHaveCount(2);

    await tabelle.getByRole("button", { name: "Hier abmelden" }).click();
    await eigentuemer.getByRole("dialog", { name: "Diese Sitzung beenden" }).getByRole("button", { name: "Beenden", exact: true }).click();
    await expect(eigentuemer.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
    expect((await eigentuemer.request.get("/api/auth/status")).status()).toBe(401);
    expect((await page.request.get("/api/auth/status")).status()).toBe(200);
  } finally {
    await Promise.all([mobil.close(), firefox.close(), edge.close()]);
  }
});
