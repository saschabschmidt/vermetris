// Einheit bearbeiten: Speichern im Dialog, auch mit MEA wie 4,888/1000 und 4888/1000000.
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

test("Abweichende Adresse gilt für die Einheit und steht im selben Haus zur Auswahl", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG", adresse: "TEST-Weg 10–14, 12345 TEST-Ort" } })).json();
  const ids: number[] = [];
  for (const bezeichnung of ["TEST-A1", "TEST-A2"]) {
    ids.push((await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung } })).json()).id);
  }
  const adresse = "TEST-Weg 12, 12345 TEST-Ort";

  await page.goto(`/einheiten/${ids[0]}`);
  await expect(page.getByText("TEST-Weg 10–14, 12345 TEST-Ort")).toBeVisible();
  await page.getByRole("button", { name: "Einheit bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "Einheit bearbeiten" });
  const feld = dialog.getByLabel("Abweichende Adresse", { exact: true });
  await expect(feld).toHaveAttribute("placeholder", "wie Objekt: TEST-Weg 10–14, 12345 TEST-Ort");
  await feld.fill(adresse);
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(adresse)).toBeVisible();
  await expect(page.getByText("TEST-Weg 10–14, 12345 TEST-Ort")).toBeHidden();

  await page.goto(`/objekte/${o.id}`);
  await expect(page.getByRole("row").filter({ hasText: "TEST-A1" })).toContainText(adresse);
  await page.getByRole("button", { name: "TEST-A2 (Wohnung) bearbeiten" }).click();
  await expect(dialog.locator(`datalist option[value="${adresse}"]`)).toHaveCount(1);
});
