import { expect, test, uebernaechsterMonat } from "./fixtures";

test("WEG-Jahresabrechnung an der Einheit erfassen und in die Betriebskostenabrechnung übernehmen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Jahr", adresse: "TEST-Weg 9" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE WEG", mea_zaehler: 85, mea_nenner: 1000 },
  })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "WEG-Mieter" } })).json();
  const erstellt = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-03-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 700, nk_vorauszahlung: 50 },
  } });
  expect(erstellt.status()).toBe(201);
  const vertrag = await erstellt.json();
  const bescheid = await request.post("/api/grundsteuerbescheide", { data: {
    anlage_id: crypto.randomUUID(), immobilie_id: objekt.id, einheit_id: einheit.id,
    jahresbetrag: 240, leistung_von: "2026-01-01", leistung_bis: "2026-12-31", lieferant: "TEST-Stadtkasse",
    raten: [{ termin: "2026-07-01", betrag: 240 }],
  } });
  expect(bescheid.status()).toBe(201);

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  await page.getByRole("button", { name: "Jahresabrechnung erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "WEG-Jahresabrechnung erfassen" });
  await dialog.getByLabel("Wirtschaftsjahr von").fill("2025-01-01");
  await dialog.getByLabel("Wirtschaftsjahr bis").fill("2025-12-31");
  await dialog.getByLabel("Hausgeld-Vorschüsse laut Plan (€)").fill("3000");
  await dialog.getByLabel("Zuführung zur Erhaltungsrücklage (€)").fill("600");
  await dialog.getByLabel("Jahresabrechnung (Beleg) hochladen").setInputFiles({
    name: "TEST-WEG-2025.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST-WEG-Jahresabrechnung\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Jahresabrechnung (Beleg)", { exact: true }).locator("option:checked")).toHaveText("TEST-WEG-2025.pdf");

  // Die Kostenart wird aus der Bezeichnung erkannt, der Schlüssel MEA übernimmt Zähler und Nenner der Einheit.
  await dialog.getByLabel("Bezeichnung Position 1").fill("Allgemeinstrom Treppenhaus");
  await expect(dialog.getByLabel("Kostenart Position 1")).toHaveValue("allgemeinstrom");
  await expect(dialog.getByLabel("Umlagefähig Position 1")).toBeChecked();
  await dialog.getByLabel("Gesamt Position 1").fill("1200");
  await dialog.getByLabel("Schlüssel Position 1").selectOption("MEA");
  await expect(dialog.getByLabel("Zähler Position 1")).toHaveValue("85");
  await expect(dialog.getByLabel("Nenner Position 1")).toHaveValue("1000");
  await expect(dialog.getByLabel("Anteil Position 1")).toHaveAttribute("placeholder", "102,00");
  await expect(dialog.getByLabel("Belegstelle Position 1")).toHaveAttribute("placeholder", "Pos. 1");

  await dialog.getByRole("button", { name: "Position hinzufügen" }).click();
  await dialog.getByLabel("Bezeichnung Position 2").fill("Verwaltervergütung");
  await expect(dialog.getByLabel("Kostenart Position 2")).toHaveValue("verwaltung");
  await expect(dialog.getByLabel("Umlagefähig Position 2")).not.toBeChecked();
  await expect(dialog.getByLabel("Umlagefähig Position 2")).toBeDisabled();
  await dialog.getByLabel("Belegstelle Position 2").fill("S. 2, Nr. 2");
  await dialog.getByLabel("Gesamt Position 2").fill("4800");
  await dialog.getByLabel("Schlüssel Position 2").selectOption("Einheiten");
  await expect(dialog.getByLabel("Zähler Position 2")).toHaveValue("1");
  await dialog.getByLabel("Nenner Position 2").fill("12");

  // Direkt zugeordnet: Anteil gleich Gesamtbetrag, ohne Zähler und Nenner; ohne Bezeichnung gilt der Name der Kostenart.
  await dialog.getByRole("button", { name: "Position hinzufügen" }).click();
  await dialog.getByLabel("Kostenart Position 3").selectOption("instandhaltung");
  await dialog.getByLabel("Gesamt Position 3").fill("40");
  await dialog.getByLabel("Schlüssel Position 3").selectOption({ label: "Direkt der Einheit" });
  await expect(dialog.getByLabel("Zähler Position 3")).toBeDisabled();
  await expect(dialog.getByLabel("Anteil Position 3")).toHaveAttribute("placeholder", "40,00");

  const ergebnis = dialog.getByLabel("Ergebnis für die Einheit");
  await expect(ergebnis).toContainText("542,00");
  // 542 − 3.000 Vorschüsse; ohne Häkchen ist die Zuführung von 600 nur eine Angabe. Das andere Ergebnis steht zum Vergleich da.
  await expect(ergebnis).toContainText(/Erstattung 2\.458,00/);
  await expect(dialog.getByText(/Mit Zuführung wäre es Erstattung 1\.858,00/)).toBeVisible();
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  const liste = page.getByRole("list", { name: "WEG-Jahresabrechnungen" });
  await expect(liste).toContainText("01.01.2025 bis 31.12.2025");
  await expect(liste).toContainText(/Kosten der Einheit 542,00/);
  // Ohne Wirtschaftsplan wird die Erstattung vollständig als nicht umlagefähiges Hausgeld gebucht.
  await expect(liste).toContainText("nicht für jeden Monat ein Wirtschaftsplan");
  await liste.getByRole("button", { name: "Als Ausgabe buchen" }).click();
  const buchen = page.getByRole("dialog", { name: "Abrechnungsspitze als Ausgabe buchen" });
  await expect(buchen).toContainText(/Erstattung der WEG über 2\.458,00/);
  await buchen.getByLabel("Belegdatum").fill("2026-05-20");
  await buchen.getByRole("button", { name: "Buchen" }).click();
  await expect(buchen).toBeHidden();
  await expect(liste).toContainText("als Ausgabe gebucht");

  // Betriebskostenabrechnung: nur die umlagefähige Position kommt als WEG-Zeile mit Schlüssel und Beleg.
  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  await page.getByRole("button", { name: "Abrechnung erstellen", exact: true }).click();
  const bk = page.getByRole("dialog", { name: "Betriebskostenabrechnung erstellen" });
  await bk.getByLabel("Abrechnungszeitraum von").fill("2025-01-01");
  await bk.getByLabel("Abrechnungszeitraum bis").fill("2025-12-31");
  await bk.getByRole("button", { name: "WEG-Zeilen aus der Jahresabrechnung übernehmen" }).click();
  await expect(bk.getByRole("status").filter({ hasText: "aus der WEG-Jahresabrechnung übernommen" })).toContainText("1 umlagefähige Position");
  await expect(bk.getByLabel("Bezeichnung Zeile 1")).toHaveValue("Allgemeinstrom Treppenhaus");
  await expect(bk.getByLabel("Belegstelle Zeile 1")).toHaveValue("Pos. 1");
  await expect(bk.getByLabel("Gesamtbetrag Zeile 1")).toHaveValue("1200,00");
  await expect(bk.getByLabel("Schlüssel Zeile 1")).toHaveValue("MEA");
  await expect(bk.getByLabel("Zähler Zeile 1")).toHaveValue("85");
  await expect(bk.getByLabel("Nenner Zeile 1")).toHaveValue("1000");
  await expect(bk.getByLabel("Beleg Zeile 1", { exact: true }).locator("option:checked")).toHaveText("TEST-WEG-2025.pdf");
  await expect(bk.getByLabel("Bezeichnung Zeile 2")).toHaveCount(0);

  await bk.getByLabel("Absender mit Anschrift").fill("TEST-Verwaltung, Weg 2");
  await bk.getByLabel("Anschrift des Mieters").fill("TEST-Weg 9");
  await bk.getByLabel("Geprüfte Umlagegrundlage").fill("WEG-Schlüssel laut Teilungserklärung.");
  await bk.getByLabel("Abgleich der Vorauszahlungen").fill("Zahlungen für das Beispiel sind vollständig abgeglichen.");
  await bk.getByRole("button", { name: "Berechnung prüfen", exact: true }).click();
  // 1.200 × 85/1.000 = 102,00 für die Einheit, davon 306 von 365 Tagen Mietzeit
  await expect(bk.getByRole("region", { name: "Berechnungsvorschau" })).toContainText(/85,51/);
  // Vorschlag: 85,51 € für 306 Tage, auf einen Monat umgerechnet 8,50 €, gerundet 8 €
  const vorschlag = bk.getByRole("group", { name: "Vorschlag für die Vorauszahlung" });
  const beginn = uebernaechsterMonat();
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 8,00/);
  await expect(vorschlag).toContainText(`ab ${beginn.split("-").reverse().join(".")}`);
  await expect(vorschlag).toContainText(/Bisher\s+50,00.*das sind\s+42,00.*weniger/);
  await expect(vorschlag).toContainText("Ergebnis der Abrechnung 8,50 € je Monat; auf volle Euro gerundet.");
  // Grundsteuer läuft nicht über die WEG und fehlt hier: Der Bescheid der Einheit wird angeboten, zählt aber erst nach „Hinzufügen“
  await expect(vorschlag).toContainText("Grundsteuer ist in dieser Abrechnung nicht enthalten; laut Bescheid ab 01.01.2026 240,00 € im Jahr");
  await vorschlag.getByRole("button", { name: "Hinzufügen", exact: true }).click();
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 28,00/);
  await expect(vorschlag).toContainText("Grundsteuer 240,00 € im Jahr, bisher nicht enthalten");
  await vorschlag.getByRole("button", { name: "Weitere Kosten 1 entfernen" }).click();
  await expect(vorschlag).toContainText(/monatliche Vorauszahlung: 8,00/);
  // Ein Klick trägt Betrag, Beginn und Begründung ein und prüft die Berechnung gleich neu
  await vorschlag.getByRole("button", { name: "In das Anschreiben übernehmen" }).click();
  await expect(bk.getByLabel("Neue monatliche Vorauszahlung (€)")).toHaveValue("8,00");
  await expect(bk.getByLabel("Neue Vorauszahlung ab")).toHaveValue(beginn);
  await expect(bk.getByLabel("Grundlage der Anpassung")).toHaveValue("Ergebnis der Abrechnung 8,50 € je Monat; auf volle Euro gerundet.");
  await expect(vorschlag).toContainText("Übernommen ab");
  await vorschlag.getByRole("button", { name: "Zurücknehmen" }).click();
  await expect(bk.getByLabel("Neue Vorauszahlung ab")).toHaveValue("");
  await vorschlag.getByRole("button", { name: "In das Anschreiben übernehmen" }).click();
  await expect(vorschlag).toContainText("Übernommen ab");
  await bk.getByRole("button", { name: "PDFs erstellen und als Fassung speichern" }).click();
  await expect(bk).toBeHidden();
  const abrechnungen = await (await request.get(`/api/betriebskosten/vertraege/${vertrag.id}`)).json();
  expect(abrechnungen[0].fassungen[0]).toMatchObject({ vorschuss_neu: 8, vorschuss_ab: beginn });
});

