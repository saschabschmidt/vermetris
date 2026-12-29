// Grundriss-Editor: Räume zusammenfassen, teilen und entfernen, Wand zeichnen, Tür setzen,
// Rückgängig, Live-Prüfung und Speichern.
import { readFileSync } from "node:fs";
import type { Locator } from "@playwright/test";
import { expect, test } from "./fixtures";

const beispiel = readFileSync(new URL("../../tests/fixtures/grundriss_test_wohnung.json", import.meta.url), "utf-8");

/** Bildschirmpunkt zu einem Punkt des Grundrisses in Metern (y nach oben). */
async function bildpunkt(flaeche: Locator, x: number, y: number): Promise<[number, number]> {
  const box = (await flaeche.boundingBox())!;
  const [vx, vy, vb, vh] = (await flaeche.getAttribute("data-ansicht"))!.split(" ").map(Number);
  const massstab = Math.min(box.width / vb, box.height / vh);
  const rx = (box.width - vb * massstab) / 2, ry = (box.height - vh * massstab) / 2;
  return [box.x + rx + (x - vx) * massstab, box.y + ry + (-y - vy) * massstab];
}

async function klickeAuf(flaeche: Locator, x: number, y: number) {
  await flaeche.page().mouse.click(...await bildpunkt(flaeche, x, y));
}

async function ziehe(flaeche: Locator, von: [number, number], bis: [number, number]) {
  const maus = flaeche.page().mouse;
  await maus.move(...await bildpunkt(flaeche, ...von));
  await maus.down();
  const ziel = await bildpunkt(flaeche, ...bis);
  await maus.move(ziel[0], ziel[1], { steps: 5 });
  await maus.up();
}

