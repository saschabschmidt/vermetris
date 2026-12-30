import type { APIRequestContext } from "@playwright/test";
import { expect, reiterOeffnen, test } from "./fixtures";

async function neu(request: APIRequestContext, pfad: string, data: object) {
  const antwort = await request.post(`/api${pfad}`, { data });
  expect(antwort.ok(), await antwort.text()).toBeTruthy();
  return (await antwort.json()).id as number;
}

/** Zwei Käufe im selben Haus; der erste umfasst einen Stellplatz auf einem eigenen Grundstück, vermietet mit der Wohnung. */
async function bestand(request: APIRequestContext, name: string) {
  const haus = await neu(request, "/immobilien/", { name: `${name} Haus`, adresse: "TEST-Bankweg 1" });
  const platz = await neu(request, "/immobilien/", { name: `${name} Platz`, adresse: "TEST-Bankweg 9" });
  const einheit = (immobilie_id: number, typ: string, kuerzel: string, flaeche?: number) => neu(request, "/einheiten/", { immobilie_id, typ, bezeichnung: `${name}-${kuerzel}`, flaeche });
  const a = await einheit(haus, "Wohnung", "A", 50);
  const b = await einheit(haus, "Wohnung", "B", 70);
  const sp = await einheit(platz, "Stellplatz", "SP");
  const kauf = await neu(request, "/erwerbe", { bezeichnung: `${name} Kauf 1`, datum: "2021-01-01", kaufpreis: 150000, nebenkosten: 15000, einheit_ids: [a, sp] });
  await neu(request, "/erwerbe", { bezeichnung: `${name} Kauf 2`, datum: "2022-01-01", kaufpreis: 200000, nebenkosten: 20000, einheit_ids: [b] });
  const mieter = await neu(request, "/miete/mieter", { vorname: name, nachname: "Mieter" });
  await neu(request, "/miete/vertraege", { einheit_id: a, weitere_einheit_ids: [sp], mieter_id: mieter, startdatum: "2024-01-01", erste_kondition: { kaltmiete: 500, nk_vorauszahlung: 100 } });
  return { haus, a, b, sp, kauf };
}

test("Unterlagen für die Bank: Auswahl nach Erwerb gilt für Tabellen und Berichte", async ({ page, request }) => {
  const { a, sp } = await bestand(request, "TEST-BU");
  await page.goto("/finanzierung");
  await reiterOeffnen(page, "Unterlagen für die Bank");
  await expect(page.getByRole("heading", { name: "Unterlagen für die Bank", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "Auswahl leeren" }).click();
  await expect(page.getByText("Bitte mindestens eine Einheit auswählen.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Bankbericht (PDF)" })).toBeDisabled();

  await page.getByRole("checkbox", { name: "TEST-BU Kauf 1", exact: true }).check();
  await expect(page).toHaveURL(`/finanzierung/bankunterlagen?einheiten=${a},${sp}`.replaceAll(",", "%2C"));
  await expect(page.getByText(/^2 von \d+ Einheiten ausgewählt/)).toBeVisible();
  const tabelle1 = page.locator("section").filter({ has: page.getByRole("heading", { name: "1. Finanzierung und Marktwert" }) });
  await expect(tabelle1).toContainText("TEST-BU Kauf 1");
  await expect(tabelle1).not.toContainText("TEST-BU Kauf 2");

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Bankbericht (PDF)" }).click();
  expect((await download).suggestedFilename()).toMatch(/^bankbericht_\d{4}-\d\d-\d\d\.pdf$/);
  const portfolio = page.waitForEvent("download");
  await page.getByRole("button", { name: "Portfoliobericht (PDF)" }).click();
  expect((await portfolio).suggestedFilename()).toMatch(/^vermetris_portfolio_\d{4}\.pdf$/);

  // Die Auswahl steht in der Adresse und übersteht das Neuladen.
  await page.reload();
  await expect(page.getByRole("checkbox", { name: "TEST-BU Kauf 1", exact: true })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "TEST-BU Kauf 2", exact: true })).not.toBeChecked();

  // Nach Objekt gruppiert ist das Haus nur zum Teil gewählt; „Als ein Haus“ fasst die Auswahl zusammen.
  await page.getByLabel("Gruppieren nach").selectOption("objekt");
  await expect(page.getByRole("checkbox", { name: "TEST-BU Haus", exact: true })).toBeChecked({ indeterminate: true });
  await page.getByRole("radio", { name: /Als ein Haus/ }).check();
  await expect(tabelle1).toContainText("TEST-BU Haus");
});

