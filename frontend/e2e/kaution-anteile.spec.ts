// MM-PR 3b: Kautionsanteile in der Oberfläche – zwei Anteile anlegen (einer mit Abtretung
// an TEST-Jobcenter, Rückzahlungsvorschlag nennt TEST-Jobcenter), Bankzuordnung „Kaution“
// mit Anteilsauswahl, Eigentümer sieht keine Mieternamen.
// Namen je Test eindeutig (Suffix), da die E2E-Tests dieselbe Datenbank nutzen.
import { expect, sammelpruefungSchliessen, test } from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function vertragMitParteien(request: APIRequestContext, suffix: string, parteien: { vorname: string; nachname: string }[]) {
  const haus = await (await request.post("/api/immobilien/", { data: { name: `TEST-Haus ${suffix}`, adresse: "TEST-Weg 1" } })).json();
  const wohnung = await (await request.post("/api/einheiten/", { data: { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `TEST-WE ${suffix}` } })).json();
  const parteiIds: number[] = [];
  for (const p of parteien) {
    parteiIds.push((await (await request.post("/api/miete/mieter", { data: p })).json()).id);
  }
  const v = await (await request.post("/api/miete/vertraege", {
    data: {
      einheit_id: wohnung.id,
      parteien: parteiIds.map((id) => ({ mieter_id: id })),
      startdatum: "2026-01-01",
      erste_kondition: { kaltmiete: 600 },
    },
  })).json();
  return { haus, wohnung, v, parteiIds };
}

test("Zwei Kautionsanteile anlegen; Abtretung an TEST-Jobcenter im Rückzahlungsvorschlag", async ({ page, request }) => {
  const s = "MM3c";
  const { v } = await vertragMitParteien(request, s, [
    { vorname: "TEST", nachname: `${s}-Alpha` },
    { vorname: "TEST", nachname: `${s}-Beta` },
  ]);

  await page.goto(`/vertraege/${v.id}?reiter=kaution`);

  // Anteil 1: Partei Alpha, zahlt und rückzahlungsberechtigt ist TEST-Jobcenter (Abtretung)
  await page.getByRole("button", { name: "Kautionsanteil anlegen" }).click();
  const dialog = page.getByRole("dialog", { name: "Kautionsanteil anlegen" });
  await dialog.getByLabel("Partei", { exact: true }).selectOption({ label: `TEST ${s}-Alpha` });
  await dialog.getByLabel("Betrag (€)", { exact: true }).fill("600");
  await dialog.getByLabel("Zahler", { exact: true }).selectOption({ label: "Dritter (z. B. Jobcenter)" });
  await dialog.getByLabel("Name des zahlenden Dritten").fill("TEST-Jobcenter");
  await dialog.getByLabel("Rückzahlung an", { exact: true }).selectOption({ label: "einen Dritten (z. B. abgetreten)" });
  await dialog.getByLabel("Name des Rückzahlungsberechtigten").fill("TEST-Jobcenter");
  await dialog.getByLabel("Abtretung angezeigt am", { exact: true }).fill("2026-02-01");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden({ timeout: 10_000 });

  // Anteil 2: Partei Beta
  await page.getByRole("button", { name: "Kautionsanteil anlegen" }).click();
  const dialog2 = page.getByRole("dialog", { name: "Kautionsanteil anlegen" });
  await dialog2.getByLabel("Partei", { exact: true }).selectOption({ label: `TEST ${s}-Beta` });
  await dialog2.getByLabel("Betrag (€)", { exact: true }).fill("600");
  await dialog2.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog2).toBeHidden({ timeout: 10_000 });

  // Anteilsliste mit beiden Parteien und dem Rückzahlungsvorschlag an TEST-Jobcenter
  const anteile = page.getByRole("region", { name: "Kautionsanteile" });
  await expect(anteile).toContainText(`TEST ${s}-Alpha`);
  await expect(anteile).toContainText(`TEST ${s}-Beta`);
  await expect(anteile).toContainText("an Dritten: TEST-Jobcenter");

  const api = await (await request.get(`/api/miete/vertraege/${v.id}/kautionsanteile`)).json();
  expect(api.anteile).toHaveLength(2);
  const alpha = api.anteile.find((a: { partei_id: number }) => a.partei_id !== null && a.zahler_name === "TEST-Jobcenter");
  expect(alpha.rueckzahlung_vorschlag).toEqual({ an: "dritter", name: "TEST-Jobcenter" });
  expect(alpha.abtretung_angezeigt_am).toBe("2026-02-01");

  // Dritter Anteil über 3 Nettokaltmieten: Höchstgrenzen-Hinweis (§ 551 Abs. 1) aus der API
  const parteien = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  await request.post(`/api/miete/vertraege/${v.id}/kautionsanteile`, {
    data: { partei_id: parteien.parteien[1].id, betrag: 700, raten: 1, zahler_art: "mieter", rueckzahlung_an: "mieter" },
  });
  await page.reload();
  await expect(page.getByText(/höher als drei Monatsmieten/)).toBeVisible();
});