test("Als Kostenzeile erfasste Zuführung zur Rücklage in das Feld übernehmen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Zuführung", adresse: "TEST-Weg 12" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Zuführung" },
  })).json();
  const erstellt = await request.post("/api/weg-abrechnungen", { data: {
    einheit_id: einheit.id, von: "2025-01-01", bis: "2025-12-31", vorschuesse_soll: "1500.00",
    positionen: [
      { kategorie: "verwaltung", bezeichnung: "Verwaltervergütung", gesamt: "1000.00", anteil: "1000.00" },
      { kategorie: "instandhaltung", bezeichnung: "Instandhaltung, teilweise aus Rücklage bezahlt", gesamt: "200.00", anteil: "200.00" },
      { kategorie: "instandhaltung", bezeichnung: "Zuführung Erhaltungsrücklage", gesamt: "400.00", anteil: "400.00" },
    ],
  } });
  expect(erstellt.status()).toBe(201);

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  await page.getByRole("list", { name: "WEG-Jahresabrechnungen" }).getByRole("button", { name: "Bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "WEG-Jahresabrechnung bearbeiten" });
  const ergebnis = dialog.getByLabel("Ergebnis für die Einheit");
  await expect(ergebnis).toContainText(/Nachzahlung 100,00/);
  // Nur die Zuführung wird angeboten, nicht die aus der Rücklage bezahlte Maßnahme.
  await expect(dialog.getByRole("button", { name: /als Zuführung übernehmen/ })).toHaveCount(1);
  await dialog.getByRole("button", { name: "Position 3 als Zuführung übernehmen" }).click();
  await expect(dialog.getByLabel("Bezeichnung Position 3")).toHaveCount(0);
  await expect(dialog.getByLabel("Zuführung zur Erhaltungsrücklage (€)")).toHaveValue("400,00");
  await expect(dialog.getByRole("checkbox", { name: /Zuführung zählt zum Ergebnis/ })).toBeChecked();
  await expect(ergebnis).toContainText(/Nachzahlung 100,00/);
  await expect(dialog.getByText(/Ohne Zuführung wäre es Erstattung 300,00/)).toBeVisible();
  // Ohne geladene Kostenarten hält die Formularprüfung des Browsers das Speichern ohne Meldung an.
  await expect(dialog.getByLabel("Kostenart Position 1")).toHaveValue("verwaltung");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  const gespeichert = await (await request.get(`/api/weg-abrechnungen/${(await erstellt.json()).id}`)).json();
  expect(gespeichert.zufuehrung_in_spitze).toBe(true);
  expect(Number(gespeichert.kosten)).toBe(1200);
  expect(Number(gespeichert.abrechnungsspitze)).toBe(100);
});

