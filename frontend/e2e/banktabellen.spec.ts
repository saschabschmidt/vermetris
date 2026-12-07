import { expect, test } from "./fixtures";

test("Banktabellen zeigen die Einheit und sperren bei doppeltem Kürzel", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Bankhaus", adresse: "TEST-Bankweg 1" } });
  expect(objekt.ok()).toBeTruthy();
  const o = await objekt.json();
  const wohnung = await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-BANK-1", flaeche: 50 } });
  const mieter = await request.post("/api/miete/mieter", { data: { vorname: "TEST-Bank", nachname: "Mieter" } });
  expect(wohnung.ok() && mieter.ok()).toBeTruthy();
  const vertrag = await request.post("/api/miete/vertraege", { data: {
    einheit_id: (await wohnung.json()).id, mieter_id: (await mieter.json()).id, startdatum: "2024-01-01",
    erste_kondition: { kaltmiete: 500, nk_vorauszahlung: 100 },
  } });
  expect(vertrag.ok()).toBeTruthy();

  await page.goto("/finanzierung");
  await page.getByRole("link", { name: "Banktabellen" }).click();
  await expect(page.getByRole("heading", { name: "Banktabellen", level: 1 })).toBeVisible();
  const zeile = page.getByRole("row").filter({ hasText: "TEST-Bankweg 1" });
  await expect(zeile).toContainText("TEST-BANK-1");
  await expect(zeile).toContainText("TEST-Bank Mieter");

  const doppelt = await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "test-bank-1" } });
  expect(doppelt.ok()).toBeTruthy();
  await page.reload();
  await expect(page.getByText("Download gesperrt: Kürzel prüfen")).toBeVisible();
  await expect(page.getByRole("button", { name: "Excel (alle drei Tabellen)" })).toBeDisabled();
});