test("Bankzuordnung „Kaution“ mit Anteilsauswahl bei mehreren Anteilen", async ({ page, request }) => {
  const s = "MM3d";
  const { v } = await vertragMitParteien(request, s, [
    { vorname: "TEST", nachname: `${s}-Alpha` },
    { vorname: "TEST", nachname: `${s}-Beta` },
  ]);
  const parteien = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  const a1 = await (await request.post(`/api/miete/vertraege/${v.id}/kautionsanteile`, {
    data: { partei_id: parteien.parteien[0].id, betrag: 600, raten: 1, zahler_art: "mieter", rueckzahlung_an: "mieter" },
  })).json();
  await request.post(`/api/miete/vertraege/${v.id}/kautionsanteile`, {
    data: { partei_id: parteien.parteien[1].id, betrag: 600, raten: 1, zahler_art: "mieter", rueckzahlung_an: "mieter" },
  });
  await request.post("/api/bankkonten", { data: { name: `TEST-Kaution ${s}` } });

  await page.goto("/bank");
  await page.getByRole("button", { name: new RegExp(`TEST-Kaution ${s}`) }).click();
  const csv = [
    "Buchungstag;Betrag;Name;Transaktions-ID",
    `09.01.2026;500,00;TEST-Kaution ${s};TEST-KAUT-${s}`,
  ].join("\n");
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({ name: `kaution-${s}.csv`, mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  await page.getByRole("button", { name: "1 Umsatz importieren" }).click();
  await expect(page.getByText("1 Umsatz importiert.")).toBeVisible();
  await sammelpruefungSchliessen(page);

  await page.getByRole("row").filter({ hasText: `TEST-Kaution ${s}` }).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("kaution"); // value statt Label
  await dialog.getByLabel("Mietvertrag", { exact: true }).selectOption({ value: String(v.id) }); // exakter value statt Regex-Label
  // Anteil-Auswahl erscheint, sobald die Anteile geladen sind; ohne Anteil ist der Pflicht-Hinweis sichtbar
  // und „Zuordnung bestätigen“ deaktiviert (kein Klick auf den deaktivierten Button – der würde hängen)
  const anteilSelect = dialog.getByLabel("Kautionsanteil", { exact: true });
  await expect(anteilSelect).toBeVisible();
  await expect(dialog).toContainText("Kautionsanteil wählen");
  await anteilSelect.selectOption({ value: String(a1.id) }); // exakter value statt Regex-Label
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();

  const zahlungen = await (await request.get(`/api/miete/zahlungen?mietvertrag_id=${v.id}`)).json();
  const kaution = zahlungen.find((z: { art: string }) => z.art === "kaution");
  expect(kaution.kautionsanteil_id).toBe(a1.id);
  expect(kaution.betrag).toBe(500);
});
