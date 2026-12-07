import { expect, tabellenzellen, test } from "./fixtures";

for (const thema of ["hell", "dunkel"] as const) {
  test(`Cashflow mit Prognose (${thema})`, async ({ page, request }) => {
    const heute = new Date();
    const monat = `${heute.getFullYear()}-${String(heute.getMonth() + 1).padStart(2, "0")}`;
    const datum = monat + "-01";
    const o = await request.post("/api/immobilien/", { data: { name: `Cashflow ${thema}`, adresse: "Testweg" } });
    expect(o.ok()).toBeTruthy();
    const immo = await o.json();
    const er = await request.post("/api/einheiten/", { data: { immobilie_id: immo.id, typ: "Wohnung", bezeichnung: "CF Wohnung" } });
    expect(er.ok()).toBeTruthy();
    const e = await er.json();
    const m = await request.post("/api/miete/mieter", { data: { vorname: "Test", nachname: thema } });
    expect(m.ok()).toBeTruthy();
    const v = await request.post("/api/miete/vertraege", { data: { einheit_id: e.id, mieter_id: (await m.json()).id, startdatum: datum, erste_kondition: { kaltmiete: 1000 } } });
    expect(v.ok()).toBeTruthy();
    const a = await request.post("/api/ausgaben", { data: { immobilie_id: immo.id, einheit_id: e.id, datum, bezahlt_am: datum, positionen: [{ kategorie: "verwaltung", betrag: 120 }] } });
    expect(a.ok()).toBeTruthy();
    const z = await request.post("/api/miete/zahlungen", { data: { mietvertrag_id: (await v.json()).id, datum, betrag: 1000, art: "miete", status: "bezahlt" } });
    expect(z.ok()).toBeTruthy();
    const d = await request.post("/api/finanzierung/darlehen", { data: { immobilie_id: immo.id, einheit_ids: [e.id], kreditgeber: "Testbank", ursprungsbetrag: 50000, zinssatz: 3, rate: 400, art: "annuitaet", laufzeit_beginn: datum } });
    expect(d.ok()).toBeTruthy();
    const vorlage = await request.post("/api/vorlagen", { data: {
      bezeichnung: "Testserie Cashflow", immobilie_id: immo.id, einheit_id: e.id, erster_termin: datum,
      turnus: "monatlich", positionen: [{ kategorie: "verwaltung", betrag: 25 }],
    } });
    expect(vorlage.ok()).toBeTruthy();
    const termin = await request.post(`/api/kostenserien/einzel/${(await vorlage.json()).id}`, { data: { termine: [datum] } });
    expect(termin.ok()).toBeTruthy();
    const antwort = await request.get("/api/analytics/cashflow", { params: { ebene: "einheit", einheit_id: e.id, von: datum, prognose_jahre: 1 } });
    expect(antwort.ok()).toBeTruthy();
    const daten = await antwort.json();
    const prognose = daten.punkte.find((p: { art: string }) => p.art === "prognose");
    expect(prognose.netto).toBeGreaterThan(0);
    await page.addInitScript((t) => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/");
    await page.getByRole("link", { name: "Analysen" }).first().click();
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    await page.getByLabel("Cashflow-Ebene").selectOption("einheit");
    await page.getByLabel("Cashflow-Einheit").selectOption(String(e.id));
    await page.getByLabel("Ist-Beginn").fill(monat);
    await page.getByLabel("Prognose (Jahre)").fill("1");
    await expect(page.getByRole("figure", { name: "Netto-Cashflow je Periode" }).locator(".recharts-bar-rectangle").first()).toBeVisible();
    await expect(page.getByRole("figure", { name: "Kumulierter Cashflow", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Cashflow-Tabelle anzeigen", exact: true }).click();
    const tabelle = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Netto", exact: true }) });
    const zelle = await tabellenzellen(tabelle);
    const einheitszeilen = tabelle.getByRole("row").filter({ has: page.getByRole("cell", { name: "Einheit", exact: true }) });
    const istzeile = einheitszeilen.filter({ has: page.getByRole("cell", { name: "Ist", exact: true }) }).first();
    await expect(zelle(istzeile, "Fällige Serienausgaben offen")).toContainText("25,00");
    await expect(zelle(istzeile, "Ausgaben")).toContainText("120,00");
    const zeile = einheitszeilen.filter({ hasText: "Prognose" }).first();
    const euro = (n: number) => n.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const felder = {
      einnahmen: "Einnahmen", ausgaben: "Ausgaben", faellige_serienausgaben: "Fällige Serienausgaben offen",
      zins: "Zins", tilgung: "Tilgung", kapitaldienst_unaufgeteilt: "Kapitaldienst (nicht aufgeteilt)",
      kapitaldienst_gesamt: "Kapitaldienst gesamt", netto: "Netto", kumuliert: "Kumuliert ab Ist-Beginn",
      kumuliert_prognose: "Kumuliert ab Prognosebeginn",
    };
    for (const [feld, name] of Object.entries(felder)) {
      const wert = prognose[feld];
      await expect(zelle(zeile, name)).toContainText(wert == null ? "–" : euro(wert));
    }
    await expect(page.getByText("Objektebene, nicht auf Einheiten verteilt", { exact: true }).first()).toBeVisible();
  });
}
