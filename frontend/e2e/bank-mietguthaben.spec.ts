// Mietguthaben (06.12.2026): Mieteingang deckt den Zielmonat, Überschuss bleibt standardmäßig
// als Guthaben; Verrechnung nur auf ausdrückliche Wahl nach Vorschau. Nur synthetische TEST-Daten.
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

const CSV = [
  "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID",
  "05.02.2026;05.02.2026;850,00;EUR;Guthaben E2E;;Miete Februar 2026 WE Guthaben;E2E-GUTHABEN-1",
].join("\n");

test("Mietzahlung: Deckt Zielmonat, Überschuss als Guthaben, Verrechnung nur nach Wahl", async ({ page, request }) => {
  await request.post("/api/bankkonten", { data: { name: "TEST-Guthabenkonto" } });
  const o = await (await request.post("/api/immobilien/", { data: { name: "Guthabenobjekt E2E", adresse: "Weg 8" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Guthaben" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Mieter", nachname: "Guthaben E2E" } })).json();
  const v = await (await request.post("/api/miete/vertraege", { data: {
    einheit_id: e.id, mieter_id: m.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 800 } } })).json();
  expect(v.id).toBeTruthy();

  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Guthabenkonto/ }).click();
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({ name: "guthaben.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") });
  await page.getByRole("button", { name: "1 Umsatz importieren" }).click();
  await expect(page.getByText("1 Umsatz importiert.")).toBeVisible();
  await sammelpruefungSchliessen(page); // öffnet sich nach dem Import automatisch

  await page.getByRole("row").filter({ hasText: "Guthaben E2E" }).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("mietzahlung");
  const vertragsfeld = dialog.getByLabel("Mietvertrag", { exact: true });
  // selectOption kennt keine regulären Ausdrücke: Wert der passenden Option lesen
  await vertragsfeld.selectOption(await vertragsfeld.locator("option", { hasText: "Guthaben E2E" }).first().getAttribute("value") ?? "");

  // Anzeige: Deckt Zielmonat, Überschuss; voreingestellt "Als Guthaben offen lassen"
  const guthabenWahl = dialog.getByRole("group", { name: "Mietguthaben" });
  await expect(guthabenWahl).toContainText("Deckt Feb. 2026: 800,00 €");
  await expect(guthabenWahl).toContainText("Überschuss: 50,00 €");
  await expect(dialog.getByLabel("Als Guthaben offen lassen")).toBeChecked();
  // Januar 2026 ist fällig und offen -> Verrechnen wählbar, mit Vorschau-Tabelle
  await dialog.getByLabel("Mit offenen Rückständen verrechnen").click();
  const tabelle = dialog.getByRole("table", { name: "Verrechnungsvorschau" });
  await expect(tabelle).toContainText("Jan. 2026");
  await expect(tabelle).toContainText("50,00 €");
  await expect(tabelle).toContainText("Verbleibendes Guthaben");
  await expect(tabelle).toContainText("0,00 €");
  // Standard bleibt Guthaben: zurückwählen und bestätigen
  await dialog.getByLabel("Als Guthaben offen lassen").click();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();

  await expect(dialog.getByText("50,00 € Guthaben")).toBeVisible();
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  // Mietkonto des Vertrags: 800 € auf Februar, 50 € Guthaben, Januar bleibt offen
  const konto = await (await request.get(`/api/miete/vertraege/${v.id}/mietkonto`)).json();
  const offen = Object.fromEntries(konto.forderungen.map((f: { monat: string; offen: number }) => [f.monat, f.offen]));
  expect(offen["2026-02-01"]).toBe(0);
  expect(offen["2026-01-01"]).toBe(800);
  expect(konto.summen.guthaben).toBe(50);
});
