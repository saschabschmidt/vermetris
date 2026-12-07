// E4b: Weitere Einheiten objektübergreifend – beim Anlegen (VertragNeu) und in der
// Vertragsansicht (VertragDetail) wählbar, z. B. ein Stellplatz aus einem anderen Objekt.
// Namen je Test eindeutig (Suffix), da beide Tests dieselbe E2E-Datenbank nutzen.
import { expect, test } from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function testDatenAnlegen(request: APIRequestContext, suffix: string) {
  const haus = await (await request.post("/api/immobilien/", { data: { name: `TEST-Haus E4b ${suffix}`, adresse: "TEST-Straße 1" } })).json();
  const wohnung = await (await request.post("/api/einheiten/", { data: { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `TEST-WE E4b ${suffix}` } })).json();
  // Zweite Einheit im Objekt der Haupteinheit, damit dessen Gruppe in der Auswahl erscheint
  await request.post("/api/einheiten/", { data: { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `TEST-WE 2 ${suffix}` } });
  const hof = await (await request.post("/api/immobilien/", { data: { name: `TEST-Garagenhof E4b ${suffix}`, adresse: "TEST-Weg 2" } })).json();
  const stellplatz = await (await request.post("/api/einheiten/", { data: { immobilie_id: hof.id, typ: "Stellplatz", bezeichnung: `TEST-TG 9 ${suffix}` } })).json();
  return { haus, wohnung, hof, stellplatz };
}

test("Vertrag anlegen mit Stellplatz aus einem anderen Objekt", async ({ page, request }) => {
  const s = "A";
  const { wohnung, stellplatz } = await testDatenAnlegen(request, s);

  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt").selectOption({ label: `TEST-Haus E4b ${s}` });
  await page.getByLabel("Einheit").selectOption({ label: `TEST-WE E4b ${s} (Wohnung)` });

  const weitere = page.getByRole("group", { name: /Weitere Einheiten/ });
  await expect(weitere).toContainText(`TEST-Haus E4b ${s} (Objekt der Haupteinheit)`);
  await expect(weitere).toContainText(`TEST-Garagenhof E4b ${s}`);
  // Stellplatz über das Suchfeld finden und anhaken
  await page.getByLabel("Weitere Einheiten durchsuchen").fill(`TEST-TG 9 ${s}`);
  await weitere.getByRole("checkbox", { name: `TEST-TG 9 ${s} (Stellplatz)`, exact: true }).check();
  // Ausgewählt bleibt sichtbar, auch wenn die Suche die Einheit ausblendet
  await page.getByLabel("Weitere Einheiten durchsuchen").fill(`TEST-WE 2 ${s}`);
  await expect(page.getByRole("group", { name: "Ausgewählt" }).getByRole("checkbox", { name: new RegExp(`TEST-TG 9 ${s}`) })).toBeChecked();
  await page.getByLabel("Weitere Einheiten durchsuchen").fill("");

  await page.getByLabel("Vorname").fill("TEST-E4b");
  await page.getByLabel("Nachname").fill("Mieterin");
  await page.getByLabel("Beginn", { exact: true }).fill("2026-01-01");
  await page.getByLabel("Kaltmiete (€)").fill("500");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();

  await expect(page).toHaveURL(/\/vertraege\/\d+/);
  await expect(page.getByRole("link", { name: `TEST-WE E4b ${s} (Wohnung)` })).toBeVisible();
  await expect(page.getByRole("link", { name: `TEST-TG 9 ${s} (Stellplatz)` })).toBeVisible();
  const vid = Number(page.url().split("/").pop());
  const vertrag = await (await request.get(`/api/miete/vertraege/${vid}`)).json();
  expect(vertrag.einheit_id).toBe(wohnung.id);
  expect(vertrag.weitere_einheit_ids).toEqual([stellplatz.id]);
  expect(vertrag.einheit_ids).toEqual([wohnung.id, stellplatz.id]);
});

test("Weitere Einheit in der Vertragsansicht ändern", async ({ page, request }) => {
  const s = "B";
  const { wohnung, stellplatz } = await testDatenAnlegen(request, s);
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST-E4b", nachname: "Mieterin" } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: { einheit_id: wohnung.id, mieter_id: mieter.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 500 } },
  })).json();

  await page.goto(`/vertraege/${v.id}`);
  await expect(page.getByRole("link", { name: `TEST-TG 9 ${s} (Stellplatz)` })).toHaveCount(0);

  await page.getByRole("button", { name: "Vertrag bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "Vertrag bearbeiten" });
  // Stellplatz über den Typfilter finden und anhaken
  await dialog.getByLabel("Typ der weiteren Einheit").selectOption({ label: "Stellplatz, Garage, Tiefgarage, Carport" });
  await dialog.getByRole("group", { name: /Weitere Einheiten/ }).getByRole("checkbox", { name: `TEST-TG 9 ${s} (Stellplatz)`, exact: true }).check();
  // Ausgewählt bleibt sichtbar, auch wenn der Typfilter die Einheit ausblendet
  await dialog.getByLabel("Typ der weiteren Einheit").selectOption({ label: "Wohnung" });
  await expect(dialog.getByRole("group", { name: "Ausgewählt" }).getByRole("checkbox", { name: new RegExp(`TEST-TG 9 ${s}`) })).toBeChecked();
  await dialog.getByLabel("Typ der weiteren Einheit").selectOption({ label: "Alle Typen" });
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden({ timeout: 10_000 });

  await expect(page.getByRole("link", { name: `TEST-TG 9 ${s} (Stellplatz)` })).toBeVisible();
  const neu = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  expect(neu.weitere_einheit_ids).toEqual([stellplatz.id]);
  expect(neu.einheit_ids).toEqual([wohnung.id, stellplatz.id]);
});
