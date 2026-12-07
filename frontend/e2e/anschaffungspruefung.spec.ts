import { expect, test } from "./fixtures";

test("Erwerb öffnen und belegte WEG-Maßnahme auf die 15-%-Grenze prüfen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", {
    data: { name: "WEG Steuerprüfung", adresse: "Weg 20" },
  })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Steuerprüfung" },
  })).json();
  const erworben = await request.post("/api/erwerbe", { data: {
    bezeichnung: "Kauf für NK-20", datum: "2021-01-01", kaufpreis: 150000, gebaeudeanteil: 80,
    einheit_ids: [einheit.id],
  } });
  expect(erworben.status()).toBe(201);

  await page.goto(`/objekte/${objekt.id}`);
  await page.getByRole("link", { name: "15-%-Prüfung", exact: true }).click();
  await expect(page.getByRole("heading", { name: "15-%-Prüfung", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Prüfgrundlage bearbeiten" }).click();
  const grundlage = page.getByRole("dialog", { name: "Prüfgrundlage bearbeiten" });
  await expect(grundlage.getByLabel("Gebäudeanschaffungskosten (€)")).toHaveValue("120000,00");
  await expect(grundlage.getByLabel("Wirtschaftlicher Erwerbsstichtag")).toHaveValue("2021-01-01");
  await grundlage.getByLabel("Übergangszeitpunkt am Erwerbstag").selectOption("tagesbeginn");
  await grundlage.getByLabel("Grundlage und Fundstelle").fill("Belegte Aufteilung im Kaufvertrag");
  await grundlage.getByLabel("Nachweis der Prüfgrundlage hochladen").setInputFiles({
    name: "kauf-nk20.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%Kauf\n%%EOF\n"),
  });
  await expect(grundlage.getByLabel("Nachweis der Prüfgrundlage", { exact: true }).locator("option:checked")).toHaveText("kauf-nk20.pdf");
  await grundlage.getByRole("button", { name: "Prüfgrundlage speichern" }).click();
  await expect(grundlage).toBeHidden();
  await expect(page.getByText(/18\.000,00\s*€/).first()).toBeVisible();

  await page.getByRole("button", { name: "Position erfassen", exact: true }).click();
  const position = page.getByRole("dialog", { name: "Prüfposition erfassen" });
  await position.getByLabel("Herkunft", { exact: true }).selectOption("weg");
  await position.getByLabel("Maßnahme", { exact: true }).fill("Fassadenarbeiten");
  await position.getByLabel("Steuerliche Einstufung", { exact: true }).selectOption("einbeziehen");
  await position.getByLabel("Nachweis der Maßnahme hochladen").setInputFiles({
    name: "weg-nk20.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%Fassade\n%%EOF\n"),
  });
  await expect(position.getByLabel("Nachweis der Maßnahme", { exact: true }).locator("option:checked")).toHaveText("weg-nk20.pdf");
  await position.getByLabel("Fundstelle im Beleg").fill("Seite 4, Position 2");
  await position.getByLabel("Begründung der Einstufung").fill("Belegte Instandsetzung, Anteil der Wohnung geprüft.");
  await position.getByLabel("Ausgeführte Arbeiten von").fill("2023-10-01");
  await position.getByLabel("Ausgeführte Arbeiten bis").fill("2023-11-20");
  await position.getByLabel("Nettoanteil der Einheit (€)").fill("19000,00");
  await position.getByLabel("Erstattungen netto (€)").fill("0,00");
  await position.getByLabel("Verausgabung durch die WEG am").fill("2024-01-15");
  await position.getByLabel("Finanzierung der WEG-Maßnahme").selectOption("ruecklage");
  await position.getByRole("button", { name: "Position speichern" }).click();
  await expect(position).toBeHidden();
  await expect(page.getByText("15-%-Grenze überschritten", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fassadenarbeiten" })).toBeVisible();
  await expect(page.getByText(/betroffene Vorjahre.*2024/)).toBeVisible();
});
