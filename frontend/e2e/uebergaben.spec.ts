import { expect, reiterOeffnen, test } from "./fixtures";

const PNG = Buffer.concat([Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64"), Buffer.from("TEST-Übergabe")]);  // eigener Anhang: gleiche Dateien lehnt die Ablage ab

/** Tag in der Zeitzone der Tests, `monate` Monate und `tage` Tage vor heute. */
function vorher(monate: number, tage = 0) {
  const [j, m, t] = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" }).split("-").map(Number);
  return new Date(Date.UTC(j, m - 1 - monate, Math.min(t, 28) - tage)).toISOString().slice(0, 10);
}

test("Übergabe: Einzug vorbereiten, nachtragen und abschließen, Auszug vergleichen, an die Frist erinnern", async ({ page, request }) => {
  const anlegen = async (pfad: string, data: object) => {
    const r = await request.post(`/api${pfad}`, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return (await r.json()).id as number;
  };
  const objekt = await anlegen("/immobilien/", { name: "TEST-Haus Übergabe", adresse: "TEST-Straße 12, 12345 TESTstadt" });
  const einheit = await anlegen("/einheiten/", { immobilie_id: objekt, typ: "Wohnung", bezeichnung: "TEST-WE Ü", nummer_im_haus: "12", zimmeranzahl: 2 });
  const mieter = await anlegen("/miete/mieter", { vorname: "Anna", nachname: "TEST-Übergabe" });
  const vertrag = await anlegen("/miete/vertraege", { einheit_id: einheit, startdatum: "2024-02-01", enddatum: vorher(5), parteien: [{ mieter_id: mieter }] });

  await page.goto(`/vertraege/${vertrag}`);
  await reiterOeffnen(page, "Übergabe");
  await page.getByRole("button", { name: "Einzug vorbereiten" }).click();
  const einzug = page.getByRole("dialog", { name: "Übergabeprotokoll zum Einzug" });
  await expect(einzug.getByLabel("Mietsache")).toHaveValue("TEST-Straße 12, 12345 TESTstadt, Wohnung 12");
  await expect(einzug.getByLabel("Mieter", { exact: true })).toHaveValue("Anna TEST-Übergabe");

  // Einen Raum ergänzen und einen umbenennen
  await einzug.getByRole("button", { name: "Raum hinzufügen" }).click();
  await einzug.getByRole("group", { name: "Neuer Raum" }).getByLabel("Raum", { exact: true }).fill("Balkon");
  await einzug.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(einzug).toBeHidden();
  const karte = page.getByRole("article", { name: "Übergabe zum Einzug" });
  await expect(karte.getByText("Räume ohne Angabe: Flur, Wohnzimmer, Schlafzimmer, Küche, Bad, Balkon.")).toBeVisible();
  const [blatt] = await Promise.all([page.waitForEvent("download"), karte.getByRole("link", { name: "Zum Ausdrucken (PDF)" }).click()]);
  expect(blatt.suggestedFilename()).toBe(`uebergabeprotokoll_einzug_vertrag_${vertrag}.pdf`);

  // Angaben vom Papier nachtragen; Abschließen meldet, was fehlt
  await karte.getByRole("button", { name: "Bearbeiten und nachtragen" }).click();
  for (const raum of ["Flur", "Wohnzimmer", "Schlafzimmer", "Küche"]) {
    await einzug.getByRole("group", { name: raum, exact: true }).getByLabel("Besichtigung").selectOption("nichts_aufgefallen");
  }
  const bad = einzug.getByRole("group", { name: "Bad", exact: true });
  await bad.getByLabel("Was ist aufgefallen?").fill("TEST-Riss in einer Fliese");
  await expect(bad.getByLabel("Besichtigung")).toHaveValue("feststellung");
  await einzug.getByRole("group", { name: "Haustür" }).getByLabel("Anzahl").fill("3");
  await einzug.getByLabel("Schlüssel übergeben am").fill("2024-02-01");
  await einzug.getByLabel("Unterschriften").selectOption("beide");
  await einzug.getByRole("button", { name: "Speichern und abschließen" }).click();
  await expect(einzug.getByText("Räume ohne Angabe: Balkon.")).toBeVisible();
  await einzug.getByRole("group", { name: "Balkon" }).getByLabel("Besichtigung").selectOption("nicht_besichtigt");
  await einzug.getByRole("button", { name: "Speichern und abschließen" }).click();
  await expect(einzug).toBeHidden();
  await expect(karte.getByText("abgeschlossen", { exact: true })).toBeVisible();
  await expect(karte.getByRole("button", { name: "Bearbeiten und nachtragen" })).toHaveCount(0);

  await karte.getByLabel("Fotos zu", { exact: true }).selectOption({ label: "Bad" });
  await karte.getByLabel("Fotos hochladen").setInputFiles({ name: "TEST-bad.png", mimeType: "image/png", buffer: PNG });
  await expect(karte.getByRole("img", { name: "Foto 1, Bad" })).toBeVisible();

  // Auch nach dem Abschließen: falschen Raum korrigieren, Foto löschen und dieselbe Datei neu hochladen
  await karte.getByLabel("Raum zu Foto 1").selectOption({ label: "Küche" });
  await expect(karte.getByRole("img", { name: "Foto 1, Küche" })).toBeVisible();
  await karte.getByRole("button", { name: "Foto 1 löschen" }).click();
  const fotoLoeschen = page.getByRole("dialog", { name: "Foto 1 löschen?" });
  await expect(fotoLoeschen.getByRole("button", { name: "Löschen", exact: true })).toBeDisabled();
  await fotoLoeschen.getByLabel("Begründung").fill("TEST-falsches Bild");
  await fotoLoeschen.getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(fotoLoeschen).toBeHidden();
  await expect(karte.getByRole("img")).toHaveCount(0);
  await karte.getByLabel("Fotos hochladen").setInputFiles({ name: "TEST-bad.png", mimeType: "image/png", buffer: PNG });
  await expect(karte.getByRole("img", { name: "Foto 1, Bad" })).toBeVisible();
  await karte.getByLabel("Unterschriebenes Protokoll hochladen").setInputFiles({ name: "TEST-scan.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 TEST-Übergabe") });
  await expect(karte.getByRole("link", { name: "Unterschriebenes Protokoll ansehen" })).toBeVisible();
  await karte.getByLabel("Nachtrag mit heutigem Datum").fill("TEST-Kellerschlüssel nachgereicht");
  await karte.getByRole("button", { name: "Anfügen" }).click();
  await expect(karte.getByText("TEST-Kellerschlüssel nachgereicht")).toBeVisible();

  // Der Auszug übernimmt die Räume und zeigt den Stand beim Einzug
  await page.getByRole("button", { name: "Auszug vorbereiten" }).click();
  const auszug = page.getByRole("dialog", { name: "Übergabeprotokoll zum Auszug" });
  await expect(auszug.getByText("Beim Einzug am 01.02.2024: TEST-Riss in einer Fliese")).toBeVisible();
  await expect(auszug.getByText("Beim Einzug: 3")).toBeVisible();
  for (const auswahl of await auszug.getByLabel("Besichtigung", { exact: true }).all()) await auswahl.selectOption("nichts_aufgefallen");
  await auszug.getByLabel("Rückgabetag").fill(vorher(5));
  await auszug.getByLabel("Schlüsselrückgabe").fill("TEST-Briefkasten");
  await auszug.getByLabel("Geräumt").selectOption("nicht_vollstaendig");
  await auszug.getByRole("button", { name: "Vereinbarung hinzufügen" }).click();
  await auszug.getByRole("group", { name: "Neuer Punkt" }).getByLabel("Was").fill("TEST-Schlüssel nachreichen");
  await auszug.getByRole("button", { name: "Punkt hinzufügen" }).click();
  await expect(auszug.getByRole("region", { name: "Noch zu klären" }).getByLabel("Bis")).toHaveCount(0);
  await auszug.getByRole("group", { name: "Neuer Punkt" }).getByRole("button", { name: "entfernen" }).click();
  await auszug.getByLabel("Unterschriften").selectOption("nicht_erschienen");
  await auszug.getByLabel("Grund", { exact: true }).fill("TEST-Zeugin war dabei");
  await auszug.getByRole("button", { name: "Speichern und abschließen" }).click();
  await expect(auszug.getByText("Angeben, was aus dem Schaden vom Einzug wurde: Bad.")).toBeVisible();
  await auszug.getByRole("group", { name: "Bad", exact: true }).getByLabel("Schaden vom Einzug").selectOption("unveraendert");
  await auszug.getByRole("button", { name: "Speichern und abschließen" }).click();
  await expect(auszug).toBeHidden();
  const auszugKarte = page.getByRole("article", { name: "Übergabe zum Auszug" });
  await expect(auszugKarte.getByText("verjähren mit Ablauf des")).toBeVisible();

  await page.goto("/");
  const erinnerung = page.getByRole("link", { name: "Anna TEST-Übergabe" });
  await expect(page.getByText("Nach dem Auszug: Ansprüche verjähren bald")).toBeVisible();
  await erinnerung.click();
  await page.getByRole("button", { name: "Keine Ansprüche offen" }).click();
  await expect(auszugKarte.getByText("erledigt seit")).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Übersicht" })).toBeVisible();
  await expect(page.getByText("Nach dem Auszug: Ansprüche verjähren bald")).toBeHidden();
});

test("Übergabe: Zähler der Einheit hinterlegen, altes Einzugsprotokoll nachtragen, Auszug darauf aufbauen", async ({ page, request }) => {
  const anlegen = async (pfad: string, data: object) => {
    const r = await request.post(`/api${pfad}`, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return (await r.json()).id as number;
  };
  const objekt = await anlegen("/immobilien/", { name: "TEST-Haus Zähler", adresse: "TEST-Straße 13, 12345 TESTstadt" });
  const einheit = await anlegen("/einheiten/", { immobilie_id: objekt, typ: "Wohnung", bezeichnung: "TEST-WE Z", nummer_im_haus: "13", zimmeranzahl: 1 });
  const mieter = await anlegen("/miete/mieter", { vorname: "Anna", nachname: "TEST-Zähler" });
  const vertrag = await anlegen("/miete/vertraege", { einheit_id: einheit, startdatum: "2022-03-01", parteien: [{ mieter_id: mieter }] });

  // Nur Strom und ein Gaszähler statt der üblichen vier
  await page.goto(`/einheiten/${einheit}`);
  await page.getByRole("button", { name: "Zähler hinterlegen" }).click();
  const liste = page.getByRole("dialog", { name: "Zähler der Einheit" });
  for (const name of ["Kaltwasser", "Warmwasser", "Heizung"]) await liste.getByRole("button", { name: `${name} entfernen` }).click();
  await liste.getByRole("button", { name: "Zähler hinzufügen" }).click();
  await liste.getByRole("group", { name: "Neuer Zähler" }).getByLabel("Zähler", { exact: true }).fill("Gas");
  await liste.getByRole("group", { name: "Gas" }).getByLabel("Ort").fill("TEST-Keller");
  await liste.getByRole("button", { name: "Speichern" }).click();
  await expect(liste).toBeHidden();
  await expect(page.getByText("Nummer fehlt · TEST-Keller")).toBeVisible();

  await page.goto(`/vertraege/${vertrag}?reiter=uebergabe`);
  await page.getByRole("button", { name: "Altes Einzugsprotokoll nachtragen" }).click();
  const einzug = page.getByRole("dialog", { name: "Übergabeprotokoll zum Einzug" });
  await expect(einzug.getByLabel("Schlüssel übergeben am")).toHaveValue("2022-03-01");
  await expect(einzug.getByRole("group", { name: "Kaltwasser" })).toHaveCount(0);
  await einzug.getByLabel("Altes Protokoll hochladen").setInputFiles({ name: "TEST-alt.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 TEST-Altes Protokoll") });
  await expect(einzug.getByLabel("Altes Protokoll", { exact: true })).not.toHaveValue("");
  await einzug.getByRole("group", { name: "Bad", exact: true }).getByLabel("Was ist aufgefallen?").fill("TEST-Fuge dunkel");
  await einzug.getByRole("group", { name: "Gas" }).getByLabel("Nummer").fill("TEST-G7");
  await einzug.getByRole("group", { name: "Gas" }).getByLabel("Stand").fill("321");
  await einzug.getByLabel("Unterschriften").selectOption("beide");
  await einzug.getByRole("button", { name: "Speichern und abschließen" }).click();
  await expect(einzug).toBeHidden();
  const karte = page.getByRole("article", { name: "Übergabe zum Einzug" });
  await expect(karte.getByRole("link", { name: "Unterschriebenes Protokoll ansehen" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Altes Einzugsprotokoll nachtragen" })).toHaveCount(0);

  await page.getByRole("button", { name: "Auszug vorbereiten" }).click();
  const auszug = page.getByRole("dialog", { name: "Übergabeprotokoll zum Auszug" });
  await expect(auszug.getByText("Beim Einzug am 01.03.2022: TEST-Fuge dunkel")).toBeVisible();
  // Der Zähler steht mit Nummer, aber ohne Stand vom Einzug da
  await expect(auszug.getByRole("group", { name: "Gas" }).getByLabel("Nummer")).toHaveValue("TEST-G7");
  await expect(auszug.getByText("321")).toHaveCount(0);
  await auszug.getByLabel("In Vertretung des Vermieters").fill("TEST-Verwalterin");
  await auszug.getByLabel("Zeugen").fill("TEST-Nachbar");
  await auszug.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(auszug).toBeHidden();
  await page.getByRole("article", { name: "Übergabe zum Auszug" }).getByRole("button", { name: "Bearbeiten und nachtragen" }).click();
  await expect(auszug.getByLabel("Zeugen")).toHaveValue("TEST-Nachbar");

  // Die Nummer aus dem Protokoll in die Liste der Einheit holen
  await page.goto(`/einheiten/${einheit}`);
  await page.getByRole("button", { name: "Zähler bearbeiten" }).click();
  await liste.getByRole("button", { name: "Aus dem letzten Protokoll ergänzen" }).click();
  await expect(liste.getByRole("group", { name: "Gas" })).toHaveCount(1);
  await expect(liste.getByRole("group", { name: "Gas" }).getByLabel("Nummer")).toHaveValue("TEST-G7");
});
