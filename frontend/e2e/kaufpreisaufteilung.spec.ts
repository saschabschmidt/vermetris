// Kaufpreisaufteilung am Erwerb: Gebäudeanteil je Einheit und Arbeitshilfe mit zwei Flurstücken.
import { expect, test } from "./fixtures";

test("Gebäudeanteil je Einheit und Arbeitshilfe mit zwei Flurstücken", async ({ page, request }) => {
  const name = `TEST-KA-${Date.now()}`;
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const haus = await post("/api/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const platz = await post("/api/immobilien/", { name: `${name} Plätze`, adresse: "TEST-Weg 2" });
  const we = await post("/api/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `${name} WE`, flaeche: 61.5, kaufpreisanteil: 180000, mea_zaehler: 4.888, mea_nenner: 1000 });
  const sp = await post("/api/einheiten/", { immobilie_id: platz.id, typ: "Stellplatz", bezeichnung: `${name} SP`, kaufpreisanteil: 20000, mea_zaehler: 1, mea_nenner: 40 });
  const erwerb = await post("/api/erwerbe", {
    bezeichnung: `${name} Kauf`, datum: "2026-08-01", vertragsdatum: "2026-06-15", kaufpreis: 200000, baujahr: 1994, einheit_ids: [we.id, sp.id],
    gebaeudeanteil: 80, gebaeudeanteil_methode: "kaufvertrag", afa_satz: 2,
  });

  await page.goto(`/erwerbe/${erwerb.id}`);
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Kaufpreisaufteilung", exact: true }) });
  await expect(panel).toContainText("IX R 26/19");

  // Eigener Gebäudeanteil für den Stellplatz
  await panel.getByRole("button", { name: "Gebäudeanteil eintragen" }).click();
  const anteil = page.getByRole("dialog", { name: "Gebäudeanteil eintragen" });
  await anteil.getByRole("checkbox", { name: new RegExp(`${name} WE`) }).uncheck();
  await anteil.getByLabel("Gebäudeanteil (%)").fill("30");
  await anteil.getByRole("button", { name: "Speichern" }).click();
  await expect(anteil).toBeHidden();
  await expect(panel.getByRole("row").filter({ hasText: `${name} SP` })).toContainText("30 %");
  await expect(panel).toContainText("Gebäudeanteil des ganzen Erwerbs: 75 %");

  // Arbeitshilfe: Angaben sind vorbelegt, die zweite Fläche wird umgerechnet
  await panel.getByRole("button", { name: "Arbeitshilfe ausfüllen" }).click();
  const dialog = page.getByRole("dialog", { name: "Arbeitshilfe zur Kaufpreisaufteilung" });
  await expect(dialog.getByLabel("Kaufpreis mit Nebenkosten (€)")).toHaveValue("200000");
  await expect(dialog.getByLabel("Grundstücksart")).toHaveValue("Wohnungseigentum [WE]");
  await expect(dialog.getByLabel("Flurstück 1: Miteigentumsanteil Zähler")).toHaveValue("4,888");
  await expect(dialog).toContainText("Flurstück 2: Bodenrichtwert");
  const original = dialog.getByLabel("Original der Arbeitshilfe (Excel)");
  await expect(original).toBeDisabled();
  for (const [nr, flaeche] of [[1, "8450"], [2, "600"]] as const) {
    const gruppe = dialog.getByRole("group", { name: new RegExp(`^Flurstück ${nr}`) });
    await gruppe.getByLabel("Ganze Fläche (m²)").fill(flaeche);
    await gruppe.getByLabel("Bodenrichtwert (€/m²)").fill("310");
  }
  await expect(dialog.getByRole("list", { name: "Umrechnung der Flurstücke" })).toContainText("3.068,74 m²");
  await expect(dialog).toContainText("eigene Herleitung");
  await expect(dialog.getByRole("link", { name: "beim Bundesfinanzministerium herunterladen" })).toHaveAttribute("href", /^https:\/\/www\.bundesfinanzministerium\.de\//);

  // Eine fremde Datei lehnt der Server ab
  await expect(original).toBeEnabled();
  const datei = (inhalt: string) => ({ name: "TEST.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from(inhalt) });
  await original.setInputFiles(datei("TEST"));
  await expect(dialog.getByRole("alert")).toContainText("keine Excel-Datei");

  // Die Originaldatei gehört nicht ins Repo; Ausfüllen und Lesen prüft tests/test_kaufpreisaufteilung.py.
  await page.route("**/arbeitshilfe/ausgefuellt", (route) => route.fulfill({
    body: "TEST", headers: { "Content-Disposition": 'attachment; filename="kaufpreisaufteilung_TEST.xlsx"' } }));
  await page.route("**/arbeitshilfe/ergebnis", (route) => route.fulfill({
    json: { gebaeudeanteil: 86.76, verfahren: "Vorläufiger Ertragswert", fassung: "März 2026", abweichungen: ["Baujahr: in der Datei 1995, in Vermetris 1994"] } }));
  const download = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "Abrufen und ausfüllen" }).click();
  expect((await download).suggestedFilename()).toBe("kaufpreisaufteilung_TEST.xlsx");
  await dialog.getByLabel("Gespeicherte Arbeitshilfe").setInputFiles(datei("TEST"));
  await expect(dialog).toContainText("Gebäudeanteil laut Arbeitshilfe: 86,76 %");
  await expect(dialog).toContainText("Baujahr: in der Datei 1995");
  await dialog.getByRole("button", { name: "Gebäudeanteil übernehmen" }).click();
  await expect(dialog).toBeHidden();
  await expect(panel.getByRole("row").filter({ hasText: `${name} SP` })).toContainText("86,76 %");
  await expect(panel.getByRole("row").filter({ hasText: `${name} WE` })).toContainText("Arbeitshilfe des BMF");
});
