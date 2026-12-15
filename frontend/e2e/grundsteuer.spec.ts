import { expect, test } from "./fixtures";

test("Grundsteuerbescheid erfassen und Rate ausdrücklich abgleichen", async ({ page, request }) => {
  const name = "TEST-Grundsteuerobjekt";
  const lieferant = "TEST-Stadtkasse";
  const objekt = await request.post("/api/immobilien/", { data: { name, adresse: "Testweg 1" } });
  expect(objekt.ok()).toBe(true);
  const einheit = await request.post("/api/einheiten/", { data: {
    immobilie_id: (await objekt.json()).id, typ: "Wohnung", bezeichnung: "TEST-Grundsteuerwohnung",
  } });
  expect(einheit.ok()).toBe(true);
  const konto = await request.post("/api/bankkonten", { data: {
    name: "TEST-Grundsteuerkonto", einheit_ids: [(await einheit.json()).id],
  } });
  expect(konto.ok()).toBe(true);
  const bankkonto_id = String((await konto.json()).id);
  const datei = { name: "TEST-Grundsteuer.csv", mimeType: "text/csv", buffer: Buffer.from([
    "Buchungstag;Betrag;Name;Transaktions-ID",
    `15.02.2025;-490,00;${lieferant};TEST-Grundsteuer-1`,
  ].join("\n")) };
  const importVorschau = await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id, datei } });
  expect(importVorschau.ok()).toBe(true);
  const profil = JSON.stringify((await importVorschau.json()).profil);
  expect((await request.post("/api/bankimporte", { multipart: { bankkonto_id, datei, profil } })).ok()).toBe(true);

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Bescheid erfassen" }).click();
  const erfassung = page.getByRole("dialog", { name: "Grundsteuerbescheid erfassen" });
  await erfassung.getByLabel("Objekt", { exact: true }).selectOption({ label: name });
  await erfassung.getByLabel("Kostenbezug", { exact: true }).selectOption({ label: "TEST-Grundsteuerwohnung (Wohnung)" });
  await expect(erfassung.getByLabel("Bankkonto").locator("option:checked")).toHaveText("TEST-Grundsteuerkonto");
  await erfassung.getByLabel("Erhebende Stelle").fill(lieferant);
  await erfassung.getByLabel("Jahresbetrag").fill("1000");
  await erfassung.getByLabel("Leistungszeitraum von").fill("2025-01-01");
  await erfassung.getByLabel("Leistungszeitraum bis").fill("2025-12-31");
  await erfassung.getByLabel("Fälligkeit Rate 1").fill("2025-02-15");
  await erfassung.getByLabel("Betrag Rate 1").fill("490");
  await erfassung.getByRole("button", { name: "Rate hinzufügen" }).click();
  await erfassung.getByLabel("Fälligkeit Rate 2").fill("2025-08-15");
  await erfassung.getByLabel("Betrag Rate 2").fill("509");
  await erfassung.getByRole("button", { name: "Raten und Altbelege prüfen" }).click();
  await expect(erfassung.getByText("Die Raten müssen sich centgenau zum Jahresbetrag addieren.", { exact: false })).toBeVisible();
  await erfassung.getByLabel("Betrag Rate 2").fill("510");
  await erfassung.getByRole("button", { name: "Raten und Altbelege prüfen" }).click();
  await erfassung.getByRole("button", { name: "Bescheid speichern" }).click();

  const detail = page.getByRole("dialog", { name: "Grundsteuerbescheid", exact: true });
  const ersteRate = detail.getByRole("row").filter({ has: page.getByLabel("Bankumsatz für 2025-02-15") });
  await expect(ersteRate.getByRole("button", { name: "Zahlung bestätigen" })).toBeDisabled();
  await ersteRate.getByLabel("Bankumsatz für 2025-02-15").selectOption({ index: 1 });
  await ersteRate.getByRole("button", { name: "Zahlung bestätigen" }).click();
  await expect(detail.getByText("Bezahlt", { exact: true })).toBeVisible();
  await expect(detail.getByText(/Insgesamt offen.*510,00/)).toBeVisible();
  // Schließen ohne Esc (Rückmeldung 07.12.2026)
  await detail.getByRole("button", { name: "Schließen", exact: true }).click();
  await expect(detail).toBeHidden();

  // Folgejahr: gleicher Bescheid, ein Jahr später vorbelegt
  const zeilen = page.getByRole("group", { name: `Grundsteuerbescheid ${lieferant}` }).filter({ hasText: name });
  await expect(zeilen).toHaveCount(1);
  await zeilen.getByRole("button", { name: "Folgejahr übernehmen" }).click();
  const folge = page.getByRole("dialog", { name: "Grundsteuerbescheid für das Folgejahr" });
  await expect(folge.getByLabel("Erhebende Stelle")).toHaveValue(lieferant);
  await expect(folge.getByLabel("Jahresbetrag")).toHaveValue("1000,00");
  await expect(folge.getByLabel("Leistungszeitraum von")).toHaveValue("2026-01-01");
  await expect(folge.getByLabel("Leistungszeitraum bis")).toHaveValue("2026-12-31");
  await expect(folge.getByLabel("Fälligkeit Rate 2")).toHaveValue("2026-08-15");
  await expect(folge.getByLabel("Betrag Rate 2")).toHaveValue("510,00");
  await expect(folge.getByLabel("Kostenbezug", { exact: true }).locator("option:checked")).toHaveText("TEST-Grundsteuerwohnung (Wohnung)");
  await folge.getByRole("button", { name: "Raten und Altbelege prüfen" }).click();
  await folge.getByRole("button", { name: "Bescheid speichern" }).click();
  const neuerBescheid = page.getByRole("dialog", { name: "Grundsteuerbescheid", exact: true });
  await expect(neuerBescheid.getByText("Leistungszeitraum 01.01.2026 bis 31.12.2026")).toBeVisible();
  await expect(neuerBescheid.getByText(/Insgesamt offen.*1\.000,00/)).toBeVisible();
  await neuerBescheid.getByRole("button", { name: "Dialog schließen" }).click();
  await expect(neuerBescheid).toBeHidden();
  // Für den Vorjahresbescheid gibt es jetzt einen Nachfolger
  await expect(zeilen).toHaveCount(2);
  await expect(zeilen.filter({ has: page.getByRole("button", { name: "Folgejahr übernehmen" }) })).toHaveCount(1);

  // Falsch erfassten Termin korrigieren und den Bescheid danach löschen (15.12.2026)
  const folgezeile = zeilen.filter({ hasText: "01.01.2026" });
  await folgezeile.getByRole("button", { name: "Bearbeiten" }).click();
  const korrektur = page.getByRole("dialog", { name: "Grundsteuerbescheid bearbeiten" });
  await expect(korrektur.getByLabel("Fälligkeit Rate 2")).toHaveValue("2026-08-15");
  await expect(korrektur.getByLabel("Kostenbezug", { exact: true })).toBeDisabled();
  await korrektur.getByLabel("Fälligkeit Rate 2").fill("2026-08-17");
  await korrektur.getByRole("button", { name: "Änderungen speichern" }).click();
  const korrigiert = page.getByRole("dialog", { name: "Grundsteuerbescheid", exact: true });
  await expect(korrigiert.getByRole("cell", { name: "17.08.2026" })).toBeVisible();
  await korrigiert.getByRole("button", { name: "Schließen", exact: true }).click();
  await folgezeile.getByRole("button", { name: "Löschen" }).click();
  const loeschen = page.getByRole("dialog", { name: "Grundsteuerbescheid löschen" });
  await loeschen.getByRole("button", { name: "Löschen bestätigen" }).click();
  await expect(loeschen).toBeHidden();
  await expect(zeilen).toHaveCount(1);
});
