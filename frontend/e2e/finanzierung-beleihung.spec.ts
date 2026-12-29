// Beleihung je Einheit auf der Finanzierungsseite: Umschalter Objekt/Einheit im Panel „Beleihung“.
import { expect, reiterOeffnen, test } from "./fixtures";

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

  await page.goto("/finanzierung?reiter=beleihung");
  const einheitPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Einheit", exact: true }) });
  const zeile1 = einheitPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" }).filter({ hasText: "TEST-WE 1" });
  await expect(zeile1.getByRole("cell").nth(2)).toHaveText("150.000,00");
  await expect(zeile1.getByRole("cell").nth(3)).toHaveText("200.000,00");
  await expect(zeile1.getByRole("cell").nth(4)).toHaveText("75,0 % (G)");  // LTV mit Kürzel der Grundlage (Gutachten)
  await expect(zeile1).not.toContainText("anteilig");
  const zeile2 = einheitPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" }).filter({ hasText: "TEST-WE 2" });
  await expect(zeile2.getByRole("cell").nth(2)).toHaveText("0,00");

  await page.getByRole("group", { name: "Beleihungssicht" }).getByRole("button", { name: "Objekt", exact: true }).click();
  const objektPanel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Objekt", exact: true }) });
  await expect(objektPanel.getByRole("row").filter({ hasText: "TEST-LTV-Haus" })).toContainText("150.000,00");
});

test("Finanzierung: Beleihung sortieren, Darlehen nennen Einheit oder Erwerb", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name: "TEST-Sortierhaus", adresse: "TEST-Weg 4" });
  const einheit = (bezeichnung: string) => posten("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung, flaeche: 50 });
  const we10 = await einheit("TEST-Sort 10");
  const we2 = await einheit("TEST-Sort 2");
  await posten("/api/erwerbe", { datum: "2021-05-01", bezeichnung: "TEST-Sortierkauf", kaufpreis: 100000, einheit_ids: [we10.id] })
    .then((erwerb) => posten("/api/finanzierung/darlehen", { immobilie_id: o.id, erwerb_id: erwerb.id, kreditgeber: "TEST-Sortbank A", ursprungsbetrag: 90000, restschuld: 90000 }));
  await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber: "TEST-Sortbank B", ursprungsbetrag: 50000, restschuld: 50000, einheit_ids: [we2.id] });

  await page.goto("/finanzierung?reiter=beleihung");
  const beleihung = page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Einheit", exact: true }) });
  const zeilen = beleihung.getByRole("row").filter({ hasText: "TEST-Sort " });
  await expect(zeilen).toHaveText([/TEST-Sort 2/, /TEST-Sort 10/]);
  const kopf = beleihung.getByRole("columnheader", { name: /Einheit/ });
  await expect(kopf).toHaveAttribute("aria-sort", "ascending");
  await kopf.getByRole("button").click();
  await expect(kopf).toHaveAttribute("aria-sort", "descending");
  await expect(zeilen).toHaveText([/TEST-Sort 10/, /TEST-Sort 2/]);
  await beleihung.getByRole("columnheader", { name: /Restschuld/ }).getByRole("button").click();
  await expect(zeilen).toHaveText([/TEST-Sort 2/, /TEST-Sort 10/]);

  await reiterOeffnen(page, "Darlehen");
  const darlehen = page.locator("section").filter({ has: page.getByRole("heading", { name: "Darlehen", exact: true }) });
  await expect(darlehen.getByRole("row").filter({ hasText: "TEST-Sortbank A" })).toContainText("Erwerb TEST-Sortierkauf · 01.05.2021");
  await expect(darlehen.getByRole("row").filter({ hasText: "TEST-Sortbank B" })).toContainText("TEST-Sort 2");
  await expect(darlehen.getByRole("row").filter({ hasText: "TEST-Sortbank" }).filter({ hasText: "TEST-Sortierhaus" })).toHaveCount(0);
});