test("Wirtschaftsplan aus der Jahresabrechnung vorbelegen und Hausgeld-Serie fortschreiben", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Plan", adresse: "TEST-Weg 11" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Plan" },
  })).json();
  const serie = await request.post("/api/vorlagen", { data: {
    bezeichnung: "TEST-Hausgeld bisher", immobilie_id: objekt.id, einheit_id: einheit.id, lieferant: "TEST-WEG",
    turnus: "monatlich", erster_termin: "2025-01-03",
    positionen: [{ kategorie: "hausgeld_umlagefaehig", betrag: 150, umlagefaehig: true }, { kategorie: "hausgeld_nicht_umlagefaehig", betrag: 100 }],
  } });
  expect(serie.status()).toBe(201);
  const alt = await serie.json();
  const ja = await request.post("/api/weg-abrechnungen", { data: {
    einheit_id: einheit.id, von: "2025-01-01", bis: "2025-12-31", ruecklage_zufuehrung: "600.00",
    positionen: [
      { kategorie: "allgemeinstrom", bezeichnung: "Allgemeinstrom", belegstelle: "S. 2", gesamt: "20000.00",
        schluessel: "MEA", zaehler: "100", nenner: "1000", umlagefaehig: true },
      { kategorie: "verwaltung", bezeichnung: "Verwaltervergütung", belegstelle: "S. 3", gesamt: "550.00", anteil: "550.00" },
    ],
  } });
  expect(ja.status()).toBe(201);

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  await expect(page.getByRole("list", { name: "WEG-Jahresabrechnungen" })).toContainText("01.01.2025 bis 31.12.2025");
  await page.getByRole("button", { name: "Wirtschaftsplan erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Wirtschaftsplan erfassen" });
  await expect(dialog.getByLabel("Grundlage")).toHaveValue(String((await ja.json()).id));
  await expect(dialog.getByLabel("Bezeichnung Planposition 1")).toHaveValue("Allgemeinstrom");
  await expect(dialog.getByLabel("Umlagefähig Planposition 1")).toBeChecked();
  await expect(dialog.getByRole("row").filter({ hasText: "2000,00" })).toHaveCount(1);
  await expect(dialog.getByLabel("Zuführung zur Rücklage je Jahr (€)")).toHaveValue("600,00");
  await dialog.getByLabel("Gültig ab").fill("2026-01-01");
  await dialog.getByLabel("Hausgeld je Monat (€)").fill("280");
  await dialog.getByLabel("Plan je Jahr Planposition 1").fill("2160");
  await dialog.getByLabel("Plan je Jahr Planposition 2").fill("600");
  const monat = dialog.getByLabel("Hausgeld je Monat", { exact: true });
  await expect(monat).toContainText(/umlagefähig je Monat\s*180,00/);
  await expect(monat).toContainText(/nicht umlagefähig je Monat\s*50,00/);
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  const plaene = page.getByRole("list", { name: "Wirtschaftspläne" });
  await expect(plaene).toContainText(/ab 01\.01\.2026 · Hausgeld 280,00\s€ je Monat/);
  await expect(plaene).toContainText(/Rücklage 50,00/);
  const vorlagen = await (await request.get(`/api/vorlagen?immobilie_id=${objekt.id}`)).json();
  expect(vorlagen.find((v: { id: number }) => v.id === alt.id).letzter_termin).toBe("2025-12-03");
  const neu = vorlagen.find((v: { bezeichnung: string }) => v.bezeichnung === "Hausgeld laut Wirtschaftsplan ab 01.01.2026");
  expect(neu.erster_termin).toBe("2026-01-03");
  expect(neu.summe).toBe(280);
});

