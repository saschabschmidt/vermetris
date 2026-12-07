// Historische Zahlungsflüsse im Diagramm und in der Tabelle, hell und dunkel.
import { expect, test } from "./fixtures";

for (const thema of ["hell", "dunkel"] as const) {
  test(`Einnahmen und Ausgaben 2019 (${thema})`, async ({ page, request }) => {
    const o = await request.post("/api/immobilien/", { data: { name: `ZF Haus ${thema}`, adresse: "Weg 19" } });
    expect(o.ok()).toBeTruthy();
    const immo = await o.json();
    const e = await request.post("/api/einheiten/", { data: { immobilie_id: immo.id, typ: "Wohnung", bezeichnung: "WE A" } });
    expect(e.ok()).toBeTruthy();
    const einheit = await e.json();
    const m = await request.post("/api/miete/mieter", { data: { vorname: "Ada", nachname: thema } });
    expect(m.ok()).toBeTruthy();
    const v = await request.post("/api/miete/vertraege", { data: { einheit_id: einheit.id, mieter_id: (await m.json()).id, startdatum: "2019-01-01", erste_kondition: { kaltmiete: 650 } } });
    expect(v.ok()).toBeTruthy();
    const z = await request.post("/api/miete/zahlungen", { data: { mietvertrag_id: (await v.json()).id, datum: "2019-06-01", betrag: 650, art: "miete", status: "bezahlt" } });
    expect(z.ok()).toBeTruthy();
    const a = await request.post("/api/ausgaben", { data: { immobilie_id: immo.id, datum: "2019-05-01", bezahlt_am: "2019-06-30", positionen: [{ kategorie: "versicherung", betrag: 123.45 }] } });
    expect(a.ok()).toBeTruthy();
    // Punkt 9: Tilgung nur ergänzend, nicht im Saldo.
    const d = await request.post("/api/finanzierung/darlehen", { data: { immobilie_id: immo.id, einheit_ids: [einheit.id], kreditgeber: "Testbank",
      ursprungsbetrag: 50000, zinssatz: 3, rate: 400, art: "annuitaet", laufzeit_beginn: "2018-01-01" } });
    expect(d.ok(), await d.text()).toBeTruthy();
    const darlehen = await d.json();
    const st = await request.post(`/api/finanzierung/darlehen/${darlehen.id}/sondertilgungen`, { data: { darlehen_id: darlehen.id, datum: "2019-08-15", betrag: 1000 } });
    expect(st.ok(), await st.text()).toBeTruthy();
    await page.addInitScript((t) => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/");
    await page.getByRole("link", { name: "Analysen" }).first().click();
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: `ZF Haus ${thema}` });
    await page.getByLabel("Von", { exact: true }).fill("2019-01");
    await page.getByLabel("Bis", { exact: true }).fill("2019-12");
    await expect(page.getByText("Saldo im Zeitraum:")).toContainText("526,55");
    const diagramm = page.getByRole("figure", { name: "Säulendiagramm Einnahmen und Ausgaben" });
    await expect(diagramm.locator(".recharts-bar-rectangle").first()).toBeVisible();
    await expect(diagramm.getByText("Laufende Kosten", { exact: true })).toBeVisible();
    await expect(diagramm.getByText("Saldo", { exact: true })).toBeVisible();
    await expect(diagramm).toHaveAttribute("data-tilgung", "nein");
    await expect(diagramm.getByText("Tilgung (nicht im Saldo)")).toHaveCount(0);
    await page.getByRole("button", { name: "Tilgung zeigen", exact: true }).click();
    await expect(diagramm).toHaveAttribute("data-tilgung", "ja");
    await expect(diagramm.getByText("Tilgung (nicht im Saldo)", { exact: true })).toBeVisible();
    await expect(diagramm.getByText("Saldo nach Tilgung", { exact: true })).toBeVisible();
    await expect(page.getByText("Saldo im Zeitraum:")).toContainText("526,55");
    await page.getByRole("button", { name: "Mieteinnahmen je Vertrag", exact: true }).click();
    await expect(diagramm).toHaveAttribute("data-je-vertrag", "ja");
    await expect(diagramm.getByText(new RegExp(`· ZF Haus ${thema} WE A$`))).toBeVisible();
    await page.getByRole("button", { name: "Tabelle anzeigen", exact: true }).click();
    const zeile = page.getByRole("row").filter({ hasText: "Jun 2019" });
    await expect(zeile).toContainText("650,00");
    await expect(zeile).toContainText("123,45");
    await expect(zeile).toContainText("526,55");
    await expect(page.getByRole("row").filter({ hasText: "Aug 2019" })).toContainText("1.000,00");
    await expect(page.getByText("Gebäude- und Haftpflichtversicherung", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Jahr", exact: true }).click();
    await expect(page.getByRole("row").filter({ hasText: "2019" }).filter({ hasText: "526,55" })).toBeVisible();
  });
}
