import { expect, test } from "./fixtures";

test("Mietwert aus Ortsfaktor oder eigener Bruttomietrendite berechnen", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Mietwert", adresse: "TEST-Adresse" } });
  expect(objekt.ok()).toBeTruthy();
  const o = await objekt.json();
  const wohnung = await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE" } });
  const mieter = await request.post("/api/miete/mieter", { data: { vorname: "TEST-Vorname", nachname: "TEST-Nachname" } });
  expect(wohnung.ok() && mieter.ok()).toBeTruthy();
  const vertrag = await request.post("/api/miete/vertraege", { data: {
    einheit_id: (await wohnung.json()).id, mieter_id: (await mieter.json()).id, startdatum: "2024-01-01",
    erste_kondition: { kaltmiete: 740, nk_vorauszahlung: 190 },
  } });
  expect(vertrag.ok()).toBeTruthy();

  await page.goto(`/objekte/${o.id}?reiter=wert`);
  await page.getByRole("button", { name: "Ort anlegen" }).click();
  const dialog = page.getByRole("dialog", { name: "Bewertungsort anlegen" });
  await dialog.getByLabel("Ort", { exact: true }).fill("TEST-Ort Mietwert");
  await dialog.getByLabel("Mietfaktor", { exact: true }).fill("15,5");
  await dialog.getByRole("button", { name: "Ort speichern" }).click();
  await expect(dialog).toBeHidden();
  await page.getByLabel("Bewertungsort", { exact: true }).selectOption({ label: "TEST-Ort Mietwert · Faktor 15,5" });
  await page.getByRole("button", { name: "Objekteinstellung speichern" }).click();
  const werte = page.getByLabel("Geschätzter Marktwert", { exact: true });
  await expect(werte).toContainText("8.880,00");
  await expect(werte).toContainText("137.640,00");
  await expect(page.getByText(/Ansatz des Bewertungsorts/)).toBeVisible();

  await page.getByLabel("Eigener Ansatz für dieses Objekt").check();
  await page.getByLabel("Bewertungsmethode").selectOption("rendite");
  await page.getByLabel("Bruttomietrendite (%)", { exact: true }).fill("5");
  await page.getByRole("button", { name: "Objekteinstellung speichern" }).click();
  await expect(werte).toContainText("177.600,00");
  await page.reload();
  await expect(werte).toContainText("177.600,00");
  await expect(page.getByText(/Ansatz des Objekts/)).toBeVisible();
});