test("Früheren Wirtschaftsplan nachträglich erfassen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Nachtrag", adresse: "TEST-Weg 12" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Nachtrag" },
  })).json();
  const spaet = await request.post("/api/wirtschaftsplaene", { data: {
    einheit_id: einheit.id, gueltig_ab: "2026-07-01", hausgeld_monat: "280.00", ruecklage_jahr: "600.00",
    positionen: [{ kategorie: "allgemeinstrom", bezeichnung: "Allgemeinstrom", jahresbetrag: "2160.00", umlagefaehig: true }],
  } });
  expect(spaet.status()).toBe(201);

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  const plaene = page.getByRole("list", { name: "Wirtschaftspläne" });
  await expect(plaene).toContainText("ab 01.07.2026");
  await page.getByRole("button", { name: "Wirtschaftsplan erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Wirtschaftsplan erfassen" });
  await dialog.getByLabel("Gültig ab").fill("2026-01-01");
  await expect(dialog).toContainText("Ab 01.07.2026 gilt schon ein späterer Plan.");
  await dialog.getByLabel("Beschlossen am").fill("2025-11-20");
  await dialog.getByLabel("Hausgeld je Monat (€)").fill("250");
  // Die Kostenart aus dem späteren Plan steht erst fest, wenn die Kostenarten geladen sind;
  // vorher hält die Formularprüfung des Browsers das Speichern ohne Meldung an.
  await expect(dialog.getByLabel("Kostenart Planposition 1")).toHaveValue("allgemeinstrom");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(plaene).toContainText(/ab 01\.01\.2026 · Hausgeld 250,00\s€ je Monat/);

  const vorlagen = await (await request.get(`/api/vorlagen?immobilie_id=${objekt.id}`)).json();
  const serie = vorlagen.find((v: { bezeichnung: string }) => v.bezeichnung === "Hausgeld laut Wirtschaftsplan ab 01.01.2026");
  expect([serie.erster_termin, serie.letzter_termin]).toEqual(["2026-01-01", "2026-06-01"]);
});

