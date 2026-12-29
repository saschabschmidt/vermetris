// Liste der Erwerbe und Seite eines Erwerbs mit Einheiten aus zwei Objekten.
import { expect, reiterOeffnen, test } from "./fixtures";

test("Erwerbe: Liste, Seite mit Einheiten beider Objekte, Bearbeiten und Löschen", async ({ page, request }) => {
  const name = `TEST-EW-${Date.now()}`;
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const jahr = new Date().getFullYear() - 2;
  const haus = await post("/api/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const platz = await post("/api/immobilien/", { name: `${name} Stellplätze`, adresse: "TEST-Weg 2" });
  const we = await post("/api/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `${name} WE`, flaeche: 60, kaufpreisanteil: 90000 });
  const sp = await post("/api/einheiten/", { immobilie_id: platz.id, typ: "Stellplatz", bezeichnung: `${name} SP`, kaufpreisanteil: 10000 });
  const erwerb = await post("/api/erwerbe", {
    bezeichnung: `${name} Kauf`, datum: `${jahr}-01-01`, kaufpreis: 100000, einheit_ids: [we.id, sp.id],
    nebenkosten_positionen: [{ art: "grunderwerbsteuer", betrag: 6500, status: "rechnung" }],
  });
  await post("/api/finanzierung/darlehen", {
    immobilie_id: haus.id, erwerb_id: erwerb.id, einheit_ids: [we.id, sp.id], kreditgeber: `${name} Bank`, ursprungsbetrag: 80000,
    zinssatz: 3, rate: 400, art: "annuitaet", laufzeit_beginn: `${jahr}-01-01` });
  await post("/api/erwerbe", { bezeichnung: `${name} leer`, datum: `${jahr}-02-01`, kaufpreis: 1, einheit_ids: [] });

  await page.goto("/");
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Erwerbe", exact: true }).click();
  const zeile = page.getByRole("row").filter({ hasText: `${name} Kauf` });
  await expect(zeile).toContainText(`${name} Haus, ${name} Stellplätze`);
  await expect(zeile).toContainText("100.000,00");
  await zeile.getByRole("link", { name: new RegExp(`${name} Kauf`) }).click();

  await expect(page.getByRole("heading", { level: 1 })).toContainText(`${name} Kauf`);
  const panel = (titel: string) => page.locator("section").filter({ has: page.getByRole("heading", { name: titel, exact: true }) });
  await expect(panel("Eckdaten")).toContainText("Haltefrist § 23 EStG");
  await expect(panel("Einheiten").getByRole("row").filter({ hasText: `${name} SP` })).toContainText("10.000,00");
  await expect(panel("Nebenkosten").getByRole("list", { name: "Nebenkosten", exact: true })).toContainText("6.500,00");
  await reiterOeffnen(page, "Finanzierung und Wert");
  await expect(panel("Darlehen").getByRole("row").filter({ hasText: `${name} Bank` })).toContainText("80.000,00");
  await expect(panel("Rendite").getByRole("table", { name: "Rendite je Einheit", exact: true })).toContainText(`${name} WE`);

  await page.getByRole("button", { name: "Bearbeiten", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Erwerb bearbeiten" });
  await expect(dialog.getByRole("checkbox", { name: new RegExp(`${name} SP`) })).toBeChecked();
  await dialog.getByLabel("Bezeichnung", { exact: true }).fill(`${name} Paketkauf`);
  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`${name} Paketkauf`);

  // Stammdaten der Einheit verweisen auf den Erwerb
  await reiterOeffnen(page, "Überblick");
  await panel("Einheiten").getByRole("link", { name: new RegExp(`${name} WE`) }).click();
  await panel("Stammdaten").getByRole("link", { name: new RegExp(`${name} Paketkauf`) }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`${name} Paketkauf`);

  // Ein Erwerb ohne Einheiten lässt sich auf seiner Seite löschen
  await page.goto("/erwerbe");
  await page.getByRole("link", { name: new RegExp(`${name} leer`) }).click();
  await expect(panel("Einheiten")).toContainText("Diesem Erwerb ist noch keine Einheit zugeordnet.");
  await page.getByRole("button", { name: "Bearbeiten", exact: true }).click();
  await dialog.getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(page).toHaveURL(/\/erwerbe$/);
  await expect(page.getByRole("link", { name: new RegExp(`${name} leer`) })).toHaveCount(0);
});
