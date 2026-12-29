// Restschuld, Zinsbindungen und Kapitaldienstdeckung beim Objekt, bei der Einheit und beim Erwerb.
import { expect, test } from "./fixtures";

test("Finanzierung im Verlauf je Einheit, Erwerb und Objekt mit dem jeweiligen Anteil", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const jahr = new Date().getFullYear() - 1;
  const haus = await posten("/api/immobilien/", { name: "TEST Verlaufshaus", adresse: "Testweg 1" });
  const platz = await posten("/api/immobilien/", { name: "TEST Verlaufsstellplätze", adresse: "Testweg 2" });
  const we = await posten("/api/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST WE", flaeche: 60, kaufpreisanteil: 90000 });
  const sp = await posten("/api/einheiten/", { immobilie_id: platz.id, typ: "Stellplatz", bezeichnung: "TEST SP", kaufpreisanteil: 10000 });
  const erwerb = await posten("/api/erwerbe", { datum: `${jahr - 1}-01-01`, kaufpreis: 100000, einheit_ids: [we.id, sp.id] });
  await posten("/api/finanzierung/darlehen", { immobilie_id: haus.id, einheit_ids: [we.id, sp.id], kreditgeber: "Testbank Verlauf", ursprungsbetrag: 80000,
    art: "annuitaet", zinssatz: 3, rate: 500, laufzeit_beginn: `${jahr - 1}-12-01`, end_zinsbindung: `${jahr + 6}-12-01` });
  const m = await posten("/api/miete/mieter", { vorname: "TEST", nachname: "Verlauf" });
  const v = await posten("/api/miete/vertraege", { einheit_id: we.id, mieter_id: m.id, startdatum: `${jahr}-01-01`, erste_kondition: { kaltmiete: 900 } });
  for (let monat = 1; monat <= 12; monat++) {
    await posten("/api/miete/zahlungen", { mietvertrag_id: v.id, datum: `${jahr}-${String(monat).padStart(2, "0")}-03`, betrag: 900, art: "miete" });
  }
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Finanzierung im Verlauf", exact: true }) }).last();
  const art = (name: string) => panel.getByRole("group", { name: "Finanzierungsgrafik" }).getByRole("button", { name, exact: true });
  const zeile = panel.getByRole("row").filter({ hasText: String(jahr) }).first();

  await page.goto(`/einheiten/${we.id}?reiter=wert`);
  await expect(panel.getByRole("img", { name: /Restschuldverlauf/ })).toBeVisible();
  await expect(panel.getByText(/Hier zählen 90 % des Darlehens, nach Kaufpreisanteil/)).toBeVisible();
  await art("Zinsbindungen").click();
  await expect(panel.getByRole("figure", { name: /Zinsbindungs-Zeitstrahl/ })).toContainText("Testbank Verlauf");
  await art("Kapitaldienstdeckung (DSCR)").click();
  await expect(zeile).toContainText("5.400,00"); // 90 % von 12 × 500 € aus dem Plan
  await expect(zeile).toContainText("2,00"); // 10.800 / 5.400

  await page.goto(`/erwerbe/${erwerb.id}?reiter=wert`);
  await expect(panel.getByRole("img", { name: /Restschuldverlauf/ })).toBeVisible();
  await expect(panel.getByText(/Hier zählen/)).toHaveCount(0);
  await art("Kapitaldienstdeckung (DSCR)").click();
  await expect(zeile).toContainText("6.000,00");
  await expect(zeile).toContainText("1,80");

  await page.goto(`/objekte/${platz.id}?reiter=wert`);
  await expect(panel.getByText(/Hier zählen 10 % des Darlehens/)).toBeVisible();
  await panel.getByRole("button", { name: "Tabelle", exact: true }).click();
  await expect(panel.getByRole("row").filter({ hasText: "Prognose" }).first()).toBeVisible();
});
