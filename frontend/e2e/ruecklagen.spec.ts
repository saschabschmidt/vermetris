// Rücklagen: Zuführungsart „€ je m² und Jahr“ mit Live-Vorschau im Formular.
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

test("Instandhaltungsrücklage mit 12 €/m²/Jahr anlegen: Vorschau und Bestand stimmen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Ruecklagenhaus", adresse: "Weg 5" } })).json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 1", flaeche: 250 } });
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 2", flaeche: 162.5 } });

  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  const anlegen = page.getByRole("button", { name: "Rücklage anlegen" });
  await expect(anlegen).toBeVisible();
  await anlegen.click();
  const dialog = page.getByRole("dialog", { name: "Rücklage anlegen" });
  await dialog.getByLabel("Name").fill("Instandhaltung");
  await dialog.getByLabel("Zuführung").selectOption("flaeche");
  await dialog.getByLabel("€ je m² und Jahr", { exact: true }).fill("12,00");
  await expect(dialog.getByLabel("Zuführungsvorschau")).toHaveText("412,5 m² × 12,00 € ÷ 12 = 412,50 € je Monat");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  const liste = page.getByRole("list", { name: "Rücklagen" });
  await expect(liste).toContainText("Instandhaltung");
  await expect(liste).toContainText("12,00 €/m²/Jahr (derzeit 412,50 €/Monat)");
  await expect(liste).toContainText("412,50 €");

  const api = await request.get(`/api/ruecklagen?immobilie_id=${o.id}`);
  expect(api.ok()).toBeTruthy();
  const topf = (await api.json())[0];
  expect(topf.zufuehrung_art).toBe("flaeche");
  expect(topf.flaeche_aktuell).toBeCloseTo(412.5);
  expect(topf.zufuehrung_aktuell).toBeCloseTo(412.5);
  expect(topf.bestand).toBeCloseTo(412.5);
});

test("Rücklage an der Admin-Einheit anlegen: vorbelegte Einheit, Bestand je m²", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Einheitenhaus", adresse: "Weg 9" } })).json();
  const we1 = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 1", flaeche: 50 } })).json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 2", flaeche: 75 } });

  await page.goto(`/einheiten/${we1.id}?reiter=ergebnis`);
  const anlegen = page.getByRole("button", { name: "Rücklage anlegen" });
  await expect(anlegen).toBeVisible();
  await anlegen.click();
  const dialog = page.getByRole("dialog", { name: "Rücklage anlegen" });
  await dialog.getByLabel("Name").fill("Instandhaltung WE 1");
  await dialog.getByLabel("Zuführung").selectOption("flaeche");
  await dialog.getByLabel("€ je m² und Jahr", { exact: true }).fill("12,00");
  await expect(dialog.getByLabel("Zuführungsvorschau")).toHaveText("50 m² × 12,00 € ÷ 12 = 50,00 € je Monat");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  const liste = page.getByRole("list", { name: "Rücklagen" });
  await expect(liste).toContainText("Instandhaltung WE 1");
  await expect(liste).toContainText("50,00 €");
  const api = await request.get(`/api/ruecklagen?einheit_id=${we1.id}`);
  expect(api.ok()).toBeTruthy();
  const toepfe = await api.json();
  expect(toepfe).toHaveLength(1);
  expect(toepfe[0].einheit_id).toBe(we1.id);
  expect(toepfe[0].flaeche_aktuell).toBeCloseTo(50);
  expect(toepfe[0].bestand).toBeCloseTo(50);

  // Objektseite: Beim Bearbeiten des Einheitstopfs zeigt die Vorschau nur dessen Fläche (50 m², nicht 125 m²)
  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  const ruecklagenListe = page.getByRole("list", { name: "Rücklagen" });
  await ruecklagenListe.getByRole("button", { name: /Instandhaltung WE 1/ }).click();
  await ruecklagenListe.getByRole("button", { name: "Bearbeiten" }).click();
  const bearbeiten = page.getByRole("dialog", { name: "Rücklage bearbeiten" });
  await expect(bearbeiten.getByLabel("Zuführungsvorschau")).toHaveText("50 m² × 12,00 € ÷ 12 = 50,00 € je Monat");
  await bearbeiten.getByRole("button", { name: "Abbrechen" }).click();
});

