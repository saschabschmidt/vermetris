import { expect, test } from "@playwright/test";
import { reiterOeffnen } from "../e2e/fixtures";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.55" };
test.use({ extraHTTPHeaders: quelle });

test("Admin legt den Vorschlag für ein Altdarlehen mit Originalbeleg erneut vor", async ({ page, browser, baseURL }) => {
  test.slow();
  const origin = new URL(baseURL!).origin;
  const heute = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" });
  const belegtag = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" });
  const login = await page.request.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
  expect(login.ok()).toBeTruthy();
  const headers = { Origin: origin, "X-Vermetris-CSRF": (await login.json()).csrf_token };
  async function post(pfad: string, data: object) {
    const antwort = await page.request.post("/api" + pfad, { headers, data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  }

  const haus = await post("/immobilien/", { name: "TEST-Altdarlehen Haus", adresse: "TEST-Adresse" });
  const einheit = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-Finanzierte Einheit" });
  const zweite = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-Zweite Einheit" });
  const erwerb = await post("/erwerbe", { datum: heute, kaufpreis: 150000, einheit_ids: [einheit.id, zweite.id] });
  await post("/bewertungen", { immobilie_id: haus.id, einheit_id: einheit.id, datum: heute, methode: "gutachten", betrag: 200000 });
  const darlehen = await post("/finanzierung/darlehen", {
    immobilie_id: haus.id, erwerb_id: erwerb.id, kreditgeber: "TEST-Altdarlehen Bank", ursprungsbetrag: 100000,
    art: "annuitaet", zinssatz: 4, rate: 800, laufzeit_beginn: heute,
  });
  const pfad = `/finanzierung/darlehen/${darlehen.id}`;
  const rate = await post(pfad + "/ist-zahlungen", { datum: heute, betrag: 800, zinsen: 300, tilgung: 500 });
  const name = "TEST-Altdarlehen-Eigentümer";
  const person = await post("/eigentum/eigentuemer", { name });
  await post("/eigentum/anteile", { einheit_ids: [einheit.id, zweite.id], eigentuemer_id: person.id, anteil: "1/1", gueltig_ab: heute });
  const konto = await post("/benutzer", { login: name, anzeigename: name, rolle: "eigentuemer" });
  await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, { eigentuemer_id: person.id, gueltig_ab: heute });
  const dokument = await page.request.post("/api/dokumente", { headers, multipart: {
    objekt_typ: "immobilie", objekt_id: haus.id, kategorie: "darlehensvertrag", dokument_datum: belegtag,
    datei: { name: "TEST-Finanzierungsbeleg.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST\n%%EOF\n") },
  } });
  expect(dokument.status(), await dokument.text()).toBe(201);
  const { id: beleg } = await dokument.json();
  await post(`/dokumente/${beleg}/freigabe`, {
    von: belegtag, bis: belegtag, grundlage: "TEST-Finanzierungsumfang", objektweiter_inhalt_geprueft: true,
  });

  async function einheitenansicht() {
    await page.goto("/finanzierung?reiter=beleihung");
    await page.getByRole("group", { name: "Beleihungssicht" }).getByRole("button", { name: "Einheit", exact: true }).click();
    return page.locator("section").filter({ has: page.getByRole("heading", { name: "Beleihung je Einheit", exact: true }) });
  }

  const vorher = await einheitenansicht();
  for (const nameEinheit of [einheit.bezeichnung, zweite.bezeichnung]) {
    const zeile = vorher.getByRole("row").filter({ hasText: nameEinheit });
    await expect(zeile.getByRole("cell").nth(2)).toContainText("50.000,00");
    await expect(zeile).toContainText("anteilig (Vorschlag)");
  }
  await reiterOeffnen(page, "Darlehen");
  await page.getByRole("button", { name: /TEST-Altdarlehen Bank/ }).click();
  await page.getByRole("link", { name: "Einheiten und Auszahlungen vorschlagen" }).click();
  await expect(page.getByLabel("Vorgang")).toHaveValue("erstzuordnung");
  await expect(page.getByLabel("Gemeinsames Darlehen")).toHaveValue(String(darlehen.id));
  await page.getByLabel("Freigegebener Objektbeleg").selectOption(String(beleg));
  await expect(page.getByRole("button", { name: "Vorschlag erfassen" })).toBeDisabled();
  await page.getByRole("checkbox", { name: "TEST-Finanzierte Einheit" }).check();
  await expect(page.getByRole("checkbox", { name: "TEST-Zweite Einheit" })).not.toBeChecked();
  await page.getByRole("checkbox", { name: /Der Beleg bestätigt/ }).check();
  await page.getByRole("button", { name: "Auszahlung hinzufügen" }).click();
  await page.getByLabel("Valutadatum").fill(heute);
  await page.getByLabel("Auszahlungsbetrag (€)").fill("30000");
  await page.getByRole("button", { name: "Vorschlag erfassen" }).click();
  await expect(page.getByRole("heading", { name: "Unbestätigt" })).toBeVisible();
  expect(await (await page.request.get("/api" + pfad)).json()).toMatchObject({ einheit_ids: [], erwerb_id: erwerb.id });
  expect(await (await page.request.get("/api" + pfad + "/auszahlungen")).json()).toEqual([]);

  const eigentuemer = await browser.newContext({ baseURL, extraHTTPHeaders: quelle });
  try {
    const passwort = "TEST-Altdarlehen-Passwort-lang-genug";
    const reset = await eigentuemer.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: origin }, data: { token: konto.token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);
    expect((await eigentuemer.request.post("/api/auth/login", { data: { benutzername: name, passwort } })).ok()).toBeTruthy();
    expect((await eigentuemer.request.get(`/api/dokumente/${beleg}/datei`)).status()).toBe(404);
    expect(await (await eigentuemer.request.get("/api/objektaenderungen?nur_eigene_bestaetigungen=true")).json()).toEqual([]);
    const alteAdresse = page.url();
    await page.getByRole("button", { name: "Mit Originalbeleg erneut vorlegen" }).click();
    const dialog = page.getByRole("dialog", { name: "Mit Originalbeleg erneut vorlegen" });
    await expect(dialog.getByText(name, { exact: true })).toBeVisible();
    await dialog.getByLabel("Grund für die Freigabe").fill("TEST-Originalvertrag zur Einheitszuordnung");
    await dialog.getByRole("checkbox", { name: /den vollständigen Originalbeleg sehen dürfen/ }).check();
    await dialog.getByRole("button", { name: "Neue Version vorlegen" }).click();
    await expect(page).not.toHaveURL(alteAdresse);
    const seite = await eigentuemer.newPage();
    await seite.goto(page.url());
    const beleglink = (await seite.getByRole("link", { name: "Beleg öffnen" }).getAttribute("href"))!;
    expect(beleglink).toContain("/originalbeleg?");
    expect((await eigentuemer.request.get(beleglink)).status()).toBe(200);
    await expect(seite.getByText("Keine Tranchen in deinem Lesebereich")).toBeVisible();
    await expect(seite.getByRole("row", { name: /Auszahlungen/ })).toContainText("30.000,00");
    await seite.getByRole("button", { name: `Für ${name} bestätigen` }).click();
    await seite.getByRole("button", { name: "Version bestätigen" }).click();
    await expect(seite.getByText("Die Änderung ist wirksam.")).toBeVisible();
    expect((await eigentuemer.request.get(beleglink)).status()).toBe(404);
  } finally {
    await eigentuemer.close();
  }
  expect(await (await page.request.get("/api" + pfad)).json()).toMatchObject({
    id: darlehen.id, einheit_ids: [einheit.id], erwerb_id: erwerb.id,
  });
  expect(await (await page.request.get("/api" + pfad + "/auszahlungen")).json()).toMatchObject([{ betrag: 30000 }]);
  expect(await (await page.request.get("/api" + pfad + "/ist-zahlungen")).json()).toMatchObject([
    { id: rate.id, betrag: 800, zinsen: 300, tilgung: 500 },
  ]);

  const nachher = await einheitenansicht();
  const finanziert = nachher.getByRole("row").filter({ hasText: einheit.bezeichnung });
  await expect(finanziert.getByRole("cell").nth(2)).toContainText("30.000,00");
  await expect(finanziert.getByRole("cell").nth(4)).toHaveText("15,0 % (G)");  // LTV mit Kürzel der Grundlage (Gutachten)
  await expect(finanziert).not.toContainText("anteilig (Vorschlag)");
  await expect(nachher.getByRole("row").filter({ hasText: zweite.bezeichnung }).getByRole("cell").nth(2)).toHaveText("0,00");
});
