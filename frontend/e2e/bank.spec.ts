// Bankumsätze: Konto anlegen, CSV mit Vorschau importieren, zuordnen, Wiederholung erkennen.
import { readFile } from "node:fs/promises";
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

const CSV = [
  "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID",
  "05.01.2026;05.01.2026;850,00;EUR;Mieter Beispiel A;;Miete Januar 2026 WE1;E2E-0001",
  "06.01.2026;06.01.2026;-79,50;EUR;Reparatur Beispiel GmbH;;Reparatur R-1;E2E-0002",
  "13.01.2026;13.01.2026;-23,90;EUR;Privater Einkauf;;Privater Vorgang;E2E-0003",
].join("\n");

test("Kontoauszug importieren, zuordnen und Wiederholung erkennen", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Bankumsätze", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Bankumsätze", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "Neues Konto", exact: true }).click();
  const form = page.getByRole("form", { name: "Bankkonto anlegen" });
  await form.getByLabel("Name", { exact: true }).fill("E2E Mietkonto");
  await form.getByLabel("IBAN", { exact: true }).fill("DE02 1203 0000 0000 2020 51");
  await form.getByRole("button", { name: "Konto anlegen" }).click();
  await expect(page.getByRole("list", { name: "Bankkonten" })).toContainText("DE02 •••• 2051");

  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") };
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(datei);
  const vorschau = page.getByRole("group", { name: "Vorschau" });
  await expect(vorschau).toContainText("Umsätze in der Datei");
  await expect(page.getByRole("row").filter({ hasText: "Reparatur Beispiel GmbH" })).toContainText("79,50");
  await page.getByRole("button", { name: "3 Umsätze importieren" }).click();
  await expect(page.getByText("3 Umsätze importiert.")).toBeVisible();
  const mieterUmsatz = page.getByRole("row").filter({
    hasText: "Mieter Beispiel A", has: page.getByRole("button", { name: /^Umsatz vom / }),
  });
  await expect(mieterUmsatz).toContainText("nicht zugeordnet");

  // Miete einem Vertrag zuordnen (Name passt), privaten Umsatz als privat
  const o = await (await request.post("/api/immobilien/", { data: { name: "Bankobjekt E2E", adresse: "Weg 5" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Bank" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Mieter", nachname: "Beispiel A" } })).json();
  const v = await (await request.post("/api/miete/vertraege", { data: { einheit_id: e.id, mieter_id: m.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 853 } } })).json();
  await page.reload();
  await page.getByLabel("Status").selectOption("alle"); // zugeordnete Umsaetze bleiben sichtbar
  await page.getByRole("row").filter({ hasText: "Mieter Beispiel A" }).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await expect(dialog.getByRole("group", { name: "Vorschläge" })).toContainText("Name der Gegenseite enthält eine Vertragspartei");
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("mietzahlung");
  await expect(dialog.getByLabel("Mietvertrag", { exact: true }).locator("option").nth(1)).toContainText("Name passt");
  await dialog.getByLabel("Mietvertrag", { exact: true }).selectOption({ index: 1 });
  await dialog.getByRole("button", { name: "Folgemonat" }).click();
  await expect(dialog.getByLabel("Mietmonat", { exact: true })).toHaveValue("2026-02");
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  const zuordnungen = dialog.getByRole("list", { name: "Zuordnungen" });
  await expect(zuordnungen).toContainText("Feb. 2026");
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Mietmonat ändern" }).click();
  await dialog.getByRole("button", { name: "Buchungsmonat" }).click();
  await dialog.getByRole("button", { name: "Mietmonat speichern" }).click();
  await expect(zuordnungen).toContainText("Jan. 2026");
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "Mieter Beispiel A" })).not.toContainText("nicht zugeordnet");

  await page.getByRole("row").filter({ hasText: "Privater Einkauf" }).getByRole("button", { name: /zuordnen/ }).click();
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("privat");
  await dialog.getByRole("button", { name: "Bestätigen und weiter" }).click();
  await expect(dialog.getByRole("group", { name: "Umsatz" })).toContainText("Reparatur Beispiel GmbH");
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  await expect(page.getByRole("group", { name: "Abgleich" })).toContainText("Umsätze");
  await expect(page.getByRole("link", { name: "Export (CSV)" })).toHaveAttribute("href", /bankumsaetze\/export\.csv/);

  // gleiche Datei noch einmal: nichts Neues
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(datei);
  await expect(page.getByText("Diese Datei wurde für dieses Konto schon importiert.")).toBeVisible();
  await expect(page.getByRole("button", { name: "0 Umsätze importieren" })).toBeVisible();

  await page.goto(`/vertraege/${v.id}?reiter=mietkonto`);
  const forderungen = page.getByRole("region", { name: "Forderungen" });
  await forderungen.getByLabel("Nur offene Monate").check();
  const januar = forderungen.getByRole("group", { name: "Jan. 2026" });
  await januar.getByRole("button", { name: "Rest erlassen" }).click();
  const erlass = page.getByRole("dialog", { name: "Forderung erlassen" });
  await expect(erlass.getByLabel("Erlassbetrag (€)")).toHaveValue("3,00");
  await erlass.getByRole("button", { name: "Erlass speichern" }).click();
  await expect(januar).toBeHidden();
  await forderungen.getByLabel("Nur offene Monate").uncheck();
  const alleMonate = forderungen.getByRole("button", { name: /^Alle \d+ Monate anzeigen$/ });
  if (await alleMonate.isVisible()) await alleMonate.click();
  await expect(januar).toContainText("ausgeglichen");
  await expect(januar).toContainText(/3,00\s€ erlassen/);

  await januar.getByRole("button", { name: "Erlass zurücknehmen" }).click();
  const ruecknahme = page.getByRole("dialog", { name: "Erlass zurücknehmen" });
  const bestaetigen = ruecknahme.getByRole("button", { name: "Rücknahme bestätigen" });
  await expect(bestaetigen).toBeDisabled();
  await ruecknahme.getByLabel("Stornogrund").fill("TEST-Erlass versehentlich erfasst");
  await bestaetigen.click();
  await expect(ruecknahme).toBeHidden();
  await expect(januar.getByRole("button", { name: "Rest erlassen" })).toBeVisible();
});

