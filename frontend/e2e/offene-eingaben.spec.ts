// Offene Eingaben je Einheit: fehlende Angaben nach Arbeitsschritt, mit Sprung zur Eingabe.
import { expect, test } from "./fixtures";

test("Offene Eingaben zeigen Lücken und verschwinden nach dem Ergänzen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Haus Eingaben", adresse: "TEST-Weg 7", bundesland: "NW" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE Eingaben", mea_zaehler: 85, mea_nenner: 1000 } })).json();
  const erwerb = await (await request.post("/api/erwerbe", { data: { datum: "2024-03-01", kaufpreis: 200000, einheit_ids: [e.id] } })).json();

  const darlehen = await (await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: o.id, kreditgeber: "TEST-Bank Eingaben", ursprungsbetrag: 100000, art: "annuitaet", zinssatz: 3, laufzeit_beginn: "2024-03-01", rate: 500,
  } })).json();

  await page.goto("/einheiten");
  await page.getByLabel("Einheiten durchsuchen").fill("TEST-Haus Eingaben");
  await page.getByRole("link", { name: /TEST-WE Eingaben.*offene Eingaben/ }).click();
  await expect(page).toHaveURL(new RegExp(`/einheiten/${e.id}`));

  const konto = page.getByRole("region", { name: "Laufendes Mietkonto" });
  await expect(konto).toContainText("Kein laufender Mietvertrag");
  const weg = page.getByRole("region", { name: "Nächste WEG-Abrechnung" });
  await expect(weg).toContainText("Wirtschaftsplan");
  const kanzlei = page.getByRole("region", { name: /^Kanzleipaket/ });
  await expect(kanzlei.getByRole("link", { name: /Gebäudeanteil oder AfA-Satz fehlt/ })).toHaveAttribute("href", `/erwerbe/${erwerb.id}/assistent?schritt=5`);

  await weg.getByRole("button", { name: /Wohnfläche ergänzen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Einheit bearbeiten" });
  await dialog.getByLabel(/Fläche/).fill("60");
  await dialog.getByLabel(/Grundsteuer-Aktenzeichen/).fill("TEST-123");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(weg.getByRole("button", { name: /Wohnfläche ergänzen/ })).toHaveCount(0);
  await expect(kanzlei.getByRole("button", { name: /Aktenzeichen/ })).toHaveCount(0);

  // Das Darlehen öffnet sich direkt, nicht nur die Finanzierungsseite.
  await kanzlei.getByRole("link", { name: /TEST-Bank Eingaben: Zinsen/ }).click();
  await expect(page).toHaveURL(`/finanzierung?darlehen=${darlehen.id}`);
  await expect(page.getByRole("heading", { name: "TEST-Bank Eingaben · TEST-Haus Eingaben" })).toBeVisible();
});
