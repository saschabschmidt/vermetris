// Kündigung erfassen, Erinnerung in Vertrag, Vertragsliste und Mietübersicht, Vertragsende übernehmen.
import { expect, test } from "./fixtures";

test("Kündigung erfassen und Vertragsende übernehmen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Kündigungshaus", adresse: "Weg 1" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE K" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Karl", nachname: "Kündiger" } })).json();
  const v = await (await request.post("/api/miete/vertraege", { data: { einheit_id: e.id, mieter_id: m.id, startdatum: "2025-01-01", erste_kondition: { kaltmiete: 500 } } })).json();

  await page.goto(`/vertraege/${v.id}`);
  const k = page.getByRole("group", { name: "Kündigung" });
  await expect(k).toContainText("nicht gekündigt");
  await k.getByRole("button", { name: "Kündigung erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Kündigung erfassen" });
  await dialog.getByLabel("Gekündigt zum").fill("2026-03-31");
  await dialog.getByLabel("Eingegangen am").fill("2025-12-20");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(k).toContainText("gekündigt zum 31.03.2026");
  await expect(k).toContainText("Vertragsende ist nicht gesetzt");

  await page.goto("/mieten?jahr=2026&monat=2");
  await expect(page.getByRole("row").filter({ hasText: "Karl Kündiger" })).toContainText("gekündigt zum 31.03.2026");

  await page.goto(`/vertraege/${v.id}`);
  await page.getByRole("group", { name: "Kündigung" }).getByRole("button", { name: "Vertragsende übernehmen" }).click();
  await expect(page.getByRole("group", { name: "Kündigung" })).not.toContainText("Vertragsende ist");
});
