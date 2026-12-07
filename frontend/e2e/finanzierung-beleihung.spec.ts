// Beleihung je Einheit auf der Finanzierungsseite (28.11.2026): Umschalter Objekt/Einheit im Panel „Beleihung“.
import { expect, test } from "./fixtures";

test("Finanzierung: Beleihung je Objekt und je Einheit umschalten", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name: "TEST-LTV-Haus", adresse: "TEST-Weg 3" });
  const we1 = await posten("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE 1", flaeche: 60 });
  await posten("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE 2", flaeche: 40 });
  await posten("/api/bewertungen", { immobilie_id: o.id, einheit_id: we1.id, datum: "2026-01-01", methode: "gutachten", betrag: 200000 });
  await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber: "TEST-LTV Bank", ursprungsbetrag: 150000, restschuld: 150000, einheit_ids: [we1.id] });

  await page.goto("/finanzierung");
  const objektPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Objekt", exact: true }) });
  await expect(objektPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" })).toContainText("150.000,00");

  await page.getByRole("group", { name: "Beleihungssicht" }).getByRole("button", { name: "Einheit", exact: true }).click();
  const einheitPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Einheit", exact: true }) });
  const zeile1 = einheitPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" }).filter({ hasText: "TEST-WE 1" });
  await expect(zeile1.getByRole("cell").nth(2)).toHaveText("150.000,00");
  await expect(zeile1.getByRole("cell").nth(3)).toHaveText("200.000,00");
  await expect(zeile1.getByRole("cell").nth(4)).toHaveText("75,0 % (G)");  // LTV mit Kürzel der Grundlage (Gutachten)
  await expect(zeile1).not.toContainText("anteilig");
  const zeile2 = einheitPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" }).filter({ hasText: "TEST-WE 2" });
  await expect(zeile2.getByRole("cell").nth(2)).toHaveText("0,00");

  await page.getByRole("group", { name: "Beleihungssicht" }).getByRole("button", { name: "Objekt", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Beleihung je Objekt", exact: true })).toBeVisible();
});
