import { expect, test, uebernaechsterMonat } from "./fixtures";

test("Vorhandene Betriebskostenabrechnung mit drei Belegen und Teilzahlung erfassen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "BK Testhaus", adresse: "Weg 7" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE BK" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "BK", nachname: "Mieter" } })).json();
  const vertrag = await request.post("/api/miete/vertraege", { data: {
    einheit_id: e.id, mieter_id: m.id, startdatum: "2023-01-01", konto_ab: "2023-11-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  } });
  expect(vertrag.status()).toBe(201);
  const v = await vertrag.json();
  const soll = await request.post(`/api/miete/vertraege/${v.id}/sollstellung?bis_monat=2023-12-01`);
  expect(soll.ok()).toBeTruthy();
  const konto = await (await request.get(`/api/miete/vertraege/${v.id}/mietkonto`)).json();
  const vorauszahlung = konto.forderungen.find((f: { monat: string; typ: string }) =>
    f.monat === "2023-11-01" && f.typ === "nk_vorauszahlung");
  const zahlung = await request.post("/api/miete/zahlungen", { data: {
    mietvertrag_id: v.id, datum: "2024-01-06", betrag: 100, status: "bezahlt",
    zuordnungen: [{ forderung_id: vorauszahlung.id, betrag: 100 }],
  } });
  expect(zahlung.status()).toBe(201);

  await page.goto(`/vertraege/${v.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erfassen", exact: true }).click();
  const entwurf = page.getByRole("dialog", { name: "Vorhandene Abrechnung erfassen" });
  await entwurf.getByLabel("Abrechnungszeitraum von").fill("2023-01-01");
  await entwurf.getByLabel("Abrechnungszeitraum bis").fill("2023-12-31");
  await expect(entwurf.getByLabel("Ergebnis der Abrechnung", { exact: true })).toHaveCount(0);
  await expect(entwurf.getByLabel("Saldo (€)", { exact: true })).toHaveCount(0);
  const angerechnet = entwurf.getByLabel("Angerechnete Vorauszahlungen (€)", { exact: true });
  await expect(angerechnet).toHaveValue("100,00");
  const kosten = entwurf.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true });
  const saldo = entwurf.getByLabel("Berechneter Saldo", { exact: true });
  await kosten.fill("100");
  await expect(saldo).toContainText("Ausgeglichen");
  await angerechnet.fill("105");
  await expect(saldo).toContainText(/Guthaben\s+5,00/);
  await entwurf.getByRole("button", { name: "Betrag aus Mietkonto übernehmen" }).click();
  await expect(angerechnet).toHaveValue("100,00");
  await kosten.fill("580");
  await expect(saldo).toContainText(/Nachforderung\s+480,00/);
  await entwurf.getByLabel("Zugegangen am", { exact: true }).fill("2024-11-21");
  for (const [rolle, name] of [["Anschreiben", "brief"], ["Abrechnung", "abrechnung"], ["Heizkostenabrechnung", "heizung"]]) {
    await entwurf.getByLabel(`${rolle} hochladen`, { exact: true }).setInputFiles({
      name: `${name}.pdf`, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.4\n%${name}\n%%EOF\n`),
    });
    await expect(entwurf.getByLabel(rolle, { exact: true }).locator("option:checked")).toHaveText(`${name}.pdf`);
  }
  await entwurf.getByRole("button", { name: "Fassung speichern" }).click();
  await expect(entwurf).toBeHidden();

  const zeile = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Betriebs- und Heizkosten/ }) });
  await zeile.getByRole("button", { name: "Fassung übernehmen" }).click();
  const uebernahme = page.getByRole("dialog", { name: "Abrechnung ins Mietkonto übernehmen" });
  await expect(uebernahme.getByLabel(/Ablösen 2023-12/)).toHaveValue("100,00");
  await uebernahme.getByRole("button", { name: "Im Mietkonto übernehmen" }).click();
  await expect(uebernahme).toBeHidden();

  await zeile.getByRole("button", { name: "Ausgleich erfassen" }).click();
  const ausgleich = page.getByRole("dialog", { name: "Abrechnung ausgleichen" });
  await ausgleich.getByLabel("Tatsächliches Zahlungsdatum").fill("2025-04-15");
  await ausgleich.getByLabel("Betrag (€)", { exact: true }).fill("180,00");
  await ausgleich.getByRole("button", { name: "Ausgleich buchen" }).click();
  await expect(ausgleich).toBeHidden();
  await expect(zeile).toContainText(/Nachforderung offen\s+300,00/);
  await expect(zeile).toContainText(/Nachzahlung\s+180,00/);
  await zeile.getByText("Fassungen und Belege").click();
  await expect(zeile.getByRole("link", { name: "Heizkostenabrechnung", exact: true })).toHaveAttribute("href", /dokumente\/\d+\/datei/);
});