test("Entnahme mit Rechnung: Betrag übernommen, Eingaben bleiben bei Fehlern, Rückfrage vor dem Löschen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Entnahmehaus", adresse: "Weg 12" } })).json();
  const we = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE 1", flaeche: 50 } })).json();
  const jahr = new Date().getFullYear();
  await request.post("/api/ausgaben", { data: { datum: `${jahr}-01-02`, bezahlt_am: `${jahr}-01-03`, immobilie_id: o.id, einheit_id: we.id, lieferant: "TEST-Heizungsbau",
    positionen: [{ kategorie: "instandhaltung", betrag: 400 }] } });
  await request.post("/api/ruecklagen", { data: { immobilie_id: o.id, einheit_id: we.id, name: "TEST-Reparaturen", anfangsbestand: 1000, beginn: `${jahr}-01-01` } });
  await request.post("/api/ruecklagen", { data: { immobilie_id: o.id, name: "TEST-Dach", beginn: `${jahr}-01-01` } });

  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  const liste = page.getByRole("list", { name: "Rücklagen" });
  await expect(liste.getByRole("button", { name: /TEST-Reparaturen/ })).toContainText("TEST-WE 1 (Wohnung)");
  await expect(liste.getByRole("button", { name: /TEST-Dach/ })).toContainText("ganzes Objekt");

  await liste.getByRole("button", { name: /TEST-Reparaturen/ }).click();
  await liste.getByLabel("Rechnung").selectOption({ label: `02.01.${jahr} · TEST-Heizungsbau · 400,00 €` });
  await expect(liste.getByLabel("Betrag (€)")).toHaveValue("400,00");
  await expect(liste.getByLabel("Datum")).toHaveValue(`${jahr}-01-03`);

  // Zu hoher Betrag wird abgelehnt, die Eingaben bleiben stehen
  await liste.getByLabel("Betrag (€)").fill("500,00");
  await liste.getByLabel("Notiz").fill("TEST-Notiz");
  await liste.getByRole("button", { name: "Buchen" }).click();
  await expect(liste.getByText("Die Entnahme übersteigt die Rechnung")).toBeVisible();
  await expect(liste.getByLabel("Betrag (€)")).toHaveValue("500,00");
  await expect(liste.getByLabel("Notiz")).toHaveValue("TEST-Notiz");

  await liste.getByLabel("Betrag (€)").fill("400,00");
  await liste.getByRole("button", { name: "Buchen" }).click();
  const bewegungen = page.getByRole("list", { name: "Bewegungen TEST-Reparaturen" });
  await expect(bewegungen).toContainText("mit Rechnung");
  // Vollständig entnommene Rechnungen stehen nicht mehr zur Wahl
  await expect(liste.getByLabel("Rechnung").locator("option")).toHaveText(["ohne"]);
  await expect(page.getByText("Entnahmen aus Rücklagen")).toBeVisible();

  await bewegungen.getByRole("button", { name: "Bewegung löschen" }).click();
  const frage = page.getByRole("dialog", { name: "Bewegung löschen?" });
  await frage.getByRole("button", { name: "Abbrechen" }).click();
  await expect(bewegungen).toContainText("mit Rechnung");
  await bewegungen.getByRole("button", { name: "Bewegung löschen" }).click();
  await frage.getByRole("button", { name: "Löschen" }).click();
  await expect(bewegungen).toBeHidden();
});

test("Zuführung ab einem Monat ändern: bisheriger Bestand bleibt, Änderung löschbar", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Stufenhaus", adresse: "Weg 13" } })).json();
  const jetzt = new Date();
  const monat = (versatz: number) => {
    const d = new Date(jetzt.getFullYear(), jetzt.getMonth() + versatz, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
  };
  await request.post("/api/ruecklagen", { data: { immobilie_id: o.id, name: "TEST-Topf", zufuehrung_wert: 100, beginn: monat(-2) } });

  await page.goto(`/objekte/${o.id}?reiter=ergebnis`);
  const topf = page.getByRole("list", { name: "Rücklagen" }).getByRole("button", { name: /TEST-Topf/ });
  await topf.click();
  await page.getByRole("button", { name: "Zuführung ändern" }).click();
  const dialog = page.getByRole("dialog", { name: "Zuführung ändern" });
  await expect(dialog.getByLabel("Gültig ab")).toHaveValue(monat(1));
  await dialog.getByLabel("Betrag je Monat (€)").fill("150,00");
  await dialog.getByLabel("Gültig ab").fill(monat(0));
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();

  await expect(topf).toContainText("150,00 €/Monat");
  const zeile = page.getByRole("list", { name: "Rücklagen" }).getByRole("listitem").filter({ hasText: "TEST-Topf" }).first();
  await expect(zeile).toContainText("350,00 €"); // zweimal 100 € und einmal 150 €
  const stufen = page.getByRole("list", { name: "Zuführungen TEST-Topf" });
  await expect(stufen.getByRole("listitem")).toHaveCount(2);

  // „Bearbeiten“ weist auf die Rückwirkung hin
  await page.getByRole("button", { name: "Bearbeiten" }).last().click();
  const bearbeiten = page.getByRole("dialog", { name: "Rücklage bearbeiten" });
  await bearbeiten.getByLabel("Betrag je Monat (€)").fill("200,00");
  await expect(bearbeiten).toContainText("rückwirkend ab Beginn");
  await bearbeiten.getByRole("button", { name: "Abbrechen" }).click();

  await stufen.getByRole("button", { name: "Geänderte Zuführung löschen" }).click();
  await page.getByRole("dialog", { name: "Geänderte Zuführung löschen?" }).getByRole("button", { name: "Löschen" }).click();
  await expect(zeile).toContainText("300,00 €");
});