test("Rückwirkend neu beschlossenen Wirtschaftsplan zum selben Datum erfassen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Neubeschluss", adresse: "TEST-Weg 13" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Neubeschluss" },
  })).json();
  const alt = await request.post("/api/wirtschaftsplaene", { data: {
    einheit_id: einheit.id, gueltig_ab: "2026-01-01", hausgeld_monat: "280.00", ruecklage_jahr: "600.00", lieferant: "TEST-WEG",
    positionen: [{ kategorie: "allgemeinstrom", bezeichnung: "Allgemeinstrom", jahresbetrag: "2160.00", umlagefaehig: true }],
  } });
  expect(alt.status()).toBe(201);
  const serie = (await alt.json()).serie.id;
  for (const monat of ["01", "02", "03"]) {
    const rate = await request.post("/api/ausgaben", { data: {
      datum: `2026-${monat}-01`, immobilie_id: objekt.id, einheit_id: einheit.id, vorlage_id: serie, vorlage_termin: `2026-${monat}-01`,
      lieferant: "TEST-WEG", positionen: [
        { kategorie: "hausgeld_umlagefaehig", betrag: 180, umlagefaehig: true }, { kategorie: "hausgeld_nicht_umlagefaehig", betrag: 50 },
        { kategorie: "weg_ruecklage", betrag: 50 },
      ],
    } });
    expect(rate.status()).toBe(201);
  }

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  const plaene = page.getByRole("list", { name: "Wirtschaftspläne" });
  await expect(plaene).toContainText("ab 01.01.2026");
  await page.getByRole("button", { name: "Wirtschaftsplan erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Wirtschaftsplan erfassen" });
  await dialog.getByLabel("Gültig ab").fill("2026-01-01");
  await dialog.getByLabel("Beschlossen am").fill("2026-03-20");
  await dialog.getByLabel("Hausgeld je Monat (€)").fill("310");
  await dialog.getByLabel("Zuführung zur Rücklage je Jahr (€)").fill("840");
  await dialog.getByRole("checkbox", { name: /Rückwirkend neu beschlossen/ }).check();
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  // Drei Monate: Hausgeld +30 €, davon Rücklage +20 € und nicht umlagefähig +10 €
  await expect(plaene).toContainText(/Nachzahlung 90,00\s€ \(umlagefähig 0,00\s€, nicht umlagefähig 30,00\s€, Rücklage 60,00\s€\)/);
  await expect(plaene.getByRole("listitem").filter({ hasText: "ersetzt durch neueren Beschluss" })).toContainText(/280,00\s€/);
  await plaene.getByRole("button", { name: "Als Ausgabe buchen" }).click();
  await page.getByRole("dialog", { name: "Ausgleich als Ausgabe buchen" }).getByRole("button", { name: "Buchen" }).click();
  await expect(plaene).toContainText("als Ausgabe gebucht");
  if (process.env.BILD) await plaene.screenshot({ path: process.env.BILD });
});

