// Ein Darlehen finanziert einen Kauf mit Einheiten in mehreren Objekten: Auswahl im Darlehensformular
// und im Erwerbsassistenten, Aufteilung nach Kaufpreisanteilen, Verteilung früher übernommener Zinsen.
import type { APIRequestContext } from "@playwright/test";

import { expect, test } from "./fixtures";

async function kaufAnlegen(request: APIRequestContext, name: string) {
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const jahr = new Date().getFullYear() - 1;
  const haus = await post("/api/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const platz = await post("/api/immobilien/", { name: `${name} Stellplätze`, adresse: "TEST-Weg 2" });
  const we = await post("/api/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `${name} WE`, flaeche: 60, kaufpreisanteil: 90000 });
  const sp = await post("/api/einheiten/", { immobilie_id: platz.id, typ: "Stellplatz", bezeichnung: `${name} SP`, kaufpreisanteil: 10000 });
  const erwerb = await post("/api/erwerbe", { bezeichnung: `${name} Kauf`, datum: `${jahr}-01-01`, kaufpreis: 100000, einheit_ids: [we.id, sp.id] });
  return { post, jahr, haus, platz, we, sp, erwerb };
}

test("Darlehensformular: ganzer Kauf vorbelegt, Zinsen nachträglich aufgeteilt", async ({ page, request }) => {
  const name = `TEST-DM-${Date.now()}`;
  const { post, jahr, haus, we, erwerb } = await kaufAnlegen(request, name);

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: "Darlehen anlegen", exact: true }).click();
  const formular = page.getByRole("form", { name: "Darlehen anlegen", exact: true });
  await formular.getByLabel("Objekt", { exact: true }).selectOption({ label: `${name} Haus` });
  await formular.getByLabel("Erwerb", { exact: true }).selectOption(String(erwerb.id));
  await expect(formular.getByRole("group", { name: `${name} Haus`, exact: true }).getByRole("checkbox")).toBeChecked();
  await expect(formular.getByRole("group", { name: `${name} Stellplätze`, exact: true }).getByRole("checkbox")).toBeChecked();
  await formular.getByLabel("Kreditgeber", { exact: true }).fill(`${name} Bank`);
  await formular.getByLabel("Darlehensbetrag (€)", { exact: true }).fill("80.000,00");
  await formular.getByLabel("Zinssatz (% p. a.)", { exact: true }).fill("3");
  await formular.getByLabel("Rate je Monat (€)", { exact: true }).fill("400,00");
  await formular.getByLabel("Auszahlung", { exact: true }).fill(`${jahr}-01-01`);
  await formular.getByRole("button", { name: "Anlegen", exact: true }).click();
  await expect(page.getByText(`Aufteilung nach Kaufpreisanteilen: ${name} Haus 90 %, ${name} Stellplätze 10 %.`)).toBeVisible();
  await expect(page.getByRole("button", { name: new RegExp(`${name} Bank`) })).toContainText(`${name} WE (Wohnung) + ${name} SP (Stellplatz)`);

  // Vorhandenes Darlehen, zuerst nur für das Haus erfasst und mit übernommenen Zinsen
  const altes = await post("/api/finanzierung/darlehen", {
    immobilie_id: haus.id, erwerb_id: erwerb.id, einheit_ids: [we.id], kreditgeber: `${name} Altbank`, ursprungsbetrag: 10000,
    zinssatz: 3, rate: 100, art: "annuitaet", laufzeit_beginn: `${jahr}-01-01` });
  await post(`/api/finanzierung/darlehen/${altes.id}/zinsen`, { von: `${jahr}-01-01`, bis: `${jahr}-12-31`, zusammenfassen: true });
  await page.goto(`/finanzierung?darlehen=${altes.id}`);
  const konditionen = page.getByRole("region", { name: "Konditionen", exact: true });
  await konditionen.getByRole("group", { name: `${name} Stellplätze`, exact: true }).getByRole("checkbox").check();
  await konditionen.getByRole("button", { name: "Konditionen speichern", exact: true }).click();
  const aufteilen = page.getByRole("region", { name: "Zinsen aufteilen", exact: true });
  await aufteilen.getByRole("button", { name: "Zinsen aufteilen", exact: true }).click();
  await expect(aufteilen).toHaveCount(0);
  const ausgaben = (await (await request.get("/api/ausgaben")).json()).filter((a: { darlehen_id: number }) => a.darlehen_id === altes.id);
  expect(ausgaben).toHaveLength(2);
});

test("Erwerbsassistent: neues Darlehen für alle Objekte des Kaufs", async ({ page, request }) => {
  const name = `TEST-DA-${Date.now()}`;
  const { haus, platz, we, sp, erwerb } = await kaufAnlegen(request, name);
  await page.goto(`/erwerbe/${erwerb.id}/assistent?schritt=5`);
  await page.getByRole("button", { name: "Neues Darlehen anlegen", exact: true }).click();
  const darlehen = page.getByRole("group", { name: "Neues Darlehen 1", exact: true });
  await expect(darlehen.getByRole("group", { name: `${name} Stellplätze`, exact: true }).getByRole("checkbox")).toBeChecked();
  await darlehen.getByLabel("Kreditgeber", { exact: true }).fill(`${name} Bank`);
  await darlehen.getByLabel("Darlehensbetrag (€)", { exact: true }).fill("80.000,00");
  await darlehen.getByLabel("Zinssatz (% p. a.)", { exact: true }).fill("3");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(page.getByText(`${name} Bank`).first()).toBeVisible();
  const alle = await (await request.get("/api/finanzierung/darlehen", { params: { immobilie_id: platz.id } })).json();
  expect(alle).toHaveLength(1);
  expect(alle[0]).toMatchObject({ immobilie_id: haus.id, erwerb_id: erwerb.id, einheit_ids: [we.id, sp.id], immobilie_ids: [haus.id, platz.id] });
});