test("Von der Einheit aus: vorausgewählt, der mitvermietete Stellplatz wird vorgeschlagen", async ({ page, request }) => {
  const { haus, a, kauf } = await bestand(request, "TEST-BV");
  await page.goto(`/einheiten/${a}`);
  await page.getByRole("link", { name: "Unterlagen für die Bank" }).click();
  await expect(page.getByText(/^1 von \d+ Einheiten ausgewählt/)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /^TEST-BV-A / })).toBeChecked();
  await page.getByRole("button", { name: "TEST-BV-SP dazunehmen" }).click();
  await expect(page.getByText(/^2 von \d+ Einheiten ausgewählt/)).toBeVisible();
  await expect(page.getByRole("button", { name: "TEST-BV-SP dazunehmen" })).toBeHidden();

  for (const [pfad, anzahl] of [[`/erwerbe/${kauf}`, 2], [`/objekte/${haus}`, 2]] as const) {
    await page.goto(pfad);
    await page.getByRole("link", { name: "Unterlagen für die Bank" }).click();
    await expect(page.getByText(new RegExp(`^${anzahl} von \\d+ Einheiten ausgewählt`))).toBeVisible();
  }
});

test("Banktabellen zeigen die Einheit und sperren bei doppeltem Kürzel", async ({ page, request }) => {
  const { haus, a } = await bestand(request, "TEST-BANK");
  await page.goto("/finanzierung/banktabellen"); // bisherige Adresse
  await expect(page).toHaveURL("/finanzierung/bankunterlagen");
  const zeile = page.getByRole("row").filter({ hasText: "TEST-Bankweg 1" }).filter({ hasText: "TEST-BANK-A" });
  await expect(zeile).toContainText("TEST-BANK Mieter");

  const doppelt = await neu(request, "/einheiten/", { immobilie_id: haus, typ: "Wohnung", bezeichnung: "test-bank-a" });
  await page.goto(`/finanzierung/bankunterlagen?einheiten=${a},${doppelt}`);
  await expect(page.getByText("Excel und CSV gesperrt: Kürzel prüfen")).toBeVisible();
  await expect(page.getByRole("button", { name: "Excel (alle drei Tabellen)" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Bankbericht (PDF)" })).toBeEnabled();
});

test("Immobilienaufstellung: ganzer Bestand, fehlende Angaben am Haus und Darlehen nachtragen, Auszug", async ({ page, request }) => {
  const { haus, b } = await bestand(request, "TEST-IA");
  const darlehen = await neu(request, "/finanzierung/darlehen", { immobilie_id: haus, kreditgeber: "TEST-IA Bank", ursprungsbetrag: 120000, restschuld: 100000, rate: 450, zinssatz: 3.1, einheit_ids: [b] });
  await page.goto(`/objekte/${haus}`);
  const baujahr = page.getByLabel("Baujahr");
  await baujahr.fill("65");
  await baujahr.blur();
  await expect(page.getByText("Bitte vierstellig eingeben, z. B. 1965")).toBeVisible();
  await baujahr.fill("1965");
  await baujahr.blur();
  await page.getByLabel("Grundstücksfläche (m²)").fill("620,5");
  await page.getByLabel("Grundstücksfläche (m²)").blur();
  await expect(page.getByLabel("Grundstücksfläche (m²)")).toHaveValue("620,50");

  await page.goto(`/finanzierung/bankunterlagen?einheiten=${b}`);
  const tabelle = page.locator("section").filter({ has: page.getByRole("heading", { name: "4. Immobilienaufstellung" }) });
  const zeile = tabelle.getByRole("row").filter({ hasText: "TEST-IA Kauf 2" });
  await expect(zeile).toContainText("1965");
  await expect(zeile).toContainText("620,50");
  await expect(tabelle.getByRole("row").filter({ hasText: "TEST-IA Kauf 1" })).toBeVisible(); // die Auswahl grenzt sie nicht ein
  await expect(tabelle).toContainText("Gesamter Bestand");

  await tabelle.getByRole("link", { name: "Darlehen TEST-IA Bank" }).click();
  await expect(page).toHaveURL(`/finanzierung?darlehen=${darlehen}`);
  await page.getByLabel("Grundschuld (€)").fill("130.000");
  await page.getByRole("button", { name: "Konditionen speichern" }).click();
  await expect.poll(async () => (await (await request.get("/api/finanzierung/darlehen")).json()).find((d: { id: number }) => d.id === darlehen).grundschuld).toBe(130000);

  await page.goto(`/finanzierung/bankunterlagen?einheiten=${b}`);
  await page.getByRole("checkbox", { name: /mit Vermerk „Auszug“/ }).check();
  await expect(tabelle).toContainText(/Auszug: 1 von \d+ Einheiten des Bestands/);
  await expect(tabelle.getByRole("row").filter({ hasText: "TEST-IA Kauf 1" })).toHaveCount(0);
  await expect(zeile).toContainText("130.000,00");
  await page.getByRole("checkbox", { name: /Nicht umlegbare Kosten/ }).check();
  await expect(tabelle.getByRole("columnheader", { name: /Nicht umlegbare Kosten \d{4}/ })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Immobilienaufstellung PDF" }).click();
  expect((await download).suggestedFilename()).toMatch(/^immobilienaufstellung_auszug_\d{4}-\d\d-\d\d\.pdf$/);
});

test("Checkliste: hochladen, abwählen, Frist ändern und Dokument der richtigen Kategorie zuordnen", async ({ page, request }) => {
  const { haus, a } = await bestand(request, "TEST-CL");
  const pdf = (text: string) => ({ name: `${text}.pdf`, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.4\n%${text}\n%%EOF\n`) });
  await page.goto(`/objekte/${haus}`);
  await reiterOeffnen(page, "Unterlagen");
  const ausweis = page.getByRole("form", { name: "Energieausweis" });
  await ausweis.getByLabel("Effizienzklasse").selectOption("C");
  await ausweis.getByLabel("Endenergie, kWh/(m²·a)").fill("95,5");
  await ausweis.getByLabel("Ausgestellt am").fill("2020-02-29");
  await ausweis.getByLabel("Ausgestellt am").blur();
  await expect(ausweis.getByLabel("Gültig bis")).toHaveValue("2030-02-28");
  await ausweis.getByRole("button", { name: "Energieausweis speichern" }).click();
  await expect(ausweis.getByText("Gespeichert.")).toBeVisible();

  // Ein altes Dokument unter „Sonstiges“ zählt erst mit der passenden Kategorie.
  const alt = await request.post("/api/dokumente", { multipart: { objekt_typ: "immobilie", objekt_id: String(haus), kategorie: "sonstiges", datei: pdf("TEST-CL Flurkarte") } });
  expect(alt.ok(), await alt.text()).toBeTruthy();
  await page.goto(`/finanzierung/bankunterlagen?einheiten=${a}`);
  const liste = page.getByRole("list", { name: "Unterlagen TEST-CL Haus" });
  const zeile = (titel: string) => liste.getByRole("listitem", { name: titel });
  await expect(zeile("Energieausweis, TEST-CL Haus")).toContainText("Angaben erfasst (Klasse C, 95,5 kWh/(m²·a)");
  await expect(zeile("Flurkarte oder Lageplan, TEST-CL Haus")).toContainText("fehlt");
  await page.goto(`/objekte/${haus}?reiter=unterlagen`);
  await page.getByRole("button", { name: "TEST-CL Flurkarte.pdf bearbeiten" }).click();
  await page.getByRole("dialog").getByLabel("Kategorie").selectOption("flurkarte");
  await page.getByRole("dialog").getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();

  await page.goto(`/finanzierung/bankunterlagen?einheiten=${a}`);
  await expect(zeile("Flurkarte oder Lageplan, TEST-CL Haus")).toContainText("vorhanden");
  const grundbuch = zeile("Grundbuchauszug, TEST-CL Haus");
  await grundbuch.getByRole("button", { name: "hochladen" }).click();
  const dialog = page.getByRole("dialog", { name: "Grundbuchauszug hochladen" });
  await dialog.getByLabel("Datei").setInputFiles(pdf("TEST-CL Grundbuch"));
  await expect(dialog.getByRole("button", { name: "Hochladen", exact: true })).toBeDisabled(); // ohne Datum bleibt das Alter unbekannt
  const vorFuenfMonaten = new Date();
  vorFuenfMonaten.setDate(vorFuenfMonaten.getDate() - 150);
  await dialog.getByLabel("Datum des Dokuments").fill(vorFuenfMonaten.toISOString().slice(0, 10));
  await dialog.getByRole("button", { name: "Hochladen", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(grundbuch).toContainText("veraltet");
  await expect(grundbuch.getByRole("link", { name: "TEST-CL Grundbuch.pdf" })).toBeVisible();
  const frist = page.getByLabel("Grundbuchauszug: Frist in Monaten");
  await frist.fill("6");
  await frist.blur();
  await expect(grundbuch).toContainText("vorhanden");
  await frist.fill("3");
  await frist.blur();
  await expect(grundbuch).toContainText("veraltet");

  await zeile("Modernisierungen, TEST-CL Haus").getByRole("button", { name: "nicht benötigt" }).click();
  await expect(zeile("Modernisierungen, TEST-CL Haus")).toBeHidden();
  await page.getByRole("checkbox", { name: "Nicht benötigte zeigen (1)" }).check();
  await zeile("Modernisierungen, TEST-CL Haus").getByRole("button", { name: "wieder benötigt" }).click();
  await expect(zeile("Modernisierungen, TEST-CL Haus")).toContainText("fehlt");
  await page.getByRole("checkbox", { name: "Nur fehlende und veraltete" }).check();
  await expect(zeile("Flurkarte oder Lageplan, TEST-CL Haus")).toBeHidden();
});

test("Paket: Dateiliste mit Vorauswahl, Mieterdaten nur ausdrücklich, danach vermerkt", async ({ page, request }) => {
  const { a, kauf } = await bestand(request, "TEST-ZIP");
  const vertrag = (await (await request.get("/api/miete/vertraege")).json()).find((v: { einheit_id: number }) => v.einheit_id === a).id as number;
  for (const [objekt_typ, objekt_id, kategorie] of [["erwerb", kauf, "kaufvertrag"], ["mietvertrag", vertrag, "mietvertrag"]] as const) {
    const antwort = await request.post("/api/dokumente", { multipart: { objekt_typ, objekt_id: String(objekt_id), kategorie,
      datei: { name: `TEST-ZIP ${kategorie}.pdf`, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.4\n%TEST-ZIP ${kategorie}\n%%EOF\n`) } } });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
  }
  await page.goto(`/finanzierung/bankunterlagen?einheiten=${a}`);
  await page.getByRole("button", { name: "Paket zusammenstellen" }).click();
  const dialog = page.getByRole("dialog", { name: "Paket für die Bank" });
  await expect(dialog.getByRole("checkbox", { name: /^Bankbericht/ })).toBeChecked();
  await expect(dialog.getByRole("checkbox", { name: /^Kaufvertrag, TEST-ZIP Kauf 1/ })).toBeChecked();
  await expect(dialog.getByRole("checkbox", { name: /^Banktabellen/ })).not.toBeChecked();
  const mietvertrag = dialog.getByRole("checkbox", { name: /^Mietvertrag, TEST-ZIP-A/ });
  await expect(mietvertrag).not.toBeChecked();
  await expect(dialog.getByText("Das Paket enthält Mieterdaten")).toBeHidden();
  await mietvertrag.check();
  await expect(dialog.getByText("Das Paket enthält Mieterdaten")).toBeVisible();
  await dialog.getByRole("checkbox", { name: /^Immobilienaufstellung/ }).uncheck();

  const download = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "ZIP mit 4 Dateien herunterladen" }).click();
  expect((await download).suggestedFilename()).toMatch(/^unterlagen_bank_\d{4}-\d\d-\d\d\.zip$/);
  await expect(dialog.getByText("Das Paket wurde heruntergeladen und vermerkt.")).toBeVisible();
  await dialog.getByText(/^Bisher erstellte Pakete/).click();
  await expect(dialog.getByRole("listitem").filter({ hasText: "TEST-ZIP-A" }).last()).toContainText("Mietvertrag_TEST-ZIP-A.pdf");
});
