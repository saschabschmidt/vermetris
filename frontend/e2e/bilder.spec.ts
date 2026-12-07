// Bilder und Grundrisse (23.11.2026): Foto zur Einheit hochladen, als Titelbild wählen, Bankbericht bleibt erreichbar.
import { expect, test } from "./fixtures";

const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");

test("Foto zur Einheit hochladen und als Titelbild wählen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Fotohaus", adresse: "Weg 4" } })).json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE F" } });

  await page.goto(`/objekte/${o.id}`);
  await page.getByRole("button", { name: "Bilder und Grundrisse von WE F" }).click();
  const dialog = page.getByRole("dialog", { name: /Bilder und Grundrisse – WE F/ });
  await dialog.getByLabel("Dateien auswählen").setInputFiles({ name: "wohnzimmer.png", mimeType: "image/png", buffer: PNG });
  await expect(dialog.getByRole("img", { name: /Foto wohnzimmer/ })).toBeVisible();
  await dialog.getByRole("button", { name: "Als Titelbild" }).click();
  await expect(dialog.getByRole("button", { name: "Titelbild ✓" })).toBeVisible();
  const bericht = await request.get(`/api/reports/immobilien/${o.id}/bank`);
  expect(bericht.ok()).toBeTruthy();
});