test("Startseite Bewirtschaftung: Einheiten als Hauptzeilen mit Link, gemeinsame Werte je Objekt", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "StartHaus", adresse: "Weg 11" } })).json();
  const we1 = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 1", flaeche: 50 } })).json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 2", flaeche: 75 } });
  const jahr = new Date().getFullYear(); // gemeinsame Ausgabe im Jahr der Jahreswahl auf der Startseite
  await request.post("/api/ausgaben", { data: { datum: `${jahr}-01-10`, bezahlt_am: `${jahr}-01-10`, immobilie_id: o.id,
    positionen: [{ kategorie: "grundsteuer", betrag: 60 }] } });

  await page.goto("/?reiter=ergebnis");
  // Bewirtschaftungstabelle: Einheiten als Hauptzeilen, darunter je Objekt die gemeinsamen Werte
  const tabelle = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Einheit" }) })
    .filter({ has: page.getByRole("columnheader", { name: "Kapitaldienst" }) });
  const we1Zeile = tabelle.getByRole("row").filter({ hasText: "StartHaus" }).filter({ hasText: "WE 1" });
  await expect(we1Zeile).toBeVisible();
  await expect(we1Zeile.getByRole("link", { name: "WE 1" })).toHaveAttribute("href", `/einheiten/${we1.id}`);
  await expect(tabelle.getByRole("row").filter({ hasText: "StartHaus" }).filter({ hasText: "WE 2" })).toBeVisible();
  const gemeinsam = tabelle.getByRole("row").filter({ hasText: "StartHaus" }).filter({ hasText: "Gemeinsam" });
  await expect(gemeinsam).toBeVisible();
  await expect(gemeinsam).toContainText("60,00");
});

test("Überweisung im Bankabgleich einer Rücklage zuordnen und auf gebuchte Einlagen umstellen", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "TEST-Bankhaus", adresse: "Weg 14" } })).json();
  const we = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "TEST-WE 7" } })).json();
  const jahr = new Date().getFullYear();
  await request.post("/api/ruecklagen", { data: { immobilie_id: o.id, einheit_id: we.id, name: "TEST-Bankruecklage", zufuehrung_wert: 100,
    beginn: `${jahr}-01-01`, ende: `${jahr}-01-31`, anfangsbestand: 40 } });
  const konto = await (await request.post("/api/bankkonten", { data: { name: "TEST-Konto Rücklage" } })).json();

  await page.goto(`/bank?konto=${konto.id}`);
  const csv = ["Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID", `01.01.${jahr};-100,00;TEST-Tagesgeld;Sparen;RL-1`].join("\n");
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({ name: "ruecklage.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  await page.getByRole("button", { name: "1 Umsatz importieren" }).or(page.getByRole("button", { name: "1 Umsätze importieren" })).click();
  await sammelpruefungSchliessen(page);
  await page.getByRole("row").filter({ hasText: "TEST-Tagesgeld" }).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("ruecklage");
  await expect(dialog.getByLabel("Art", { exact: true })).toHaveValue("einlage");
  await dialog.getByLabel("Rücklage", { exact: true }).selectOption({ label: "TEST-Bankruecklage · TEST-WE 7 (Wohnung) · TEST-Bankhaus" });
  await expect(dialog).toContainText("stecken schon 100,00 € geplante Zuführung");
  await expect(dialog).toContainText("beträgt dann 40,00 €");
  await dialog.getByRole("button", { name: "Nur gebuchte Einlagen zählen" }).click();
  await expect(dialog.getByRole("button", { name: "Nur gebuchte Einlagen zählen" })).toBeHidden();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByRole("list", { name: "Zuordnungen" })).toContainText("Einlage · TEST-Bankruecklage · TEST-WE 7 (Wohnung)");
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  // Startseite: alle Rücklagen, der Name führt zur Einheit
  await page.goto("/?reiter=ergebnis");
  const block = page.locator('[data-block="ruecklagen"]');
  const zeile = block.getByRole("row").filter({ hasText: "TEST-Bankruecklage" });
  await expect(zeile).toContainText("TEST-Bankhaus");
  await expect(zeile).toContainText("140,00"); // Anfangsbestand und Einlage, ohne Plan
  await zeile.getByRole("link", { name: "TEST-Bankruecklage" }).click();
  await expect(page).toHaveURL(new RegExp(`/einheiten/${we.id}#block-ruecklagen-titel$`));

  // Aus der Bank gebuchte Bewegungen haben keinen Löschknopf
  await page.getByRole("list", { name: "Rücklagen" }).getByRole("button", { name: /TEST-Bankruecklage/ }).click();
  await expect(page.getByText("zählt nur gebuchte Einlagen")).toBeVisible();
  const bewegungen = page.getByRole("list", { name: "Bewegungen TEST-Bankruecklage" });
  await expect(bewegungen).toContainText("Bankumsatz: TEST-Tagesgeld");
  await expect(bewegungen.getByRole("button", { name: "Bewegung löschen" })).toHaveCount(0);
});
