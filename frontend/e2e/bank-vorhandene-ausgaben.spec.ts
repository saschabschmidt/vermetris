// Bankabgleich: vorhandene Ausgabe und abgelegten Beleg wiederfinden, statt die Rechnung doppelt zu erfassen.
import type { APIRequestContext, Page } from "@playwright/test";
import { expect, test } from "./fixtures";

async function vorbereiten(request: APIRequestContext, name: string, zeile: string) {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: "Weg 1" } })).json();
  const konto = await (await request.post("/api/bankkonten", { data: { name: `${name} Giro` } })).json();
  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(`Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n${zeile}`, "utf-8") };
  const vorschau = await (await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(konto.id), datei } })).json();
  const importiert = await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(konto.id), profil: JSON.stringify(vorschau.profil), datei } });
  expect(importiert.ok()).toBe(true);
  return { objekt, konto };
}

async function dialogOeffnen(page: Page, name: string, gegenseite: string) {
  await page.goto("/bank");
  await page.getByRole("button", { name: new RegExp(name) }).click();
  await page.getByRole("row").filter({ hasText: gegenseite }).getByRole("button", { name: "Zuordnen" }).click();
  return page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
}

test("Vorhandene Ausgabe wird vorgeschlagen, neue Ausgabe warnt vor doppelter Erfassung", async ({ page, request }) => {
  const name = "TEST-Wiederfinden";
  const { objekt, konto } = await vorbereiten(request, name, "05.03.2026;-123,40;TEST MUELLER SANITAER;Danke;E2E-WF-1");
  await request.post("/api/ausgaben", { data: { datum: "2026-03-02", lieferant: "TEST-Müller Sanitär GmbH", immobilie_id: objekt.id,
    positionen: [{ kategorie: "instandhaltung", betrag: 123.4 }] } });

  const dialog = await dialogOeffnen(page, name, "TEST MUELLER SANITAER");
  const vorschlaege = dialog.getByRole("group", { name: "Vorschläge" });
  await expect(vorschlaege).toContainText("TEST-Müller Sanitär GmbH");
  await expect(vorschlaege).toContainText("Gegenseite entspricht dem Lieferanten");

  await dialog.getByLabel("Ziel", { exact: true }).selectOption({ label: "Ausgabe" });
  await dialog.getByLabel("Ausgabe", { exact: true }).selectOption("neu");
  await expect(dialog.getByText("Vielleicht ist diese Rechnung schon erfasst")).toBeVisible();

  await vorschlaege.getByRole("button", { name: "Übernehmen" }).first().click();
  await expect(dialog.getByText("Vielleicht ist diese Rechnung schon erfasst")).toBeHidden();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();

  const umsatz = (await (await request.get("/api/bankumsaetze", { params: { bankkonto_id: konto.id } })).json())[0];
  expect(umsatz.status).toBe("zugeordnet");
  const ausgaben = await (await request.get("/api/ausgaben")).json();
  expect(ausgaben.filter((a: { immobilie_id: number }) => a.immobilie_id === objekt.id)).toHaveLength(1);
});

test("Abgelegter Beleg wird mit der neuen Ausgabe verknüpft", async ({ page, request }) => {
  const name = "TEST-Belegsuche";
  const { objekt } = await vorbereiten(request, name, "05.03.2026;-88,20;Testladen Nord;Rechnung TN-2026-044;E2E-WF-2");
  const beleg = await request.post("/api/dokumente", { multipart: { objekt_typ: "immobilie", objekt_id: String(objekt.id), kategorie: "rechnung",
    datei: { name: "TN_2026_044.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%TEST\n%%EOF\n") } } });
  expect(beleg.ok()).toBe(true);
  const { id } = await beleg.json();

  const dialog = await dialogOeffnen(page, name, "Testladen Nord");
  const belege = dialog.getByRole("group", { name: "Passende Belege" });
  await expect(belege).toContainText("Nummer aus dem Verwendungszweck im Beleg genannt");
  // Eine schon begonnene Aufteilung bleibt erhalten: Der Beleg füllt nur den freien Anteil
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("privat");
  await dialog.getByLabel("Betrag (€)", { exact: true }).fill("8,20");
  await dialog.getByRole("button", { name: "Weiteren Anteil hinzufügen" }).click();
  await belege.getByRole("button", { name: "Neue Ausgabe mit Beleg" }).click();
  await expect(dialog.getByLabel("Betrag (€)", { exact: true }).first()).toHaveValue("8,20");
  await expect(dialog.getByLabel("Beleg", { exact: true })).toHaveValue(String(id));
  await dialog.getByLabel("Kategorie", { exact: true }).selectOption("instandhaltung");
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  const ausgaben = await (await request.get("/api/ausgaben")).json();
  expect(ausgaben.find((a: { immobilie_id: number }) => a.immobilie_id === objekt.id).dokument_id).toBe(id);
});