test("WEG-Kosten berechnen und Anschreiben und Abrechnung als PDFs ablegen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "WEG BK", adresse: "Weg 7" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE BK" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "WEG", nachname: "Mieter" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01", enddatum: "2025-06-30",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 25 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  // Mietzeit im Zeitraum wird angezeigt; Anschrift des Mieters ist vorbelegt
  await expect(dialog.getByText("Mietzeit in diesem Zeitraum: 01.01.2025 bis 30.06.2025 (181 von 365 Tagen).", { exact: false })).toBeVisible();
  await expect(dialog.getByLabel("Anschrift des Mieters")).toHaveValue(/WEG Mieter/);
  await dialog.getByLabel("Absender mit Anschrift").fill("Verwaltung, Weg 2");
  await dialog.getByLabel("Anschrift des Mieters").fill("Weg 7");
  await dialog.getByLabel("Geprüfte Umlagegrundlage").fill("Vereinbarter Flächenschlüssel und Nutzerzeitraum.");
  await dialog.getByLabel("Beleg für alle Zeilen ohne Beleg hochladen").setInputFiles({
    name: "weg.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%WEG-Abrechnung\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("weg.pdf");
  await dialog.getByLabel("Belegstelle Zeile 1").fill("Seite 2, Grundsteuer");
  await dialog.getByLabel("Bezeichnung Zeile 1").fill("Grundsteuer");
  await dialog.getByLabel("Kostenart Zeile 1").selectOption("grundsteuer");
  await dialog.getByLabel("Gesamtbetrag Zeile 1").fill("600,00");
  await dialog.getByLabel("Schlüssel Zeile 1").fill("Wohnfläche");
  await dialog.getByLabel("Zähler Zeile 1").fill("70");
  await dialog.getByLabel("Nenner Zeile 1").fill("200");
  await dialog.getByLabel("Abgleich der Vorauszahlungen").fill("Zahlungen für das Beispiel sind vollständig abgeglichen.");
  await dialog.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  await expect(dialog.getByRole("region", { name: "Berechnungsvorschau" })).toContainText(/104,14/);
  await dialog.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(dialog).toBeHidden();

  const zeile = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Betriebs- und Heizkosten/ }) });
  await expect(zeile).toContainText(/Entwurf · Nachforderung\s+104,14/);
  await zeile.getByText("Fassungen und Belege").click();
  for (const name of ["Anschreiben", "Abrechnung"]) {
    const href = await zeile.getByRole("link", { name, exact: true }).getAttribute("href");
    const antwort = await request.get(href!);
    expect(antwort.ok()).toBeTruthy();
    expect((await antwort.body()).subarray(0, 5).toString()).toBe("%PDF-");
  }

  // Folgeabrechnung: Zeitraum des Folgejahres, Zeilen der Vorjahresabrechnung ohne Beleg und Betrag
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  await expect(dialog.getByLabel("Abrechnungszeitraum von")).toHaveValue("2026-01-01");
  await expect(dialog.getByText(/Zeilen aus der Abrechnung ab 01.01.2025 übernommen/)).toBeVisible();
  await expect(dialog.getByLabel("Bezeichnung Zeile 1")).toHaveValue("Grundsteuer");
  await expect(dialog.getByLabel("Schlüssel Zeile 1")).toHaveValue("Wohnfläche");
  await expect(dialog.getByLabel("Gesamtbetrag Zeile 1")).toHaveValue("");
  await expect(dialog.getByLabel("Absender mit Anschrift")).toHaveValue("Verwaltung, Weg 2");
});

