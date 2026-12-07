import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.52" };
test.use({ extraHTTPHeaders: quelle });

test("Feldfreigaben sind an Konto, Feld und bestätigten Abschluss gebunden", async ({ page, playwright, baseURL }) => {
  test.slow();
  const origin = new URL(baseURL!).origin;
  const jahr = new Date().getFullYear() - 1;
  const ab = jahr + "-01-01";
  const bis = jahr + "-12-31";
  const jahresdatum = jahr + "-06-15";
  const alsAdmin = await page.request.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
  expect(alsAdmin.ok()).toBeTruthy();
  const headers = { Origin: origin, "X-Vermetris-CSRF": (await alsAdmin.json()).csrf_token };
  const admin = page.request;

  async function post(pfad: string, data: Record<string, unknown>, methode = "POST") {
    const antwort = await admin.fetch("/api" + pfad, { method: methode, headers, data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  }

  const haus = await post("/immobilien/", { name: "TEST-ST-Freigaben Haus", adresse: "TEST" });
  const einheit = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-ST Einheit" });
  const a = await post("/eigentum/eigentuemer", { name: "TEST-ST Person A", typ: "natuerliche_person" });
  const b = await post("/eigentum/eigentuemer", { name: "TEST-ST Person B", typ: "natuerliche_person" });
  const mieter = await post("/miete/mieter", { vorname: "TEST-ST", nachname: "Freigaben" });
  const vertrag = await post("/miete/vertraege", { einheit_id: einheit.id, mieter_id: mieter.id, startdatum: ab, erste_kondition: { kaltmiete: 1200 } });
  await post("/miete/zahlungen", { mietvertrag_id: vertrag.id, datum: jahresdatum, betrag: 1200, art: "miete", status: "bezahlt" });
  const kreis = await post("/steuer/q5/kreise", {
    name: "TEST-ST Kreis Feldfreigaben", rechtsform: "bruchteil", auswertbar: true, gueltig_ab: ab, gueltig_bis: bis,
    einheiten: [{ einheit_id: einheit.id, gueltig_ab: ab, gueltig_bis: bis, afa_status: "keine" }],
    beteiligte: [a, b].map((p, i) => ({
      eigentuemer_id: p.id, gueltig_ab: ab, gueltig_bis: bis, zaehler: i + 1, nenner: 3, rolle: "miteigentuemer",
    })),
  });
  const kreisPfad = `/steuer/q5/kreise/${kreis.id}`;
  const auswertungPfad = `/api/steuer/q5/aufstellung?kreis_id=${kreis.id}&jahr=${jahr}`;
  const freigabePfad = `/api${kreisPfad}/freigaben?jahr=${jahr}`;
  const auszugPfad = `/api/steuer/q5/eigene-kreise/${kreis.id}`;
  await post(`${kreisPfad}/jahr?jahr=${jahr}`, {
    verfahren: { status: "feststellung" }, regel: { art: "beteiligungsquote", bestaetigt: true }, kostenschluessel: [],
  }, "PUT");

  async function eigentuemerAnmelden(context: APIRequestContext, benutzername: string, person: number) {
    const konto = await post("/benutzer", { login: benutzername, anzeigename: benutzername, rolle: "eigentuemer" });
    await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, { eigentuemer_id: person, gueltig_ab: ab });
    const passwort = "TEST-Passwort-lang-genug-ST-Freigaben";
    const reset = await context.post("/api/auth/ruecksetzung", {
      headers: { Origin: origin }, data: { token: konto.token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);
    const login = await context.post("/api/auth/login", { data: { benutzername, passwort } });
    expect(login.ok()).toBeTruthy();
    return konto.benutzer_id as number;
  }

  async function auszug(context: APIRequestContext) {
    const antwort = await context.get(`${auszugPfad}?jahr=${jahr}`);
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  }

  async function verwaltungOeffnen() {
    await page.goto("/steuer/beteiligte");
    await page.getByLabel("Zurechnungskreis", { exact: true }).selectOption(String(kreis.id));
    await page.getByRole("button", { name: "Freigaben verwalten" }).click();
  }

  const eigentuemerA = await playwright.request.newContext({ baseURL, extraHTTPHeaders: quelle });
  const eigentuemerB = await playwright.request.newContext({ baseURL, extraHTTPHeaders: quelle });
  try {
    const kontoA = await eigentuemerAnmelden(eigentuemerA, "TEST-ST-Freigabe-A", a.id);
    await eigentuemerAnmelden(eigentuemerB, "TEST-ST-Freigabe-B", b.id);
    expect((await eigentuemerA.get(freigabePfad)).status()).toBe(403);
    const formular = page.getByRole("form", { name: "Feldfreigabe erteilen" });

    await verwaltungOeffnen();
    await expect(page.getByText(/Für neue Freigaben braucht dieses Kreisjahr/)).toBeVisible();
    await expect(formular).toHaveCount(0);
    const entwurf = await (await admin.get(auswertungPfad)).json();
    await post(`${kreisPfad}/bestaetigen?jahr=${jahr}`, { version: entwurf.version });
    const vorFreigaben = await (await admin.get(auswertungPfad)).json();
    await verwaltungOeffnen();
    await expect(formular).toBeVisible();

    async function felderAuswaehlen(bezug: "kreis" | "person", zweck: string) {
      await formular.getByLabel("Empfängerkonto").selectOption(String(kontoA));
      await formular.getByLabel("Bezug der Felder").selectOption(bezug);
      if (bezug === "person") {
        await formular.getByLabel("Beteiligte Person").selectOption(String(b.id));
        await expect(formular.getByRole("checkbox", { name: "Individuelle AfA" })).toBeVisible();
      } else {
        await expect(formular.getByRole("checkbox", { name: "Individuelle AfA" })).toHaveCount(0);
      }
      const feld = formular.getByRole("checkbox", { name: "Gemeinsame Einnahmen", exact: true });
      await expect(feld).not.toBeChecked();
      await feld.check();
      await formular.getByLabel("Zweck", { exact: true }).fill(zweck);
      await formular.getByLabel("Grundlage", { exact: true }).fill("TEST-Beleg geprüft");
      await formular.getByRole("button", { name: "Felder freigeben" }).click();
    }

    await felderAuswaehlen("kreis", "TEST-Gemeinsam");
    await expect(formular.getByText("Feldfreigaben gespeichert.")).toBeVisible();
    expect((await auszug(eigentuemerA)).gemeinsame_felder).toEqual({});

    await felderAuswaehlen("person", "TEST-Anteil");
    await expect(formular.getByText("Feldfreigaben gespeichert.")).toBeVisible();
    expect((await auszug(eigentuemerA)).gemeinsame_felder).toEqual({ einnahmen: "1200.00" });
    expect((await auszug(eigentuemerA)).weitere_anteile).toEqual([{ eigentuemer_id: b.id, werte: { einnahmen: "800.00" } }]);
    expect((await auszug(eigentuemerB)).gemeinsame_felder).toEqual({});
    const csv = await eigentuemerA.get(`${auszugPfad}/csv?jahr=${jahr}`);
    expect(csv.ok()).toBeTruthy();
    expect(await csv.text()).toContain("1200,00");

    const zeile = page.getByRole("row").filter({ hasText: "TEST-Anteil" });
    await zeile.getByRole("button", { name: "Widerrufen" }).click();
    await page.getByRole("dialog", { name: "Feldfreigabe widerrufen" }).getByRole("button", { name: "Widerrufen" }).click();
    await expect(zeile.getByText(/Widerrufen am/)).toBeVisible();
    expect((await auszug(eigentuemerA)).gemeinsame_felder).toEqual({});
    expect((await auszug(eigentuemerA)).weitere_anteile).toEqual([]);
    expect(await (await admin.get(auswertungPfad)).json()).toEqual(vorFreigaben);

    await post(`${kreisPfad}/bestaetigen?jahr=${jahr}`, { version: vorFreigaben.version });
    await felderAuswaehlen("person", "TEST-Veralteter Entwurf");
    await expect(formular.getByText(/Der bestätigte Steuerabschluss hat sich geändert/)).toBeVisible();
    await formular.getByRole("button", { name: "Abschluss neu laden" }).click();
    await page.getByRole("button", { name: "Freigaben verwalten" }).click();
    await expect(page.getByRole("row").filter({ hasText: "TEST-Gemeinsam" }).getByText("Abschluss ersetzt")).toBeVisible();
    expect((await auszug(eigentuemerA)).gemeinsame_felder).toEqual({});
    await expect(page.getByRole("row").filter({ hasText: "TEST-Veralteter Entwurf" })).toHaveCount(0);
  } finally {
    await Promise.all([eigentuemerA.dispose(), eigentuemerB.dispose()]);
  }
});