function csvDatei(name: string, ...zeilen: string[]) {
  return { name, mimeType: "text/csv", buffer: Buffer.from(zeilen.join("\n"), "utf-8") };
}

test("XML und CSV gemeinsam prüfen und mit dateiweisen Entscheidungen importieren", async ({ page, request }) => {
  const response = await request.post("/api/bankkonten", { data: { name: "TEST-Mehrfachimport" } });
  expect(response.ok()).toBeTruthy();
  const konto = await response.json();
  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Mehrfachimport/ }).click();

  const camt053 = "bankumsatz-beispiel-camt053-v02.xml";
  const camt052 = "bankumsatz-beispiel-camt052-v08.xml";
  const csvA = csvDatei("tag-a.csv", "Buchungstag;Betrag;Name;Transaktions-ID",
    "09.01.2026;12,00;TEST-Gegenpartei A;TEST-CSV-A", "09.01.2026;-3,00;TEST-Gegenpartei B;TEST-CSV-B");
  const csvB = csvDatei("tag-b.csv", "Date,Amount,Partner Export,Transaction ID",
    "2026-01-09,-3.00,TEST-Gegenpartei B,TEST-CSV-B", "2026-01-10,5.00,TEST-Gegenpartei C,TEST-CSV-C");
  const xml = await Promise.all([camt053, camt052].map(async (name) => ({
    name, mimeType: "application/xml",
    buffer: await readFile(new URL(`../../docs/testdaten/${name}`, import.meta.url)),
  })));
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles([...xml, csvA, csvB, csvDatei("leer.csv")]);

  const auswahl = page.getByRole("list", { name: "Ausgewählte Kontoauszüge" });
  const datei = (name: string) => auswahl.getByRole("listitem").filter({ hasText: name });
  await expect(datei(camt053)).toContainText("2 neu");
  await expect(datei(camt052)).toContainText("1 fehlerhaft");
  await expect(datei("tag-a.csv")).toContainText("2 neu");
  await expect(datei("tag-b.csv")).toContainText("2 neu");
  await expect(datei("leer.csv").getByRole("alert")).toContainText("Die Datei ist leer.");
  await expect(page.getByRole("button", { name: "5 Dateien importieren" })).toBeDisabled();
  expect(await (await request.get(`/api/bankimporte?bankkonto_id=${konto.id}`)).json()).toEqual([]);

  await page.getByRole("button", { name: "leer.csv aus der Auswahl entfernen" }).click();
  const importieren = page.getByRole("button", { name: "4 Dateien importieren" });
  await expect(importieren).toBeDisabled();
  await datei(camt052).locator("summary").click();
  await datei(camt052).getByRole("checkbox", { name: /fehlerhafte Zeile/ }).check();
  await expect(importieren).toBeEnabled();

  const tagB = datei("tag-b.csv");
  await tagB.locator("summary").first().click();
  await tagB.getByText("Format und Spaltenzuordnung", { exact: false }).click();
  await tagB.getByLabel("Name Gegenseite", { exact: true }).selectOption("Partner Export");
  await expect(importieren).toBeDisabled();
  await tagB.getByRole("button", { name: "Vorschau aktualisieren" }).click();
  await expect(tagB.getByRole("row").filter({ hasText: "TEST-Gegenpartei C" })).toBeVisible();
  await importieren.click();

  await expect(datei(camt053)).toContainText("2 Umsätze importiert.");
  await expect(datei(camt052)).toContainText("1 Umsatz importiert, 1 fehlerhafte Zeile ausgelassen.");
  await expect(datei("tag-a.csv")).toContainText("2 Umsätze importiert.");
  await expect(tagB).toContainText("1 Umsatz importiert, 1 Dublette übersprungen.");
  // Nach dem Import öffnet sich die Sammelprüfung; danach gezielt in der Umsatzliste prüfen. Seitenweit fand
  // der Locator je nach Zeitpunkt auch die noch sichtbare Vorschauzeile der Datei (strict mode, zwei Treffer).
  await sammelpruefungSchliessen(page);
  const umsatzliste = page.locator("section").filter({ has: page.getByRole("heading", { name: "Umsätze", exact: true }) });
  await expect(umsatzliste.getByRole("row").filter({ hasText: "TEST-Gegenpartei C" })).toContainText("nicht zugeordnet");
  const umsaetze = await (await request.get(`/api/bankumsaetze?bankkonto_id=${konto.id}`)).json();
  expect(umsaetze).toHaveLength(6);
  expect(umsaetze).toEqual(expect.arrayContaining([
    expect.objectContaining({ gegenpartei: "TEST-Gegenpartei A", betrag: 12, status: "offen" }),
    expect.objectContaining({ gegenpartei: "TEST-Gegenpartei C", betrag: 5, status: "offen" }),
  ]));
});