test("Geschätzte Heizkosten bei späterem Einzug nach Gradtagszahlen umrechnen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-Heizung", adresse: "TEST-Weg 8" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "TEST-WE Heizung" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Einzug" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-07-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 25 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await dialog.getByLabel("Absender mit Anschrift").fill("TEST-Verwaltung, TEST-Weg 2");
  await dialog.getByLabel("Anschrift des Mieters").fill("TEST-Weg 8");
  await dialog.getByLabel("Geprüfte Umlagegrundlage").fill("Betriebskosten laut Mietvertrag.");
  await dialog.getByLabel("Abgleich der Vorauszahlungen").fill("Zahlungen für das Beispiel sind vollständig abgeglichen.");
  await dialog.getByLabel("Beleg für alle Zeilen ohne Beleg hochladen").setInputFiles({
    name: "TEST-Messdienst.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST-Messdienst\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("TEST-Messdienst.pdf");
  await dialog.getByLabel("Quelle Zeile 1").selectOption("messdienst");
  await dialog.getByLabel("Bezeichnung Zeile 1").fill("Heizkosten");
  await dialog.getByLabel("Belegstelle Zeile 1").fill("S. 1");
  await dialog.getByLabel("Gesamtbetrag Zeile 1").fill("1000,00");

  // Zeitraum gleich der Mietzeit: Betrag gilt unverändert, keine Umrechnung
  const umrechnung = dialog.getByRole("group", { name: "Auf die Mietzeit umrechnen" });
  await dialog.getByLabel("Leistungszeitraum von").fill("2025-07-01");
  await dialog.getByLabel("Leistungszeitraum bis").fill("2025-12-31");
  await expect(umrechnung).toBeHidden();
  // Abrechnung des Messdienstes ab Übernahme der Einheit am 1. März
  await dialog.getByLabel("Leistungszeitraum von").fill("2025-03-01");
  await expect(umrechnung).toContainText("01.07.2025 bis 31.12.2025");
  await umrechnung.getByLabel("Davon Warmwasser (€)").fill("200,00");
  await umrechnung.getByLabel("Grund der Umrechnung").fill("TEST Zählerstand zum Einzug nicht verwertbar.");
  await umrechnung.getByLabel("Der Messdienst hat den Verbrauch geschätzt").check();
  await dialog.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();

  // Heizung 800 × 416,96/680 = 490,54; Warmwasser 200 × 184/306 = 120,26
  const vorschau = dialog.getByRole("region", { name: "Berechnungsvorschau" });
  await expect(vorschau).toContainText("416,96/680 Promille Gradtagszahlen");
  await expect(vorschau).toContainText("184/306 Tage");
  await expect(vorschau).toContainText(/610,80/);
  // Vorschlag: Heizung über Gradtagszahlen auf ein Jahr hochgerechnet statt nach Tagen
  await expect(dialog.getByRole("group", { name: "Vorschlag für die Vorauszahlung" })).toContainText("117,92 € je Monat");
  await dialog.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("article").filter({ hasText: "Betriebs- und Heizkosten" })).toContainText(/Nachforderung\s+610,80/);
});

