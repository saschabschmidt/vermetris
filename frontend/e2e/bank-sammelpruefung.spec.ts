// Sammelpruefung: Datei importieren, Sammelpruefung oeffnet sich automatisch,
// sicherer Vorschlag ist vorab markiert, "Markierte uebernehmen" bucht, Umsatz ist zugeordnet.
import { expect, test } from "./fixtures";

const CSV = [
  "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID",
  "05.01.2026;05.01.2026;850,00;EUR;Mieter Sammel B;;Miete Januar 2026 WE Sammel;E2E-SAMMEL-1",
].join("\n");

test("Import oeffnet die Sammelpruefung: sicherer Vorschlag markiert, ein Klick bucht", async ({ page, request }) => {
  await request.post("/api/bankkonten", { data: { name: "TEST-Sammelkonto" } });
  const o = await (await request.post("/api/immobilien/", { data: { name: "Sammelobjekt E2E", adresse: "Weg 6" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Sammel" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Mieter", nachname: "Sammel B" } })).json();
  const v = await (await request.post("/api/miete/vertraege", { data: {
    einheit_id: e.id, mieter_id: m.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 850 } } })).json();
  expect(v.id).toBeTruthy();

  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Sammelkonto/ }).click();
  await page.getByLabel("Kontoausz\u00fcge ausw\u00e4hlen").setInputFiles({ name: "sammel.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") });
  await page.getByRole("button", { name: "1 Umsatz importieren" }).click();
  await expect(page.getByText("1 Umsatz importiert.")).toBeVisible();

  // Sammelpruefung oeffnet sich automatisch nach dem Import
  const dialog = page.getByRole("dialog", { name: /Sammelpr\u00fcfung/ });
  await expect(dialog).toBeVisible();
  const zeile = dialog.getByRole("row").filter({ hasText: "Mieter Sammel B" });
  await expect(zeile).toContainText("850,00");
  await expect(zeile).toContainText("Mietzahlung"); // Name + Monats-Soll + Einheit -> sicher
  await expect(zeile).toContainText("sicher");
  await expect(zeile.getByRole("checkbox")).toBeChecked(); // sicherer Vorschlag vorab markiert

  await dialog.getByRole("button", { name: "Markierte \u00fcbernehmen (1)" }).click();
  await expect(dialog.getByRole("list", { name: "Ergebnis der \u00dcbernahme" })).toContainText("gebucht");
  // bleibt auch stehen, wenn danach alle Daten neu geladen sind und der Umsatz aus der Liste fällt
  await expect(zeile).toHaveCount(0);
  await expect(dialog.getByRole("list", { name: "Ergebnis der \u00dcbernahme" })).toContainText("gebucht");
  await dialog.getByRole("button", { name: "Schlie\u00dfen", exact: true }).click();
  await page.getByLabel("Status").selectOption("alle"); // zugeordneter Umsatz bleibt sichtbar
  await expect(page.getByRole("row").filter({ hasText: "Mieter Sammel B" })).not.toContainText("nicht zugeordnet");

  // dieselbe Pruefung dauerhaft ueber die Schaltflaeche im Umsatz-Panel (hier ohne offene Umsaetze deaktiviert)
  await expect(page.getByRole("button", { name: "Vorschl\u00e4ge pr\u00fcfen (0)" })).toBeDisabled();
});
