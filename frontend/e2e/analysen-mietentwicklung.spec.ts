// synthetische Staffel und Indexmiete in beiden Themen.
import { expect, test } from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function post(request: APIRequestContext, path: string, data: object) {
  const response = await request.post(`/api${path}`, { data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

for (const thema of ["hell", "dunkel"] as const) {
  test(`Mietentwicklung (${thema})`, async ({ page, request }) => {
    const o = await post(request, "/immobilien/", { name: `ME Haus ${thema}`, adresse: "Testweg 4" });
    const s = await post(request, "/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "Staffelwohnung", flaeche: 50 });
    const i = await post(request, "/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "Indexwohnung", flaeche: 100 });
    const m1 = await post(request, "/miete/mieter", { vorname: "Test", nachname: "Staffel" });
    const m2 = await post(request, "/miete/mieter", { vorname: "Test", nachname: "Index" });
    const v1 = await post(request, "/miete/vertraege", { einheit_id: s.id, mieter_id: m1.id,
      startdatum: "2024-02-01", mietart: "staffel", erste_kondition: { kaltmiete: 500 } });
    const v2 = await post(request, "/miete/vertraege", { einheit_id: i.id, mieter_id: m2.id,
      startdatum: "2024-02-01", mietart: "index", erste_kondition: { kaltmiete: 1000 },
      index_basis_monat: "2023-12-01", index_basis_wert: 100, index_basisjahr: 2020 });
    await post(request, `/miete/vertraege/${v1.id}/staffeln`, { staffeln: [{ ab: "2025-02-01", kaltmiete: 550 }] });
    for (const [monat, wert] of [["2023-12-01", 100], ["2024-02-01", 101], ["2025-02-01", 110], ["2025-05-01", 112]] as const) {
      const r = await request.put(`/api/index/vpi/${monat}`, { data: { basisjahr: 2020, wert } });
      expect(r.ok(), await r.text()).toBeTruthy();
    }
    await post(request, `/miete/vertraege/${v2.id}/indexanpassungen`, { zugang_am: "2025-03-20", index_monat: "2025-02-01" });
    await page.addInitScript(t => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/");
    await page.getByRole("link", { name: "Analysen" }).first().click();
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: `ME Haus ${thema}` });
    await page.getByLabel("Mietentwicklung von", { exact: true }).fill("2024-02");
    await page.getByLabel("Mietentwicklung bis", { exact: true }).fill("2025-06");
    const diagramm = page.getByRole("figure", { name: "Miete je Einheit" });
    await expect(diagramm.locator('[data-ereignis^="Staffelsprung"]')).toBeVisible();
    await expect(diagramm.locator('[data-ereignis^="Indexanpassung"]')).toBeVisible();
    await page.getByRole("button", { name: "Mietentwicklung: Tabelle", exact: true }).click();
    await expect(page.getByRole("row").filter({ hasText: "Staffelsprung" })).toContainText("11,00");
    await expect(page.getByRole("row").filter({ hasText: "Indexanpassung" })).toContainText("11,00");
    await page.getByRole("button", { name: "€ absolut", exact: true }).click();
    await expect(page.getByRole("row").filter({ hasText: "Staffelsprung" })).toContainText("550,00");
    await page.getByRole("button", { name: "Miete vs. Inflation", exact: true }).click();
    await page.getByLabel("Einheit für Inflationsvergleich").selectOption(String(i.id));
    await expect(page.getByRole("columnheader", { name: "VPI (Beginn = 100)" })).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: "Mai 2025" }).filter({ hasText: "110,00" })).toContainText("110,89");
    await page.getByRole("button", { name: "Mietentwicklung: Diagramm", exact: true }).click();
    await expect(page.getByRole("figure", { name: "Miete vs. Inflation" })).toBeVisible();
    await page.getByRole("button", { name: "Portfolio", exact: true }).click();
    const portfolio = page.getByRole("figure", { name: "Portfolio-Miete je Quadratmeter" });
    await expect(portfolio).toBeVisible();
    await expect(portfolio.getByText("Miete mit Inflation seit Vertragsbeginn")).toBeVisible();
    // Mai 2025: Miete (550 + 1100) / 150, mit Inflation (500 + 1000) × 112 / 101 / 150
    await expect(page.getByText(/^Mai 2025:/)).toContainText("Miete 0,81 % darunter");
    await page.getByRole("button", { name: "Mietentwicklung: Tabelle", exact: true }).click();
    await expect(page.getByRole("row").filter({ hasText: "Mai 2025" })).toContainText("11,09");
  });
}
