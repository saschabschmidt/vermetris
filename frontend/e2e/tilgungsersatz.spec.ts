// Tilgungsersatz am Darlehen: Vertrag, Beiträge (Bank und nachgetragen), Vertragswert, Zahlungsfluss und Szenarien.
import type { APIRequestContext } from "@playwright/test";
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

const JAHR = new Date().getFullYear();

async function darlehen(request: APIRequestContext, name: string) {
  const senden = async (pfad: string, data: object) => {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return await antwort.json() as { id: number };
  };
  const o = await senden("/immobilien/", { name: `${name}-Haus`, adresse: "TEST-Weg 3" });
  const d = await senden("/finanzierung/darlehen", {
    immobilie_id: o.id, kreditgeber: `${name}-Bank`, art: "endfaellig", ursprungsbetrag: 100000, zinssatz: 3,
    laufzeit_beginn: `${JAHR - 5}-01-01`, end_zinsbindung: `${JAHR + 5}-12-31`, laufzeitende: `${JAHR + 5}-12-31`,
  });
  return { objekt: o.id, darlehen: d.id, senden };
}

test("Vertrag anlegen, Beitrag aus der Bank zuordnen, Rest nachtragen und Vertragswert erfassen", async ({ page, request }) => {
  const b = await darlehen(request, "TEST-Ersatz");
  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Ersatz-Bank/ }).click();
  const bereich = page.getByRole("region", { name: "Tilgungsersatz", exact: true });
  await bereich.getByRole("button", { name: "Vertrag erfassen" }).click();
  let dialog = page.getByRole("dialog", { name: "Tilgungsersatz erfassen" });
  await dialog.getByLabel("Anbieter").fill("TEST-Lebensversicherer");
  await dialog.getByLabel("Vertragsnummer").fill("TEST-4711");
  await dialog.getByLabel("Beitrag (€)", { exact: true }).fill("200,00");
  await dialog.getByLabel("Erster Beitrag").fill(`${JAHR - 5}-01-01`);
  await dialog.getByLabel("Auszahlung am").fill(`${JAHR + 5}-12-01`);
  await dialog.getByLabel("Erwartete Auszahlung (€)").fill("70000,00");
  await dialog.getByLabel("Schon eingezahlt (€)").fill("9600,00");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden();
  const vertrag = bereich.getByRole("list", { name: "Verträge zum Tilgungsersatz" }).getByRole("listitem");
  await expect(vertrag).toContainText("TEST-4711 · 200,00 € monatlich");
  await expect(vertrag).toContainText("70.000,00 €");

  // Bankabgleich: Die Vertragsnummer im Verwendungszweck genügt für den Vorschlag
  const konto = await b.senden("/bankkonten", { name: "TEST-Konto Ersatz" });
  await page.goto(`/bank?konto=${konto.id}`);
  const csv = ["Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID", `01.01.${JAHR};-200,00;TEST-Lebensversicherer;Beitrag TEST-4711;TE-1`].join("\n");
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({ name: "ersatz.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  await page.getByRole("button", { name: /^1 Ums.tze? importieren$/ }).click();
  await sammelpruefungSchliessen(page);
  await page.getByRole("row").filter({ hasText: "TEST-Lebensversicherer" }).getByRole("button", { name: /zuordnen/ }).click();
  dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("tilgungsersatz");
  await dialog.getByLabel("Vertrag", { exact: true }).selectOption({ label: "TEST-Lebensversicherer · TEST-4711 (Darlehen TEST-Ersatz-Bank)" });
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByRole("list", { name: "Zuordnungen" })).toContainText("Beitrag · TEST-Lebensversicherer · TEST-4711");

  // Am Vertrag: Bankzahlung ohne Löschknopf, Nachtragen lässt den Januar aus
  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Ersatz-Bank/ }).click();
  await vertrag.getByRole("button", { name: "Zahlungen und Werte" }).click();
  await expect(vertrag).toContainText(`01.01.${JAHR} · Beitrag · Bank`);
  await vertrag.getByLabel("Fehlende Beiträge laut Vertrag ab").fill(`${JAHR - 2}-01-01`);
  await vertrag.getByRole("button", { name: "Nachtragen" }).click();
  await expect(vertrag.getByText(/Beitr(ag|äge) über .* nachgetragen\./)).toBeVisible();
  await vertrag.getByRole("button", { name: /^Alle \d+ anzeigen$/ }).click();
  const stand = async () => (await (await request.get(`/api/finanzierung/tilgungsersatz?darlehen_id=${b.darlehen}`)).json())[0];
  const januar = (await stand()).zahlungen.filter((z: { datum: string }) => z.datum.startsWith(`${JAHR}-01`));
  expect(januar).toHaveLength(1);
  await expect(vertrag.getByRole("button", { name: `Beitrag vom 01.01.${JAHR} löschen` })).toHaveCount(0);
  const vorher = (await stand()).eingezahlt;
  await vertrag.getByRole("button", { name: `Beitrag vom 01.12.${JAHR - 1} löschen` }).click();
  await page.getByRole("dialog", { name: "Löschen" }).getByRole("button", { name: "Löschen" }).click();
  await expect(vertrag.getByRole("button", { name: `Beitrag vom 01.12.${JAHR - 1} löschen` })).toHaveCount(0);
  expect((await stand()).eingezahlt).toBeCloseTo(vorher - 200);

  await vertrag.getByLabel("Stichtag").fill(`${JAHR - 1}-12-31`);
  await vertrag.getByLabel("Wert (€)").fill("15000,00");
  await vertrag.getByRole("button", { name: "Wert speichern" }).click();
  await expect(vertrag).toContainText(`Vertragswert am 31.12.${JAHR - 1}`);
  await expect(page.getByText("Restschuld abzüglich Vertragswert").locator("..")).toContainText("85.000,00 €");

  // Zahlungsfluss des Objekts: eigene Zeile vor dem Cashflow
  await page.goto(`/objekte/${b.objekt}?reiter=ergebnis`);
  await expect(page.getByText("Beiträge zum Tilgungsersatz").first()).toBeVisible();
});

