// angemietete Wohnung mit Garage zur Untervermietung erfassen.
// Nur synthetische TEST-Daten.
import { expect, test } from "./fixtures";

test("Anmietung: Wohnung und Garage mit einem Hauptmietvertrag, Kategorie erscheint", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name: "TEST-Mietshaus Anmietung", adresse: "Weg 11" });
  const whg = await posten("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Anmietung" });
  await posten("/api/einheiten/", { immobilie_id: o.id, typ: "Garage", bezeichnung: "Garage Anmietung" });

  await page.goto(`/einheiten/${whg.id}`);
  await page.getByRole("button", { name: "Angemietet erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Angemietet erfassen" });
  await dialog.getByLabel("Hauptvermieter", { exact: true }).fill("TEST-Hauptvermieter");
  await dialog.getByLabel("Beginn").fill("2025-01-01");
  await expect(dialog.getByRole("checkbox", { name: "WE Anmietung" })).toBeChecked();
  await dialog.getByRole("checkbox", { name: "Garage Anmietung" }).check();
  await dialog.getByLabel("Kaution an den Hauptvermieter (€)").fill("1500");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  const bereich = page.getByRole("region", { name: "Anmietung bei TEST-Hauptvermieter" });
  await expect(bereich).toContainText("TEST-Hauptvermieter");
  await expect(bereich.getByRole("list", { name: "Angemietete Einheiten" })).toContainText("Garage Anmietung");
  await expect(bereich).toContainText("1.500,00");
  await expect(page.getByRole("button", { name: "Angemietet erfassen" })).toHaveCount(0);

  const kategorien = await (await request.get("/api/ausgaben/kategorien")).json();
  expect(kategorien.grund.map((k: { schluessel: string }) => k.schluessel)).toContain("hauptmiete");
});
