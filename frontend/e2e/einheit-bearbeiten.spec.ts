// Einheit bearbeiten (24.11.2026): Speichern im Dialog, auch mit MEA wie 4,888/1000 und 4888/1000000.
import { expect, test } from "./fixtures";

test("Einheit bearbeiten speichert MEA mit und ohne Nachkommastellen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "MEA-Haus", adresse: "Weg 1" } })).json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE M", flaeche: 62.5 } });

  await page.goto(`/objekte/${o.id}`);
  for (const [eingabe, anzeige] of [["4888/1000000", "4888/1000000"], ["4,888/1000", "4,888/1000"]]) {
    await page.getByRole("button", { name: "WE M (Wohnung) bearbeiten" }).click();
    const dialog = page.getByRole("dialog", { name: "Einheit bearbeiten" });
    await dialog.getByLabel("Anteil am Objekt (MEA bzw. Miteigentumsanteil)", { exact: true }).fill(eingabe);
    await dialog.getByRole("button", { name: "Speichern" }).click();
    await expect(dialog).toBeHidden({ timeout: 10_000 });
    await expect(page.getByRole("row").filter({ hasText: "WE M" })).toContainText(anzeige);
  }
});
