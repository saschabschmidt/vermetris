// Indexmiete (§ 557b BGB): Indexwert eintragen, Anpassung prüfen und nach Zugang der Erklärung übernehmen.
import { expect, test } from "./fixtures";

test("Indexanpassung vorschlagen und übernehmen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Indexhaus E2E", adresse: "Weg 2" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE I" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Ines", nachname: "Indexmieterin" } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: { einheit_id: e.id, mieter_id: m.id, startdatum: "2024-01-01", erste_kondition: { kaltmiete: 1000, nk_vorauszahlung: 200 },
            mietart: "index", index_basis_monat: "2023-11-01", index_basis_wert: 117.8, index_basisjahr: 2020 },
  })).json();

  await page.goto("/vertraege");
  await page.getByLabel("Monat", { exact: true }).fill("2025-09");
  await page.getByLabel("Wert (Punkte)").fill("122,6");
  await page.getByRole("button", { name: "Eintragen" }).click();
  await expect(page.getByRole("list", { name: "Indexwerte" })).toContainText("09/2025");

  await page.goto(`/vertraege/${v.id}`);
  await expect(page.getByText("Ausgangsindex laut Vertrag")).toBeVisible();
  await page.getByRole("button", { name: "Indexanpassung prüfen" }).click();
  const dialog = page.getByRole("dialog", { name: "Indexanpassung prüfen" });
  await dialog.getByLabel("Zugang der Erklärung").fill("2025-10-15");
  await expect(dialog).toContainText("1.040,75");
  await expect(dialog).toContainText("40,75");
  await expect(dialog).toContainText("01.12.2025");
  await dialog.getByLabel(/Die Erklärung ist dem Mieter/).check();
  await dialog.getByRole("button", { name: "Anpassung übernehmen" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Indexanpassungen", { exact: true })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "01.12.2025" })).toContainText("1.040,75");
});

test("Historische Indexanpassung erfassen und nach der Umbasierung weiterrechnen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Indexhaus Historie", adresse: "TEST-Weg 3" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE I" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST-Ina", nachname: "Indexhistorie" } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: {
      einheit_id: e.id, mieter_id: m.id, startdatum: "2021-01-01", erste_kondition: { kaltmiete: 1000 },
      mietart: "index", index_basis_monat: "2020-10-01", index_basis_wert: 105.5, index_basisjahr: 2015,
    },
  })).json();
  const vpi = await request.post("/api/index/vpi", { data: [
    { monat: "2020-10-01", wert: 100, basisjahr: 2020 },
    { monat: "2022-08-01", wert: 104.6, basisjahr: 2020 },
    { monat: "2023-10-01", wert: 112, basisjahr: 2020 },
  ] });
  expect(vpi.ok()).toBeTruthy();

  await page.goto(`/vertraege/${v.id}`);
  await page.getByRole("button", { name: "Indexanpassung prüfen" }).click();
  const dialog = page.getByRole("dialog", { name: "Indexanpassung prüfen" });
  await dialog.getByLabel("Historischen Nachtrag erfassen").check();
  await dialog.getByLabel("Wirksam ab").fill("2022-11-01");
  await dialog.getByLabel("Indexmonat", { exact: true }).fill("2022-08");
  await dialog.getByLabel("Basisjahr").fill("2020");
  await expect(dialog).toContainText("1.046,00");
  await dialog.getByLabel("Basisjahr").fill("2015");
  await dialog.getByLabel("Bezugsmonat").fill("2020-10");
  await dialog.getByLabel("Index vorher (Punkte)").fill("105,5");
  await dialog.getByLabel("Index nachher (Punkte)").fill("110,2");
  await dialog.getByLabel("Bisherige Nettokaltmiete").fill("1000");
  await dialog.getByLabel("Geltend gemachte Nettokaltmiete").fill("1044,50");
  await expect(dialog).toContainText("Rechnerisch ergeben sich 1.044,55 €");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(/Basis 2015 = 100:.*110,20/)).toBeVisible();
  await page.getByRole("button", { name: "Berichtigen", exact: true }).click();
  await expect(dialog.getByLabel("Historischen Nachtrag erfassen")).toBeChecked();
  await expect(dialog.getByLabel("Geltend gemachte Nettokaltmiete")).toHaveValue("1044,50");
  await dialog.getByRole("button", { name: "Schließen", exact: true }).first().click();

  await page.getByRole("button", { name: "Indexanpassung prüfen" }).click();
  const vorschlag = page.getByRole("dialog", { name: "Indexanpassung prüfen" });
  await vorschlag.getByLabel("Zugang der Erklärung").fill("2023-11-20");
  await expect(vorschlag).toContainText("104,6 (08/2022)");
  await expect(vorschlag).toContainText("1.118,39");
});

test("Indexanpassung abrunden und nur einen Teil der Erhöhung übernehmen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Indexmiete Teilanpassung", adresse: "TEST-Weg 4" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST-Mieter", nachname: "Teilanpassung" } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: {
      einheit_id: e.id, mieter_id: m.id, startdatum: "2021-01-01", erste_kondition: { kaltmiete: 1000 },
      mietart: "index", index_basis_monat: "2020-10-01", index_basis_wert: 100, index_basisjahr: 2020,
    },
  })).json();
  expect((await request.put("/api/index/vpi/2023-10-01", { data: { wert: 141.16, basisjahr: 2020 } })).ok()).toBeTruthy();

  await page.goto(`/vertraege/${v.id}`);
  await page.getByRole("button", { name: "Indexanpassung prüfen" }).click();
  const dialog = page.getByRole("dialog", { name: "Indexanpassung prüfen" });
  await dialog.getByLabel("Zugang der Erklärung").fill("2023-11-20");
  await expect(dialog).toContainText("1.411,60");
  await dialog.getByLabel("Nettokaltmiete auf volle Euro abrunden").check();
  await expect(dialog.getByLabel("Monatliche Änderung")).toHaveValue("411,00");

  await dialog.getByLabel("Geltend gemachte Nettokaltmiete").fill("1390");
  await expect(dialog.getByLabel("Monatliche Änderung")).toHaveValue("390,00");
  await dialog.getByLabel("Monatliche Änderung").fill("400");
  await expect(dialog.getByLabel("Geltend gemachte Nettokaltmiete")).toHaveValue("1400,00");
  await expect(dialog.getByLabel("Textvorschlag für die Erklärung")).toHaveValue(/Die geltend gemachte Änderung beträgt 400,00 €/);
  await dialog.getByLabel(/Die Erklärung ist dem Mieter/).check();
  await dialog.getByRole("button", { name: "Anpassung übernehmen" }).click();
  await expect(dialog).toBeHidden();

  const mietart = await (await request.get(`/api/miete/vertraege/${v.id}/mietart`)).json();
  expect(mietart.anpassungen[0]).toMatchObject({ miete_neu: 1400, index_neu_wert: 141.16 });
  const konditionen = await (await request.get(`/api/miete/vertraege/${v.id}/konditionen`)).json();
  expect(konditionen.at(-1).kaltmiete).toBe(1400);
});