test("Kaltwasser, Nutzerwechsel und CO₂-Anteil einer gespeicherten Heizkostenabrechnung ergänzen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-Messdienst", adresse: "TEST-Weg 9" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "TEST-WE Messdienst" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Wechsel" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-07-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 25 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const neu = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  await neu.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await neu.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await neu.getByLabel("Absender mit Anschrift").fill("TEST-Verwaltung, TEST-Weg 2");
  await neu.getByLabel("Anschrift des Mieters").fill("TEST-Weg 9");
  await neu.getByLabel("Geprüfte Umlagegrundlage").fill("Betriebskosten laut Mietvertrag.");
  await neu.getByLabel("Abgleich der Vorauszahlungen").fill("Zahlungen für das Beispiel sind vollständig abgeglichen.");
  await neu.getByLabel("Beleg für alle Zeilen ohne Beleg hochladen").setInputFiles({
    name: "TEST-Messdienst.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST-Messdienst 9\n%%EOF\n"),
  });
  await expect(neu.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("TEST-Messdienst.pdf");
  await neu.getByLabel("Quelle Zeile 1").selectOption("messdienst");
  await neu.getByLabel("Bezeichnung Zeile 1").fill("Heizkosten");
  await neu.getByLabel("Belegstelle Zeile 1").fill("S. 1");
  await neu.getByLabel("Gesamtbetrag Zeile 1").fill("925,00");
  await neu.getByLabel("Leistungszeitraum von").fill("2025-07-01");
  await neu.getByLabel("Leistungszeitraum bis").fill("2025-12-31");
  await neu.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  await neu.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(neu).toBeHidden();
  const artikel = page.getByRole("article").filter({ hasText: "Betriebs- und Heizkosten" });
  await expect(artikel).toContainText(/Nachforderung\s+925,00/);

  // Gespeicherte Fassung ohne Aufteilung öffnen und wie auf dem Papier ergänzen
  await artikel.getByRole("button", { name: "Neu berechnen" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Abrechnung neu berechnen" });
  await dialog.getByLabel("Korrekturgrund").fill("TEST Aufteilung ergänzt.");
  const teile = dialog.getByRole("group", { name: "Im Gesamtbetrag enthalten" });
  await expect(teile.getByLabel("Kaltwasser (€)")).toHaveValue("");
  await expect(teile.getByLabel("Umlagefähiger Betrag")).toBeHidden();
  await dialog.getByLabel("Gesamtbetrag Zeile 1").fill("1000,00");
  await teile.getByLabel("Kaltwasser (€)").fill("150,00");
  await teile.getByLabel("Nicht umlagefähig (€)").fill("35,00");
  await teile.getByLabel("Wofür").fill("TEST Nutzerwechsel");
  await teile.getByLabel("CO₂-Kosten: Anteil des Vermieters (€)").fill("40,00");
  await expect(teile.getByLabel("Umlagefähiger Betrag")).toBeHidden();
  const stand = teile.getByLabel("CO₂-Anteil im Gesamtbetrag");
  await stand.selectOption("abgezogen");
  await expect(teile.getByLabel("Umlagefähiger Betrag")).toContainText(/965,00/);
  await stand.selectOption("enthalten");
  await expect(teile.getByLabel("Umlagefähiger Betrag")).toContainText(/925,00.*775,00.*150,00/);
  await dialog.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  const vorschau = dialog.getByRole("region", { name: "Berechnungsvorschau" });
  await expect(vorschau).toContainText(/Trägt der Vermieter: TEST Nutzerwechsel\s+35,00/);
  await expect(vorschau).toContainText("(hier abgezogen)");
  await dialog.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(artikel).toContainText("Fassungen und Belege (2)");
  await expect(artikel).toContainText(/Nachforderung\s+925,00/);

  // Beim nächsten Öffnen sind die Angaben vorbelegt
  await artikel.getByRole("button", { name: "Neu berechnen" }).first().click();
  await expect(teile.getByLabel("Kaltwasser (€)")).toHaveValue("150,00");
  await expect(teile.getByLabel("Nicht umlagefähig (€)")).toHaveValue("35,00");
  await expect(stand).toHaveValue("enthalten");
});

test("Vorauszahlungen aus dem Mietkonto beim Erstellen übernehmen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-BK Vorauszahlung", adresse: "TEST-Weg 7" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "TEST-WE" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Vorauszahler" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2024-01-01", konto_ab: "2025-01-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();
  expect((await request.post(`/api/miete/vertraege/${vertrag.id}/sollstellung?bis_monat=2025-12-01`)).ok()).toBeTruthy();
  const konto = await (await request.get(`/api/miete/vertraege/${vertrag.id}/mietkonto`)).json();
  const forderungen = konto.forderungen.filter((f: { monat: string; typ: string }) =>
    f.typ === "nk_vorauszahlung" && ["2025-01-01", "2025-02-01"].includes(f.monat));
  expect(forderungen).toHaveLength(2);
  const zahlung = await request.post("/api/miete/zahlungen", { data: {
    mietvertrag_id: vertrag.id, datum: "2025-02-03", betrag: 200, status: "bezahlt",
    zuordnungen: forderungen.map((f: { id: number }) => ({ forderung_id: f.id, betrag: 100 })),
  } });
  expect(zahlung.status()).toBe(201);

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  const voraus = dialog.getByRole("group", { name: "Vorauszahlungen aus dem Mietkonto" });
  const abgleich = dialog.getByLabel("Abgleich der Vorauszahlungen");

  // Zeitraum vor Beginn des Mietkontos: kein Betrag, der Abgleich bleibt offen.
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2024-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2024-12-31");
  await expect(voraus).toContainText("vor Beginn des Mietkontos");
  await expect(voraus).not.toContainText("übernommen");
  await expect(abgleich).toHaveValue("");

  // Betrag und Vermerk erscheinen ohne Eingabe, schon vor „Berechnung prüfen“.
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await expect(voraus).toContainText(/Aus dem Mietkonto übernommen:\s+200,00/);
  await expect(abgleich).toHaveValue("Zugeordnete Vorauszahlungen vom 01.01.2025 bis 31.12.2025 aus dem Mietkonto übernommen.");
  await dialog.getByLabel("Zusätzlich belegte Vorauszahlungen (€)").fill("50");
  await expect(voraus).toContainText(/angerechnet\s+250,00/);
  await expect(abgleich).toHaveValue(/Weitere Vorauszahlungen laut Zahlungsnachweis\.$/);
  await dialog.getByLabel("Zusätzlich belegte Vorauszahlungen (€)").fill("");

  await dialog.getByLabel("Absender mit Anschrift").fill("TEST-Verwaltung, Weg 2");
  await dialog.getByLabel("Geprüfte Umlagegrundlage").fill("Wohnfläche laut Mietvertrag.");
  await dialog.getByLabel("Beleg für alle Zeilen ohne Beleg hochladen").setInputFiles({
    name: "TEST-weg.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST-WEG\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("TEST-weg.pdf");
  await dialog.getByLabel("Belegstelle Zeile 1").fill("Seite 2");
  await dialog.getByLabel("Bezeichnung Zeile 1").fill("Grundsteuer");
  await dialog.getByLabel("Kostenart Zeile 1").selectOption("grundsteuer");
  await dialog.getByLabel("Gesamtbetrag Zeile 1").fill("600,00");
  await dialog.getByLabel("Schlüssel Zeile 1").fill("Wohnfläche");
  await dialog.getByLabel("Zähler Zeile 1").fill("70");
  await dialog.getByLabel("Nenner Zeile 1").fill("140");
  await dialog.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  // 600 × 70/140 = 300 Kosten, abzüglich 200 aus dem Mietkonto
  const vorschau = dialog.getByRole("region", { name: "Berechnungsvorschau" });
  await expect(vorschau).toContainText(/Angerechnete Vorauszahlungen\s*200,00/);
  await expect(vorschau).toContainText(/Nachforderung\s*100,00/);
});

test("Vorauszahlung beim Erfassen einer vorhandenen Abrechnung vorschlagen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-BK Anpassung", adresse: "TEST-Weg 12" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "TEST-WE Anpassung" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Anpassung" } })).json();
  const beginn = uebernaechsterMonat();
  const vertragMit = async (daten: object) => {
    const antwort = await request.post("/api/miete/vertraege", { data: {
      einheit_id: einheit.id, mieter_id: mieter.id, nebenkosten_art: "vorauszahlung",
      erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 }, ...daten,
    } });
    expect(antwort.status()).toBe(201);
    return antwort.json();
  };
  const beendet = await vertragMit({ startdatum: "2024-01-01", enddatum: "2025-06-30" });
  const laufend = await vertragMit({ startdatum: "2025-07-01" });

  await page.goto(`/vertraege/${laufend.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Vorhandene Abrechnung erfassen" });
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await dialog.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true }).fill("736");
  await dialog.getByLabel("Angerechnete Vorauszahlungen (€)", { exact: true }).fill("600");
  // 736 € für 184 Tage Mietzeit sind 4 € am Tag, also 1.460 € im Jahr und 121,67 € im Monat
  await dialog.getByText(/Anpassung der Vorauszahlung · Vorschlag 122,00/).click();
  const vorschlag = dialog.getByRole("group", { name: "Vorschlag für die Vorauszahlung" });
  await expect(vorschlag).toContainText(/Bisher\s+100,00.*das sind\s+22,00.*mehr/);
  await expect(vorschlag).toContainText("121,67 € je Monat");
  await expect(vorschlag).toContainText("nur 184 Tage");
  await vorschlag.getByRole("button", { name: "Vorschlag übernehmen" }).click();
  await expect(dialog.getByLabel("Neue monatliche Vorauszahlung (€)")).toHaveValue("122,00");
  await expect(dialog.getByLabel("Neue Vorauszahlung ab")).toHaveValue(beginn);
  // Grundsteuer steigt laut neuem Bescheid von 300 € auf 420 € im Jahr: 10 € mehr im Monat
  await vorschlag.getByRole("button", { name: "Weitere Kosten hinzufügen" }).click();
  await vorschlag.getByLabel("Bezeichnung weitere Kosten 1").fill("Grundsteuer");
  await vorschlag.getByLabel("Bisher weitere Kosten 1").fill("300");
  await vorschlag.getByLabel("Künftig weitere Kosten 1").fill("420");
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 132,00/);
  await vorschlag.getByRole("button", { name: "Weitere Kosten 1 entfernen" }).click();
  // Betrag bleibt gleich: kein Grund für eine Anpassung
  await vorschlag.getByRole("button", { name: "Zurücknehmen" }).click();
  await dialog.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true }).fill("605");
  await expect(vorschlag).toContainText("eine Anpassung ist nicht nötig");
  await expect(vorschlag.getByRole("button", { name: "Vorschlag übernehmen" })).toHaveCount(0);
  await dialog.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true }).fill("736");
  await vorschlag.getByRole("button", { name: "Vorschlag übernehmen" }).click();
  await dialog.getByRole("button", { name: "Fassung speichern" }).click();
  await expect(dialog).toBeHidden();
  const gespeichert = await (await request.get(`/api/betriebskosten/vertraege/${laufend.id}`)).json();
  expect(gespeichert[0].fassungen[0]).toMatchObject({ vorschuss_neu: 122, vorschuss_ab: beginn });

  // Ältere Abrechnung nachtragen: Grundlage bleibt die letzte. Beendeter Vertrag: keine Anpassung.
  await page.getByRole("button", { name: "Abrechnung erfassen", exact: true }).click();
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-07-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-09-30");
  await dialog.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true }).fill("300");
  await dialog.getByText("Anpassung der Vorauszahlung", { exact: true }).click();
  await expect(dialog).toContainText("Grundlage ist die letzte Abrechnung, hier die bis 31.12.2025");
  await page.goto(`/vertraege/${beendet.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erfassen", exact: true }).click();
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await dialog.getByLabel("Kostenanteil laut Abrechnung (€)", { exact: true }).fill("900");
  await dialog.getByText("Anpassung der Vorauszahlung", { exact: true }).click();
  await expect(dialog).toContainText("Der Mietvertrag endet am 30.06.2025");
});

test("Grundsteuerbescheid mit nachgereichtem PDF als Betriebskostenquelle wählen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "Grundsteuer BK", adresse: "Weg 7" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE BK" },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "BK", nachname: "Grundsteuer" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();
  const gespeichert = await request.post("/api/grundsteuerbescheide", { data: {
    anlage_id: crypto.randomUUID(), immobilie_id: objekt.id, einheit_id: null,
    jahresbetrag: 1000, leistung_von: "2025-01-01", leistung_bis: "2025-12-31", lieferant: "TEST-Stadtkasse",
    raten: [{ termin: "2025-02-15", betrag: 490 }, { termin: "2025-08-15", betrag: 510 }],
  } });
  expect(gespeichert.status()).toBe(201);
  const bescheid = await gespeichert.json();
  expect(bescheid.dokument_id).toBeNull();
  // Neuer Bescheid für das Folgejahr: höherer Jahresbetrag, noch nicht abgerechnet
  const folgejahr = await request.post("/api/grundsteuerbescheide", { data: {
    anlage_id: crypto.randomUUID(), immobilie_id: objekt.id, einheit_id: null,
    jahresbetrag: 1240, leistung_von: "2026-01-01", leistung_bis: "2026-12-31", lieferant: "TEST-Stadtkasse",
    raten: [{ termin: "2026-02-15", betrag: 620 }, { termin: "2026-08-15", betrag: 620 }],
  } });
  expect(folgejahr.status()).toBe(201);

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  await dialog.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await dialog.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await dialog.getByLabel("Absender mit Anschrift").fill("Verwaltung, Weg 2");
  await dialog.getByLabel("Anschrift des Mieters").fill("Weg 7");
  await dialog.getByLabel("Geprüfte Umlagegrundlage").fill("Wohnfläche laut Mietvertrag.");
  await dialog.getByLabel("Quelle Zeile 1").selectOption("direkt");
  await dialog.getByLabel("Kostenart Zeile 1").selectOption("grundsteuer");
  await dialog.getByLabel("Beleg für alle Zeilen ohne Beleg hochladen").setInputFiles({
    name: "grundsteuer.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%Grundsteuer\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("grundsteuer.pdf");
  await dialog.getByLabel("Gespeicherter Grundsteuerbescheid").selectOption(String(bescheid.id));
  await dialog.getByLabel("Belegstelle Zeile 1").fill("Seite 1");
  await dialog.getByLabel("Bezeichnung Zeile 1").fill("Grundsteuer");
  await dialog.getByLabel("Schlüssel Zeile 1").fill("Wohnfläche");
  await dialog.getByLabel("Zähler Zeile 1").fill("50");
  await dialog.getByLabel("Nenner Zeile 1").fill("100");
  await dialog.getByLabel("Abgleich der Vorauszahlungen").fill("Vorauszahlungen mit Mietkonto geprüft.");
  await dialog.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  await expect(dialog.getByRole("region", { name: "Berechnungsvorschau" })).toContainText(/500,00/);

  // Vorschlag: 500 € im Jahr sind 41,67 € im Monat; laut neuem Bescheid 1.240 × 50/100 = 620 €, also +10,00 €
  const vorschlag = dialog.getByRole("group", { name: "Vorschlag für die Vorauszahlung" });
  await expect(vorschlag.getByLabel("Künftig Grundsteuer", { exact: true })).toHaveValue("620,00");
  await expect(vorschlag).toContainText("neuer Bescheid");
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 52,00/);
  await expect(vorschlag).toContainText("durch weitere Kostenänderungen voraussichtlich 10,00 € je Monat mehr (Grundsteuer 620,00 € im Jahr, bisher 500,00 €)");
  await vorschlag.getByLabel("Künftig Grundsteuer", { exact: true }).fill("");
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 42,00/);
  await vorschlag.getByLabel("Künftig Grundsteuer", { exact: true }).fill("620");
  // Kosten, die in der Abrechnung fehlen
  await vorschlag.getByRole("button", { name: "Weitere Kosten hinzufügen" }).click();
  await vorschlag.getByLabel("Bezeichnung weitere Kosten 1").fill("TEST-Dachrinnenreinigung");
  await vorschlag.getByLabel("Künftig weitere Kosten 1").fill("36");
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 55,00/);
  await vorschlag.getByRole("button", { name: "In das Anschreiben übernehmen" }).click();
  await expect(vorschlag).toContainText("Übernommen ab");
  await expect(dialog.getByLabel("Grundlage der Anpassung")).toHaveValue(/TEST-Dachrinnenreinigung 36,00 € im Jahr, bisher nicht enthalten/);
  // Gleicher Betrag, andere Grundlage: Begründung nachziehen
  await vorschlag.getByLabel("Künftig weitere Kosten 1").fill("37");
  await vorschlag.getByRole("button", { name: "Begründung aktualisieren" }).click();
  await expect(dialog.getByLabel("Grundlage der Anpassung")).toHaveValue(/TEST-Dachrinnenreinigung 37,00 €/);
  await expect(vorschlag.getByRole("button", { name: "Begründung aktualisieren" })).toHaveCount(0);
  await dialog.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(dialog).toBeHidden();
  const abrechnungen = await (await request.get(`/api/betriebskosten/vertraege/${vertrag.id}`)).json();
  expect(abrechnungen[0].fassungen[0].vorschuss_neu).toBe(55);
});

