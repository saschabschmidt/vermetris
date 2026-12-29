// Digitaler Grundriss: KI-Antwort einfügen, prüfen, Wohnfläche je Raum sehen, Balkonfaktor wählen.
import { readFileSync } from "node:fs";
import { expect, reiterOeffnen, test } from "./fixtures";

const beispiel = readFileSync(new URL("../../tests/fixtures/grundriss_test_wohnung.json", import.meta.url), "utf-8");

test("Grundriss importieren und Balkon zur Hälfte anrechnen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Grundrisshaus", adresse: "TEST-Weg 5" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE G", flaeche: 23.5, zimmeranzahl: 1.5 },
  })).json();

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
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

test("Räume von Hand erfassen und bearbeiten", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Handhaus", adresse: "TEST-Weg 6" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE H", flaeche: 20.5, zimmeranzahl: 1 },
  })).json();

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
  const bereich = page.locator("section").filter({ has: page.getByRole("heading", { name: "Digitaler Grundriss" }) });
  await bereich.getByRole("button", { name: "Von Hand erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Räume von Hand erfassen" });

  const wohnen = dialog.getByRole("group", { name: "Raum 1", exact: true });
  await wohnen.getByLabel("Raum", { exact: true }).fill("Wohnen");
  await wohnen.getByRole("group", { name: "Raum 1, Zeile 1" }).getByLabel("Länge (m)").fill("4,20");
  await wohnen.getByRole("group", { name: "Raum 1, Zeile 1" }).getByLabel("Breite (m)").fill("3,90");
  await wohnen.getByRole("button", { name: "Zeile hinzufügen" }).click();
  const abzug = wohnen.getByRole("group", { name: "Raum 1, Zeile 2" });
  await abzug.getByLabel("Länge (m)").fill("0,4");
  await abzug.getByLabel("Breite (m)").fill("0,3");
  await abzug.getByLabel("Abzug").check();
  await expect(wohnen.getByLabel("Summe Raum 1")).toHaveText("= 16,26 m²");

  await dialog.getByRole("button", { name: "Raum hinzufügen" }).click();
  const balkon = dialog.getByRole("group", { name: "Raum 2", exact: true });
  await balkon.getByLabel("Raum", { exact: true }).fill("Balkon");
  await balkon.getByLabel("Nutzung").selectOption("balkon");
  await balkon.getByRole("group", { name: "Raum 2, Zeile 1" }).getByLabel("Fläche (m²)").fill("4,5");

  await dialog.getByRole("button", { name: "Prüfen" }).click();
  await expect(dialog.getByLabel("Flächen")).toContainText("17,39 m²");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(bereich.getByRole("row").filter({ hasText: "Wohnen" })).toContainText("16,26 m²");

  await bereich.getByRole("button", { name: "Räume bearbeiten" }).click();
  const bearbeiten = page.getByRole("dialog", { name: "Räume bearbeiten" });
  await bearbeiten.getByRole("group", { name: "Raum 2, Zeile 1" }).getByLabel("Fläche (m²)").fill("6");
  await bearbeiten.getByRole("button", { name: "Prüfen" }).click();
  await expect(bearbeiten.getByLabel("Flächen")).toContainText("17,76 m²");
  await bearbeiten.getByRole("button", { name: "Speichern" }).click();
  await expect(bearbeiten).toBeHidden();
  await expect(bereich.getByLabel("Flächen")).toContainText("17,76 m²");
});

test("Zeichnung und Fläche übernehmen oder behalten", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Abgleichhaus", adresse: "TEST-Weg 7" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE A", flaeche: 30, zimmeranzahl: 1.5 },
  })).json();
  const fassung = await (await request.post(`/api/einheiten/${e.id}/grundrisse`, {
    data: { inhalt: beispiel, gueltig_ab: "2020-01-01" },
  })).json();

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
  const bereich = page.locator("section").filter({ has: page.getByRole("heading", { name: "Digitaler Grundriss" }) });
  const bild = bereich.getByRole("img", { name: /Grundriss TEST WE A/ });
  await expect(bild).toBeVisible();
  await expect.poll(() => bild.evaluate((b: HTMLImageElement) => b.naturalWidth)).toBeGreaterThan(0);
  await expect(bereich.getByText("Fläche der Einheit abgleichen?")).toBeHidden();

  await bereich.getByRole("button", { name: "Als geprüft markieren" }).click();
  await expect(bereich.getByText("Fläche der Einheit abgleichen?")).toBeVisible();
  await bereich.getByRole("button", { name: "Bisherige Fläche behalten" }).click();
  await expect(bereich.getByText("Bisherige Fläche der Einheit behalten")).toBeVisible();
  await bereich.getByRole("button", { name: "Entscheidung zurücknehmen" }).click();

  await bereich.getByRole("button", { name: "Fläche übernehmen …" }).click();
  const dialog = page.getByRole("dialog", { name: "Fläche übernehmen?" });
  await expect(dialog).toContainText("von 30,00 m² auf 23,47 m²");
  await dialog.getByRole("button", { name: "Fläche übernehmen" }).click();
  await expect(dialog).toBeHidden();
  await expect(bereich.getByText("Fläche aus diesem Grundriss in die Einheit übernommen")).toBeVisible();
  await reiterOeffnen(page, "Überblick");
  await expect(page.locator("section").filter({ has: page.getByRole("heading", { name: "Stammdaten" }) })).toContainText("23,47 m²");
  expect(fassung.id).toBeGreaterThan(0);
});