test("Gelöschte Hausgeld-Serie am Wirtschaftsplan wiederherstellen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Serie", adresse: "TEST-Weg 14" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Serie" },
  })).json();
  const angelegt = await request.post("/api/wirtschaftsplaene", { data: {
    einheit_id: einheit.id, gueltig_ab: "2026-01-01", hausgeld_monat: "280.00", ruecklage_jahr: "600.00", lieferant: "TEST-WEG",
    positionen: [{ kategorie: "allgemeinstrom", bezeichnung: "Allgemeinstrom", jahresbetrag: "2160.00", umlagefaehig: true }],
  } });
  expect(angelegt.status()).toBe(201);
  const serie = (await angelegt.json()).serie.id;
  const rate = await request.post("/api/ausgaben", { data: {
    datum: "2026-01-01", immobilie_id: objekt.id, einheit_id: einheit.id, vorlage_id: serie, vorlage_termin: "2026-01-01", lieferant: "TEST-WEG",
    positionen: [{ kategorie: "hausgeld_umlagefaehig", betrag: 180, umlagefaehig: true }, { kategorie: "weg_ruecklage", betrag: 100 }],
  } });
  expect(rate.status()).toBe(201);
  expect((await request.delete(`/api/vorlagen/${serie}`)).status()).toBe(204);

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  const plaene = page.getByRole("list", { name: "Wirtschaftspläne" });
  await expect(plaene).toContainText("Die Hausgeld-Serie dieses Plans wurde gelöscht.");
  await plaene.getByRole("button", { name: "Serie wiederherstellen" }).click();
  await expect(plaene).toContainText("Die Hausgeld-Serie ist wieder angelegt.");
  await expect(plaene).toContainText("Serie „Hausgeld laut Wirtschaftsplan ab 01.01.2026“ ab 01.01.2026");
  await expect(plaene).not.toContainText("wurde gelöscht");

  const [neu] = await (await request.get(`/api/vorlagen?immobilie_id=${objekt.id}`)).json();
  expect([neu.summe, neu.lieferant]).toEqual([280, "TEST-WEG"]);
  const termine = (await (await request.get(`/api/kostenserien/einzel/${neu.id}`)).json()).termine;
  expect(termine[0].ausgabe_id).toBe((await rate.json()).id);
});

