// Abnahmeszenario aus dem Entwicklungsplan, vollständig in der Oberfläche:
// Objekt und Einheit anlegen, Mietvertrag mit erster Kondition, Dokument ablegen,
// Mietübersicht prüfen, Zahlung buchen, Startseite.
import { expect, reiterOeffnen, test } from "./fixtures";

const PDF = Buffer.from("%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n");

test("Abnahmeszenario Mietverwaltung", async ({ page }) => {
  // 1. Objekt anlegen
  await page.goto("/objekte");
  await expect(page.getByRole("heading", { name: "Objekte", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Objekt anlegen" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Objekt anlegen" });
  await dialog.getByLabel("Name", { exact: true }).fill("Lindenhof 12");
  await dialog.getByLabel("Adresse", { exact: true }).fill("Lindenhof 12, 12345 Musterstadt");
  await dialog.getByRole("button", { name: "Anlegen" }).click();
  await expect(dialog).toBeHidden();

  // 2. Einheit anlegen
  await page.getByRole("link", { name: /Lindenhof 12/ }).click();
  await expect(page.getByRole("heading", { name: "Lindenhof 12", level: 1 })).toBeVisible();
  const einheitForm = page.getByRole("form", { name: "Einheit anlegen" });
  await einheitForm.getByLabel("Bezeichnung").fill("WE 3");
  await einheitForm.getByLabel("Fläche (m²)").fill("62,5");
  await einheitForm.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WE 3" })).toContainText("frei");

  // 2a. Erwerb erfassen (Kauf mit Datum und Preis, Einheit zuordnen)
  await page.getByRole("button", { name: "Erwerb erfassen" }).click();
  const erwerb = page.getByRole("form", { name: "Erwerb erfassen" });
  await erwerb.getByLabel("Übergang (Nutzen und Lasten)", { exact: true }).fill("2020-05-01");
  await erwerb.getByLabel("Kaufpreis (€)", { exact: true }).fill("420.000,00");
  await erwerb.getByRole("checkbox", { name: /WE 3/ }).check();
  await erwerb.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByRole("list", { name: "Erwerbe" })).toContainText("420.000,00");
  await expect(page.getByRole("row").filter({ hasText: "WE 3" })).toContainText("01.05.2020");

  // 3. Mietvertrag mit erster Kondition anlegen
  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: "Lindenhof 12" });
  await page.getByLabel("Einheit", { exact: true }).selectOption({ label: "WE 3 (Wohnung)" });
  await page.getByLabel("Vorname", { exact: true }).fill("Max");
  await page.getByLabel("Nachname", { exact: true }).fill("TEST-Becker");
  await page.getByLabel("Beginn", { exact: true }).fill("2026-01-01");
  await page.getByLabel("Kaltmiete (€)", { exact: true }).fill("512,30");
  await page.getByLabel("NK-Vorauszahlung (€)", { exact: true }).fill("95,10");
  await page.getByLabel("Stellplatzmiete (€)", { exact: true }).fill("40,20");
  await expect(page.getByText(/647,60\s€/)).toBeVisible();
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();

  await expect(page.getByRole("heading", { name: "Max TEST-Becker", level: 1 })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "01.01.2026" })).toContainText("647,60");

  // 4. Dokument ablegen; dieselbe Datei ein zweites Mal ergibt einen Hinweis
  await reiterOeffnen(page, "Unterlagen");
  await page.getByLabel("Datei auswählen").setInputFiles({ name: "Mietvertrag TEST-Becker.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByRole("button", { name: "Hochladen" }).click();
  await expect(page.getByRole("link", { name: "Mietvertrag TEST-Becker.pdf" })).toBeVisible();
  await page.getByLabel("Datei auswählen").setInputFiles({ name: "Kopie.pdf", mimeType: "application/pdf", buffer: PDF });
  await page.getByRole("button", { name: "Hochladen" }).click();
  await expect(page.getByText(/bereits abgelegt/)).toBeVisible();

  // 5. Mietübersicht Februar 2026: noch nicht bezahlt, Fälligkeit verstrichen
  await page.goto("/mieten?jahr=2026&monat=2");
  const zeile = page.getByRole("row").filter({ hasText: "Max TEST-Becker" });
  await expect(zeile).toContainText("647,60");
  await expect(zeile).toContainText("überfällig"); // Februar 2026 liegt in der Vergangenheit

  // 6. Zahlung buchen (Betrag ist mit dem offenen Betrag vorbelegt)
  await zeile.getByRole("button", { name: /Max TEST-Becker/ }).click();
  const buchen = page.getByRole("form", { name: "Zahlung buchen" });
  await expect(buchen.getByLabel("Betrag (€)")).toHaveValue("647,60");
  await buchen.getByLabel("Kommentar").fill("Überweisung Februar");
  await buchen.getByRole("button", { name: "Zahlung buchen" }).click();
  await expect(page.getByText(/647,60\s€ gebucht/)).toBeVisible();
  await expect(zeile).toContainText("bezahlt");
  // Januar ist noch offen: Februar bezahlt, aber nicht grün (Rückstand aus Vormonaten)
  await expect(zeile).toContainText("Monat bezahlt");
  await expect(zeile).toContainText("Rückstand seit 01/2026");
  await expect(zeile).toContainText("647,60");

  // 6-Storno: Fehlbuchung mit Begründung stornieren; ein Nachweis bleibt im Korrekturprotokoll
  await buchen.getByLabel("Betrag (€)").fill("10");
  await buchen.getByLabel("Kommentar").fill("Fehlbuchung");
  await buchen.getByLabel("Zuordnung").selectOption("keine");
  await buchen.getByRole("button", { name: "Zahlung buchen" }).click();
  const zahlungenImMonat = page.getByRole("region", { name: "Zahlungen im Monat" });
  await zahlungenImMonat.getByRole("listitem").filter({ hasText: "Fehlbuchung" }).getByRole("button", { name: /stornieren/ }).click();
  const storno = page.getByRole("dialog", { name: "Zahlung stornieren?" });
  await storno.getByLabel("Grund").fill("doppelt gebucht");
  await storno.getByRole("button", { name: "Stornieren" }).click();
  await expect(zahlungenImMonat).not.toContainText("Fehlbuchung");
  await buchen.getByLabel("Kommentar").fill("");

  // 6a. Weitere Zahlung ohne Zuordnung buchen, dann im Mietkonto per Vorschlag zuordnen
  await buchen.getByLabel("Betrag (€)").fill("647,60");
  await buchen.getByLabel("Zuordnung").selectOption("keine");
  await buchen.getByRole("button", { name: "Zahlung buchen" }).click();
  await expect(page.getByText(/noch nicht zugeordnet/).first()).toBeVisible();
  await page.getByRole("link", { name: "Vertrag und Mietkonto" }).click();
  await reiterOeffnen(page, "Mietkonto");
  await page.getByRole("button", { name: /647,60\s€ zuordnen/ }).click();
  const zuordnung = page.getByRole("dialog", { name: "Zahlung zuordnen" });
  await expect(zuordnung.getByRole("list", { name: "Zuordnungen" })).toContainText("Jan. 2026"); // älteste offene zuerst
  await zuordnung.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(zuordnung).toBeHidden();
  await expect(page.getByRole("button", { name: /zuordnen$/ })).toHaveCount(0);

  // 6b. Kautionskonto: Einzahlung buchen
  await reiterOeffnen(page, "Kaution");
  const kaution = page.getByRole("form", { name: "Kaution buchen" });
  await kaution.getByLabel("Betrag (€)").fill("1.536,90");
  await kaution.getByRole("button", { name: "Buchen" }).click();
  await expect(page.getByRole("region", { name: "Kautionsbuchungen" })).toContainText("Einzahlung");

  // 6c. Ausgabe erfassen: Hausgeld mit drei Positionen
  await page.getByRole("link", { name: "Ausgaben", exact: true }).click();
  await page.getByRole("button", { name: "Ausgabe erfassen" }).first().click();
  const ausgabe = page.getByRole("form", { name: "Ausgabe" });
  await ausgabe.getByLabel("Objekt", { exact: true }).selectOption({ label: "Lindenhof 12" });
  await ausgabe.getByLabel("Lieferant", { exact: true }).fill("WEG Lindenhof");
  await ausgabe.getByLabel("Kategorie").first().selectOption("hausgeld_umlagefaehig");
  await ausgabe.getByLabel("Betrag (€)").first().fill("180");
  await ausgabe.getByRole("button", { name: "Position hinzufügen" }).click();
  await ausgabe.getByLabel("Kategorie").nth(1).selectOption("weg_ruecklage");
  await ausgabe.getByLabel("Betrag (€)").nth(1).fill("60");
  await expect(ausgabe).toContainText(/240,00\s€/);
  await ausgabe.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WEG Lindenhof" })).toContainText("240,00");

  // 6d. Maßnahme anlegen und Angebot erfassen; Instandhaltung ist Reiter neben Ausgaben
  await page.getByRole("navigation", { name: "Kosten" }).getByRole("link", { name: "Instandhaltung", exact: true }).click();
  await expect(page).toHaveURL(/\/instandhaltung/);
  await page.getByRole("button", { name: "Maßnahme anlegen" }).first().click();
  const mass = page.getByRole("form", { name: "Maßnahme anlegen" });
  await mass.getByLabel("Titel", { exact: true }).fill("Heizung defekt");
  await mass.getByLabel("Objekt", { exact: true }).selectOption({ label: "Lindenhof 12" });
  await mass.getByRole("button", { name: "Anlegen" }).click();
  await page.getByRole("button", { name: /Heizung defekt/ }).click();
  await page.getByLabel("Anbieter", { exact: true }).fill("Heizung TEST-Huber");
  await page.getByLabel("Angebot (€)", { exact: true }).fill("850");
  await page.getByRole("button", { name: "Angebot hinzufügen" }).click();
  await expect(page.getByRole("region", { name: "Angebote" })).toContainText("Heizung TEST-Huber");

  // 7. Startseite: Objekt, offene Posten des laufenden Monats, Wert führt zur Detailseite
  await page.getByRole("link", { name: "Übersicht", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Übersicht", level: 1 })).toBeVisible();
  await expect(page.getByRole("list", { name: "Offene Posten" })).toContainText("Max TEST-Becker");
  await page.getByRole("link", { name: /^Offen / }).click(); // nicht die Kachel „Offenes Mietguthaben“
  await expect(page).toHaveURL(/\/mieten\?.*filter=offen/);
  await page.goto("/");
  await reiterOeffnen(page, "Einnahmen und Kosten");
  await expect(page.getByText(/Portfolio \d{4}/)).toBeVisible(); // Bewirtschaftung
  await reiterOeffnen(page, "Rendite");
  await expect(page.getByRole("link", { name: "Portfoliobericht (PDF)" })).toHaveAttribute("href", /\/api\/reports\/portfolio\/bank\?jahr=\d{4}/); // 5.5
  // Einheitenliste: Mieter mit Link zum Vertrag
  await page.getByRole("link", { name: "Einheiten", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "Lindenhof 12" }).first().getByRole("link", { name: /Max TEST-Becker/ })).toHaveAttribute("href", /\/vertraege\/\d+/);
  await page.getByRole("row").filter({ hasText: "Lindenhof 12" }).first().getByRole("link", { name: /Lindenhof 12/ }).click();
  await expect(page.getByRole("heading", { name: "Lindenhof 12", level: 1 })).toBeVisible();

  // 7a. Objektseite: Bewirtschaftung und Rücklage
  await reiterOeffnen(page, "Einnahmen und Kosten");
  await expect(page.getByText("Überschuss vor Kapitaldienst")).toBeVisible();
  await page.getByRole("button", { name: "Rücklage anlegen" }).click();
  const rl = page.getByRole("form", { name: "Rücklage" });
  await rl.getByLabel("Name", { exact: true }).fill("Instandhaltung");
  await rl.getByLabel("Betrag je Monat (€)", { exact: true }).fill("100");
  await rl.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByRole("list", { name: "Rücklagen" })).toContainText("100,00 €/Monat");

  await reiterOeffnen(page, "Finanzierung und Wert");
  await expect(page.getByRole("group", { name: "Renditen" })).toContainText("Bruttomietrendite"); // 5.4

  // 7a2. Bewertung erfassen: Wertbasis wechselt vom Kaufpreis zur Bewertung
  await page.getByLabel("Wert (€)", { exact: true }).fill("500000");
  await page.getByRole("button", { name: "Bewertung erfassen" }).click();
  await expect(page.getByRole("list", { name: "Bewertungen" })).toContainText("500.000,00");
  await expect(page.getByRole("group", { name: "Beleihung" })).toContainText("Gutachten vom");

  // 7a3. Eigentümer allein für alle Einheiten erfassen (Eigentum je Einheit)
  await reiterOeffnen(page, "Überblick");
  await page.getByLabel("Eigentümer", { exact: true }).selectOption({ label: "Neuer Eigentümer …" });
  await page.getByLabel("Name", { exact: true }).fill("TEST Eigentümer");
  await expect(page.getByLabel("Anteil", { exact: true })).toHaveValue("1");
  await page.getByRole("button", { name: "Eigentum erfassen" }).click();
  await expect(page.getByRole("list", { name: "Eigentumsanteile" })).toContainText("TEST Eigentümer");
  await expect(page.getByRole("list", { name: "Eigentumsanteile" })).toContainText("1/1 (100 %)");

  // 7b. Steueraufstellung mit Export
  await page.getByRole("link", { name: "Steuer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Steuer", level: 1 })).toBeVisible();
  await page.getByLabel("Jahr", { exact: true }).selectOption(String(new Date().getFullYear()));
  await expect(page.getByRole("region", { name: "Aufstellung" })).toContainText("Mieteinnahmen");
  await expect(page.getByRole("link", { name: "CSV" })).toHaveAttribute("href", /\/api\/steuer\/aufstellung\/csv\?erwerb_id=\d+&schluessel=flaeche&jahr=\d{4}/);

  // 7c. Navigation einklappen: Links bleiben bedienbar, Einstellung bleibt nach dem Neuladen
  await page.getByRole("button", { name: "Navigation einklappen" }).click();
  await expect(page.locator("aside[data-leiste='schmal']")).toBeVisible();
  await page.reload();
  await expect(page.locator("aside[data-leiste='schmal']")).toBeVisible();
  await page.getByRole("link", { name: "Ausgaben", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ausgaben", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Navigation ausklappen" }).click();
  await expect(page.locator("aside[data-leiste='breit']")).toBeVisible();

  // 8. Finanzierung: Darlehen für eine Einheit anlegen, Zinsen als Ausgabe übernehmen
  // Bei erfasstem Eigentum braucht die Finanzierung aller Einheiten einen bestätigten Vorschlag.
  await page.goto("/objekte");
  await page.getByRole("link", { name: /Lindenhof 12/ }).click();
  await einheitForm.getByLabel("Bezeichnung").fill("WE 4");
  await einheitForm.getByRole("button", { name: "Einheit anlegen" }).click();
  await expect(page.getByRole("row").filter({ hasText: "WE 4" })).toContainText("frei");
  await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finanzierung", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Darlehen anlegen" }).first().click();
  const dl = page.getByRole("form", { name: "Darlehen anlegen" });
  await dl.getByLabel("Objekt", { exact: true }).selectOption({ label: "Lindenhof 12" });
  await dl.getByRole("checkbox", { name: /WE 3/ }).check();
  await dl.getByLabel("Kreditgeber", { exact: true }).fill("TEST-Sparkasse");
  await dl.getByLabel("Darlehensbetrag (€)", { exact: true }).fill("300000");
  await dl.getByLabel("Zinssatz (% p. a.)", { exact: true }).fill("3");
  await dl.getByLabel("Rate je Monat (€)", { exact: true }).fill("1250");
  await dl.getByLabel("Auszahlung", { exact: true }).fill("2025-01-01");
  await dl.getByRole("button", { name: "Anlegen" }).click();
  await expect(page.getByRole("group", { name: "Plan-Kennzahlen" })).toContainText("1.250,00");
  await expect(page.getByRole("region", { name: "Tilgungsplan", exact: true })).toContainText("2025");
  await page.getByLabel("Jahr der Zinsen").selectOption("2025");
  await page.getByRole("button", { name: "Als eine Ausgabe übernehmen" }).click();
  await expect(page.getByRole("region", { name: "Zinsen übernehmen" })).toContainText("1 Ausgabe(n)");
});
