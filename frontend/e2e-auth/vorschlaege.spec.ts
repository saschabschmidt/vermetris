import { expect, test } from "@playwright/test";
import type { BrowserContext } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.54" };
test.use({ extraHTTPHeaders: quelle });

test("Admins geben einen Beleg frei und Eigentümer erfassen Änderungen aus den Fachansichten", async ({ page, browser, baseURL }) => {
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

  const haus = await post("/immobilien/", { name: "TEST-Vorschlag Haus", adresse: "TEST-Vorschlag Adresse" });
  const fremd = await post("/immobilien/", { name: "TEST-Vorschlag Fremdobjekt", adresse: "TEST-Vorschlag Fremd" });
  const einheit = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-Vorschlag Einheit" });
  const zweite = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-Vorschlag Einheit 2" });
  const kontexte: BrowserContext[] = [];
  async function eigentuemer(kennung: string, einheiten: number[], anteil: string) {
    const name = "TEST-Vorschlag Person " + kennung;
    const person = await post("/eigentum/eigentuemer", { name });
    await post("/eigentum/anteile", { einheit_ids: einheiten, eigentuemer_id: person.id, anteil, gueltig_ab: heute });
    const konto = await post("/benutzer", { login: name.replaceAll(" ", "-"), anzeigename: name, rolle: "eigentuemer" });
    await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, { eigentuemer_id: person.id, gueltig_ab: heute });
    const kontext = await browser.newContext({ baseURL, extraHTTPHeaders: quelle });
    kontexte.push(kontext);
    const passwort = "TEST-Vorschlag-Passwort-lang-genug";
    const reset = await kontext.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: origin }, data: { token: konto.token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);
    const login = await kontext.request.post("/api/auth/login", { data: { benutzername: name.replaceAll(" ", "-"), passwort } });
    expect(login.ok()).toBeTruthy();
    return { seite: await kontext.newPage(), name, id: person.id };
  }

  try {
    const beideEinheiten = [einheit.id, zweite.id];
    const erwerb = await post("/erwerbe", { datum: heute, kaufpreis: 200000, einheit_ids: beideEinheiten });
    const a = await eigentuemer("A", beideEinheiten, "1/2");
    const b = await eigentuemer("B", beideEinheiten, "1/4");
    const c = await eigentuemer("Teil", [einheit.id], "1/4");
    await c.seite.goto(`/objekte/${haus.id}`);
    await expect(c.seite.getByRole("heading", { name: haus.name })).toBeVisible();
    await expect(c.seite.getByRole("link", { name: "Änderung vorschlagen" })).toHaveCount(0);
    await c.seite.goto(`/aenderungen/neu?objekt=${haus.id}`);
    await expect(c.seite.getByText(/an allen Einheiten beteiligt/)).toBeVisible();
    await c.seite.goto(`/aenderungen/neu?objekt=${fremd.id}`);
    await expect(c.seite.getByText("Seite nicht gefunden", { exact: true })).toBeVisible();

    await page.goto(`/objekte/${haus.id}`);
    await page.getByRole("link", { name: "Änderung vorschlagen" }).click();
    await expect(page.getByRole("button", { name: "Vorschlag erfassen" })).toBeDisabled();
    await page.getByRole("button", { name: "Beleg vorbereiten" }).click();
    await page.getByLabel("Datei für den Beleg").setInputFiles({
      name: "TEST-Vorschlag Beleg.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% TEST-Vorschlag\n%%EOF\n"),
    });
    const hochgeladen = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/dokumente"));
    await page.getByRole("button", { name: "Beleg hochladen", exact: true }).click();
    const dokument = await (await hochgeladen).json();
    await expect(page.getByLabel("Beleg zur Freigabe")).toHaveValue(String(dokument.id));
    expect((await a.seite.request.get(`/api/dokumente/${dokument.id}/datei`)).status()).toBe(404);
    await page.getByLabel("Grundlage der Freigabe").fill("TEST-Beschluss geprüft");
    await page.getByRole("button", { name: "Objektbeleg freigeben", exact: true }).click();
    expect((await a.seite.request.get(`/api/dokumente/${dokument.id}/datei`)).status()).toBe(404);
    await page.getByRole("checkbox", { name: /Inhalt und Dateiname/ }).check();
    const freigabe = page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith(`/api/dokumente/${dokument.id}/freigabe`));
    await page.getByRole("button", { name: "Objektbeleg freigeben", exact: true }).click();
    expect((await freigabe).postDataJSON()).toEqual({
      von: heute, bis: heute, grundlage: "TEST-Beschluss geprüft", objektweiter_inhalt_geprueft: true, nur_erstfreigabe: true,
    });
    await expect(page.getByLabel("Freigegebener Objektbeleg")).toHaveValue(String(dokument.id));
    const alt = haus.name;
    const neu = "TEST-Vorschlag Neuer Objektname";
    await page.getByLabel("Objektname").fill(neu);
    await page.getByRole("button", { name: "Vorschlag erfassen" }).click();
    await expect(page.getByText("0 von 3 bestätigt")).toBeVisible();
    await expect(page.getByRole("row", { name: /Objektname/ })).toContainText(neu);
    expect((await (await page.request.get(`/api/immobilien/${haus.id}`)).json()).name).toBe(alt);

    await a.seite.goto("/finanzierung");
    await a.seite.getByRole("link", { name: "Darlehensvorschlag erfassen" }).click();
    await a.seite.getByLabel("Objekt", { exact: true }).selectOption(String(haus.id));
    await expect(a.seite.getByLabel("Vorschlag im Namen von").locator("option")).toHaveText(["Person wählen", a.name]);
    await expect(a.seite.getByRole("button", { name: "Beleg vorbereiten" })).toHaveCount(0);
    await a.seite.getByLabel("Freigegebener Objektbeleg").selectOption(String(dokument.id));
    await a.seite.getByLabel("Kreditgeber").fill("TEST-Vorschlag Bank");
    await a.seite.getByLabel("Darlehensbetrag (€)", { exact: true }).fill("120000,00");
    await a.seite.getByLabel("Rate je Monat (€)", { exact: true }).fill("725,90");
    await a.seite.getByLabel("Zinssatz (% p. a.)", { exact: true }).fill("3,9512");
    await a.seite.getByLabel("Auszahlung", { exact: true }).fill(heute);
    const beantragt = a.seite.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/finanzierung/darlehen/vorschlaege"));
    await a.seite.getByRole("button", { name: "Vorschlag erfassen" }).click();
    const antwort = await beantragt;
    expect(antwort.status(), await antwort.text()).toBe(201);
    expect(antwort.request().postDataJSON()).toMatchObject({
      beleg_id: dokument.id, eigentuemer_id: a.id, daten: { einheit_ids: beideEinheiten, rate: 725.90, zinssatz: 3.9512 },
    });
    const vorschlag = await antwort.json();
    await expect(a.seite.getByRole("heading", { name: "Unbestätigt", exact: true })).toBeVisible();
    const darlehen = async () => (await (await page.request.get("/api/finanzierung/darlehen")).json())
      .filter((d: { immobilie_id: number }) => d.immobilie_id === haus.id);
    expect(await darlehen()).toEqual([]);

    for (const konto of [b, c]) {
      await konto.seite.goto(`/aenderungen/${vorschlag.id}`);
      await konto.seite.getByRole("button", { name: `Für ${konto.name} bestätigen` }).click();
      await konto.seite.getByRole("dialog", { name: "Änderung bestätigen" }).getByRole("button", { name: "Version bestätigen" }).click();
      await expect(konto.seite.getByText(konto === b ? "Deine Bestätigung wurde gespeichert." : "Die Änderung ist wirksam.")).toBeVisible();
    }
    expect(await darlehen()).toEqual([expect.objectContaining({ kreditgeber: "TEST-Vorschlag Bank", einheit_ids: beideEinheiten, rate: 725.90 })]);
    const [kredit] = await darlehen();

    await a.seite.goto(`/aenderungen/neu?objekt=${haus.id}&art=finanzierung&darlehen=${kredit.id}`);
    await expect(a.seite.getByLabel("Gemeinsames Darlehen", { exact: true })).toHaveValue(String(kredit.id));
    await a.seite.getByLabel("Freigegebener Objektbeleg").selectOption(String(dokument.id));
    await a.seite.getByLabel("Basiszinssatz (% p. a.)", { exact: true }).fill("3,75");
    await a.seite.getByLabel("Basisrate (€)", { exact: true }).fill("711,27");
    await a.seite.getByRole("checkbox", { name: "Laufende und künftige Zinsperioden bearbeiten" }).check();
    await a.seite.getByRole("button", { name: "Zinsperiode hinzufügen" }).click();
    await a.seite.getByLabel("Ende der Zinsperiode").fill(heute.slice(0, 4) + "-12-31");
    await a.seite.getByLabel("Zinssatz der Periode (% p. a.)").fill("3,456");
    const konditionen = a.seite.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith(`/finanzierung/darlehen/${kredit.id}/aenderungen`));
    await a.seite.getByRole("button", { name: "Vorschlag erfassen" }).click();
    const konditionsantwort = await konditionen;
    expect(konditionsantwort.status(), await konditionsantwort.text()).toBe(201);
    expect(konditionsantwort.request().postDataJSON().daten).toMatchObject({ zinssatz: 3.75, rate: 711.27, zinsperioden: [{ beginn: heute, zinssatz: 3.456 }] });
    await a.seite.getByRole("button", { name: "Vorschlag widerrufen" }).click();
    await a.seite.getByRole("dialog", { name: "Vorschlag widerrufen" }).getByRole("button", { name: "Widerrufen", exact: true }).click();
    await expect(a.seite.getByRole("heading", { name: "Widerrufen", exact: true })).toBeVisible();

    await page.goto("/finanzierung");
    await page.getByRole("button", { name: /TEST-Vorschlag Bank/ }).click();
    const auszahlungen = page.getByRole("region", { name: "Auszahlungen", exact: true });
    await expect(auszahlungen.getByRole("link", { name: "Auszahlungen vorschlagen" })).toBeVisible();
    await expect(auszahlungen.getByRole("button", { name: "Auszahlung erfassen" })).toHaveCount(0);

    await a.seite.goto("/finanzierung");
    await a.seite.getByRole("button", { name: "Auszahlungen ansehen" }).click();
    await expect(a.seite.getByText("Keine Auszahlungen für deinen Eigentumszeitraum freigegeben.")).toBeVisible();
    await a.seite.getByRole("link", { name: "Auszahlungen vorschlagen" }).click();
    await expect(a.seite.getByLabel("Vorgang")).toHaveValue("auszahlungen");
    await a.seite.getByLabel("Freigegebener Objektbeleg").selectOption(String(dokument.id));
    await expect(a.seite.getByLabel("Interne Notiz")).toHaveCount(0);
    for (const [i, betrag] of ["30000,00", "70000,00"].entries()) {
      await a.seite.getByRole("button", { name: "Auszahlung hinzufügen" }).click();
      const tranche = a.seite.getByRole("group", { name: `Auszahlung ${i + 1}`, exact: true });
      await tranche.getByLabel("Valutadatum").fill(heute);
      await tranche.getByLabel("Auszahlungsbetrag (€)").fill(betrag);
    }
    const pfad = `/api/finanzierung/darlehen/${kredit.id}/auszahlungen`;
    await a.seite.getByRole("button", { name: "Vorschlag erfassen" }).click();
    await expect(a.seite.getByRole("heading", { name: "Unbestätigt", exact: true })).toBeVisible();
    const vorschlagsurl = a.seite.url();
    const zahlen = a.seite.getByRole("row", { name: /Auszahlungen/ });
    await expect(zahlen).toContainText("30.000,00");
    await expect(zahlen).toContainText("70.000,00");
    expect(await (await page.request.get(pfad)).json()).toEqual([]);
    for (const konto of [b, c]) {
      await konto.seite.goto(vorschlagsurl);
      await konto.seite.getByRole("button", { name: `Für ${konto.name} bestätigen` }).click();
      await konto.seite.getByRole("dialog", { name: "Änderung bestätigen" }).getByRole("button", { name: "Version bestätigen" }).click();
      await expect(konto.seite.getByText(konto === b ? "Deine Bestätigung wurde gespeichert." : "Die Änderung ist wirksam.")).toBeVisible();
    }
    expect(await (await page.request.get(pfad)).json()).toMatchObject([{ betrag: 30000 }, { betrag: 70000 }]);
    await a.seite.goto("/finanzierung");
    await a.seite.getByRole("button", { name: "Auszahlungen ansehen" }).click();
    await expect(a.seite.getByText("30.000,00 €")).toBeVisible();
    await expect(a.seite.getByText("70.000,00 €")).toBeVisible();

    for (const [vorgang, daten] of [["erwerb", { erwerb_id: erwerb.id }], ["abloesung", { abgeloest_am: heute }]] as const) {
      await page.goto(`/aenderungen/neu?objekt=${haus.id}&art=finanzierung&darlehen=${kredit.id}`);
      await page.getByLabel("Vorgang").selectOption(vorgang);
      await page.getByLabel("Freigegebener Objektbeleg").selectOption(String(dokument.id));
      if (vorgang === "erwerb") {
        await page.getByLabel("Zielerwerb").selectOption(String(erwerb.id));
      } else {
        await page.getByLabel("Ablösedatum").fill(heute);
      }
      const erfasst = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith(`/finanzierung/darlehen/${kredit.id}/aenderungen`));
      await page.getByRole("button", { name: "Vorschlag erfassen" }).click();
      const erfasstAntwort = await erfasst;
      expect(erfasstAntwort.status(), await erfasstAntwort.text()).toBe(201);
      expect(erfasstAntwort.request().postDataJSON().daten).toEqual(daten);
      await page.getByRole("button", { name: "Vorschlag widerrufen" }).click();
      await page.getByRole("dialog", { name: "Vorschlag widerrufen" }).getByRole("button", { name: "Widerrufen", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Widerrufen", exact: true })).toBeVisible();
    }
  } finally {
    await Promise.all(kontexte.map((kontext) => kontext.close()));
  }
});
