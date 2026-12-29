import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

async function anmelden(page: Page, name: string, passwort: string) {
  await page.getByLabel("Benutzername").fill(name);
  await page.getByLabel("Passwort", { exact: true }).fill(passwort);
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
}

async function codeEinloesen(page: Page, code: string, passwort: string) {
  await page.getByRole("button", { name: "Mit Einmalcode Passwort festlegen" }).click();
  await page.getByLabel("Einmalcode").fill(code);
  await page.getByLabel("Neues Passwort", { exact: true }).fill(passwort);
  await page.getByLabel("Neues Passwort wiederholen").fill(passwort);
  await page.getByRole("button", { name: "Passwort speichern" }).click();
}

test("Admin verwaltet zwei Eigentümerkonten und trennt aktuellen Bestand und Historie", async ({ page, browser, baseURL }) => {
  test.slow();
  await page.goto("/");
  await anmelden(page, testLogin, testPasswort);
  await page.getByRole("link", { name: "Einstellungen", exact: true }).click();
  const status = await page.request.get("/api/auth/status");
  expect(status.ok()).toBeTruthy();
  const headers = { "X-Vermetris-CSRF": (await status.json()).csrf_token, Origin: new URL(baseURL!).origin };

  async function stamm(pfad: string, data: Record<string, unknown>) {
    const response = await page.request.post(`/api${pfad}`, { data, headers });
    expect(response.ok(), pfad).toBeTruthy();
    return response.json();
  }

  const hausA = await stamm("/immobilien/", { name: "TEST-Verwaltung Haus A", adresse: "TEST-Adresse A" });
  const hausB = await stamm("/immobilien/", { name: "TEST-Verwaltung Haus B", adresse: "TEST-Adresse B" });
  const einheitA = await stamm("/einheiten/", { immobilie_id: hausA.id, typ: "Wohnung", bezeichnung: "TEST-Wohnung A" });
  const einheitB = await stamm("/einheiten/", { immobilie_id: hausB.id, typ: "Wohnung", bezeichnung: "TEST-Wohnung B" });
  const personA = await stamm("/eigentum/eigentuemer", { name: "TEST-Verwaltung Person A" });
  const personB = await stamm("/eigentum/eigentuemer", { name: "TEST-Verwaltung Person B" });
  for (const [einheit, person, ab, bis] of [
    [einheitA.id, personA.id, "2025-07-01", null],
    [einheitA.id, personB.id, "2025-01-01", "2025-06-30"],
    [einheitB.id, personB.id, "2025-01-01", null],
  ]) {
    await stamm("/eigentum/anteile", { einheit_ids: [einheit], eigentuemer_id: person, anteil: "1", gueltig_ab: ab, gueltig_bis: bis });
  }
  const vertraege: number[] = [];
  for (const [monat, ende, betrag] of [["2025-06-01", "2025-06-30", 810], ["2025-07-01", "2025-07-31", 820]] as const) {
    const mieter = await stamm("/miete/mieter", { vorname: "TEST", nachname: "TEST-Verwaltung Mietdaten" });
    const vertrag = await stamm("/miete/vertraege", {
      einheit_id: einheitA.id, mieter_id: mieter.id, startdatum: monat, enddatum: ende,
      erste_kondition: { kaltmiete: betrag },
    });
    vertraege.push(vertrag.id);
  }

  // Die Eigentümer sind an der Oberfläche vorbei angelegt, die Übersicht hat die Liste schon geladen
  await page.reload();
  await page.getByRole("tab", { name: "Benutzer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Benutzerverwaltung" })).toBeVisible();
  // Thema wechseln über die Befehlspalette (Fußzeilen-Knopf entfällt beim Menü-Aufräumen)
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: /Dunkles Design/ }).click();
  await expect(page.locator('[data-theme="dunkel"]').first()).toBeVisible();

  async function kontoAnlegen(name: string, personId: number, datenAb: string) {
    await page.getByRole("button", { name: "Benutzer anlegen" }).click();
    const dialog = page.getByRole("dialog", { name: "Benutzer anlegen" });
    await dialog.getByLabel("Benutzername").fill(name);
    await dialog.getByLabel("Anzeigename").fill(name + " Anzeigename");
    await expect(dialog.getByLabel("Rolle")).toHaveValue("eigentuemer");
    await dialog.getByRole("button", { name: "Anlegen", exact: true }).click();
    const codeDialog = page.getByRole("dialog", { name: "Einmalcode für die Passwortvergabe" });
    const feld = codeDialog.getByLabel("Einmalcode");
    await expect(feld).toBeVisible();
    const code = await feld.inputValue();
    expect(code).toBeTruthy();
    expect(page.url()).not.toContain(code);
    expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain(code);
    await codeDialog.getByRole("button", { name: "Schließen", exact: true }).click();
    await expect(feld).toHaveCount(0);
    const zuordnung = page.getByRole("form", { name: "Eigentümer zuordnen" });
    await zuordnung.getByLabel("Eigentümer", { exact: true }).selectOption(String(personId));
    await zuordnung.getByLabel("Gültig ab", { exact: true }).fill("2025-01-01");
    await zuordnung.getByLabel("Daten ab", { exact: true }).fill(datenAb);
    await zuordnung.getByRole("button", { name: "Zuordnen", exact: true }).click();
    await expect(zuordnung.getByText("Eigentümer zugeordnet.")).toBeVisible();
    return code;
  }

  const loginA = "TEST-Verwaltung-A";
  const loginB = "TEST-Verwaltung-B";
  const codeA = await kontoAnlegen(loginA, personA.id, "2025-07-01");
  const codeB = await kontoAnlegen(loginB, personB.id, "2025-06-01");

  await page.getByRole("button", { name: `${loginB} verwalten` }).click();
  await page.getByRole("button", { name: "Kontodaten bearbeiten" }).click();
  const bearbeiten = page.getByRole("dialog", { name: "Kontodaten bearbeiten" });
  await bearbeiten.getByLabel("Anzeigename").fill("TEST-Verwaltung B bearbeitet");
  await bearbeiten.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(page.getByRole("table").getByText("TEST-Verwaltung B bearbeitet", { exact: true })).toBeVisible();

  const kontextA = await browser.newContext({ baseURL });
  const kontextB = await browser.newContext({ baseURL });
  try {
    const [seiteA, seiteB] = await Promise.all([kontextA.newPage(), kontextB.newPage()]);
    const passwort = "TEST-Passwort-lang-genug-neuer-Eigentuemer";
    for (const [seite, login, code, eigenes, fremdes] of [
      [seiteA, loginA, codeA, hausA, hausB],
      [seiteB, loginB, codeB, hausB, hausA],
    ] as const) {
      await seite.goto("/");
      await codeEinloesen(seite, code, passwort);
      await expect(seite.getByText(/Das Passwort wurde gespeichert/)).toBeVisible();
      await anmelden(seite, login, passwort);
      await expect(seite.getByRole("heading", { name: "Objekte", exact: true })).toBeVisible();
      await expect(seite.getByRole("link", { name: eigenes.name })).toBeVisible();
      await expect(seite.getByRole("link", { name: fremdes.name })).toHaveCount(0);
      expect((await seite.request.get("/api/benutzer")).status()).toBe(403);
    }
    await seiteB.goto("/einstellungen?reiter=benutzer");
    await expect(seiteB.getByText("Seite nicht gefunden", { exact: true })).toBeVisible();
    await expect(seiteB.getByRole("button", { name: "Benutzer anlegen" })).toHaveCount(0);

    const [juni, juli] = vertraege;
    const historisch = await seiteB.request.get(`/api/miete/eigene-mietkonten/${juni}`);
    expect(historisch.ok()).toBeTruthy();
    expect((await historisch.json()).sichtbare_forderungen_summe).toBe("810.00");
    expect((await seiteB.request.get(`/api/miete/eigene-mietkonten/${juli}`)).status()).toBe(404);
    expect((await seiteA.request.get(`/api/miete/eigene-mietkonten/${juni}`)).status()).toBe(404);
    expect((await seiteA.request.get(`/api/miete/eigene-mietkonten/${juli}`)).status()).toBe(200);
    await seiteB.goto("/mieten/mietkonten");
    await seiteB.getByRole("link", { name: `Mietkonto ${juni}`, exact: true }).click();
    await expect(seiteB.getByRole("region", { name: "Summen im Mietkonto" }).getByText(/810,00/)).toBeVisible();
    await seiteB.goto(`/mieten/mietkonten/${juli}`);
    await expect(seiteB.getByText("Mietkonto nicht gefunden", { exact: true })).toBeVisible();
    await expect(seiteB.getByRole("link", { name: "Mietkonto als CSV" })).toHaveCount(0);

    await page.getByRole("button", { name: "Sitzungen beenden", exact: true }).click();
    await page.getByRole("dialog", { name: "Sitzungen beenden" }).getByRole("button", { name: "Bestätigen" }).click();
    await expect(page.getByText("Sitzungen beendet.", { exact: true })).toBeVisible();
    expect((await seiteB.request.get("/api/auth/status")).status()).toBe(401);

    await page.getByRole("button", { name: "Passwort zurücksetzen", exact: true }).click();
    await page.getByRole("dialog", { name: "Passwort zurücksetzen" }).getByRole("button", { name: "Bestätigen" }).click();
    const codeDialog = page.getByRole("dialog", { name: "Einmalcode für die Passwortvergabe" });
    await expect(codeDialog.getByLabel("Einmalcode")).toBeVisible();
    const neuerCode = await codeDialog.getByLabel("Einmalcode").inputValue();
    expect(neuerCode).not.toBe(codeB);
    await codeDialog.getByRole("button", { name: "Schließen", exact: true }).click();
    const rollenwahl = page.getByRole("form", { name: "Rolle ändern" });
    const rolleDialog = page.getByRole("dialog", { name: "Rolle ändern" });
    await rollenwahl.getByLabel("Rolle", { exact: true }).selectOption("admin");
    await rollenwahl.getByRole("button", { name: "Rolle ändern" }).click();
    await rolleDialog.getByRole("button", { name: "Bestätigen" }).click();
    await expect(page.getByRole("row", { name: new RegExp(loginB) }).getByText("Administrator", { exact: true })).toBeVisible();
    await seiteB.goto("/");
    await codeEinloesen(seiteB, neuerCode, passwort);
    await expect(seiteB.getByText(/Rücksetz-Token ist ungültig oder abgelaufen/)).toBeVisible();

    await page.getByRole("button", { name: `${loginA} verwalten` }).click();
    await page.getByRole("button", { name: "Widerrufen", exact: true }).click();
    await page.getByRole("dialog", { name: "Eigentümerzuordnung widerrufen" }).getByRole("button", { name: "Bestätigen" }).click();
    await expect(page.getByText(/Widerrufen am/)).toBeVisible();
    expect((await seiteA.request.get("/api/immobilien/")).status()).toBe(401);

    await page.getByRole("button", { name: `${testLogin} verwalten` }).click();
    await rollenwahl.getByLabel("Rolle", { exact: true }).selectOption("eigentuemer");
    await rollenwahl.getByRole("button", { name: "Rolle ändern" }).click();
    await rolleDialog.getByRole("button", { name: "Bestätigen" }).click();
    await expect(rolleDialog.getByText(/letzte.*Admin/i)).toBeVisible();
    await rolleDialog.press("Escape");
    await expect(rolleDialog).toBeHidden();

    await page.getByRole("button", { name: `${loginA} verwalten` }).click();
    await page.getByRole("button", { name: "Konto deaktivieren", exact: true }).click();
    await page.getByRole("dialog", { name: "Konto deaktivieren" }).getByRole("button", { name: "Bestätigen" }).click();
    await expect(page.getByRole("row", { name: new RegExp(loginA) }).getByText("Deaktiviert", { exact: true })).toBeVisible();
  } finally {
    await Promise.all([kontextA.close(), kontextB.close()]);
  }
});
