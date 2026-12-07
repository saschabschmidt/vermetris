// Ablauf „vom Erwerb her“, wie beim Pi-Test (22.11.2026): Objekt, dann Erwerb,
// dann die erste Einheit mit Zuordnung zum Erwerb. Danach Neuladen und alle
// Hauptseiten aufrufen. Die Fixture meldet jeden Fehler in der Oberfläche.
import { expect, test } from "./fixtures";

async function objektAnlegen(page: import("@playwright/test").Page, name: string) {
  await page.goto("/objekte");
  await page.getByRole("button", { name: "Objekt anlegen" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Objekt anlegen" });
  await dialog.getByLabel("Name", { exact: true }).fill(name);
  await dialog.getByLabel("Adresse", { exact: true }).fill(`${name}, 12345 Musterstadt`);
  await dialog.getByRole("button", { name: "Anlegen" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("link", { name: new RegExp(name) }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
}

test("Erwerb vor der ersten Einheit, danach alle Seiten", async ({ page }) => {
  const erwerbeLaden = page.waitForResponse("**/api/erwerbe");
  await objektAnlegen(page, "Erwerbshaus 1");
  // Das Formular erst benutzen, wenn die Abfrage der bestehenden Erwerbe abgeschlossen ist.
  const initialeErwerbe = await erwerbeLaden;
  expect(initialeErwerbe.ok()).toBe(true);
  await initialeErwerbe.finished();

  // Erwerb ohne Einheiten erfassen
  await page.getByRole("button", { name: "Erwerb erfassen" }).click();
  const erwerb = page.getByRole("form", { name: "Erwerb erfassen" });
  await erwerb.getByLabel("Übergang (Nutzen und Lasten)", { exact: true }).fill("2024-03-01");
  await erwerb.getByLabel("Kaufpreis (€)", { exact: true }).fill("300.000,00");
  // Nebenkosten als Positionen: Grunderwerbsteuer laut Bescheid, Notar geschätzt
  await erwerb.getByLabel("Art der neuen Position").selectOption("grunderwerbsteuer");
  await erwerb.getByRole("button", { name: "Position hinzufügen" }).click();
  await erwerb.getByLabel("Grunderwerbsteuer: Betrag").fill("19.500,00");
  await erwerb.getByLabel("Art der neuen Position").selectOption("notar_kaufvertrag");
  await erwerb.getByRole("button", { name: "Position hinzufügen" }).click();
  await erwerb.getByLabel("Notar (Kaufvertrag): Status").selectOption("schaetzung");
  await erwerb.getByLabel("Notar (Kaufvertrag): Satz in Prozent").fill("1,5");
  await expect(erwerb.getByLabel("Notar (Kaufvertrag): Betrag")).toHaveValue("4500,00");
  await erwerb.getByLabel("Art der neuen Position").selectOption("makler");
  await erwerb.getByRole("button", { name: "Position hinzufügen" }).click();
  await erwerb.getByLabel("Makler: Kostenträger").selectOption("verkaeufer");
  await erwerb.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByRole("list", { name: "Erwerbe" })).toContainText("300.000,00");
  await expect(page.getByRole("list", { name: "Erwerbe" })).toContainText("24.000,00"); // 19.500 + 4.500, Makler trägt der Verkäufer
  await expect(page.getByText(/Nebenkostenposition ist geschätzt/)).toBeVisible();

  // Erste Einheit mit Erwerb und Kaufpreisanteil
  const form = page.getByRole("form", { name: "Einheit anlegen" });
  await form.getByLabel("Bezeichnung").fill("WE 1");
  await form.getByLabel("Fläche (m²)").fill("80");
  await form.getByLabel("Zimmer").fill("3");
  await form.getByLabel("Erwerb", { exact: true }).selectOption({ label: "01.03.2024" });
  await form.getByLabel("Kaufpreisanteil (€)").fill("300.000,00");
  await form.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WE 1" })).toContainText("01.03.2024");

  // Zweite Einheit ohne Angaben
  await form.getByLabel("Typ").selectOption("Stellplatz");
  await form.getByLabel("Erwerb", { exact: true }).selectOption({ label: "später zuordnen" });
  await form.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Stellplatz" })).toContainText("nicht zugeordnet");

  // Neu laden: Seite muss wieder vollständig erscheinen
  await page.reload();
  await expect(page.getByRole("heading", { name: "Erwerbshaus 1", level: 1 })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "WE 1" })).toBeVisible();

  // Zweites Objekt: Einheit ohne Erwerb
  await objektAnlegen(page, "Erwerbshaus 2");
  const form2 = page.getByRole("form", { name: "Einheit anlegen" });
  await form2.getByLabel("Bezeichnung").fill("WE A");
  await form2.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WE A" })).toContainText("nicht zugeordnet");

  // Alle Hauptseiten mit diesem Datenstand
  for (const pfad of ["/", "/mieten", "/vertraege", "/vertraege/neu", "/objekte", "/ausgaben", "/instandhaltung", "/steuer", "/finanzierung"]) {
    await page.goto(pfad);
    await expect(page.locator("h1").first(), pfad).toBeVisible();
    await expect(page.getByText("Diese Seite konnte nicht angezeigt werden"), pfad).toHaveCount(0);
  }
});
