import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

test("Eigentümer finden Bestand und verlieren den Zugriff auf einen bereits sichtbaren Treffer", async ({
  page, playwright, baseURL,
}) => {
  const admin = await playwright.request.newContext({ baseURL });
  try {
    const login = await admin.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
    expect(login.ok()).toBeTruthy();
    const headers = { "X-Vermetris-CSRF": (await login.json()).csrf_token, Origin: new URL(baseURL!).origin };
    async function post(pfad: string, data: Record<string, unknown>) {
      const antwort = await admin.post(`/api${pfad}`, { data, headers });
      expect(antwort.ok()).toBeTruthy();
      return antwort.json();
    }

    const haus = await post("/immobilien/", { name: "TEST-Suchbestand Süd", adresse: "TEST-Überweg 2" });
    const fremd = await post("/immobilien/", { name: "TEST-Suchbestand Außen", adresse: "TEST-Fremd-Adresse" });
    const fremdeEinheit = await post("/einheiten/", { immobilie_id: fremd.id, typ: "Wohnung", bezeichnung: "TEST-Fremd-Wohnung" });
    const einheit = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: "TEST-EG-Wohnung" });
    for (const [objekt, betrag] of [[haus.id, 88.31], [fremd.id, 771.29]]) {
      const ruecklage = await post("/ruecklagen", {
        immobilie_id: objekt, name: "TEST-Rücklage", beginn: "2025-06-01", anfangsbestand: 5200,
      });
      await post(`/ruecklagen/${ruecklage.id}/bewegungen`, {
        datum: "2025-06-07", typ: "einlage", betrag, notiz: "TEST-Interne-Rücklagennotiz",
      });
    }
    for (const [objekt, id, betrag] of [[haus.id, einheit.id, 123456], [fremd.id, fremdeEinheit.id, 987654]]) {
      await post("/bewertungen", {
        immobilie_id: objekt, einheit_id: id, datum: "2025-06-12", methode: "gutachten", betrag,
        quelle: "TEST-Interne-Bewertungsquelle", notizen: "TEST-Interne-Bewertungsnotiz",
      });
    }
    for (const [objekt, id, rate, betrag] of [[haus.id, einheit.id, 234.56, 130.27], [fremd.id, fremdeEinheit.id, 876.54, 726.81]]) {
      const darlehen = await post("/finanzierung/darlehen", {
        immobilie_id: objekt, einheit_ids: [id], kreditgeber: "TEST-Interner-Kreditgeber", ursprungsbetrag: 50000,
        laufzeit_beginn: "2025-01-01", zinssatz: 3.25, rate,
      });
      const zahlung = await post(`/finanzierung/darlehen/${darlehen.id}/ist-zahlungen`, {
        datum: "2025-06-15", betrag, notiz: "TEST-Interner-Zahlungstext",
      });
      const freigabe = await admin.post(`/api/finanzierung/ist-zahlungen/${zahlung.id}/eigentuemer-freigabe`, {
        headers, data: { einheit_ids: [id], grundlage: "TEST-Geprüfter-Beleg" },
      });
      expect(freigabe.status()).toBe(204);
    }
    const person = await post("/eigentum/eigentuemer", { name: "TEST-Suche Eigentümer" });
    await post("/eigentum/anteile", {
      einheit_ids: [einheit.id], eigentuemer_id: person.id, anteil: "1", gueltig_ab: "2025-01-01",
    });
    const belegInhalt = Buffer.from("%PDF-1.4\n% TEST-Beleg für die Abnahme\n%%EOF\n");
    const beleg = await admin.post("/api/dokumente", {
      headers,
      multipart: {
        objekt_typ: "einheit", objekt_id: String(einheit.id), kategorie: "protokoll", dokument_datum: "2025-06-12",
        datei: { name: "TEST-Abnahmeprotokoll.pdf", mimeType: "application/pdf", buffer: belegInhalt },
      },
    });
    expect(beleg.status()).toBe(201);
    const dokumentId = (await beleg.json()).id;
    await post(`/dokumente/${dokumentId}/freigabe`, {
      von: "2025-06-12", bis: "2025-06-12", grundlage: "TEST-Belegprüfung",
    });
    const dateipfad = `/api/dokumente/${dokumentId}/datei`;
    const mietvertraege: number[] = [];
    for (const [id, betrag] of [[einheit.id, 780], [fremdeEinheit.id, 923]]) {
      const mieter = await post("/miete/mieter", { vorname: "TEST-Mieter", nachname: "TEST-Historie" });
      const vertrag = await post("/miete/vertraege", {
        einheit_id: id, mieter_id: mieter.id, startdatum: "2025-06-01", enddatum: "2025-06-30",
        erste_kondition: { kaltmiete: betrag },
      });
      mietvertraege.push(vertrag.id);
      await post("/miete/zahlungen", {
        mietvertrag_id: vertrag.id, datum: "2025-06-10", betrag, status: "bezahlt", nach_vorschlag_zuordnen: true,
      });
    }
    for (const [objekt, id, betrag] of [[haus.id, einheit.id, 123.45], [fremd.id, fremdeEinheit.id, 987.65]]) {
      await post("/ausgaben", {
        immobilie_id: objekt, einheit_id: id, datum: "2025-06-05", bezahlt_am: "2025-06-15",
        positionen: [{ kategorie: "instandhaltung", betrag }],
      });
    }
    const benutzername = "TEST-Suche-Eigentümer";
    const konto = await post("/benutzer", { login: benutzername, anzeigename: benutzername, rolle: "eigentuemer" });
    const zuordnung = await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, {
      eigentuemer_id: person.id, gueltig_ab: "2025-01-01",
    });
    const passwort = "TEST-Suche-Eigentümer-Passwort";
    const reset = await page.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: headers.Origin }, data: { token: konto.token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);

    await page.goto("/");
    await page.getByLabel("Benutzername").fill(benutzername);
    await page.getByLabel("Passwort").fill(passwort);
    await page.getByRole("button", { name: "Anmelden" }).click();
    await expect(page.getByRole("heading", { name: "Objekte", exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Bankumsätze", exact: true })).toHaveCount(0);
    const zahlen = page.getByRole("region", { name: "Bestandszahlen" });
    await expect(zahlen.getByText("1", { exact: true })).toHaveCount(2);
    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: "Bestand als CSV" }).click();
    const csv = await download;
    expect(csv.suggestedFilename()).toBe("vermetris_bestand.csv");
    const inhalt = await readFile((await csv.path())!, "utf8");
    expect(inhalt).toContain("TEST-Suchbestand Süd");
    expect(inhalt).toContain("TEST-EG-Wohnung");
    expect(inhalt).toContain("Freigegebener Bestand");
    expect(inhalt).not.toContain("TEST-Suchbestand Außen");

    await page.getByRole("link", { name: "Mietauswertung", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Mietauswertung" })).toBeVisible();
    await page.getByLabel("Von", { exact: true }).fill("2025-06-01");
    await page.getByLabel("Bis", { exact: true }).fill("2025-06-30");
    await page.getByRole("button", { name: "Anzeigen" }).click();
    await expect(page.getByText(/780,00\s*€/)).toHaveCount(2);
    await expect(page.getByText(/923,00\s*€/)).toHaveCount(0);
    const mietDownload = page.waitForEvent("download");
    await page.getByRole("link", { name: "Mietauswertung als CSV" }).click();
    const mietCsv = await mietDownload;
    expect(mietCsv.suggestedFilename()).toBe("vermetris_mietauswertung.csv");
    const mietInhalt = await readFile((await mietCsv.path())!, "utf8");
    expect(mietInhalt).toContain("2025-06-01;2025-06-30;1;780,00;Freigegebene Mietkontopositionen");
    expect(mietInhalt).not.toContain("923,00");

    const [eigenerVertrag, fremderVertrag] = mietvertraege;
    await page.getByRole("link", { name: "Mietkonten ansehen" }).click();
    await expect(page.getByRole("heading", { name: "Freigegebene Mietkonten" })).toBeVisible();
    await expect(page.getByRole("link", { name: `Mietkonto ${fremderVertrag}`, exact: true })).toHaveCount(0);
    await page.getByRole("link", { name: `Mietkonto ${eigenerVertrag}`, exact: true }).click();
    await expect(page.getByRole("heading", { name: `Mietkonto ${eigenerVertrag}`, exact: true })).toBeVisible();
    await expect(page.getByText(/01\.06\.2025 bis 30\.06\.2025/).first()).toBeVisible();
    const kontoTabellen = page.getByRole("table");
    await expect(kontoTabellen.getByText(/780,00\s*€/)).toHaveCount(2);
    await expect(kontoTabellen.getByText(/923,00|TEST-Historie/)).toHaveCount(0);
    const kontoDownload = page.waitForEvent("download");
    await page.getByRole("link", { name: "Mietkonto als CSV" }).click();
    const kontoCsv = await kontoDownload;
    expect(kontoCsv.suggestedFilename()).toBe(`mietkonto_${eigenerVertrag}.csv`);
    const kontoInhalt = await readFile((await kontoCsv.path())!, "utf8");
    expect(kontoInhalt).toContain("2025-06-10;780,00");
    expect(kontoInhalt).not.toContain("923,00");
    await page.getByRole("link", { name: "Zu den Mietkonten" }).click();
    await page.getByRole("link", { name: "Zur Mietauswertung" }).click();
    await expect(page.getByLabel("Von", { exact: true })).toHaveValue("2025-06-01");
    await expect(page.getByLabel("Bis", { exact: true })).toHaveValue("2025-06-30");
    await page.goto(`/mieten/mietkonten/${fremderVertrag}?von=2025-06-01&bis=2025-06-30`);
    await expect(page.getByText("Mietkonto nicht gefunden", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Mietkonto als CSV" })).toHaveCount(0);

    await page.getByRole("link", { name: "Ausgabenauswertung", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Ausgabenauswertung" })).toBeVisible();
    await page.getByLabel("Von", { exact: true }).fill("2025-06-01");
    await page.getByLabel("Bis", { exact: true }).fill("2025-06-30");
    await page.getByRole("button", { name: "Anzeigen" }).click();
    await expect(page.getByText(/123,45\s*€/)).toHaveCount(2);
    await expect(page.getByText(/987,65\s*€/)).toHaveCount(0);
    const ausgabenpositionen = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Grundkategorie" }) });
    await expect(ausgabenpositionen.getByText("Instandhaltung und Reparaturen")).toBeVisible();
    await expect(ausgabenpositionen.getByText("TEST-EG-Wohnung", { exact: true })).toBeVisible();
    const ausgabenDownload = page.waitForEvent("download");
    await page.getByRole("link", { name: "Ausgabenauswertung als CSV" }).click();
    const ausgabenCsv = await ausgabenDownload;
    expect(ausgabenCsv.suggestedFilename()).toBe("vermetris_ausgabenauswertung.csv");
    const ausgabenInhalt = await readFile((await ausgabenCsv.path())!, "utf8");
    expect(ausgabenInhalt).toContain("2025-06-01;2025-06-30;1;123,45;Freigegebene bezahlte Ausgabenpositionen");
    expect(ausgabenInhalt).not.toContain("987,65");

    await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Finanzierung", exact: true })).toBeVisible();
    const finanzen = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Basisrate" }) });
    await expect(finanzen.getByText(/234,56\s*€/)).toBeVisible();
    await expect(finanzen.getByText(/876,54|TEST-Interner-Kreditgeber/)).toHaveCount(0);
    await expect(finanzen.getByRole("link", { name: "TEST-Suchbestand Süd" })).toHaveAttribute("href", `/objekte/${haus.id}`);
    await page.getByLabel("Von", { exact: true }).fill("2025-06-01");
    await page.getByLabel("Bis", { exact: true }).fill("2025-06-30");
    await page.getByRole("button", { name: "Anzeigen" }).click();
    const zahlungen = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Zahlungstag" }) });
    await expect(zahlungen.getByText(/130,27\s*€/)).toBeVisible();
    await expect(zahlungen.getByText(/726,81|TEST-Interner-Zahlungstext/)).toHaveCount(0);
    const bewertungen = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Bewertungsdatum" }) });
    await expect(bewertungen.getByText(/123\.456,00\s*€/)).toBeVisible();
    await expect(bewertungen.getByText("TEST-EG-Wohnung", { exact: true })).toBeVisible();
    await expect(bewertungen.getByText(/987\.654|TEST-Interne-Bewertungs/)).toHaveCount(0);
    const ruecklagen = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Bewegungsdatum" }) });
    await expect(ruecklagen.getByText(/88,31\s*€/)).toBeVisible();
    await expect(ruecklagen.getByText("Einlage", { exact: true })).toBeVisible();
    await expect(ruecklagen.getByText(/771,29|TEST-Interne-Rücklagennotiz|5\.200/)).toHaveCount(0);

    await page.keyboard.press("Control+k");
    const palette = page.getByRole("dialog", { name: "Befehlspalette" });
    await expect(palette.getByRole("button", { name: /Einstellungen/ })).toHaveCount(0);
    const suche = palette.getByRole("textbox", { name: "Suche" });
    await suche.fill("TEST-Suchbestand");
    await expect(palette.getByRole("button", { name: /TEST-Suchbestand Süd/ }).first()).toBeVisible();
    await expect(palette.getByRole("button", { name: /TEST-Suchbestand Außen|TEST-Fremd-Wohnung/ })).toHaveCount(0);
    await suche.fill("TEST-EG-Wohnung");
    await expect(palette.getByRole("button", { name: /TEST-EG-Wohnung/ })).toBeVisible();
    await suche.press("Enter");
    await expect(page).toHaveURL(`/einheiten/${einheit.id}`);
    await expect(page.getByRole("heading", { name: /TEST-EG-Wohnung/, level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "Einheit bearbeiten" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Mietverträge" })).toHaveCount(0);
    await page.goto(`/einheiten/${fremdeEinheit.id}`);
    await expect(page.getByText("Einheit nicht gefunden", { exact: true })).toBeVisible();
    await page.goto(`/einheiten/${einheit.id}`);
    await page.getByRole("link", { name: "TEST-Suchbestand Süd", exact: true }).click();
    await expect(page.getByRole("heading", { name: "TEST-Suchbestand Süd" })).toBeVisible();
    await expect(page.getByRole("link", { name: "TEST-EG-Wohnung", exact: true })).toHaveAttribute("href", `/einheiten/${einheit.id}`);
    const objektbericht = page.getByRole("link", { name: "Objektbericht als PDF" });
    const berichtspfad = `/api/reports/immobilien/${haus.id}/bank`;
    await expect(objektbericht).toHaveAttribute("href", berichtspfad);
    const pdf = await page.request.get(berichtspfad);
    expect(pdf.headers()["content-type"]).toContain("application/pdf");
    expect(pdf.headers()["content-disposition"]).toContain("vermetris_objektbericht.pdf");
    expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");
    expect((await page.request.get(`/api/reports/immobilien/${fremd.id}/bank`)).status()).toBe(404);
    const eigeneDatei = await page.request.get(dateipfad);
    expect(eigeneDatei.status()).toBe(200);
    expect(await eigeneDatei.body()).toEqual(belegInhalt);

    await page.keyboard.press("Control+k");
    await suche.fill("TEST-EG-Wohnung");
    const treffer = palette.getByRole("button", { name: /TEST-EG-Wohnung/ });
    await expect(treffer).toBeVisible();
    const widerruf = await admin.post(`/api/benutzer/${konto.benutzer_id}/eigentuemer/${zuordnung.id}/widerrufen`, { headers });
    expect(widerruf.status()).toBe(204);
    for (const pfad of [`/api/immobilien/${haus.id}`, dateipfad, "/api/reports/bestand.csv", berichtspfad,
      "/api/finanzierung/eigene-darlehen"]) {
      const antwort = await page.request.get(pfad);
      expect(antwort.status(), pfad).toBe(401);
      expect(antwort.headers()["cache-control"], pfad).toBe("no-store");
      expect(await antwort.json(), pfad).toEqual({ detail: "Anmeldung erforderlich." });
    }
    await treffer.click();
    const neuanmeldung = page.getByRole("dialog", { name: "Sitzung abgelaufen – bitte erneut anmelden" });
    await expect(neuanmeldung).toBeVisible();
    await expect(page).toHaveURL(`/objekte/${haus.id}`);
    await neuanmeldung.getByRole("button", { name: "Abmelden", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
  } finally {
    await admin.dispose();
  }
});
