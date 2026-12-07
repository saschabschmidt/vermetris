// Einheiten-Übersicht (23.11.2026): Einheiten mit Objekt, Mieter und Status, auch auf der Startseite.
import { expect, test } from "./fixtures";

test("Einheiten zeigen Mieter, Status und Kündigung", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Einheitenhaus", adresse: "Weg 2" } })).json();
  const frei = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Stellplatz", bezeichnung: "SP 9" } })).json();
  const we = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 9", flaeche: 55 } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Erna", nachname: "Einheit" } })).json();
  const v = await (await request.post("/api/miete/vertraege", { data: { einheit_id: we.id, mieter_id: m.id, startdatum: "2025-01-01", erste_kondition: { kaltmiete: 600 } } })).json();
  await request.patch(`/api/miete/vertraege/${v.id}`, { data: { kuendigung_zum: "2027-06-30" } });
  expect(frei.id).toBeTruthy();
  await request.post("/api/finanzierung/darlehen", { data: { immobilie_id: o.id, kreditgeber: "TEST-Bank", ursprungsbetrag: 300000, restschuld: 300000, einheit_ids: [we.id] } });

  await page.goto("/");
  await page.getByRole("link", { name: "Einheiten", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Einheiten", level: 1 })).toBeVisible();
  await page.getByLabel("Einheiten durchsuchen").fill("Einheitenhaus");
  await expect(page.getByRole("row").filter({ hasText: "WE 9" })).toContainText("Erna Einheit");
  await expect(page.getByRole("row").filter({ hasText: "WE 9" })).toContainText("gekündigt zum 30.06.2027");
  await expect(page.getByRole("row").filter({ hasText: "SP 9" })).toContainText("frei");
  // Restschuld je Einheit (23.11.2026): das Darlehen finanziert nur WE 9
  await expect(page.getByRole("row").filter({ hasText: "WE 9" })).toContainText("300.000,00");
  await expect(page.getByRole("row").filter({ hasText: "WE 9" })).not.toContainText("anteilig");
  await page.getByLabel("Einheiten durchsuchen").fill("Weg 2");
  await expect(page.getByRole("row").filter({ hasText: "WE 9" })).toContainText("Erna Einheit");
  await page.getByRole("row").filter({ hasText: "WE 9" }).getByRole("link", { name: "Erna Einheit" }).click();
  await page.getByRole("link", { name: "WE 9 (Wohnung)", exact: true }).click();
  await expect(page).toHaveURL(`/einheiten/${we.id}`);
  await expect(page.getByRole("link", { name: "Erna Einheit" })).toHaveAttribute("href", `/vertraege/${v.id}`);
});

test("Einheit direkt öffnen, bearbeiten und beim Vertrag vorauswählen", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Haus Direkt", adresse: "TEST-Weg 12" } });
  expect(objekt.ok()).toBeTruthy();
  const o = await objekt.json();
  const wohnung = await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE Direkt", flaeche: 61.5 } });
  expect(wohnung.ok()).toBeTruthy();
  const e = await wohnung.json();
  const stellplatz = await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Stellplatz", bezeichnung: "TEST-SP Direkt" } });
  expect(stellplatz.ok()).toBeTruthy();

  await page.goto("/");
  await page.getByRole("link", { name: "TEST-WE Direkt (Wohnung)", exact: true }).click();
  await expect(page).toHaveURL(`/einheiten/${e.id}`);
  await expect(page.getByRole("heading", { name: "TEST-WE Direkt (Wohnung)", level: 1 })).toBeVisible();
  await expect(page.getByText("61,5 m²", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "TEST-Haus Direkt" })).toHaveAttribute("href", `/objekte/${o.id}`);

  await page.getByRole("button", { name: "Einheit bearbeiten", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Einheit bearbeiten" });
  await dialog.getByLabel("Zimmer", { exact: true }).fill("3");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Zimmer", { exact: true }).locator("+ dd")).toHaveText("3");

  await page.getByRole("button", { name: "Befehlspalette öffnen" }).click();
  await page.getByRole("textbox", { name: "Suche", exact: true }).fill("TEST-WE Direkt");
  await page.getByRole("option", { name: /TEST-WE Direkt/ }).click();
  await expect(page).toHaveURL(`/einheiten/${e.id}`);

  await page.getByRole("link", { name: "Mietvertrag anlegen" }).click();
  await expect(page.getByLabel("Objekt", { exact: true })).toHaveValue(String(o.id));
  await expect(page.getByLabel("Einheit", { exact: true })).toHaveValue(String(e.id));
  await expect(page.getByRole("checkbox", { name: /TEST-SP Direkt/ })).toBeVisible();
});