test("Grundriss im Editor korrigieren", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Editorhaus", adresse: "TEST-Weg 7" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE E", flaeche: 23.5, zimmeranzahl: 1.5 },
  })).json();
  const angelegt = await request.post(`/api/einheiten/${e.id}/grundrisse`, {
    data: { inhalt: beispiel, gueltig_ab: "2026-01-01", faktor_aussenflaechen: "0.25" },
  });
  expect(angelegt.ok()).toBe(true);

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
  const bereich = page.locator("section").filter({ has: page.getByRole("heading", { name: "Digitaler Grundriss" }) });
  await bereich.getByRole("button", { name: "Grundriss bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "Grundriss bearbeiten" });
  const flaeche = dialog.getByRole("application", { name: "Zeichenfläche des Grundrisses" });
  const pruefung = dialog.getByLabel("Wohnfläche im Editor");
  const status = dialog.getByRole("status");
  await expect(pruefung).toContainText("23,47 m²");
  await expect(dialog.getByRole("button", { name: "Speichern" })).toBeDisabled();

  // Wohnen und Schlafen zusammenfassen: die Trennwand mit ihrer Tür entfällt
  await klickeAuf(flaeche, 1.5, 2);
  await expect(dialog.getByRole("heading", { name: /^Raum wohnen/ })).toBeVisible();
  await dialog.getByRole("button", { name: "Mit Nachbarraum zusammenfassen" }).click();
  await klickeAuf(flaeche, 4.5, 2);
  await expect(status).toContainText("Räume zusammengefasst; die Wand dazwischen ist entfernt.");
  await dialog.getByText("Alle Elemente").click();
  await expect(dialog.getByRole("list", { name: "Wände" })).not.toContainText("i-1");
  await expect(dialog.getByRole("list", { name: "Räume" })).toContainText("Wohnen/Kochen · 24,00 m²");

  // Rückgängig und wiederholen
  await dialog.getByRole("button", { name: "Rückgängig" }).click();
  await expect(dialog.getByRole("list", { name: "Räume" })).toContainText("Schlafen");
  await dialog.getByRole("button", { name: "Wiederholen" }).click();
  await expect(dialog.getByRole("list", { name: "Räume" })).not.toContainText("Schlafen");

  // Wieder teilen, mit Trennwand von 10 cm
  await dialog.getByLabel("Wandstärke neuer Wände (m)").fill("0,1");
  await dialog.getByLabel("Wandstärke neuer Wände (m)").blur();
  await dialog.getByRole("list", { name: "Räume" }).getByRole("button", { name: /Wohnen\/Kochen/ }).click();
  await dialog.getByRole("button", { name: "Raum teilen" }).click();
  await klickeAuf(flaeche, 3, 4);
  await klickeAuf(flaeche, 3, 0);
  await expect(status).toContainText("Raum geteilt.");
  await dialog.getByLabel("Name").fill("Schlafen");
  await dialog.getByLabel("Nutzung").selectOption("schlafen");
  await dialog.getByLabel("Name").press("Enter");
  await expect(dialog.getByRole("list", { name: "Räume" })).toContainText("Schlafen · 11,80 m²");
  await expect(dialog.getByRole("list", { name: "Wände" })).toContainText("Wand w-1 · 4,00 m");

  // Tür in die neue Trennwand setzen
  await dialog.getByLabel("Öffnung setzen").selectOption("tuer");
  await klickeAuf(flaeche, 3, 2);
  await expect(dialog.getByRole("heading", { name: /^Öffnung t-1/ })).toBeVisible();
  await expect(dialog.getByRole("list", { name: "Öffnungen" })).toContainText("Tür t-1 · 0,885 m");

  // Balkon gehört in diesem Test nicht dazu: entfernen
  await dialog.getByRole("list", { name: "Räume" }).getByRole("button", { name: /Balkon/ }).click();
  await dialog.getByRole("button", { name: "Raum entfernen" }).click();
  await expect(dialog.getByRole("list", { name: "Räume" })).not.toContainText("Balkon");

  // Eine fehlende Wand zeichnen und wieder löschen
  await dialog.getByRole("button", { name: "Wand zeichnen" }).click();
  await klickeAuf(flaeche, 0, 3);
  await klickeAuf(flaeche, 1.5, 3);
  await page.keyboard.press("Escape");
  await expect(dialog.getByRole("list", { name: "Wände" })).toContainText("Wand w-2 · 1,50 m");
  await page.keyboard.press("Escape");
  await dialog.getByRole("list", { name: "Wände" }).getByRole("button", { name: /w-2/ }).click();
  await dialog.getByRole("button", { name: "Wand löschen" }).click();
  await expect(dialog.getByRole("list", { name: "Wände" })).not.toContainText("w-2");
  await expect(dialog).toBeVisible();

  // Balkon neu zeichnen und eine Ecke tiefer ziehen (Trapez: 3 × 1,75 m)
  await dialog.getByRole("button", { name: "Raum zeichnen" }).click();
  for (const [x, y] of [[1, -0.3], [4, -0.3], [4, -1.8], [1, -1.8], [1, -0.3]] as const) await klickeAuf(flaeche, x, y);
  await expect(status).toContainText("Raum angelegt.");
  await dialog.getByLabel("Name").fill("Balkon");
  await dialog.getByLabel("Name").press("Enter");
  await dialog.getByLabel("Nutzung").selectOption("balkon");
  await ziehe(flaeche, [4, -1.8], [4, -2.3]);
  await expect(dialog.getByRole("list", { name: "Räume" })).toContainText("Balkon · 5,25 m²");

  // Live-Prüfung: 11,80 + (11,80 − 2,40 / 2) + 5,25 / 4 = 23,71 m²
  await expect(pruefung).toContainText("23,71 m²");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(bereich.getByLabel("Flächen")).toContainText("23,71 m²");
  await expect(bereich.getByRole("row").filter({ hasText: "Schlafen" })).toContainText("11,80 m²");
  await expect(bereich.getByText("Entwurf", { exact: true })).toBeVisible();
});
