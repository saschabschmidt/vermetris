import { expect, sammelpruefungSchliessen, test } from "./fixtures";
import type { APIRequestContext, Locator } from "@playwright/test";

async function bestand(request: APIRequestContext, name: string) {
  for (const [objekt, bezeichnung, typ] of [["A", "W1", "Wohnung"], ["S", "P1", "Stellplatz"]]) {
    const antwort = await request.post("/api/immobilien/", { data: { name: `${name} Objekt ${objekt}`, adresse: `${name} Adresse ${objekt}` } });
    expect(antwort.ok()).toBe(true);
    const einheit = await request.post("/api/einheiten/", { data: {
      immobilie_id: (await antwort.json()).id, typ, bezeichnung: `${name}-${bezeichnung}`,
    } });
    expect(einheit.ok()).toBe(true);
  }
}

async function aufteilung(dialog: Locator, name: string, betrag: string, titel: string) {
  await dialog.getByLabel("Bezeichnung", { exact: true }).fill(titel);
  await dialog.getByLabel("Gesamtbetrag (€)", { exact: true }).fill(betrag);
  for (const [objekt, kuerzel, typ, quote] of [["A", "W1", "Wohnung", "85"], ["S", "P1", "Stellplatz", "15"]]) {
    const einheit = `${name}-${kuerzel} (${typ})`;
    const objektname = `${name} Objekt ${objekt}`;
    const checkbox = dialog.getByRole("group", { name: objektname, exact: true }).getByLabel(einheit, { exact: true });
    await checkbox.press("Space");
    await expect(checkbox).toBeChecked();
    const teil = dialog.getByRole("group", { name: `${einheit} · ${objektname}`, exact: true });
    await teil.getByLabel("Aufteilen nach", { exact: true }).selectOption("quote");
    await teil.getByLabel("Quote (%)", { exact: true }).fill(quote);
  }
}

for (const thema of ["hell", "dunkel"] as const) {
  test(`E2 · Gemeinsamer Beleg und Gruppenbearbeitung (${thema})`, async ({ page, request }) => {
    const name = `TEST-E2-Beleg-${thema}`;
    const titel = `${name} Grundsteuer`;
    await bestand(request, name);
    await page.addInitScript((t) => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/ausgaben");
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    await page.getByRole("button", { name: "Beleg auf Einheiten aufteilen", exact: true }).press("Enter");
    const dialog = page.getByRole("dialog", { name: "Beleg auf Einheiten aufteilen", exact: true });
    await aufteilung(dialog, name, "100,01", titel);
    // Gesperrt, bis die Kategorien geladen sind; anders als click() wartet press() darauf nicht.
    const speichern = dialog.getByRole("button", { name: "Speichern", exact: true });
    await expect(speichern).toBeEnabled();
    await speichern.press("Enter");
    await expect(dialog).toBeHidden();

    const wohnung = page.getByRole("row").filter({ hasText: `${name}-W1` });
    const parkplatz = page.getByRole("row").filter({ hasText: `${name}-P1` });
    await expect(wohnung).toContainText("85,01");
    await expect(parkplatz).toContainText("15,00");
    await wohnung.getByRole("button", { name: new RegExp(titel) }).click();
    const bearbeiten = page.getByRole("dialog", { name: "Ausgabengruppe bearbeiten", exact: true });
    await expect(bearbeiten.getByLabel("Gesamtbetrag (€)", { exact: true })).toHaveValue("100,01");
    await bearbeiten.getByLabel("Gesamtbetrag (€)", { exact: true }).fill("400");
    await bearbeiten.getByRole("button", { name: "Speichern", exact: true }).click();
    await expect(wohnung).toContainText("340,00");
    await expect(parkplatz).toContainText("60,00");
  });
}

test("E2 · Vorlagengruppe einmal erfassen und Abbuchung gemeinsam stornieren", async ({ page, request }) => {
  const name = "TEST-E2-Rate";
  const titel = `${name} Grundsteuer`;
  await bestand(request, name);
  await page.goto("/ausgaben/wiederkehrend");
  await page.getByRole("button", { name: "Vorlagengruppe anlegen", exact: true }).click();
  const vorlage = page.getByRole("dialog", { name: "Vorlagengruppe anlegen", exact: true });
  await aufteilung(vorlage, name, "100", titel);
  await vorlage.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(vorlage).toBeHidden();
  const termine = page.getByRole("dialog", { name: `Termine · ${titel}`, exact: true });
  await expect(termine.getByText("Fällig · noch nicht erfasst")).toHaveCount(1);
  await termine.getByRole("button", { name: "Ausgewählte Termine erfassen (1)", exact: true }).click();
  await expect(termine.getByText("Offen", { exact: true })).toHaveCount(1);
  await termine.getByRole("button", { name: "Schließen", exact: true }).last().click();
  await page.getByRole("navigation", { name: "Kosten" }).getByRole("link", { name: "Ausgaben", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: `${name}-W1` })).toContainText("85,00");
  await expect(page.getByRole("row").filter({ hasText: `${name}-P1` })).toContainText("15,00");

  const konto = await request.post("/api/bankkonten", { data: { name: `${name} Bankkonto` } });
  expect(konto.ok()).toBe(true);
  await page.goto("/bank");
  await page.getByRole("button", { name: new RegExp(`${name} Bankkonto`) }).click();
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({
    name: `${name}.csv`, mimeType: "text/csv", buffer: Buffer.from([
      "Buchungstag;Betrag;Name;Transaktions-ID",
      `01.03.2025;-100,00;${name} Gemeinde;${name}-1`,
    ].join("\n")),
  });
  await page.getByRole("button", { name: "1 Umsatz importieren", exact: true }).click();
  await sammelpruefungSchliessen(page);
  await page.getByRole("row").filter({ hasText: `${name} Gemeinde` }).getByRole("button", { name: /zuordnen/ }).click();
  const bank = page.getByRole("dialog", { name: "Bankumsatz zuordnen", exact: true });
  await bank.getByLabel("Ziel", { exact: true }).selectOption("ausgabe");
  const auswahl = bank.getByLabel("Ausgabe", { exact: true });
  const option = auswahl.locator("option").filter({ hasText: `Gruppe: ${titel} (2 Einheiten)` });
  await expect(option).toHaveCount(1);
  await expect(option).toContainText("Betrag passt");
  await auswahl.selectOption(await option.getAttribute("value") ?? "");
  await bank.getByRole("button", { name: "Zuordnung bestätigen", exact: true }).click();
  const buchungen = bank.getByRole("list", { name: "Zuordnungen", exact: true });
  await expect(buchungen.getByRole("listitem")).toHaveCount(2);
  await expect(buchungen).toContainText("85,00");
  await expect(buchungen).toContainText("15,00");
  // Je Anteil ist das tatsächlich gebuchte Ziel sichtbar (Kategorie, Objekt, Einheit).
  const ziele = buchungen.getByRole("group", { name: "Gebuchtes Ziel", exact: true });
  await expect(ziele).toHaveCount(2);
  await expect(ziele.filter({ hasText: `${name}-W1` })).toHaveCount(1);
  await expect(ziele.filter({ hasText: `${name}-P1` })).toHaveCount(1);
  await bank.getByLabel("Grund für Storno der Gruppenzuordnung", { exact: true }).fill("TEST-Korrektur");
  await bank.getByRole("button", { name: "Gruppenzuordnung stornieren", exact: true }).click();
  await expect(buchungen.getByText("storniert: TEST-Korrektur", { exact: false })).toHaveCount(2);
});
