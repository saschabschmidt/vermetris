// Echte Browser-Freigabe mit aktivem Login: Login -> API -> Multipart -> Logout.
import { expect, test } from "@playwright/test";
import { reiterOeffnen } from "../e2e/fixtures";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const PDF = Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n");

test("Login, Mietvertragsdokument, Bankplan-CSV und Logout bei aktivem Schutz", async ({ page }) => {
  await page.goto("/objekte");
  await expect(page.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Objekte", exact: true })).toHaveCount(0);

  await page.getByLabel("Benutzername").fill(testLogin);
  await page.getByLabel("Passwort").fill(testPasswort);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.getByRole("heading", { name: "Objekte", level: 1 })).toBeVisible();

  // Fehlender CSRF-Header trotz Sitzung: muss als 403 abgewiesen werden.
  const csrfStatus = await page.evaluate(async () => {
    const r = await fetch("/api/immobilien/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "unerlaubt", adresse: "ohne CSRF" }),
    });
    return r.status;
  });
  expect(csrfStatus).toBe(403);

  await page.getByRole("button", { name: "Objekt anlegen" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Objekt anlegen" });
  await dialog.getByLabel("Name", { exact: true }).fill("Sicherheitstest 1");
  await dialog.getByLabel("Adresse", { exact: true }).fill("Teststraße 1");
  await dialog.getByRole("button", { name: "Anlegen" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("link", { name: /Sicherheitstest 1/ }).click();
  const einheit = page.getByRole("form", { name: "Einheit anlegen" });
  await einheit.getByLabel("Bezeichnung").fill("WE1");
  await einheit.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WE1" })).toBeVisible();

  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: "Sicherheitstest 1" });
  await page.getByLabel("Einheit", { exact: true }).selectOption({ label: "WE1 (Wohnung)" });
  await page.getByLabel("Vorname", { exact: true }).fill("Erika");
  await page.getByLabel("Nachname", { exact: true }).fill("Test");
  await page.getByLabel("Beginn", { exact: true }).fill("2026-01-01");
  await page.getByLabel("Kaltmiete (€)", { exact: true }).fill("500");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();
  await expect(page.getByRole("heading", { name: "Erika Test", level: 1 })).toBeVisible();

  const dokumentAntwort = page.waitForResponse(r =>
    r.url().includes("/api/dokumente") && r.request().method() === "POST");
  await reiterOeffnen(page, "Unterlagen");
  await page.getByLabel("Datei auswählen").setInputFiles({
    name: "Sicherheitstest.pdf", mimeType: "application/pdf", buffer: PDF,
  });
  await page.getByRole("button", { name: "Hochladen" }).click();
  expect((await dokumentAntwort).status()).toBe(201);
  await expect(page.getByRole("link", { name: "Sicherheitstest.pdf" })).toBeVisible();

  // Zweiter nativer multipart-fetch: 403 wäre ein fehlender CSRF-Header.
  await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
  await page.getByRole("button", { name: "Darlehen anlegen" }).first().click();
  const darlehen = page.getByRole("form", { name: "Darlehen anlegen" });
  await darlehen.getByLabel("Objekt", { exact: true }).selectOption({ label: "Sicherheitstest 1" });
  await darlehen.getByLabel("Kreditgeber", { exact: true }).fill("Testbank");
  await darlehen.getByLabel("Darlehensbetrag (€)").fill("200000");
  await darlehen.getByRole("button", { name: "Anlegen" }).click();
  await expect(page.getByRole("region", { name: "Tilgungsplan der Bank" })).toBeVisible();
  const csvAntwort = page.waitForResponse(r =>
    r.url().includes("/bankplan/csv") && r.request().method() === "POST");
  await page.getByLabel("Tilgungsplan der Bank (CSV)").setInputFiles({
    name: "invalid.csv", mimeType: "text/csv", buffer: Buffer.from("not-a-bankplan\n"),
  });
  const csvStatus = (await csvAntwort).status();
  expect(csvStatus).not.toBe(401);
  expect(csvStatus).not.toBe(403);

  await page.getByRole("button", { name: "Abmelden" }).click();
  await expect(page.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
});

test("Vermetris-Marke folgt Thema und Breite der Navigation", async ({ page }) => {
  // Der Markentest teilt sich das Anmeldelimit nicht mit den übrigen Tests.
  await page.context().setExtraHTTPHeaders({ "X-Real-IP": "192.0.2.58" });
  // /design gibt es nur im Entwicklungsbuild; die Objektliste zeigt dieselbe Navigation.
  await page.goto("/objekte");
  await expect(page.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
  const anmeldeLogo = page.locator("form img");
  await expect(anmeldeLogo).toHaveAttribute("src", "/marke/vermetris-logo-hell.svg");
  await expect.poll(() => anmeldeLogo.evaluate((bild: HTMLImageElement) => bild.naturalWidth)).toBeGreaterThan(0);
  const favicon = await page.request.get("/vermetris.svg");
  expect(favicon.ok()).toBeTruthy();
  expect(await favicon.text()).toContain('viewBox="0 0 16 16"');

  await page.getByLabel("Benutzername").fill(testLogin);
  await page.getByLabel("Passwort", { exact: true }).fill(testPasswort);
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Objekte", exact: true, level: 1 })).toBeVisible();
  const navigationLogo = page.locator("aside img:visible");
  await expect(navigationLogo).toHaveAttribute("src", "/marke/vermetris-logo-hell.svg");
  // Thema wechseln über die Befehlspalette (Fußzeilen-Knopf entfällt beim Menü-Aufräumen)
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: /Dunkles Design/ }).click();
  await expect(navigationLogo).toHaveAttribute("src", "/marke/vermetris-logo-dunkel.svg");
  await page.getByRole("button", { name: "Navigation einklappen" }).click();
  await expect(navigationLogo).toHaveAttribute("src", "/marke/vermetris-bildmarke-dunkel.svg");
  await page.setViewportSize({ width: 375, height: 760 });
  await expect(navigationLogo).toHaveAttribute("src", "/marke/vermetris-logo-dunkel.svg");
});
