// laufender Vertrag ab Stichtag mit Anfangssaldo, danach Historie nachtragen.
import { expect, reiterOeffnen, test } from "./fixtures";

test("Mietkonto ab Stichtag, dann volle Historie", async ({ page, request }) => {
  const immo = await (await request.post("/api/immobilien/", { data: { name: "Stichtaghaus", adresse: "Stichtagweg 1, 12345 Musterstadt" } })).json();
  const einheit = await request.post("/api/einheiten/", { data: { immobilie_id: immo.id, typ: "Wohnung", bezeichnung: "WE S" } });
  expect(einheit.ok()).toBeTruthy();

  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: "Stichtaghaus" });
  await page.getByLabel("Einheit", { exact: true }).selectOption({ label: "WE S (Wohnung)" });
  await page.getByLabel("Vorname", { exact: true }).fill("Erika");
  await page.getByLabel("Nachname", { exact: true }).fill("Alt");
  await page.getByLabel("Beginn", { exact: true }).fill("2019-01-01");
  await page.getByLabel("Kaltmiete (€)", { exact: true }).fill("500,00");
  await page.getByLabel(/Ab einem Stichtag mit Anfangssaldo/).check();
  await page.getByLabel("Geführt ab (Monat)").fill("2026-01");
  await page.getByLabel("Saldo zum Stichtag (€)").fill("1.200,00");
  await page.getByLabel("Kommentar zum Saldo").fill("laut Altakte");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();

  await expect(page.getByRole("heading", { name: "Erika Alt", level: 1 })).toBeVisible();
  await reiterOeffnen(page, "Mietkonto");
  const konto = page.getByRole("group", { name: "Kontoführung" });
  await expect(konto).toContainText("Geführt ab 01/2026");
  await expect(konto).toContainText(/1\.200,00\s€ Rückstand/);
  await expect(konto).toContainText("laut Altakte");
  const forderungen = page.getByRole("region", { name: "Forderungen" });
  await page.getByRole("button", { name: /^Alle \d+ Monate anzeigen$/ }).click();
  await expect(forderungen).toContainText("Anfangssaldo (Rückstand zum Stichtag)");
  await expect(forderungen).not.toContainText("Jan. 2019");

  // Historie nachtragen: volle Historie ab Vertragsbeginn
  await konto.getByRole("button", { name: /Historie nachtragen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Mietkonto geführt ab" });
  await dialog.getByLabel("Volle Historie ab Vertragsbeginn").check();
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(konto).toContainText("Geführt ab Vertragsbeginn");
  await expect(forderungen).not.toContainText("Anfangssaldo");
  await expect(forderungen).toContainText("Jan. 2019");
});
