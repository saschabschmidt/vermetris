// Digitaler Grundriss: KI-Antwort einfügen, prüfen, Wohnfläche je Raum sehen, Balkonfaktor wählen.
import { readFileSync } from "node:fs";
import { expect, test } from "./fixtures";

const beispiel = readFileSync(new URL("../../tests/fixtures/grundriss_test_wohnung.json", import.meta.url), "utf-8");

test("Grundriss importieren und Balkon zur Hälfte anrechnen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Grundrisshaus", adresse: "TEST-Weg 5" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE G", flaeche: 23.5, zimmeranzahl: 1.5 },
  })).json();

  await page.goto(`/einheiten/${e.id}`);
  const bereich = page.locator("section").filter({ has: page.getByRole("heading", { name: "Digitaler Grundriss" }) });
  await expect(bereich.getByText("Noch kein digitaler Grundriss")).toBeVisible();
  await bereich.getByRole("button", { name: "Grundriss importieren" }).click();

  const dialog = page.getByRole("dialog", { name: "Digitalen Grundriss importieren" });
  await dialog.getByLabel("Grundriss (JSON)").fill("Hier ist das Ergebnis:\n```json\n" + beispiel + "\n```");
  await dialog.getByRole("button", { name: "Prüfen" }).click();
  await expect(dialog.getByRole("row").filter({ hasText: "Schlafen" })).toContainText("8,34 m²");
  await expect(dialog.getByLabel("Flächen")).toContainText("23,47 m²");
  await expect(dialog.getByRole("listitem").filter({ hasText: "Wandstärke im Scan nicht bemaßt" })).toBeVisible();

  await dialog.getByLabel("Balkon, Loggia, Terrasse").selectOption("0.5");
  await expect(dialog.getByLabel("Flächen")).toContainText("24,59 m²");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  await expect(bereich.getByRole("row").filter({ hasText: "Balkon" })).toContainText("2,25 m²");
  await expect(bereich.getByLabel("Flächen")).toContainText("24,59 m²");
  await bereich.getByLabel("Balkon, Loggia, Terrasse").selectOption("0.25");
  await expect(bereich.getByLabel("Flächen")).toContainText("23,47 m²");
  await bereich.getByRole("button", { name: "Als geprüft markieren" }).click();
  await expect(bereich.getByText("Geprüft", { exact: true })).toBeVisible();
});
