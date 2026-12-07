import { expect, test } from "@playwright/test";
import type { BrowserContext, Page } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.53" };
test.use({ extraHTTPHeaders: quelle });

async function anmelden(page: Page, name: string, passwort: string) {
  await page.goto("/");
  await page.getByLabel("Benutzername").fill(name);
  await page.getByLabel("Passwort", { exact: true }).fill(passwort);
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
  // Der Link trägt ggf. den Zähler offener Bestätigungen im Namen („Änderungen 1 offen“), sobald die Abfrage antwortet.
  await expect(page.getByRole("link", { name: /^Änderungen(\s|$)/ })).toBeVisible();
}

test("Objektänderung meldet eigene Bestätigungen beim Login und übernimmt erst nach der letzten Version", async ({ page, browser, baseURL }) => {
  test.slow();
  const origin = new URL(baseURL!).origin;
  const heute = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" });
  const login = await page.request.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
  expect(login.ok()).toBeTruthy();
  const headers = { Origin: origin, "X-Vermetris-CSRF": (await login.json()).csrf_token };

  async function post(pfad: string, data: Record<string, unknown>) {
    const antwort = await page.request.post("/api" + pfad, { headers, data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  }

  const alt = "TEST-AE Alter Objektname";
  const neu = "TEST-AE Bestätigter Objektname";
  const haus = await post("/immobilien/", { name: alt, adresse: "TEST-AE Adresse" });
  const fremdesHaus = await post("/immobilien/", { name: "TEST-AE Fremdes Objekt", adresse: "TEST-AE Fremd" });
  const einheit = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-AE Wohnung" });
  const fremdeEinheit = await post("/einheiten/", { immobilie_id: fremdesHaus.id, typ: "Wohnung", bezeichnung: "TEST-AE Fremde Wohnung" });
  const belegAntwort = await page.request.post("/api/dokumente", {
    headers,
    multipart: { objekt_typ: "immobilie", objekt_id: String(haus.id), kategorie: "protokoll", dokument_datum: heute,
      datei: { name: "TEST-AE Beleg.pdf", mimeType: "application/pdf",
        buffer: Buffer.from("%PDF-1.4\n% TEST-AE Beleg\n%%EOF\n") } },
  });
  expect(belegAntwort.status()).toBe(201);
  const beleg = (await belegAntwort.json()).id as number;
  const freigabe = { von: heute, bis: heute, grundlage: "TEST-Beschluss geprüft", objektweiter_inhalt_geprueft: true };
  await post(`/dokumente/${beleg}/freigabe`, freigabe);

  const kontexte: BrowserContext[] = [];
  async function eigentuemer(kennung: string, betroffen: boolean) {
    const name = "TEST-AE Person " + kennung;
    const person = await post("/eigentum/eigentuemer", { name });
    await post("/eigentum/anteile", {
      einheit_ids: [betroffen ? einheit.id : fremdeEinheit.id],
      eigentuemer_id: person.id, anteil: betroffen ? "1/2" : "1", gueltig_ab: heute,
    });
    const benutzer = "TEST-AE-Konto-" + kennung;
    const konto = await post("/benutzer", { login: benutzer, anzeigename: benutzer, rolle: "eigentuemer" });
    await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, { eigentuemer_id: person.id, gueltig_ab: heute });
    const context = await browser.newContext({ baseURL, extraHTTPHeaders: quelle });
    kontexte.push(context);
    const passwort = "TEST-Passwort-lang-genug-AE-Browser";
    const reset = await context.request.post("/api/auth/ruecksetzung", { headers: { Origin: origin }, data: { token: konto.token, neues_passwort: passwort } });
    expect(reset.status()).toBe(204);
    return { browserseite: await context.newPage(), benutzer, name, passwort, person: person.id };
  }

  try {
    const a = await eigentuemer("A", true);
    const b = await eigentuemer("B", true);
    const c = await eigentuemer("C", false);
    const vor = await post(`/immobilien/${haus.id}/aenderungen`, { beleg_id: beleg, daten: { name: neu } });
    const pfad = `/aenderungen/${vor.id}`;
    const offen = "Änderungen warten auf deine Bestätigung";

    await anmelden(c.browserseite, c.benutzer, c.passwort);
    await expect(c.browserseite.getByText(offen, { exact: true })).toHaveCount(0);
    await c.browserseite.goto(pfad);
    await expect(c.browserseite.getByText("Seite nicht gefunden", { exact: true })).toBeVisible();
    expect((await c.browserseite.request.get(`/api/dokumente/${beleg}/datei`)).status()).toBe(404);

    await page.goto(pfad);
    await expect(page.getByText("0 von 2 bestätigt")).toBeVisible();
    await expect(page.getByRole("button", { name: /Für .* bestätigen/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Vorschlag widerrufen" })).toBeVisible();

    async function bestaetigen(konto: typeof a) {
      const seite = konto.browserseite;
      await seite.getByRole("link", { name: "Meine offenen Bestätigungen ansehen" }).click();
      await seite.getByRole("link", { name: `Objektstammdaten #${vor.id}` }).click();
      await expect(seite.getByRole("row", { name: /Objektname/ })).toContainText(alt);
      await expect(seite.getByRole("row", { name: /Objektname/ })).toContainText(neu);
      const belegLink = seite.getByRole("link", { name: "Beleg öffnen", exact: true });
      const datei = await seite.request.get((await belegLink.getAttribute("href"))!);
      expect(datei.status()).toBe(200);
      expect((await datei.body()).subarray(0, 4).toString()).toBe("%PDF");
      const pdf = await seite.request.get((await seite.getByRole("link", { name: "Objektbericht als PDF" }).getAttribute("href"))!);
      expect(pdf.status()).toBe(200);
      expect(pdf.headers()["content-type"]).toContain("application/pdf");
      const ausloeser = seite.getByRole("button", { name: `Für ${konto.name} bestätigen` });
      await ausloeser.focus();
      await seite.keyboard.press("Enter");
      const dialog = seite.getByRole("dialog", { name: "Änderung bestätigen" });
      await expect(dialog.getByText(vor.version, { exact: true })).toBeVisible();
      const dialogBeleg = dialog.getByRole("link", { name: "Beleg öffnen" });
      await expect(dialogBeleg).toBeFocused();
      await seite.keyboard.press("Tab");
      await expect(dialog.getByRole("button", { name: "Abbrechen" })).toBeFocused();
      await seite.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);
      await expect(ausloeser).toBeFocused();
      await seite.keyboard.press("Enter");
      await expect(dialogBeleg).toBeFocused();
      await seite.keyboard.press("Tab");
      await seite.keyboard.press("Tab");
      await expect(dialog.getByRole("button", { name: "Version bestätigen" })).toBeFocused();
      const gesendet = seite.waitForRequest((r) => r.method() === "POST" && r.url().endsWith(`/api/objektaenderungen/${vor.id}/bestaetigen`));
      await seite.keyboard.press("Enter");
      expect((await gesendet).postDataJSON()).toEqual({ version: vor.version, eigentuemer_id: konto.person });
    }

    await anmelden(a.browserseite, a.benutzer, a.passwort);
    await expect(a.browserseite.getByText(offen, { exact: true })).toBeVisible();
    await bestaetigen(a);
    await expect(a.browserseite.getByText("Deine Bestätigung wurde gespeichert.")).toBeVisible();
    await expect(a.browserseite.getByText(offen, { exact: true })).toHaveCount(0);
    expect((await (await a.browserseite.request.get(`/api/immobilien/${haus.id}`)).json()).name).toBe(alt);
    await page.reload();
    await expect(page.getByText("1 von 2 bestätigt")).toBeVisible();

    await anmelden(b.browserseite, b.benutzer, b.passwort);
    // Thema wechseln über die Befehlspalette (Fußzeilen-Knopf entfällt beim Menü-Aufräumen)
    await b.browserseite.keyboard.press("Control+k");
    await b.browserseite.getByRole("option", { name: /Dunkles Design/ }).click();
    await expect(b.browserseite.locator('[data-theme="dunkel"]').getByText(offen, { exact: true })).toBeVisible();
    await bestaetigen(b);
    await expect(b.browserseite.getByText("Die Änderung ist wirksam.")).toBeVisible();
    await expect(b.browserseite.getByRole("heading", { name: "Wirksam", exact: true })).toBeVisible();
    expect((await (await b.browserseite.request.get(`/api/immobilien/${haus.id}`)).json()).name).toBe(neu);

    const altEntwurf = await post(`/immobilien/${haus.id}/aenderungen`, { beleg_id: beleg, daten: { name: "TEST-AE Veralteter Entwurf" } });
    await a.browserseite.goto(`/aenderungen/${altEntwurf.id}`);
    await a.browserseite.getByRole("button", { name: `Für ${a.name} bestätigen` }).click();
    const belegtWiderrufen = await page.request.post(`/api/dokumente/${beleg}/freigabe/widerrufen`, { headers });
    expect(belegtWiderrufen.status()).toBe(204);
    const dialog = a.browserseite.getByRole("dialog", { name: "Änderung bestätigen" });
    await dialog.getByRole("button", { name: "Version bestätigen" }).click();
    await expect(dialog.getByText(/Vorschlag ist veraltet/)).toBeVisible();
    await dialog.getByRole("button", { name: "Vorschlag neu laden" }).click();
    await expect(a.browserseite.getByText("Seite nicht gefunden", { exact: true })).toBeVisible();
    expect((await (await a.browserseite.request.get(`/api/immobilien/${haus.id}`)).json()).name).toBe(neu);

    await post(`/dokumente/${beleg}/freigabe`, freigabe);
    const rueckzug = await post(`/immobilien/${haus.id}/aenderungen`, { beleg_id: beleg, daten: { name: "TEST-AE Zurückgezogen" } });
    await page.goto(`/aenderungen/${rueckzug.id}`);
    await page.getByRole("button", { name: "Vorschlag widerrufen" }).click();
    await page.getByRole("dialog", { name: "Vorschlag widerrufen" }).getByRole("button", { name: "Widerrufen", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Widerrufen", exact: true })).toBeVisible();
  } finally {
    await Promise.all(kontexte.map((context) => context.close()));
  }
});