test("Fehler zwischen zwei Dateiimporten sind sichtbar und nur die fehlende Datei wird erneut importiert", async ({ page, request }) => {
  const response = await request.post("/api/bankkonten", { data: { name: "TEST-Importwiederholung" } });
  expect(response.ok()).toBeTruthy();
  const konto = await response.json();
  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Importwiederholung/ }).click();

  let versuche = 0;
  await page.route("**/api/bankimporte", async (route) => {
    if (route.request().method() === "POST" && ++versuche === 2) {
      await route.fulfill({ status: 503, json: { detail: "TEST-Import vorübergehend nicht verfügbar." } });
    } else {
      await route.continue();
    }
  });
  const dateien = ["a", "b", "c"].map((id, index) => csvDatei(`tag-${id}.csv`, "Buchungstag;Betrag;Transaktions-ID",
    `0${index + 1}.02.2026;${index + 1},00;TEST-CSV-${id}`));
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(dateien);
  await page.getByRole("button", { name: "3 Dateien importieren" }).click();

  const auswahl = page.getByRole("list", { name: "Ausgewählte Kontoauszüge" });
  const datei = (name: string) => auswahl.getByRole("listitem").filter({ hasText: name });
  await expect(datei("tag-a.csv")).toContainText("1 Umsatz importiert.");
  await expect(datei("tag-c.csv")).toContainText("1 Umsatz importiert.");
  await expect(datei("tag-b.csv").getByRole("alert")).toContainText("Import fehlgeschlagen. TEST-Import vorübergehend nicht verfügbar.");
  expect(await (await request.get(`/api/bankimporte?bankkonto_id=${konto.id}`)).json()).toHaveLength(2);
  await sammelpruefungSchliessen(page);

  await datei("tag-b.csv").getByRole("button", { name: "Vorschau erneut prüfen" }).click();
  await page.getByRole("button", { name: "1 Datei importieren" }).click();
  await expect(datei("tag-b.csv")).toContainText("1 Umsatz importiert.");
  expect(await (await request.get(`/api/bankimporte?bankkonto_id=${konto.id}`)).json()).toHaveLength(3);
  expect(versuche).toBe(4);
});

test("Fehlgeschlagene Aktualisierung sperrt den Import bis zur nächsten erfolgreichen Vorschau", async ({ page, request }) => {
  const response = await request.post("/api/bankkonten", { data: { name: "TEST-Vorschauwiederholung" } });
  expect(response.ok()).toBeTruthy();
  await page.goto("/bank");
  await page.getByRole("button", { name: /TEST-Vorschauwiederholung/ }).click();

  const datei = csvDatei("tag.csv", "Buchungstag;Betrag;Transaktions-ID", "01.02.2026;12,00;TEST-VORSCHAU-1");
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(datei);
  const importieren = page.getByRole("button", { name: "1 Umsatz importieren" });
  await expect(importieren).toBeEnabled();

  await page.route("**/api/bankimporte/vorschau", (route) => route.fulfill({
    status: 503, json: { detail: "TEST-Vorschau vorübergehend nicht verfügbar." },
  }), { times: 1 });
  await page.getByRole("button", { name: "Vorschau aktualisieren" }).click();

  await expect(page.getByRole("alert")).toContainText("TEST-Vorschau vorübergehend nicht verfügbar.");
  await expect(importieren).toBeDisabled();
  await page.getByRole("button", { name: "Vorschau aktualisieren" }).click();
  await importieren.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByText("1 Umsatz importiert.", { exact: true })).toBeVisible();
});