test("Maßnahme einzelnen Räumen zuordnen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Raumhaus", adresse: "TEST-Weg 8" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE R" } })).json();
  await request.post(`/api/einheiten/${e.id}/grundrisse`, { data: { inhalt: beispiel, gueltig_ab: "2026-01-01" } });
  const m = await (await request.post("/api/massnahmen", {
    data: { titel: "TEST Boden erneuern", immobilie_id: o.id, einheit_id: e.id, gemeldet_am: "2026-03-01" },
  })).json();

  await page.goto(`/instandhaltung?massnahme=${m.id}`);
  const raeume = page.getByRole("group", { name: "Räume der Maßnahme" });
  await raeume.getByLabel("Schlafen").click();
  await expect(raeume.getByLabel("Schlafen")).toBeChecked();
  await raeume.getByLabel("Wohnen/Kochen").click();
  await expect(raeume.getByLabel("Wohnen/Kochen")).toBeChecked();
  // 14,00 + 9,54 m² Boden, 31,84 + 28,53 m² Wände
  await expect(page.getByLabel("Mengen der Räume")).toContainText("23,54 m²");
  await expect(page.getByLabel("Mengen der Räume")).toContainText("60,37 m²");

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
  const liste = page.getByRole("region", { name: "Maßnahmen je Raum" });
  await expect(liste).toContainText("TEST Boden erneuern");
  await expect(liste).toContainText("Wohnen/Kochen, Schlafen");
  await page.getByText("Mengen für Renovierungen").click();
  await expect(page.getByRole("row").filter({ hasText: "28,53 m²" })).toContainText("Schlafen");
  const csv = page.waitForEvent("download");
  await page.getByRole("link", { name: "Als CSV herunterladen" }).click();
  expect((await csv).suggestedFilename()).toMatch(/^mengen-grundriss-\d+-2026-01-01\.csv$/);
  await liste.getByRole("link", { name: "TEST Boden erneuern" }).click();
  await expect(page.getByRole("group", { name: "Räume der Maßnahme" }).getByLabel("Schlafen")).toBeChecked();
});

test("Zwei Fassungen vergleichen", async ({ page, request }) => {
  const umbau = readFileSync(new URL("../../tests/fixtures/grundriss_test_wohnung_umbau.json", import.meta.url), "utf-8");
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Umbauhaus", adresse: "TEST-Weg 7" } })).json();
  const e = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST WE U", flaeche: 23.5, zimmeranzahl: 1.5 },
  })).json();
  for (const [inhalt, gueltig_ab, bezeichnung] of [[beispiel, "2024-01-01", "TEST Bestand"], [umbau, "2025-01-01", "TEST nach Umbau"]]) {
    const r = await request.post(`/api/einheiten/${e.id}/grundrisse`, { data: { inhalt, gueltig_ab, bezeichnung } });
    expect(r.status()).toBe(201);
  }

  await page.goto(`/einheiten/${e.id}?reiter=unterlagen`);
  const bereich = page.locator("section").filter({ has: page.getByRole("heading", { name: "Digitaler Grundriss" }) });
  await bereich.getByText("Mit anderer Fassung vergleichen").click();
  await expect(bereich.getByLabel("Vergleichen mit")).toHaveValue(/\d+/);
  await expect(bereich.getByLabel("Flächen im Vergleich")).toContainText("23,47 m² → 22,67 m² (− 0,80 m²)");
  const raeume = bereich.getByRole("region", { name: "Räume im Vergleich" });
  await expect(raeume.getByRole("row").filter({ hasText: "TEST Bad" })).toContainText("Neu");
  await expect(raeume.getByRole("row").filter({ hasText: "Balkon" })).toContainText("Entfallen");
  await expect(raeume.getByRole("row").filter({ hasText: "Schlafen" })).toContainText("Grundfläche 9,54 m² → 4,63 m²");
  await expect(bereich.getByText("Ein weiterer Raum ist unverändert.")).toBeVisible();
  await expect(bereich.getByRole("listitem").filter({ hasText: "Innenwand i-2" })).toContainText("Neu");
  await expect(bereich.getByRole("listitem").filter({ hasText: "Fenster f-1" })).toContainText("Breite 1,20 m → 1,50 m");
  const bild = bereich.getByRole("img", { name: /mit Änderungen gegenüber/ });
  await expect(bild).toBeVisible();
  await expect.poll(() => bild.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
});
