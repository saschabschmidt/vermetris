// geführter Ablauf „Erwerb erfassen“ vom Vertrag bis zum Eigentum. Finanzierungskosten
// werden nur im Schritt „Nebenkosten“ erfasst und im Schritt „Steuer und Darlehen“ einem
// Darlehen zugeordnet.
import { expect, test } from "./fixtures";

test("Erwerb geführt erfassen: neues Objekt, Einheit, Eigentümer, Nebenkosten, Darlehenszuordnung", async ({ page }) => {
  await page.goto("/objekte");
  await page.getByRole("link", { name: "Erwerb erfassen" }).click();
  await expect(page.getByRole("heading", { name: "Erwerb erfassen", level: 1 })).toBeVisible();

  // 1. Vertrag
  await page.getByLabel("Vertragsdatum (Beurkundung)").fill("2024-02-15");
  await page.getByLabel("Übergang (Nutzen und Lasten)").fill("2024-04-01");
  await page.getByLabel("Kaufpreis (€)").fill("300.000,00");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  // 2. Objekte und Einheiten
  const objekt = page.getByRole("group", { name: "Objekt 1" });
  await objekt.getByLabel("Name", { exact: true }).fill("Assistentenhaus");
  await objekt.getByLabel("Adresse", { exact: true }).fill("Assistentenweg 1, 12345 Musterstadt");
  await objekt.getByLabel("Bundesland").selectOption("NW");
  await objekt.getByLabel("Bezeichnung").fill("WE A");
  await objekt.getByLabel("Fläche (m²)").fill("70");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  // 3. Eigentümer
  const eig = page.getByRole("group", { name: "Eigentümer 1" });
  await eig.getByLabel("Eigentümer", { exact: true }).selectOption({ label: "Neuer Eigentümer …" });
  await eig.getByLabel("Name", { exact: true }).fill("Dora");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  // 4. Nebenkosten: Vorschläge (Grunderwerbsteuer NRW 6,5 %) plus Notar Grundschuld als „Finanzierung“
  await page.getByRole("button", { name: "Vorschläge übernehmen" }).click();
  await expect(page.getByLabel("Grunderwerbsteuer: Betrag")).toHaveValue("19500,00");
  await expect(page.getByLabel("Notar (Kaufvertrag): Status")).toHaveValue("schaetzung");
  await page.getByLabel("Art der neuen Position").selectOption("notar_grundschuld");
  await page.getByRole("button", { name: "Position hinzufügen" }).click();
  await page.getByLabel("Notar (Grundschuld): Betrag").fill("900,00");
  await expect(page.getByLabel("Notar (Grundschuld): steuerliche Einordnung")).toHaveValue("finanzierung");
  // Hinweis: die Zuordnung zum Darlehen erfolgt erst im nächsten Schritt
  await expect(page.getByText(/Zuordnung zu einem Darlehen erfolgt im nächsten Schritt/)).toBeVisible();
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  // 5. Steuer und Darlehen: neues Darlehen anlegen, erfasste Finanzierungskosten zuordnen
  await page.getByRole("button", { name: "Neues Darlehen anlegen" }).click();
  const darlehen = page.getByRole("group", { name: "Neues Darlehen 1" });
  await darlehen.getByLabel("Kreditgeber").fill("Assistentenbank");
  await darlehen.getByLabel("Darlehensbetrag (€)").fill("240.000,00");
  await darlehen.getByLabel("Zinssatz (% p. a.)").fill("3,5");
  await darlehen.getByLabel("Anfängliche Tilgung (%)").fill("2");
  await expect(darlehen.getByText(/Finanzierungskosten im Schritt „Nebenkosten“/)).toHaveCount(0); // Position existiert, daher kein Leer-Hinweis
  await darlehen.getByLabel("Notar (Grundschuld)").check();
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  // 6. Übersicht: Finanzierungskosten je Darlehen mit Summe
  await expect(page.getByRole("definition").filter({ hasText: "Assistentenhaus" })).toBeVisible();
  await expect(page.getByRole("definition").filter({ hasText: "Summe 900,00" })).toContainText("Notar (Grundschuld)");
  await page.getByRole("button", { name: "Erwerb abschließen" }).click();

  await expect(page.getByRole("heading", { name: "Assistentenhaus", level: 1 })).toBeVisible();
  await expect(page.getByRole("list", { name: "Erwerbe" })).toContainText("300.000,00");
  await expect(page.getByRole("list", { name: "Eigentumsanteile" })).toContainText("Dora");
  await expect(page.getByRole("row").filter({ hasText: "WE A" })).toContainText("01.04.2024");

  // Auf der Objektseite ist die Position dem Darlehen zugeordnet
  await page.getByRole("list", { name: "Erwerbe" }).getByRole("button", { name: "Bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "Erwerb bearbeiten" });
  await expect(dialog.getByLabel("Notar (Grundschuld): Darlehen")).toBeVisible();
  const darlehensWahl = dialog.getByLabel("Notar (Grundschuld): Darlehen");
  const wert = await darlehensWahl.inputValue();
  await expect(darlehensWahl.locator(`option[value="${wert}"]`)).toContainText("Assistentenbank");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
  await expect(page.getByText("Assistentenbank").first()).toBeVisible();
});
