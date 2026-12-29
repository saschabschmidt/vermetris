import { expect, test } from "./fixtures";

test("Mahnvorgang mit Stufe, verknüpfter Forderung und übersehener Zahlung erfassen", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-Objekt Mahnwesen", adresse: "TEST-Anschrift" } })).json();
  const einheit = await (await request.post("/api/einheiten/", { data: { immobilie_id: objekt.id, typ: "Wohnung" } })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: "Mahnwesen" } })).json();
  const antwort = await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-03-01", enddatum: "2025-04-30",
    erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 0 },
  } });
  expect(antwort.status()).toBe(201);
  const vertrag = await antwort.json();

  await page.goto(`/vertraege/${vertrag.id}?reiter=mietkonto`);
  await page.getByRole("button", { name: "Mahnvorgang anlegen" }).press("Enter");
  const vorgang = page.getByRole("dialog", { name: "Mahnvorgang anlegen" });
  await expect(vorgang.getByLabel("Bezeichnung")).toBeFocused();
  await vorgang.getByLabel("Bezeichnung").fill("Testvorgang");
  await vorgang.getByLabel("Zinsmethode").selectOption("30/360");
  await vorgang.getByRole("button", { name: "Speichern" }).press("Enter");
  await page.getByRole("link", { name: "Testvorgang", exact: true }).click();

  await page.getByRole("button", { name: "Stufe erfassen" }).click();
  const stufe = page.getByRole("dialog", { name: "Stufe erfassen" });
  await stufe.getByLabel("Art der Stufe").selectOption("vollstreckungsbescheid");
  await stufe.getByLabel("Erlass- oder Schreibdatum").fill("2025-05-01");
  await stufe.getByLabel("Zinsen berechnet bis").fill("2025-04-30");
  // Dokument direkt im Dialog hochladen: landet am Mietvertrag und ist sofort ausgewählt.
  await stufe.getByLabel("Vertragsdokument hochladen").setInputFiles({
    name: "TEST-Bescheid.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST-Bescheid\n%%EOF\n"),
  });
  await expect(stufe.getByLabel("Vertragsdokument", { exact: true }).locator("option:checked")).toHaveText("TEST-Bescheid.pdf");
  await stufe.getByRole("button", { name: "Speichern" }).click();
  await expect(stufe).toBeHidden();
  await expect(page.getByRole("link", { name: "Vertragsdokument öffnen" })).toBeVisible();
  await page.getByRole("button", { name: "Posten erfassen" }).click();
  const posten = page.getByRole("dialog", { name: "Posten erfassen" });
  await posten.getByLabel("Bezeichnung").fill("Test-Hauptforderung");
  await posten.getByLabel("Betrag laut Bescheid (EUR)").fill("800,00");
  await posten.getByLabel("Zinsregel").selectOption("fest");
  await posten.getByLabel("Fester Zinssatz (%)").fill("5");
  await posten.getByLabel("Zinsen ab").fill("2025-03-01");
  await posten.getByRole("checkbox", { name: /Kaltmiete/ }).first().check();
  await posten.getByRole("button", { name: "Speichern" }).click();
  await expect(posten).toBeHidden();

  await page.getByRole("button", { name: "Zahlung erfassen" }).click();
  const zahlung = page.getByRole("dialog", { name: "Zahlung erfassen" });
  await zahlung.getByLabel("Zahlungsdatum").fill("2025-03-16");
  await zahlung.getByLabel("Zahlungsbetrag (EUR)").fill("600");
  await zahlung.getByLabel("Anrechnung").selectOption("posten");
  await zahlung.getByLabel("Posten", { exact: true }).selectOption({ label: "Test-Hauptforderung" });
  // Vor dem Titel: „bereits abgezogen“ ist bei neuen Zahlungen nicht vorausgewählt.
  await expect(zahlung.getByRole("checkbox", { name: /abgezogen/ })).not.toBeChecked();
  await zahlung.getByRole("button", { name: "Speichern" }).click();
  await expect(zahlung).toBeHidden();

  await page.getByLabel("Stichtag").fill("2025-05-01");
  await expect(page.getByText(/Zahlung\s+600,00/)).toBeVisible();
  await page.getByRole("radio", { name: "Laut Titel" }).press("Space");
  await expect(page.getByRole("radio", { name: "Laut Titel" })).toBeChecked();
  const pdf = await page.getByRole("link", { name: "PDF", exact: true }).getAttribute("href");
  expect(pdf).toContain("variante=laut_titel");
  expect((await request.get(pdf!)).headers()["content-type"]).toContain("application/pdf");
  await page.goto(`/vertraege/${vertrag.id}/kontoauszug`);
  await expect(page.getByText("tituliert", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Testvorgang", exact: true })).toBeVisible();
});