test("Zuständigen Vermieter aus dem Eigentum bestimmen und nur im Zweifel nachfragen", async ({ page, request }) => {
  const anlegen = async (pfad: string, data: object) => {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  };
  const objekt = await anlegen("/immobilien/", { name: "TEST Eigentumswechsel", adresse: "TEST-Weg 7" });
  const mieter = await anlegen("/miete/mieter", { vorname: "TEST", nachname: "Eigentumswechsel" });
  const frueher = await anlegen("/eigentum/eigentuemer", { name: "TEST Verkäufer" });
  const heute = [await anlegen("/eigentum/eigentuemer", { name: "TEST Käufer A" }), await anlegen("/eigentum/eigentuemer", { name: "TEST Käufer B" })];
  const vertragMitWechsel = async (bezeichnung: string, bis: string, ab: string) => {
    const einheit = await anlegen("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung });
    const vertrag = await anlegen("/miete/vertraege", {
      einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2022-01-01", konto_ab: "2024-01-01",
      nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
    });
    await anlegen("/eigentum/anteile", { eigentuemer_id: frueher.id, einheit_ids: [einheit.id], anteil: "1", gueltig_ab: "2010-01-01", gueltig_bis: bis });
    for (const person of heute) await anlegen("/eigentum/anteile", { eigentuemer_id: person.id, einheit_ids: [einheit.id], anteil: "1/2", gueltig_ab: ab });
    await anlegen(`/betriebskosten/vertraege/${vertrag.id}`, { von: "2023-01-01", bis: "2023-12-31", fassung: {
      kosten: 900, vorauszahlungen: 700, zugegangen_am: "2024-11-20", fehlende_belege: "TEST-Belege fehlen.",
    } });
    return vertrag.id as number;
  };
  const zeile = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Betriebs- und Heizkosten/ }) });
  const uebernahme = page.getByRole("dialog", { name: "Abrechnung ins Mietkonto übernehmen" });
  const bestaetigen = uebernahme.getByRole("button", { name: "Im Mietkonto übernehmen" });

  // Wechsel im Zeitraum: nichts einzugeben
  await page.goto(`/vertraege/${await vertragMitWechsel("TEST-WE 1", "2023-06-30", "2023-07-01")}?reiter=betriebskosten`);
  await zeile.getByRole("button", { name: "Fassung übernehmen" }).click();
  await expect(uebernahme).toContainText("Zuständiger Vermieter: TEST Käufer A und TEST Käufer B");
  await bestaetigen.click();
  await expect(uebernahme).toBeHidden();
  await expect(zeile).toContainText(/Nachforderung offen\s+200,00/);

  // Wechsel danach: Rückfrage führt direkt zur Eingabe
  await page.goto(`/vertraege/${await vertragMitWechsel("TEST-WE 2", "2024-01-31", "2024-02-01")}?reiter=betriebskosten`);
  await zeile.getByRole("button", { name: "Fassung übernehmen" }).click();
  await expect(uebernahme).toContainText("grundsätzlich noch Sache von TEST Verkäufer");
  await expect(bestaetigen).toBeDisabled();
  await uebernahme.getByRole("button", { name: "Vermieter eintragen" }).click();
  const fassung = page.getByRole("dialog", { name: "Neue Abrechnungsfassung" });
  await fassung.getByLabel("Grund der neuen Fassung").fill("TEST Vermieter eingetragen");
  await fassung.getByLabel("Zuständiger Vermieter").selectOption({ label: "TEST Käufer A" });
  await fassung.getByLabel("Prüfvermerk", { exact: true }).fill("TEST laut Kaufvertrag");
  await fassung.getByRole("button", { name: "Fassung speichern" }).click();
  await expect(fassung).toBeHidden();
  await zeile.getByRole("button", { name: "Fassung übernehmen" }).click();
  await expect(uebernahme).toContainText("Zuständiger Vermieter: TEST Käufer A");
  await bestaetigen.click();
  await expect(uebernahme).toBeHidden();
});
