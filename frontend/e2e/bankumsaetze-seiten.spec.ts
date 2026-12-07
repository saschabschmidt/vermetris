// Bankumsaetze (Admin) umblaettern, suchen, Zeitraum (04.12.2026): 230 TEST-Umsaetze per API,
// Seite 1 zeigt 100, Weiter bis Seite 3 mit 30, Suche findet genau einen, "Bestätigen und weiter"
// im Dialog oeffnet den naechsten offenen Umsatz, Neuladen behaelt Seite und Filter.
import { expect, test } from "./fixtures";

function csvSeiten(anzahl: number) {
  const zeilen = ["Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID"];
  for (let i = 1; i <= anzahl - 1; i++) {
    zeilen.push(`15.01.2026;15.01.2026;${(i % 50) + 1},00;EUR;TEST-Seiten Gegenpartei ${i};;TEST-Seiten Umsatz ${i};E2E-SEITEN-${i}`);
  }
  zeilen.push("16.01.2026;16.01.2026;42,00;EUR;TEST-Eindeutig;;E2E-EINDEUTIG-SUCHE-XYZ;E2E-SEITEN-9999");
  return { name: "seiten.csv", mimeType: "text/csv", buffer: Buffer.from(zeilen.join("\n"), "utf-8") };
}

test("Bankumsaetze: Seiten, Suche, Zuordnen mit Weiter, Neuladen behaelt Stand", async ({ page, request }) => {
  const konto = await (await request.post("/api/bankkonten", { data: { name: "TEST-Seitenkonto" } })).json();
  const datei = csvSeiten(230);
  const vorschau = await (await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(konto.id), datei } })).json();
  const importiert = await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(konto.id), profil: JSON.stringify(vorschau.profil), datei } });
  expect(importiert.ok()).toBeTruthy();
  expect((await importiert.json()).importiert).toBe(230);

  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Seitenkonto/ }).click();
  const tabelle = page.getByRole("table");
  const nav = page.getByRole("navigation", { name: "Bankumsätze umblättern" });
  const filter = page.getByRole("group", { name: "Bankumsätze filtern" });
  await expect(page.getByRole("button", { name: "Vorschläge prüfen (230)" })).toBeVisible();
  await expect(page.getByText("230 Umsätze nicht oder teilweise zugeordnet")).toBeVisible();

  // Seite 1: 100 Umsaetze, Seite 3: 30
  await expect(tabelle.getByRole("row")).toHaveCount(101); // Kopfzeile + 100
  await expect(nav).toContainText("Umsätze 1–100");
  await nav.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(nav).toContainText("Umsätze 101–200");
  expect(page.url()).toContain("seite=2");
  await expect(tabelle.getByRole("row")).toHaveCount(101);
  await nav.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(nav).toContainText("Umsätze 201–230");
  await expect(tabelle.getByRole("row")).toHaveCount(31);
  await nav.getByRole("button", { name: "Zurück", exact: true }).click();
  await expect(nav).toContainText("Umsätze 101–200");

  // Suche nach eindeutigem Verwendungszweck: genau ein Treffer, Seite zurueckgesetzt
  await filter.getByLabel("Suche").fill("E2E-EINDEUTIG-SUCHE-XYZ");
  await expect(tabelle.getByRole("row")).toHaveCount(2);
  await expect(tabelle).toContainText("TEST-Eindeutig");
  await expect(nav).toBeHidden();
  await filter.getByLabel("Suche").fill("");
  await expect(tabelle.getByRole("row")).toHaveCount(101);

  // Seite 2: Zuordnen mit "Bestätigen und weiter" oeffnet den naechsten offenen Umsatz
  await nav.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(nav).toContainText("Umsätze 101–200");
  await tabelle.getByRole("row").nth(1).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await expect(dialog.getByRole("group", { name: "Umsatz" })).toContainText("TEST-Seiten Gegenpartei 130");
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("privat");
  await dialog.getByRole("button", { name: "Bestätigen und weiter" }).click();
  await expect(dialog.getByRole("group", { name: "Umsatz" })).toContainText("TEST-Seiten Gegenpartei 129");
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  // Neuladen behaelt Seite und Filter: Status "zugeordnet" zeigt genau den zugeordneten Umsatz
  await filter.getByLabel("Status").selectOption("zugeordnet");
  await expect(tabelle.getByRole("row")).toHaveCount(2);
  await expect(tabelle).toContainText("TEST-Seiten Gegenpartei 130");
  expect(page.url()).toContain("status=zugeordnet");
  expect(page.url()).toMatch(/konto=\d+/);
  await page.reload();
  // Das gewählte Konto steht in der URL und bleibt nach dem Neuladen gewählt
  await expect(page.getByRole("button", { name: /TEST-Seitenkonto/ })).toHaveAttribute("aria-pressed", "true");
  await expect(filter.getByLabel("Status")).toHaveValue("zugeordnet");
  await expect(tabelle.getByRole("row")).toHaveCount(2);
  // Zähler gilt fuer das ganze Konto (229 offen), nicht nur die gefilterte Seite (1 Zeile)
  await expect(page.getByRole("button", { name: "Vorschläge prüfen (229)" })).toBeEnabled();

  // Seite in der URL: "alle" waehlen, auf Seite 2 blättern, Neuladen behaelt Seite 2
  await filter.getByLabel("Status").selectOption("alle");
  await expect(tabelle.getByRole("row")).toHaveCount(101);
  await nav.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(nav).toContainText("Umsätze 101–200");
  await page.reload();
  // Erneuter Klick auf das gewählte Konto behält Seite und Filter
  await page.getByRole("button", { name: /TEST-Seitenkonto/ }).click();
  await expect(nav).toContainText("Umsätze 101–200");
  expect(page.url()).toContain("seite=2");
  await expect(tabelle.getByRole("row")).toHaveCount(101);
});