test("Positionen in Jahresabrechnung und Wirtschaftsplan verschieben", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Reihenfolge", adresse: "TEST-Weg 14" } })).json();
  const einheit = await (await request.post("/api/einheiten/", {
    data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Reihenfolge" },
  })).json();
  const ja = await request.post("/api/weg-abrechnungen", { data: {
    einheit_id: einheit.id, von: "2025-01-01", bis: "2025-12-31",
    positionen: [
      { kategorie: "allgemeinstrom", bezeichnung: "Allgemeinstrom", gesamt: "2000.00", schluessel: "MEA", zaehler: "100", nenner: "1000", umlagefaehig: true },
      { kategorie: "verwaltung", bezeichnung: "Verwaltervergütung", gesamt: "550.00", anteil: "550.00" },
      { kategorie: "versicherung", bezeichnung: "Gebäudeversicherung", belegstelle: "S. 3", gesamt: "3000.00", schluessel: "MEA", zaehler: "100", nenner: "1000", umlagefaehig: true },
    ],
  } });
  expect(ja.status()).toBe(201);
  const abrechnungId = (await ja.json()).id;

  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  const abrechnungen = page.getByRole("list", { name: "WEG-Jahresabrechnungen" });
  await abrechnungen.getByRole("button", { name: "Bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "WEG-Jahresabrechnung bearbeiten" });
  await expect(dialog.getByLabel("Kostenart Position 3")).toHaveValue("versicherung");
  await expect(dialog.getByRole("button", { name: "Position 1 nach oben verschieben" })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Position 3 nach unten verschieben" })).toBeDisabled();
  // Die Zeile wandert mit allen Eingaben, auch noch nicht gespeicherten.
  await dialog.getByLabel("Gesamt Position 3").fill("3600");
  await dialog.getByRole("button", { name: "Position 3 nach oben verschieben" }).click();
  await dialog.getByRole("button", { name: "Position 2 nach oben verschieben" }).click();
  await expect(dialog.getByLabel("Bezeichnung Position 1")).toHaveValue("Gebäudeversicherung");
  await expect(dialog.getByLabel("Kostenart Position 1")).toHaveValue("versicherung");
  await expect(dialog.getByLabel("Gesamt Position 1")).toHaveValue("3600");
  await expect(dialog.getByLabel("Belegstelle Position 1")).toHaveValue("S. 3");
  await dialog.getByRole("button", { name: "Position 2 nach unten verschieben" }).click();
  await expect(dialog.getByLabel("Bezeichnung Position 3")).toHaveValue("Allgemeinstrom");
  // Tastatur: Der Knopf behält beim Verschieben den Fokus und folgt der Zeile.
  await dialog.getByRole("button", { name: "Position 1 nach unten verschieben" }).focus();
  await page.keyboard.press("Enter");
  await expect(dialog.getByRole("button", { name: "Position 2 nach unten verschieben" })).toBeFocused();
  await dialog.getByRole("button", { name: "Position 2 nach oben verschieben" }).click();
  await expect(dialog.getByLabel("Bezeichnung Position 1")).toHaveValue("Gebäudeversicherung");
  if (process.env.BILD) await dialog.getByRole("region", { name: "Positionen" }).screenshot({ path: process.env.BILD });
  // Der Dialog schließt erst mit der neuen Liste, auch wenn sie langsam lädt; sonst startet der Plan mit der alten Reihenfolge.
  await page.route(/\/api\/weg-abrechnungen\?/, async (route) => { await new Promise((fertig) => setTimeout(fertig, 700)); await route.continue(); });
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  const gespeichert = await (await request.get(`/api/weg-abrechnungen/${abrechnungId}`)).json();
  expect(gespeichert.positionen.map((p: { bezeichnung: string; belegstelle: string }) => [p.bezeichnung, p.belegstelle])).toEqual([
    ["Gebäudeversicherung", "S. 3"], ["Verwaltervergütung", "Pos. 2"], ["Allgemeinstrom", "Pos. 3"],
  ]);

  // Der Wirtschaftsplan übernimmt die Reihenfolge der Abrechnung und lässt sich selbst umordnen.
  await page.getByRole("button", { name: "Wirtschaftsplan erfassen" }).click();
  const plan = page.getByRole("dialog", { name: "Wirtschaftsplan erfassen" });
  await expect(plan.getByLabel("Kostenart Planposition 1")).toHaveValue("versicherung");
  await plan.getByLabel("Gültig ab").fill("2026-01-01");
  await plan.getByLabel("Hausgeld je Monat (€)").fill("120");
  await plan.getByLabel("Empfänger").fill("TEST-WEG");
  await plan.getByLabel("Plan je Jahr Planposition 1").fill("360");
  await plan.getByLabel("Plan je Jahr Planposition 2").fill("600");
  await plan.getByLabel("Plan je Jahr Planposition 3").fill("240");
  await plan.getByRole("button", { name: "Planposition 3 nach oben verschieben" }).click();
  await expect(plan.getByLabel("Bezeichnung Planposition 2")).toHaveValue("Allgemeinstrom");
  await expect(plan.getByLabel("Plan je Jahr Planposition 2")).toHaveValue("240");
  await plan.getByRole("button", { name: "Speichern" }).click();
  await expect(plan).toBeHidden();
  const plaene = await (await request.get(`/api/wirtschaftsplaene?einheit_id=${einheit.id}`)).json();
  expect(plaene[0].positionen.map((p: { bezeichnung: string }) => p.bezeichnung)).toEqual(["Gebäudeversicherung", "Allgemeinstrom", "Verwaltervergütung"]);
});

test("Speichern wartet, bis die Kostenarten geladen sind", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-WEG-Kostenarten", adresse: "TEST-Weg 12" } })).json();
  const einheit = await (await request.post("/api/einheiten/", { data: { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: "WE Kostenarten" } })).json();
  let freigeben = () => {};
  const angehalten = new Promise<void>((weiter) => { freigeben = weiter; });
  await page.route("**/api/ausgaben/kategorien", async (route) => { await angehalten; await route.continue(); });
  await page.goto(`/einheiten/${einheit.id}?reiter=ergebnis`);
  await page.getByRole("button", { name: "Wirtschaftsplan erfassen" }).click();
  const speichern = page.getByRole("dialog", { name: "Wirtschaftsplan erfassen" }).getByRole("button", { name: "Speichern" });
  await expect(speichern).toBeDisabled();
  freigeben();
  await expect(speichern).toBeEnabled();
});