test("Manuellen Basiszinssatz in den Einstellungen pflegen", async ({ page }) => {
  await page.goto("/einstellungen?reiter=basiszins");
  await page.getByLabel("Gültig ab").fill("2014-07-01");
  await page.getByLabel("Basiszinssatz (%)").fill("-1,75");
  await page.getByRole("button", { name: "Manuell speichern" }).click();
  const zeile = page.getByRole("row").filter({ hasText: "01.07.2014" });
  await expect(zeile).toContainText("-1,75 %");
  await expect(zeile).toContainText("Manuell");
  await zeile.getByRole("button", { name: "Löschen", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(zeile).toHaveCount(0);
});

test("Betriebskosten zeigen die Titeltilgung und schlagen nur den offenen Rest vor", async ({ page, request }) => {
  async function erfassen(pfad: string, data: object) {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBe(true);
    return antwort.json();
  }

  const objekt = await erfassen("/immobilien/", { name: "TEST-Objekt Titeltilgung", adresse: "Testweg 3" });
  const einheit = await erfassen("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung" });
  const mieter = await erfassen("/miete/mieter", { vorname: "TEST", nachname: "Nachforderung" });
  const vertrag = await erfassen("/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  });
  const vertragPfad = `/miete/vertraege/${vertrag.id}`;
  const entwurf = await erfassen(`/betriebskosten/vertraege/${vertrag.id}`, {
    von: "2025-01-01", bis: "2025-12-31", fassung: {
      saldo: 300, zugegangen_am: "2026-01-20", faellig_am: "2026-02-01", fehlende_belege: "Historische Belege fehlen.",
    },
  });
  const a = await erfassen(`/betriebskosten/${entwurf.id}/uebernehmen`, {
    fassung_id: entwurf.fassungen[0].id,
    abloesungen: entwurf.abloesbar.map((f: { id: number; betrag: number }) => ({ forderung_id: f.id, betrag: f.betrag })),
  });
  const vorgang = await erfassen(`${vertragPfad}/mahnvorgaenge`, { bezeichnung: "Testvorgang Betriebskosten" });
  const pfad = `/mahnwesen/vorgaenge/${vorgang.id}`;
  const stufe = await erfassen(`${pfad}/stufen`, { art: "vollstreckungsbescheid", datum: "2026-03-01" });
  await erfassen(`/mahnwesen/stufen/${stufe.id}/posten`, {
    art: "hauptforderung", bezeichnung: "Nachforderung", betrag: 300, rang: 0, forderung_ids: [a.forderung_id],
  });
  const zahlung = await erfassen("/miete/zahlungen", {
    mietvertrag_id: vertrag.id, datum: "2026-03-02", betrag: 100, status: "bezahlt", zuordnungen: [],
  });
  const mahn = await erfassen(`${pfad}/zahlungen`, { datum: "2026-03-02", betrag: 100, zahlung_id: zahlung.id });
  await erfassen(`/mahnwesen/zahlungen/${mahn.id}/buchen`, {});

  await page.goto(`/vertraege/${vertrag.id}?reiter=betriebskosten`);
  const abrechnung = page.locator(`#betriebskosten-${a.id}`);
  const verweis = abrechnung.getByRole("link", { name: "„Testvorgang Betriebskosten“" });
  await expect(verweis).toHaveAttribute("href", pfad);
  await expect(abrechnung.getByText(/getilgt:.*100,00/)).toBeVisible();
  await abrechnung.getByRole("button", { name: "Ausgleich erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Abrechnung ausgleichen" });
  await expect(dialog.getByLabel("Betrag (€)")).toHaveValue("200,00");
  await dialog.getByRole("button", { name: "Dialog schließen" }).click();
  await verweis.click();
  await expect(page.getByText("Nachforderung aus", { exact: false })).toBeVisible();
});

test("Vollstreckungsmaßnahme, Kosten und zugehörige Ausgabe am Vorgang erfassen", async ({ page, request }) => {
  async function erfassen(pfad: string, data: object) {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBe(true);
    return antwort.json();
  }

  const objekt = await erfassen("/immobilien/", { name: "TEST-Objekt Vollstreckung", adresse: "Testweg 4" });
  const einheit = await erfassen("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung" });
  const mieter = await erfassen("/miete/mieter", { vorname: "TEST", nachname: "Vollstreckung" });
  const vertrag = await erfassen("/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01",
    erste_kondition: { kaltmiete: 500, nk_vorauszahlung: 0 },
  });
  const vorgang = await erfassen(`/miete/vertraege/${vertrag.id}/mahnvorgaenge`, { bezeichnung: "Testakte Vollstreckung" });
  const pfad = `/mahnwesen/vorgaenge/${vorgang.id}`;
  await erfassen(`${pfad}/stufen`, { art: "urteil", datum: "2026-05-31" });

  await page.goto(pfad);
  await page.getByRole("button", { name: "Maßnahme erfassen" }).click();
  const massnahme = page.getByRole("dialog", { name: "Vollstreckungsmaßnahme erfassen" });
  await massnahme.getByLabel("Beantragt am").fill("2026-06-05");
  await massnahme.getByLabel("Stelle").fill("Testgericht");
  await massnahme.getByLabel("Aktenzeichen").fill("TEST 12/26");
  await massnahme.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText("Vollstreckungsauftrag vom 05.06.2026 ohne Rückmeldung")).toBeVisible();

  await page.getByRole("button", { name: "Kosten erfassen" }).click();
  const kosten = page.getByRole("dialog", { name: "Vollstreckungskosten erfassen" });
  await kosten.getByLabel("Bezeichnung").fill("Testvorschuss");
  await kosten.getByLabel("Betrag (€)", { exact: true }).fill("50,00");
  await kosten.getByLabel("Entstanden am").fill("2026-06-10");
  await kosten.getByRole("button", { name: "Speichern" }).click();
  await page.getByLabel("Stichtag").fill("2026-06-30");
  await expect(page.getByRole("heading", { name: "Kosten der Zwangsvollstreckung (§ 788 ZPO)" })).toBeVisible();
  await expect(page.getByText("Kosten entstanden: Testvorschuss", { exact: false })).toBeVisible();

  await page.getByRole("button", { name: "Als Ausgabe erfassen" }).click();
  const ausgabe = page.getByRole("dialog", { name: "Als Ausgabe erfassen" });
  await expect(ausgabe.getByLabel("Betrag (€)")).toHaveValue("50,00");
  await expect(ausgabe.getByLabel("Lieferant")).toHaveValue("Testgericht");
  await ausgabe.getByLabel("Bezahlt am").fill("2026-06-11");
  await ausgabe.getByRole("button", { name: "Speichern" }).click();
  await page.getByRole("link", { name: /Ausgabe vom/ }).click();
  await expect(page.getByRole("dialog").getByLabel("Beschreibung")).toHaveValue(/Testvorschuss.*TEST 12\/26/);
});
