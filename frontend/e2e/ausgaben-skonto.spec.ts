// E2 · Skonto bei einer Ausgabe: Einheit % | € als Segmentschalter am Feld (Standard Prozent),
// Liste zeigt den Zahlbetrag mit Skonto-Hinweis; Umrechnung beim Umschalten; Bearbeiten zeigt Euro.
import { expect, test } from "./fixtures";

test("E2 · Ausgabe mit 3 % Skonto erfassen, Liste zeigt Zahlbetrag", async ({ page, request }) => {
  const name = "TEST-E2-Skonto";
  const objekt = await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: `${name} Adresse` } });
  expect(objekt.ok()).toBe(true);

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  await dialog.getByLabel("Objekt", { exact: true }).selectOption({ label: `${name} Objekt` });
  await dialog.getByLabel("Lieferant", { exact: true }).fill("Reparatur GmbH");
  await dialog.getByLabel("Betrag (€)").first().fill("100");
  // Standard bei neuer Ausgabe ist Prozent; der Schalter steht bereits auf "%".
  await expect(dialog.getByRole("group", { name: "Skonto-Einheit" }).getByRole("button", { name: "%", exact: true })).toHaveAttribute("aria-pressed", "true");
  await dialog.getByLabel("Skonto (%)").fill("3");
  await expect(dialog.getByText(/Zahlbetrag/)).toBeVisible();
  await expect(dialog.getByText(/97,00\s*€/)).toBeVisible();
  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();

  const zeile = page.getByRole("row").filter({ hasText: "Reparatur GmbH" });
  await expect(zeile).toContainText("97,00");
  await expect(zeile).toContainText("inkl. Skonto 3,00");
});

test("E2 · Skonto 2 % auf 1.000,00 €: 20,00 € Skonto, Zahlbetrag 980,00 €, gespeichert wird skonto = 20", async ({ page, request }) => {
  const name = "TEST-E2-Skonto-Prozent";
  const objekt = await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: `${name} Adresse` } });
  expect(objekt.ok()).toBe(true);

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  await dialog.getByLabel("Objekt", { exact: true }).selectOption({ label: `${name} Objekt` });
  await dialog.getByLabel("Lieferant", { exact: true }).fill(`${name} Lieferant`);
  await dialog.getByLabel("Betrag (€)").first().fill("1000");
  await dialog.getByLabel("Skonto (%)").fill("2");
  // Zusammenfassung nennt im Prozent-Modus beide Werte: Skonto 2 % = 20,00 € · Zahlbetrag 980,00 €.
  await expect(dialog.getByText("2 %", { exact: true })).toBeVisible();
  await expect(dialog.getByText("20,00 €", { exact: true })).toBeVisible();
  await expect(dialog.getByText("980,00 €", { exact: true })).toBeVisible();

  // Umschalten auf € rechnet um und zeigt den Betrag; zurück auf % wieder den Prozentwert.
  const einheit = dialog.getByRole("group", { name: "Skonto-Einheit" });
  await einheit.getByRole("button", { name: "€", exact: true }).click();
  await expect(einheit.getByRole("button", { name: "€", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(dialog.getByLabel("Skonto (€)")).toHaveValue("20,00");
  await einheit.getByRole("button", { name: "%", exact: true }).click();
  await expect(dialog.getByLabel("Skonto (%)")).toHaveValue("2");

  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();

  const liste = await request.get("/api/ausgaben");
  expect(liste.ok()).toBe(true);
  const daten = await liste.json() as { lieferant?: string | null; skonto?: number | null }[];
  const treffer = daten.find((a) => a.lieferant === `${name} Lieferant`);
  expect(treffer, "Ausgabe in der API-Liste").toBeTruthy();
  expect(treffer?.skonto).toBe(20);
});

test("E2 · Bearbeiten einer Ausgabe mit Skonto zeigt € mit dem gespeicherten Betrag", async ({ page, request }) => {
  const name = "TEST-E2-Skonto-Bearbeiten";
  const objekt = await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: `${name} Adresse` } });
  expect(objekt.ok()).toBe(true);
  const immobilieId = (await objekt.json() as { id: number }).id;
  const angelegt = await request.post("/api/ausgaben", {
    data: {
      datum: "2026-12-03",
      lieferant: `${name} Lieferant`,
      immobilie_id: immobilieId,
      skonto: 12.34,
      positionen: [{ kategorie: "instandhaltung", betrag: 1000 }],
    },
  });
  expect(angelegt.ok()).toBe(true);

  await page.goto("/ausgaben");
  const zeile = page.getByRole("row").filter({ hasText: `${name} Lieferant` });
  await zeile.getByRole("button", { name: new RegExp(name) }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe bearbeiten" });
  const einheit = dialog.getByRole("group", { name: "Skonto-Einheit" });
  await expect(einheit.getByRole("button", { name: "€", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(dialog.getByLabel("Skonto (€)")).toHaveValue("12,34");

  // Umschalten auf % zeigt 1,23 %, der Betrag bleibt aber centgenau 12,34 € (nicht 12,30 € aus dem gerundeten Prozentwert).
  await einheit.getByRole("button", { name: "%", exact: true }).click();
  await expect(dialog.getByLabel("Skonto (%)")).toHaveValue("1,23");
  await expect(dialog.getByText("12,34 €", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();
  const gelesen = await request.get("/api/ausgaben");
  const daten = await gelesen.json() as { lieferant?: string | null; skonto?: number | null }[];
  expect(daten.find((a) => a.lieferant === `${name} Lieferant`)?.skonto).toBe(12.34);
});
