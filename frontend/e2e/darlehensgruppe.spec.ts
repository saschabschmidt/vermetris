import type { APIRequestContext } from "@playwright/test";
import { expect, test } from "./fixtures";

async function post(request: APIRequestContext, url: string, data: object) {
  const antwort = await request.post(url, { data });
  expect(antwort.ok(), await antwort.text()).toBeTruthy();
  return antwort.json();
}

async function bankumsatz(request: APIRequestContext) {
  const konto = await post(request, "/api/bankkonten", { name: "TEST-DG-Konto" });
  const csv = [
    "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID",
    "02.02.2026;02.02.2026;-500,00;EUR;TEST-DG-Bank;;TEST-DG-Rate;TEST-DG-UMSATZ-1",
  ].join("\n");
  const datei = { name: "TEST-DG-auszug.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") };
  const vorschauAntwort = await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(konto.id), datei } });
  expect(vorschauAntwort.ok(), await vorschauAntwort.text()).toBeTruthy();
  const vorschau = await vorschauAntwort.json();
  const importAntwort = await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(konto.id), profil: JSON.stringify(vorschau.profil), datei } });
  expect(importAntwort.ok(), await importAntwort.text()).toBeTruthy();
  const umsaetze = await (await request.get(`/api/bankumsaetze?bankkonto_id=${konto.id}`)).json();
  return { kontoId: konto.id as number, umsatzId: umsaetze[0].id as number };
}

