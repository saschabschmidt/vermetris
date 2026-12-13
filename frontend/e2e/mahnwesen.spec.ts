import { expect, test } from "./fixtures";

test("Mahnvorgang mit Stufe, verknüpfter Forderung und übersehener Zahlung erfassen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-Objekt Mahnwesen", adresse: "TEST-Anschrift" } })).json();
  const einheit = await (await request.post("/api/einheiten/", { data: { immobilie_id: objekt.id, typ: "Wohnung" } })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Mahnwesen" } })).json();
  const antwort = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-03-01", enddatum: "2025-04-30",
    erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 0 },
  } });
  expect(antwort.status()).toBe(201);
  const vertrag = await antwort.json();

  await page.goto(`/vertraege/${vertrag.id}`);
  await page.getByRole("button", { name: "Mahnvorgang anlegen" }).press("Enter");
  const vorgang = page.getByRole("dialog", { name: "Mahnvorgang anlegen" });
  await expect(vorgang.getByLabel("Bezeichnung")).toBeFocused();
  await vorgang.getByLabel("Bezeichnung").fill("Testvorgang");
  await vorgang.getByLabel("Zinsmethode").selectOption("30/360");
  await vorgang.getByRole("button", { name: "Speichern" }).press("Enter");
  await page.getByRole("link", { name: "Testvorgang", exact: true }).click();

  await page.getByRole("button", { name: "Stufe erfassen" }).click();
  const stufe = page.getByRole("dialog", { name: "Stufe erfassen" });
  await stufe.getByLabel("Art der Stufe").selectOption("vollstreckungsbescheid");
  await stufe.getByLabel("Erlass- oder Schreibdatum").fill("2025-05-01");
  await stufe.getByLabel("Zinsen berechnet bis").fill("2025-04-30");
  await stufe.getByRole("button", { name: "Speichern" }).click();
  await page.getByRole("button", { name: "Posten erfassen" }).click();
  const posten = page.getByRole("dialog", { name: "Posten erfassen" });
  await posten.getByLabel("Bezeichnung").fill("Test-Hauptforderung");
  await posten.getByLabel("Betrag laut Bescheid (EUR)").fill("800,00");
  await posten.getByLabel("Zinsregel").selectOption("fest");
  await posten.getByLabel("Fester Zinssatz (%)").fill("5");
  await posten.getByLabel("Zinsen ab").fill("2025-03-01");
  await posten.getByRole("checkbox", { name: /Kaltmiete/ }).first().check();
  await posten.getByRole("button", { name: "Speichern" }).click();
  await expect(posten).toBeHidden();

  await page.getByRole("button", { name: "Zahlung erfassen" }).click();
  const zahlung = page.getByRole("dialog", { name: "Zahlung erfassen" });
  await zahlung.getByLabel("Zahlungsdatum").fill("2025-03-16");
  await zahlung.getByLabel("Zahlungsbetrag (EUR)").fill("600");
  await zahlung.getByLabel("Anrechnung").selectOption("posten");
  await zahlung.getByLabel("Posten", { exact: true }).selectOption({ label: "Test-Hauptforderung" });
  // Vor dem Titel: „bereits abgezogen“ ist bei neuen Zahlungen nicht vorausgewählt.
  await expect(zahlung.getByRole("checkbox", { name: /abgezogen/ })).not.toBeChecked();
  await zahlung.getByRole("button", { name: "Speichern" }).click();
  await expect(zahlung).toBeHidden();

  await page.getByLabel("Stichtag").fill("2025-05-01");
  await expect(page.getByText(/Zahlung\s+600,00/)).toBeVisible();
  await page.getByRole("radio", { name: "Laut Titel" }).press("Space");
  await expect(page.getByRole("radio", { name: "Laut Titel" })).toBeChecked();
  const pdf = await page.getByRole("link", { name: "PDF", exact: true }).getAttribute("href");
  expect(pdf).toContain("variante=laut_titel");
  expect((await request.get(pdf!)).headers()["content-type"]).toContain("application/pdf");
  await page.goto(`/vertraege/${vertrag.id}/kontoauszug`);
  await expect(page.getByText("tituliert", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Testvorgang", exact: true })).toBeVisible();
});

test("Manuellen Basiszinssatz in den Einstellungen pflegen", async ({ page }) => {
  await page.goto("/einstellungen?reiter=basiszins");
  await page.getByLabel("Gültig ab").fill("2014-07-01");
  await page.getByLabel("Basiszinssatz (%)").fill("-1,75");
  await page.getByRole("button", { name: "Manuell speichern" }).click();
  const zeile = page.getByRole("row").filter({ hasText: "01.07.2014" });
  await expect(zeile).toContainText("-1,75 %");
  await expect(zeile).toContainText("Manuell");
  await zeile.getByRole("button", { name: "Löschen", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(zeile).toHaveCount(0);
});
