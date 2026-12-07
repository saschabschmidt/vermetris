import { expect, test } from "./fixtures";

test("Erwerb früh anlegen, sofort vermieten und eine Schätzung später fortsetzen", async ({ page }) => {
  await page.goto("/erwerbe/neu");
  await page.getByLabel("Bezeichnung", { exact: true }).fill("Test-Erwerb in Schritten");
  await page.getByLabel("Übergang (Nutzen und Lasten)").fill("2026-03-01");
  await page.getByLabel("Übergang noch nicht sicher (voraussichtlich)").check();
  await page.getByLabel("Kaufpreis (€)").fill("240.000,00");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();

  const objekt = page.getByRole("group", { name: "Objekt 1", exact: true });
  await objekt.getByLabel("Name", { exact: true }).fill("TEST-Schrittweises Haus");
  await objekt.getByLabel("Adresse", { exact: true }).fill("Testweg 4");
  await objekt.getByLabel("Bundesland").selectOption("NW");
  await objekt.getByLabel("Bezeichnung").fill("TEST-Schrittweise WE 1");
  await objekt.getByRole("button", { name: "Neue Einheit", exact: true }).click();
  await objekt.getByLabel("Bezeichnung").last().fill("TEST-Schrittweise WE 2");
  await page.getByRole("button", { name: "Erwerb anlegen und später fortsetzen" }).click();
  await expect(page).toHaveURL(/\/objekte\/\d+/);
  const objektUrl = new URL(page.url()).pathname;
  const erwerbe = page.getByRole("list", { name: "Erwerbe" });
  await expect(erwerbe.getByText(/Übergang vorläufig/)).toBeVisible();
  await expect(erwerbe).toContainText("2 Einheiten");

  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: "TEST-Schrittweises Haus" });
  await page.getByLabel("Einheit", { exact: true }).selectOption({ label: "TEST-Schrittweise WE 1 (Wohnung)" });
  await page.getByLabel("Vorname").fill("TEST-Schritte");
  await page.getByLabel("Nachname").fill("Mieterin");
  await page.getByLabel("Beginn", { exact: true }).fill("2026-03-01");
  await page.getByLabel("Kaltmiete (€)").fill("800");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();
  await expect(page).toHaveURL(/\/vertraege\/\d+/);

  await page.goto(objektUrl);
  await erwerbe.getByRole("link", { name: "Im Assistenten fortsetzen" }).click();
  await expect(page).toHaveURL(/\/erwerbe\/\d+\/assistent\?schritt=1$/);
  await expect(page.getByRole("button", { name: "1. Vertrag", exact: true })).toHaveAttribute("aria-current", "step");

  await page.getByRole("button", { name: "3. Eigentümer", exact: true }).click();
  const personen = ["TEST-Erwerbseigentümerin", "TEST-Miteigentümer ohne Konto"];
  for (const [index, name] of personen.entries()) {
    if (index > 0) await page.getByRole("button", { name: "Weiterer Eigentümer", exact: true }).click();
    const zeile = page.getByRole("group", { name: `Eigentümer ${index + 1}`, exact: true });
    await zeile.getByLabel("Eigentümer", { exact: true }).selectOption("neu");
    await zeile.getByLabel("Name", { exact: true }).fill(name);
    await zeile.getByLabel("Anteil", { exact: true }).fill("1/2");
  }
  await page.getByRole("button", { name: "Zwischenspeichern", exact: true }).click();
  await expect(page.getByText("Schritt gespeichert.", { exact: true })).toBeVisible();
  await page.reload();
  for (const [index, name] of personen.entries()) {
    const zeile = page.getByRole("group", { name: `Eigentümer ${index + 1}`, exact: true });
    await expect(zeile.getByLabel("Eigentümer", { exact: true }).locator("option:checked")).toHaveText(name);
    await expect(zeile.getByLabel("Anteil", { exact: true })).toHaveValue("1/2");
  }

  await page.getByRole("button", { name: "4. Nebenkosten", exact: true }).click();
  await page.getByRole("button", { name: "Position hinzufügen" }).click();
  await page.getByLabel("Grunderwerbsteuer: Betrag").fill("15.600,00");
  await page.getByLabel("Grunderwerbsteuer: Status").selectOption("schaetzung");
  await page.getByRole("button", { name: "Zwischenspeichern", exact: true }).click();
  await expect(page.getByText("Schritt gespeichert.", { exact: true })).toBeVisible();

  await page.goto(objektUrl);
  await erwerbe.locator("summary").click();
  await expect(erwerbe.getByRole("link", { name: "1 Position nur geschätzt." })).toBeVisible();
  await erwerbe.getByRole("link", { name: "Im Assistenten fortsetzen" }).click();
  await page.getByRole("button", { name: "4. Nebenkosten", exact: true }).click();
  await expect(page.getByLabel("Grunderwerbsteuer: Betrag")).toHaveValue("15600,00");
  await expect(page.getByLabel("Grunderwerbsteuer: Status")).toHaveValue("schaetzung");

  await page.getByRole("button", { name: "2. Objekte und Einheiten", exact: true }).click();
  await objekt.getByRole("button", { name: "Neue Einheit", exact: true }).click();
  await objekt.getByLabel("Bezeichnung").fill("TEST-Schrittweise WE 3");
  await page.getByRole("button", { name: "Zwischenspeichern", exact: true }).click();
  await expect(page.getByText("Schritt gespeichert.", { exact: true })).toBeVisible();
  await page.reload();
  for (const nr of [1, 2, 3]) {
    const einheit = objekt.getByRole("checkbox", { name: new RegExp(`TEST-Schrittweise WE ${nr}`) });
    await expect(einheit).toBeChecked();
    await expect(einheit).toBeDisabled();
  }
});