test("Darlehensgruppe zusammenfassen, Bankrate und Ablösungsvorschau", async ({ page, request }) => {
  const objekte = [];
  for (const name of ["TEST-DG-Haus-A", "TEST-DG-Haus-B"]) {
    objekte.push(await post(request, "/api/immobilien/", { name, adresse: `TEST-DG-Weg-${name.slice(-1)}` }));
  }
  const darlehen = [];
  for (const [index, betrag, rate] of [[0, 40000, 200], [1, 60000, 300]] as const) {
    darlehen.push(await post(request, "/api/finanzierung/darlehen", {
      immobilie_id: objekte[index].id,
      kreditgeber: "TEST-DG-Bank",
      ursprungsbetrag: betrag,
      rate,
      zinssatz: 3,
      art: "annuitaet",
      laufzeit_beginn: "2026-01-01",
      zinsmethode: "30/360",
    }));
  }

  await page.goto("/finanzierung");
  await expect(page.getByRole("heading", { name: "Finanzierung", level: 1 })).toBeVisible();
  const vorschlag = page.locator("section[aria-label='Vorschläge für den Bestandsumzug'] > div").filter({ hasText: "TEST-DG-Bank" });
  await expect(vorschlag).toBeVisible();
  await vorschlag.getByRole("button", { name: "Vorschlag übernehmen" }).click();
  const zusammenfassen = page.getByRole("dialog", { name: "Darlehensgruppe zusammenfassen" });
  await zusammenfassen.getByLabel("Bezeichnung", { exact: true }).fill("TEST-DG-Renovierung");
  // In der gemeinsamen E2E-Datenbank stehen auch Darlehen anderer Tests; übernommen sind genau die zwei des Vorschlags.
  await expect(zusammenfassen.getByRole("checkbox", { checked: true })).toHaveCount(2);
  await zusammenfassen.getByRole("button", { name: "Gruppe zusammenfassen" }).click();
  await expect(zusammenfassen).toBeHidden();

  const gruppen = await (await request.get("/api/finanzierung/darlehensgruppen")).json();
  const gruppe = gruppen.find((g: { bezeichnung: string }) => g.bezeichnung === "TEST-DG-Renovierung");
  expect(gruppe).toBeTruthy();
  const bereich = page.getByRole("region", { name: "Darlehensgruppe TEST-DG-Renovierung" });
  await expect(bereich).toBeVisible();
  await expect(bereich).toContainText("TEST-DG-Bank");
  await expect(bereich).toContainText("TEST-DG-Haus-A");
  await expect(bereich).toContainText("TEST-DG-Haus-B");
  await expect(bereich).toContainText("40 %");
  await expect(bereich).toContainText("60 %");
  await expect(bereich).toContainText("Unbelegt");

  const { kontoId } = await bankumsatz(request);
  await page.goto(`/bank?konto=${kontoId}`);
  const umsatz = page.getByRole("row").filter({ hasText: "TEST-DG-Rate" });
  await umsatz.getByRole("button", { name: /zuordnen/ }).click();
  const bankdialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await bankdialog.getByLabel("Ziel", { exact: true }).selectOption("darlehensrate");
  await bankdialog.getByLabel("Darlehensgruppe", { exact: true }).selectOption(String(gruppe.id));
  const vorschau = bankdialog.getByRole("region", { name: "Ratevorschau für TEST-DG-Renovierung" });
  await expect(vorschau).toContainText("Aufteilung nach den Planraten");
  await expect(vorschau).toContainText("TEST-DG-Haus-A");
  await expect(vorschau).toContainText("TEST-DG-Haus-B");
  await expect(vorschau).toContainText("200,00");
  await expect(vorschau).toContainText("300,00");
  const ratenmonatAnfrage = page.waitForRequest((anfrage) => anfrage.url().includes("/raten/vorschau") && anfrage.url().includes("ratenmonat=2026-02-01"));
  await bankdialog.getByLabel("Ratenmonat", { exact: true }).fill("2026-02");
  await ratenmonatAnfrage;
  await bankdialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(bankdialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await bankdialog.getByRole("button", { name: "Schließen", exact: true }).click();

  for (const [index, betrag] of [[0, 200], [1, 300]] as const) {
    const zahlungen = await (await request.get(`/api/finanzierung/darlehen/${darlehen[index].id}/ist-zahlungen`)).json();
    expect(zahlungen).toHaveLength(1);
    expect(zahlungen[0].betrag).toBe(betrag);
    expect(zahlungen[0].ratenmonat).toBe("2026-02-01");
  }

  await page.goto("/finanzierung");
  const gruppenbereich = page.getByRole("region", { name: "Darlehensgruppe TEST-DG-Renovierung" });
  await gruppenbereich.getByRole("button", { name: "Ablösung", exact: true }).click();
  const abloesung = page.getByRole("dialog", { name: "Ablösung – TEST-DG-Renovierung" });
  await abloesung.getByLabel("Ablösedatum", { exact: true }).fill("2026-06-15");
  await abloesung.getByLabel("Bankbetrag (€)", { exact: true }).fill("1000,00");
  await abloesung.getByRole("button", { name: "Vorschau laden" }).click();
  await expect(abloesung.getByRole("region", { name: "Ablösungsvorschau" })).toBeVisible();
  await expect(abloesung.getByText("Ablösung nicht möglich", { exact: true })).toBeVisible();
  await expect(abloesung.getByRole("button", { name: "Ablösung buchen" })).toBeDisabled();
  await abloesung.getByLabel("Bankbetrag (€)", { exact: true }).fill("100000,00");
  await abloesung.getByRole("button", { name: "Vorschau laden" }).click();
  await expect(abloesung.getByText(/Differenz \(Bankbetrag minus Restschuld\)/)).toBeVisible();
  await expect(abloesung.getByRole("button", { name: "Ablösung buchen" })).toBeEnabled();
  await abloesung.getByRole("button", { name: "Abbrechen" }).click();

  await page.getByRole("button", { name: /TEST-DG-Bank\s+TEST-DG-Haus-A/ }).click();
  await page.getByRole("button", { name: "Darlehen löschen" }).click();
  await expect(page.getByText(/gehört zur Darlehensgruppe/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Gruppe „TEST-DG-Renovierung“ anzeigen" })).toBeVisible();
});

test("Gruppendarlehen mit Beleg, Mittelverwendung, Sondertilgung und Auflösen", async ({ page, request }) => {
  const objekte = [];
  for (const name of ["TEST-DG2-Haus-A", "TEST-DG2-Haus-B"]) {
    objekte.push(await post(request, "/api/immobilien/", { name, adresse: `TEST-DG2-Weg-${name.slice(-1)}` }));
  }
  await page.goto("/finanzierung");
  await page.getByRole("button", { name: "Neues Gruppendarlehen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Neues Gruppendarlehen" });
  await dialog.getByLabel("Bezeichnung der Gruppe", { exact: true }).fill("TEST-DG2-Gruppe");
  await dialog.getByLabel("Kreditgeber", { exact: true }).fill("TEST-DG2-Bank");
  await dialog.getByLabel("Darlehensbetrag (€)", { exact: true }).fill("100000,00");
  await dialog.getByLabel("Zinssatz (% p. a.)", { exact: true }).fill("3,00");
  await dialog.getByLabel("Rate je Monat (€)", { exact: true }).fill("500,00");
  await dialog.getByLabel("Auszahlung", { exact: true }).fill("2026-01-01");
  await dialog.getByLabel("Objekt 1", { exact: true }).selectOption(String(objekte[0].id));
  await dialog.getByLabel("Objekt 2", { exact: true }).selectOption(String(objekte[1].id));
  await dialog.getByLabel("Mittelverwendung 1 (€)", { exact: true }).fill("30000,00");
  await dialog.getByLabel("Mittelverwendung 2 (€)", { exact: true }).fill("70000,00");
  await dialog.getByLabel("Beleg der Aufteilung hochladen", { exact: true }).setInputFiles({
    name: "TEST-DG2-Aufteilung.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\n%TEST-DG2-Aufteilung\n%%EOF\n"),
  });
  await expect(dialog.getByLabel("Beleg der Aufteilung", { exact: true }).locator("option:checked")).toHaveText("TEST-DG2-Aufteilung.pdf");
  await dialog.getByRole("button", { name: "Gruppendarlehen anlegen" }).click();
  await expect(dialog).toBeHidden();

  const gruppen = await (await request.get("/api/finanzierung/darlehensgruppen")).json();
  const gruppe = gruppen.find((g: { bezeichnung: string }) => g.bezeichnung === "TEST-DG2-Gruppe");
  expect(gruppe.dokument_id).toBeTruthy();
  expect(gruppe.teildarlehen.map((t: { ursprungsbetrag: number }) => t.ursprungsbetrag)).toEqual([30000, 70000]);
  expect(gruppe.teildarlehen.map((t: { rate_aktuell: number }) => t.rate_aktuell)).toEqual([150, 350]);
  const bereich = page.getByRole("region", { name: "Darlehensgruppe TEST-DG2-Gruppe" });
  await expect(bereich).toBeVisible();
  await expect(bereich).toContainText("Beleg der Aufteilung öffnen");
  await expect(bereich).not.toContainText("Unbelegt");

  await bereich.getByRole("button", { name: "Mittelverwendung ändern" }).click();
  const aendern = page.getByRole("dialog", { name: "Mittelverwendung ändern – TEST-DG2-Gruppe" });
  await aendern.getByLabel("Mittelverwendung für TEST-DG2-Haus-A (€)", { exact: true }).fill("25000,00");
  await aendern.getByLabel("Mittelverwendung für TEST-DG2-Haus-B (€)", { exact: true }).fill("75000,00");
  await aendern.getByRole("button", { name: "Mittelverwendung speichern" }).click();
  await expect(aendern).toBeHidden();
  const geaendert = await (await request.get(`/api/finanzierung/darlehensgruppen/${gruppe.id}`)).json();
  expect(geaendert.teildarlehen.map((t: { quote_prozent: number }) => t.quote_prozent)).toEqual([25, 75]);
  expect(geaendert.dokument_id).toBe(gruppe.dokument_id);

  await bereich.getByRole("button", { name: "Rate erfassen", exact: true }).click();
  const rate = page.getByRole("dialog", { name: "Rate erfassen – TEST-DG2-Gruppe" });
  await rate.getByLabel("Zahlungsdatum", { exact: true }).fill("2026-03-01");
  await rate.getByLabel("Ratenmonat", { exact: true }).fill("2026-03");
  await expect(rate.getByRole("region", { name: "Ratevorschau für TEST-DG2-Gruppe" })).toContainText("Aufteilung nach den Planraten");
  await rate.getByRole("button", { name: "Rate erfassen", exact: true }).click();
  await expect(rate).toBeHidden();
  for (const [index, betrag] of [[0, 150], [1, 350]] as const) {
    const zahlungen = await (await request.get(`/api/finanzierung/darlehen/${gruppe.teildarlehen[index].darlehen_id}/ist-zahlungen`)).json();
    expect(zahlungen).toHaveLength(1);
    expect(zahlungen[0].betrag).toBe(betrag);
    expect(zahlungen[0].ratenmonat).toBe("2026-03-01");
  }

  await bereich.getByRole("button", { name: "Sondertilgung", exact: true }).click();
  const sondertilgung = page.getByRole("dialog", { name: "Sondertilgung – TEST-DG2-Gruppe" });
  await sondertilgung.getByLabel("Datum", { exact: true }).fill("2026-04-15");
  await sondertilgung.getByLabel("Betrag (€)", { exact: true }).fill("1000,00");
  await sondertilgung.getByLabel("Quelle", { exact: true }).fill("TEST-DG2-Eigenkapital");
  await sondertilgung.getByRole("button", { name: "Sondertilgung erfassen" }).click();
  await expect(sondertilgung).toBeHidden();
  for (const [index, betrag] of [[0, 250], [1, 750]] as const) {
    const tilgungen = await (await request.get(`/api/finanzierung/darlehen/${gruppe.teildarlehen[index].darlehen_id}/sondertilgungen`)).json();
    expect(tilgungen).toHaveLength(1);
    expect(tilgungen[0].betrag).toBe(betrag);
    expect(tilgungen[0].quelle).toBe("TEST-DG2-Eigenkapital");
  }

  await bereich.getByRole("button", { name: "Auflösen", exact: true }).click();
  const aufloesen = page.getByRole("dialog", { name: "Darlehensgruppe auflösen – TEST-DG2-Gruppe" });
  await expect(aufloesen).toContainText("Teildarlehen, Ist-Raten, Sondertilgungen und Bankzuordnungen bleiben erhalten");
  await aufloesen.getByRole("button", { name: "Gruppe auflösen" }).click();
  await expect(aufloesen).toBeHidden();
  await expect(bereich).toBeHidden();
  for (const teil of gruppe.teildarlehen) {
    const antwort = await request.get(`/api/finanzierung/darlehen/${teil.darlehen_id}`);
    expect(antwort.ok()).toBeTruthy();
  }
});
