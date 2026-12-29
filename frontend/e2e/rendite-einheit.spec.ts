// Einheitenseite mit Einnahmen und Kosten, Rendite, Bewertung, Eigentum und Dokumenten;
// Rendite auf der Übersicht je Erwerb, Einheit und Objekt.
import { expect, reiterOeffnen, test } from "./fixtures";

test("Einheit zeigt Kosten, Rendite, Bewertung und Eigentum; Übersicht rechnet je Erwerb", async ({ page, request }) => {
  const name = `TEST-RE-${Date.now()}`;
  const jahr = new Date().getFullYear() - 1;
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await post("/api/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const we1 = await post("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: `${name} WE 1`, flaeche: 50 });
  const we2 = await post("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: `${name} WE 2`, flaeche: 100 });
  await post("/api/erwerbe", { datum: `${jahr - 3}-01-01`, kaufpreis: 100000, nebenkosten: 10000, einheit_ids: [we1.id] });
  await post("/api/erwerbe", { datum: `${jahr - 1}-01-01`, kaufpreis: 300000, nebenkosten: 30000, einheit_ids: [we2.id] });
  const mieter = await post("/api/miete/mieter", { vorname: "M.", nachname: name });
  await post("/api/miete/vertraege", { einheit_id: we1.id, mieter_id: mieter.id, startdatum: `${jahr}-01-01`, erste_kondition: { kaltmiete: 550 } });
  const ausgabe = (betrag: number, einheit_id?: number) => post("/api/ausgaben", {
    datum: `${jahr}-03-01`, bezahlt_am: `${jahr}-03-01`, immobilie_id: o.id, einheit_id, positionen: [{ kategorie: "instandhaltung", betrag }] });
  await ausgabe(240, we1.id);
  await ausgabe(300);

  const panel = (titel: string) => page.locator("section").filter({ has: page.getByRole("heading", { name: titel, exact: true }) });
  await page.goto(`/einheiten/${we1.id}`);

  await reiterOeffnen(page, "Einnahmen und Kosten");
  const kosten = panel("Einnahmen und Kosten");
  await kosten.getByLabel("Jahr", { exact: true }).selectOption(String(jahr));
  await expect(kosten).toContainText("−240,00");
  await expect(kosten).toContainText("Nicht enthalten, weil für mehrere Einheiten gebucht: Ausgaben 300,00");

  await reiterOeffnen(page, "Finanzierung und Wert");
  const rendite = panel("Rendite");
  await expect(rendite.getByRole("group", { name: "Renditen", exact: true })).toContainText("6,0 %"); // 6.600 / 110.000
  await expect(rendite).toContainText("Bewirtschaftungskosten 340,00"); // 240 + 300 × 50/150 m²
  await expect(rendite).toContainText("Gemeinsame Kosten des Hauses sind anteilig nach Wohnfläche enthalten.");

  const bewertung = panel("Bewertung");
  await bewertung.getByLabel("Wert (€)").fill("150000");
  await bewertung.getByRole("button", { name: "Bewertung erfassen", exact: true }).click();
  await expect(bewertung.getByRole("list", { name: "Bewertungen", exact: true })).toContainText("150.000,00");
  await expect(panel("Finanzierung")).toContainText("150.000,00");

  await reiterOeffnen(page, "Überblick");
  const eigentum = panel("Eigentum");
  await eigentum.getByLabel("Eigentümer", { exact: true }).selectOption("neu");
  await eigentum.getByLabel("Name", { exact: true }).fill(`${name} Eigentümer`);
  await eigentum.getByRole("button", { name: "Eigentum erfassen", exact: true }).click();
  await expect(eigentum.getByRole("list", { name: "Eigentumsanteile", exact: true })).toContainText(`${name} Eigentümer`);
  await reiterOeffnen(page, "Unterlagen");
  await expect(page.getByRole("heading", { name: "Dokumente zur Einheit", exact: true })).toBeVisible();

  // Die andere Einheit bleibt unberührt
  await page.goto(`/einheiten/${we2.id}`);
  await expect(panel("Eigentum")).toContainText("Noch keine Eigentümer erfasst");
  await reiterOeffnen(page, "Finanzierung und Wert");
  await expect(panel("Bewertung")).toContainText("Ohne eigene Bewertung gilt der Kaufpreis der Einheit als Wertbasis.");

  await page.goto(`/objekte/${o.id}?reiter=wert`);
  await expect(page.getByRole("table", { name: "Rendite je Einheit", exact: true }).getByRole("row").filter({ hasText: `${name} WE 1` })).toContainText("6,0 %");

  await page.goto("/?reiter=rendite");
  await expect(page.getByRole("table", { name: "Rendite je Erwerb", exact: true }).getByRole("row").filter({ hasText: `${name} WE 1` })).toContainText("6,0 %");
  const sicht = page.getByRole("group", { name: "Rendite aufteilen nach", exact: true });
  await sicht.getByRole("button", { name: "Einheit", exact: true }).click();
  await expect(page.getByRole("table", { name: "Rendite je Einheit", exact: true }).getByRole("row").filter({ hasText: `${name} WE 2` })).toContainText(`${name} Haus`);
  await sicht.getByRole("button", { name: "Objekt", exact: true }).click();
  await expect(page.getByRole("table", { name: "Rendite je Objekt", exact: true }).getByRole("row").filter({ hasText: `${name} Haus` })).toBeVisible();
});