test("Bankentgelt nach Fläche auf zwei Wohnungen des Kontos buchen", async ({ page, request }) => {
  const name = "TEST-Bankentgelt";
  const objekt = await request.post("/api/immobilien/", { data: { name, adresse: "Testweg 8" } });
  expect(objekt.ok()).toBe(true);
  const immobilieId = (await objekt.json()).id;
  for (const [wohnung, flaeche] of [["Entgeltwohnung A", 50], ["Entgeltwohnung B", 150]] as const) {
    const einheit = await request.post("/api/einheiten/", { data: {
      immobilie_id: immobilieId, typ: "Wohnung", bezeichnung: wohnung, flaeche,
    } });
    expect(einheit.ok()).toBe(true);
  }
  const inhaber = await request.post("/api/eigentum/eigentuemer", { data: { name: "TEST-Entgeltinhaber" } });
  expect(inhaber.ok()).toBe(true);
  const konto = await request.post("/api/bankkonten", { data: {
    name: "TEST-Entgeltkonto", bank: "TEST-Entgeltbank", inhaber_ids: [(await inhaber.json()).id],
  } });
  expect(konto.ok()).toBe(true);
  await page.goto(`/bank?konto=${(await konto.json()).id}`);

  await page.getByRole("button", { name: "Kontoeinstellungen", exact: true }).click();
  const einstellungen = page.getByRole("dialog", { name: "Kontoeinstellungen „TEST-Entgeltkonto“" });
  const kontoEinheiten = einstellungen.getByRole("group", { name: "Kontogebühren und Zinsen dieses Kontos buchen auf", exact: true })
    .getByRole("group", { name, exact: true });
  const ganzesObjekt = kontoEinheiten.getByRole("checkbox", { name: "ganzes Objekt", exact: true });
  await ganzesObjekt.click();
  await expect(ganzesObjekt).toBeChecked();
  await expect(kontoEinheiten.getByRole("checkbox", { name: "Entgeltwohnung A (Wohnung)", exact: true })).toBeChecked();
  await expect(kontoEinheiten.getByRole("checkbox", { name: "Entgeltwohnung B (Wohnung)", exact: true })).toBeChecked();
  const grundlage = einstellungen.getByLabel("Aufteilung bei mehreren Einheiten", { exact: true });
  await grundlage.selectOption("flaeche");
  await expect(grundlage).toHaveValue("flaeche");
  const hinweis = "Einheit Entgeltwohnung B gehört nicht den Kontoinhabern – bitte prüfen.";
  await expect(einstellungen.getByText(hinweis, { exact: true })).toBeVisible();
  await einstellungen.getByRole("button", { name: "Schließen", exact: true }).click();
  await expect(einstellungen).toBeHidden();
  // Die Liste markiert das Konto, solange ein Hinweis zu den Einstellungen besteht
  await expect(page.getByRole("list", { name: "Bankkonten" }).getByRole("listitem").filter({ hasText: "TEST-Entgeltkonto" })
    .getByText("Bitte Kontoeinstellungen prüfen", { exact: true })).toBeVisible();

  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(csvDatei("entgelt.csv",
    "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID",
    "10.03.2026;-9,91;TEST-Entgeltbank;Kontofuehrung TEST;TEST-Bankentgelt-1",
  ));
  await page.getByRole("button", { name: "1 Umsatz importieren", exact: true }).click();
  await sammelpruefungSchliessen(page);
  await page.getByRole("row").filter({ hasText: "Kontofuehrung TEST" }).getByRole("button", { name: /zuordnen/ }).click();

  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("bankentgelt");
  await expect(dialog.getByText(/Einheiten des Kontos: .*Entgeltwohnung A.*Entgeltwohnung B/)).toBeVisible();
  await expect(dialog.getByText("Aufteilung bei mehreren Einheiten: Fläche")).toBeVisible();
  await expect(dialog.getByText(hinweis, { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen", exact: true }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();

  await page.goto("/ausgaben");
  const ausgaben = page.getByRole("row").filter({ hasText: "Bankentgelt kontofuehrung" });
  await expect(ausgaben).toHaveCount(2);
  await expect(ausgaben.filter({ hasText: "Entgeltwohnung A" })).toContainText("2,48");
  await expect(ausgaben.filter({ hasText: "Entgeltwohnung B" })).toContainText("7,43");
});