test("Szenarien rechnen mit Beiträgen und Auszahlung", async ({ page, request }) => {
  const b = await darlehen(request, "TEST-Prognose");
  await b.senden(`/finanzierung/darlehen/${b.darlehen}/tilgungsersatz`, {
    anbieter: "TEST-Versicherer", beitrag: 200, turnus: "monatlich", beitrag_ab: `${JAHR - 5}-01-01`, auszahlung_am: `${JAHR + 5}-12-01`, erwartete_auszahlung: 70000,
  });
  await page.goto(`/szenarien?objekt=${b.objekt}`);
  await expect(page.getByText(/TEST-Prognose-Bank.*/).first()).toBeVisible();
  await expect(page.getByText(/Tilgungsersatz/).first()).toBeVisible();
  await page.getByRole("button", { name: "Tabelle anzeigen" }).click();
  await expect(page.getByRole("columnheader", { name: "Tilgungsersatz" })).toBeVisible();
  await expect(page.getByRole("row").filter({ has: page.getByRole("cell", { name: String(JAHR + 1), exact: true }) })).toContainText("2.400");
});

test("Ein Darlehen mit Tilgungsersatz lässt sich nicht löschen", async ({ request }) => {
  const b = await darlehen(request, "TEST-Sperre");
  await b.senden(`/finanzierung/darlehen/${b.darlehen}/tilgungsersatz`, { anbieter: "TEST-Versicherer", beitrag: 50, turnus: "jaehrlich", beitrag_ab: `${JAHR}-01-01` });
  const antwort = await request.delete(`/api/finanzierung/darlehen/${b.darlehen}`);
  expect(antwort.status()).toBe(409);
  expect((await antwort.json()).detail).toContain("Tilgungsersatz");
});
