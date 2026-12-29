// Grafiken dort, wo die Daten hingehören: Überschuss, Miete und Inflation, Restschuld, Kapitaldienstdeckung.
import { expect, test } from "./fixtures";

test("Überschuss je Objekt und Einheit, fehlende Raten aus dem Plan, Darlehen ohne Plan genannt", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const jetzt = new Date();
  const monatsanfang = (offset: number) => new Date(Date.UTC(jetzt.getFullYear(), jetzt.getMonth() + offset, 1)).toISOString().slice(0, 10);
  const o = await posten("/api/immobilien/", { name: "TEST Grafikhaus", adresse: "Testweg 1" });
  const e = await posten("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE 1", flaeche: 50 });
  const m = await posten("/api/miete/mieter", { vorname: "TEST", nachname: "Grafik" });
  const v = await posten("/api/miete/vertraege", {
    einheit_id: e.id, mieter_id: m.id, startdatum: monatsanfang(-3), erste_kondition: { kaltmiete: 1000 } });
  for (const offset of [-3, -2, -1]) await posten("/api/miete/zahlungen", { mietvertrag_id: v.id, datum: monatsanfang(offset), betrag: 1000, art: "miete" });
  await posten("/api/finanzierung/darlehen", {
    immobilie_id: o.id, einheit_ids: [e.id], kreditgeber: "Testbank Plan", ursprungsbetrag: 100000, art: "annuitaet",
    laufzeit_beginn: monatsanfang(-24), zinssatz: 3, rate: 400, end_zinsbindung: "2035-01-01" });

  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Einnahmen, Ausgaben und Überschuss", exact: true }) }).last();
  await expect(panel.getByRole("figure", { name: "Einnahmen, Ausgaben und Überschuss je Periode" })).toBeVisible();
  // Keine Rate erfasst: Sie kommt aus dem Plan und ist als solche benannt, es bleibt keine Lücke.
  await expect(panel.getByText(/Schraffiert: Raten ganz oder teilweise laut Darlehensplan/)).toBeVisible();
  await panel.getByRole("button", { name: "Tabelle" }).click();
  await expect(panel.getByRole("row").filter({ hasText: "600,00" })).toHaveCount(3);
  await panel.getByLabel("Zeitraum").selectOption("jahre");
  await expect(panel.getByRole("row").filter({ hasText: String(jetzt.getFullYear()) }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Miete und Inflation" }).last()).toBeVisible();

  await page.goto(`/einheiten/${e.id}?reiter=ergebnis`);
  await expect(page.getByRole("figure", { name: "Einnahmen, Ausgaben und Überschuss je Periode" })).toBeVisible();

  // Darlehen ohne Plan und Rate: Der Überschuss bleibt lesbar, das Darlehen wird mit Link genannt.
  const ohne = await posten("/api/finanzierung/darlehen", {
    immobilie_id: o.id, kreditgeber: "Testbank ohne Plan", ursprungsbetrag: 5000, restschuld: 5000, laufzeit_beginn: monatsanfang(-3) });
  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  await expect(panel.getByText(/Testbank ohne Plan.*weder erfasst noch aus einem Plan bekannt/)).toBeVisible();
  await expect(panel.getByRole("link", { name: "Darlehen ergänzen" })).toHaveAttribute("href", `/finanzierung?darlehen=${ohne.id}`);

  await page.goto("/finanzierung?reiter=verlauf");
  await expect(page.getByRole("img", { name: /Restschuldverlauf/ })).toBeVisible();
  await expect(page.getByRole("figure", { name: /Zinsbindungs-Zeitstrahl/ })).toContainText("Testbank Plan");
  await expect(page.getByText(/^DSCR = |Noch kein Jahr mit erfassten Mieten/)).toBeVisible();
  await page.goto("/mieten?reiter=auswertung");
  await expect(page.getByRole("heading", { name: "Miete je Monat: Soll und Eingang" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Mietentwicklung", exact: true })).toBeVisible();
});
