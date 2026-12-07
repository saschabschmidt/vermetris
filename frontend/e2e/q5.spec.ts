import { expect, test } from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function post(request: APIRequestContext, path: string, data: object) {
  const response = await request.post("/api" + path, { data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

for (const thema of ["hell", "dunkel"]) {
  test("Steuer je Beteiligtem: Schnellweg, GbR und Rechtsformwechsel – " + thema, async ({ page, request }) => {
    const jahr = new Date().getFullYear() - 1;
    const ab = jahr + "-01-01";
    const datum = jahr + "-06-15";
    const suffix = "ST-TEST-" + thema;
    const a = await post(request, "/eigentum/eigentuemer", { name: suffix + "-A", typ: "natuerliche_person" });
    const b = await post(request, "/eigentum/eigentuemer", { name: suffix + "-B", typ: "natuerliche_person" });
    async function objekt(name: string, betrag: number) {
      const o = await post(request, "/immobilien/", { name, adresse: "TEST" });
      const u = await post(request, "/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: name });
      const m = await post(request, "/miete/mieter", { vorname: "TEST", nachname: name });
      const v = await post(request, "/miete/vertraege", { einheit_id: u.id, mieter_id: m.id, startdatum: ab, erste_kondition: { kaltmiete: betrag } });
      await post(request, "/miete/zahlungen", { mietvertrag_id: v.id, datum, betrag, art: "miete", status: "bezahlt" });
      return { o, u, v };
    }
    const quick = await objekt(suffix + "-Schnellweg", 1000);
    await post(request, "/eigentum/anteile", { einheit_ids: [quick.u.id], eigentuemer_id: a.id, anteil: "1", gueltig_ab: ab });
    const gbr = await objekt(suffix + "-Objekt", 10000);
    await post(request, "/ausgaben", { immobilie_id: gbr.o.id, einheit_id: gbr.u.id, datum, bezahlt_am: datum, positionen: [{ kategorie: "verwaltung", betrag: 2000 }] });
    const beleg = await request.post("/api/dokumente", { multipart: { objekt_typ: "immobilie", objekt_id: String(gbr.o.id), kategorie: "sonstiges", datei: { name: suffix + ".pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n% " + suffix + "\n%%EOF\n") } } });
    expect(beleg.ok(), await beleg.text()).toBeTruthy();
    const dokument = await beleg.json();
    await page.addInitScript(t => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/steuer/beteiligte");
    await expect(page.getByRole("navigation", { name: "Jahresablauf" })).toBeVisible();
    const karte = page.getByRole("heading", { name: suffix + "-Schnellweg", exact: true }).locator("..");
    await karte.getByLabel("AfA", { exact: true }).selectOption("keine");
    await karte.getByRole("button", { name: "Vorschlag und Jahresdaten bestätigen" }).click();
    const tabelle = page.getByRole("table", { name: "Steuerliche Zuordnung je Beteiligtem" });
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-A" })).toContainText("1.000,00");
    await page.getByRole("button", { name: "Neuen Kreis anlegen" }).click();
    const form = page.locator("form").filter({ has: page.getByRole("button", { name: "Kreis speichern" }) });
    await form.getByLabel("Name des Kreises").fill(suffix + "-GbR");
    await form.getByLabel("Rechtsform", { exact: true }).selectOption("vv_gbr");
    await form.getByLabel("Vermögensverwaltende Vermietung und steuerliche Auswertbarkeit bestätigt").check();
    await form.getByRole("button", { name: "Einheit hinzufügen" }).click();
    await form.getByLabel("Einheit", { exact: true }).selectOption(String(gbr.u.id));
    for (const [i, person] of [a, b].entries()) {
      await form.getByRole("button", { name: "Beteiligten hinzufügen" }).click();
      await form.getByLabel("Beteiligter", { exact: true }).nth(i).selectOption(String(person.id));
      await form.getByLabel("Rolle", { exact: true }).nth(i).selectOption("gesellschafter");
      await form.getByLabel("Nenner", { exact: true }).nth(i).fill("2");
    }
    await form.getByLabel("AfA", { exact: true }).selectOption("keine");
    await form.getByRole("button", { name: "Kreis speichern" }).click();
    const jahresform = page.locator("form").filter({ has: page.getByRole("button", { name: "Jahresregeln speichern" }) });
    await jahresform.getByLabel("Verfahren", { exact: true }).selectOption("feststellung");
    await jahresform.getByLabel("Verteilregel", { exact: true }).selectOption("vereinbart");
    // Abweichende Verteilung muss vor Beginn des Steuerjahres vereinbart sein.
    await jahresform.getByLabel("Vereinbart am").fill((jahr - 1) + "-12-01");
    await jahresform.getByLabel("Beleg", { exact: true }).selectOption(String(dokument.id));
    await jahresform.getByLabel("Begründung der abweichenden Verteilung").fill("TEST-Regel");
    for (const [i, z] of ["3", "2"].entries()) {
      await jahresform.getByLabel("Zähler", { exact: true }).nth(i).fill(z);
      await jahresform.getByLabel("Nenner", { exact: true }).nth(i).fill("5");
    }
    await jahresform.getByLabel("Verteilregel fachlich geprüft und bestätigt").check();
    await jahresform.getByRole("button", { name: "Jahresregeln speichern" }).click();
    await page.getByRole("button", { name: "Jahresvollständigkeit bestätigen" }).click();
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-A" })).toContainText("4.800,00");
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-B" })).toContainText("3.200,00");
    await page.getByRole("button", { name: "4. AfA & Sonderposten", exact: true }).click();
    await expect(page.locator("#q5-schritt-4")).toBeFocused();
    await page.getByText("Sonderposten und Sonderzuordnungen", { exact: true }).click();
    const sonderform = page.getByRole("form", { name: "Sonderposten", exact: true });
    await sonderform.getByLabel("Beteiligter").selectOption(String(a.id));
    await sonderform.getByLabel("Betrag (€)").fill("500");
    await sonderform.getByLabel("Zahlungsdatum").fill(datum);
    await sonderform.getByLabel("Begründung").fill("TEST-Sonderkosten");
    await sonderform.getByLabel("Beleg").selectOption(String(dokument.id));
    await sonderform.getByLabel("Fachlich geprüft und bestätigt").check();
    await sonderform.getByRole("button", { name: "Sonderposten speichern" }).click();
    await page.getByRole("button", { name: "Jahresvollständigkeit bestätigen" }).click();
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-A" })).toContainText("4.300,00");
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-B" })).toContainText("3.200,00");
    await expect(tabelle.getByRole("row").filter({ hasText: "Gemeinschaft gesamt" })).toContainText("7.500,00");
    await page.getByRole("button", { name: "7. Export", exact: true }).click();
    await expect(page.locator("#q5-schritt-7")).toBeFocused();
    await expect(page.getByRole("link", { name: "CSV exportieren", exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "PDF exportieren", exact: true })).toBeVisible();
    const csv = await request.get(await page.getByRole("link", { name: "CSV exportieren", exact: true }).getAttribute("href") ?? "");
    expect(csv.ok()).toBeTruthy();
    expect(await csv.text()).toContain("7500,00");
    const kreisId = await page.getByLabel("Zurechnungskreis", { exact: true }).inputValue();
    await page.goto("/mieten?jahr=" + jahr + "&monat=6&vertrag=" + gbr.v.id);
    await page.getByRole("button", { name: "Zahlung vom " + datum + " stornieren", exact: true }).click();
    const storno = page.getByRole("dialog", { name: "Zahlung stornieren?" });
    await storno.getByLabel("Grund").fill("TEST-Storno");
    await storno.getByRole("button", { name: "Stornieren", exact: true }).click();
    await expect(storno).toHaveCount(0);
    await page.goto("/steuer/beteiligte");
    await page.getByLabel("Zurechnungskreis", { exact: true }).selectOption(kreisId);
    await expect(page.getByRole("table", { name: "Abweichungen zum bestätigten Abschluss" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Prüfliste exportieren (CSV)", exact: true })).toBeVisible();
    await expect(tabelle).toHaveCount(0);
    await page.getByRole("button", { name: "Kreis bearbeiten" }).click();
    await form.getByRole("button", { name: "Beteiligten entfernen" }).first().click();
    await form.getByLabel("Nenner", { exact: true }).fill("1");
    await form.getByLabel("AfA", { exact: true }).selectOption("keine");
    await form.getByRole("button", { name: "Kreis speichern" }).click();
    await expect(tabelle).toHaveCount(0);
    await page.getByText("Sonderposten und Sonderzuordnungen", { exact: true }).click();
    await expect(page.getByText(/Inaktiv – deaktiviert oder Beteiligter entfernt/)).toBeVisible();
    await page.getByRole("button", { name: "Kreis bearbeiten" }).click();
    await form.getByLabel("Rechtsform", { exact: true }).selectOption("gmbh");
    await form.getByRole("button", { name: "Kreis speichern" }).click();
    await expect(page.getByText("Nicht unterstützt", { exact: true })).toBeVisible();
    await expect(tabelle).toHaveCount(0);
    await page.getByRole("button", { name: "Kreis bearbeiten" }).click();
    await form.getByLabel("Rechtsform", { exact: true }).selectOption("vv_gbr");
    await form.getByLabel("Vermögensverwaltende Vermietung und steuerliche Auswertbarkeit bestätigt").check();
    await form.getByLabel("AfA", { exact: true }).selectOption("keine");
    await form.getByRole("button", { name: "Kreis speichern" }).click();
    await page.getByRole("button", { name: "2. Verfahren & Verteilung", exact: true }).click();
    await expect(jahresform.getByLabel("Verteilregel", { exact: true })).toHaveValue("beteiligungsquote");
    await expect(jahresform.getByLabel("Vereinbart am")).toHaveCount(0);
    await expect(tabelle).toHaveCount(0);
  });
}

for (const thema of ["hell", "dunkel"]) {
  test("Steuer je Beteiligtem: Eigentümerwechsel, Sammelbestätigung und offene Nachzahlung – " + thema, async ({ page, request }) => {
    const jahr = new Date().getFullYear() - 1;
    const ab = jahr + "-01-01";
    const bis = jahr + "-12-31";
    const suffix = "ST-TEST-WECHSEL-" + thema;
    const a = await post(request, "/eigentum/eigentuemer", { name: suffix + "-A", typ: "natuerliche_person" });
    const b = await post(request, "/eigentum/eigentuemer", { name: suffix + "-B", typ: "natuerliche_person" });
    const o = await post(request, "/immobilien/", { name: suffix, adresse: "TEST" });
    const u = await post(request, "/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: suffix });
    const m = await post(request, "/miete/mieter", { vorname: "TEST", nachname: suffix });
    const v = await post(request, "/miete/vertraege", { einheit_id: u.id, mieter_id: m.id, startdatum: ab, erste_kondition: { kaltmiete: 1000 } });
    const kontoResponse = await request.get("/api/miete/vertraege/" + v.id + "/mietkonto");
    expect(kontoResponse.ok(), await kontoResponse.text()).toBeTruthy();
    const konto = await kontoResponse.json() as { forderungen: { id: number; monat: string; typ: string }[] };
    for (let monat = 1; monat <= 12; monat++) {
      const prefix = jahr + "-" + String(monat).padStart(2, "0");
      const f = konto.forderungen.find(f => f.monat === prefix + "-01" && f.typ === "kaltmiete");
      expect(f).toBeDefined();
      await post(request, "/miete/zahlungen", { mietvertrag_id: v.id, datum: prefix + "-10", betrag: 1000, art: "miete", status: "bezahlt",
        zuordnungen: [{ forderung_id: f!.id, betrag: 1000 }] });
    }
    const k = await post(request, "/steuer/q5/kreise", { name: suffix + "-Kreis", rechtsform: "alleineigentum", auswertbar: true, gueltig_ab: ab, gueltig_bis: bis,
      einheiten: [{ einheit_id: u.id, gueltig_ab: ab, gueltig_bis: bis, afa_status: "keine" }],
      beteiligte: [{ eigentuemer_id: a.id, rolle: "alleineigentuemer", zaehler: 1, nenner: 1, gueltig_ab: ab, gueltig_bis: jahr + "-06-30" },
        { eigentuemer_id: b.id, rolle: "alleineigentuemer", zaehler: 1, nenner: 1, gueltig_ab: jahr + "-07-01", gueltig_bis: bis }] });
    const rules = await request.put("/api/steuer/q5/kreise/" + k.id + "/jahr?jahr=" + jahr, { data: {
      verfahren: { status: "einzel" }, regel: { art: "beteiligungsquote", bestaetigt: true }, kostenschluessel: []
    } });
    expect(rules.ok(), await rules.text()).toBeTruthy();
    await page.addInitScript(t => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/steuer/beteiligte");
    await page.getByLabel("Zurechnungskreis", { exact: true }).selectOption(String(k.id));
    const tabelle = page.getByRole("table", { name: "Steuerliche Zuordnung je Beteiligtem" });
    await expect(tabelle).toHaveCount(0);
    const ablauf = page.getByRole("navigation", { name: "Jahresablauf" });
    await expect(ablauf.getByRole("status")).toContainText("12 offene Posten");
    const pruefliste = page.getByRole("table", { name: "Beleg-Prüfliste", exact: true });
    await pruefliste.getByRole("button", { name: "Abschnitte bestätigen", exact: true }).first().click();
    await expect(page.locator("#q5-abschnitt summary")).toBeFocused();
    await page.getByLabel("Zahlungen im Leistungszeitraum an die jeweils Berechtigten zugeflossen bzw. von ihnen getragen – bestätigt", { exact: true }).check();
    await page.getByRole("button", { name: "Abschnittsvorschläge bestätigen", exact: true }).click();
    await page.getByRole("button", { name: "Jahresvollständigkeit bestätigen", exact: true }).click();
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-A" })).toContainText("6.000,00");
    await expect(tabelle.getByRole("row").filter({ hasText: suffix + "-B" })).toContainText("6.000,00");
    await expect(tabelle).not.toContainText("5.950,68");
    await expect(tabelle).not.toContainText("6.049,32");
    await expect(ablauf.getByRole("status")).toContainText("0 offene Posten");
    // Eine Nachzahlung ohne eindeutigen Leistungszeitraum bleibt offen.
    await post(request, "/miete/zahlungen", { mietvertrag_id: v.id, datum: jahr + "-12-20", betrag: 1200, art: "miete", status: "bezahlt", kommentar: "TEST-Nachzahlung" });
    await page.reload();
    await page.getByLabel("Zurechnungskreis", { exact: true }).selectOption(String(k.id));
    await expect(page.getByRole("link", { name: "Prüfliste exportieren (CSV)", exact: true })).toBeVisible();
    await expect(tabelle).toHaveCount(0);
    await expect(ablauf.getByRole("status")).toContainText("1 offene Posten");
    const zeile = pruefliste.getByRole("row").filter({ hasText: "1.200,00" });
    await expect(zeile).toContainText("Leistungszeitraum fehlt");
    await expect(zeile.getByRole("button")).toHaveCount(1);
    await zeile.getByRole("button", { name: "Einzeln zuordnen" }).click();
    const postenform = page.getByRole("form", { name: /^Postenzurechnung / }).filter({ hasText: "1.200,00" });
    await expect(postenform).toBeFocused();
    await postenform.getByLabel("Zurechnung", { exact: true }).selectOption("person");
    await postenform.getByLabel("Berechtigte Person").selectOption(String(a.id));
    await postenform.getByLabel("Begründung").fill("TEST-Entwurf");
    await postenform.getByLabel("Zurechnung", { exact: true }).selectOption("offen");
    await expect(postenform.getByLabel("Berechtigte Person")).toHaveCount(0);
    await expect(postenform.getByLabel("Begründung")).toHaveValue("");
  });
}
