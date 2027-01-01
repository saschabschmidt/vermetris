import { expect, test } from "./fixtures";

test("Privates Darlehen: Zinsbescheinigung 2026 zeigt die Zinssumme, PDF-Download antwortet mit 200", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Zinsbescheinigung", adresse: "TEST-Straße 1, 12345 TESTstadt" } });
  expect(objekt.ok(), await objekt.text()).toBeTruthy();
  const { id: immobilieId } = await objekt.json();
  const dar = await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: immobilieId, kreditgeber: "TEST-Privatgeber", kreditgeber_art: "privat",
    glaeubiger_anschrift: "TEST-Gläubigerweg 3, 12345 TESTstadt", vertragsdatum: "2025-06-01",
    ursprungsbetrag: 50000, zinssatz: 4, art: "annuitaet", rate: 500, laufzeit_beginn: "2026-01-01", zinsmethode: "30/360",
  } });
  expect(dar.ok(), await dar.text()).toBeTruthy();
  const darlehenId = (await dar.json()).id as number;

  // Zwei Zahlungen in 2026 mit Aufteilung von Hand (Zins + Tilgung).
  for (const z of [{ datum: "2026-02-01", betrag: 500, zinsen: 250, tilgung: 250 }, { datum: "2026-08-01", betrag: 500, zinsen: 240, tilgung: 260 }]) {
    const r = await request.post(`/api/finanzierung/darlehen/${darlehenId}/ist-zahlungen`, { data: z });
    expect(r.ok(), await r.text()).toBeTruthy();
  }

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Privatgeber/ }).click();
  const block = page.getByRole("region", { name: "Zinsbescheinigung", exact: true });
  await expect(block).toBeVisible();
  // Vorausgewählt ist das laufende Jahr; die Zinssumme für 2026 250 + 240 = 490,00 € erscheint in der Vorschau.
  await block.getByLabel("Jahr der Zinsbescheinigung").selectOption("2026");
  await expect(block.getByText("Zinsen 2026", { exact: true }).locator("..")).toContainText("490,00");
  await expect(block.getByText("Darlehensgeber", { exact: true }).locator("..")).toContainText("TEST-Privatgeber");
  await expect(block.getByText(/Restschuld 01\.01\./)).toBeVisible();
  await expect(block.getByLabel(/Darlehensnehmer \(laut Zuordnung zum 31\.12\.2026\)/)).toBeVisible();

  // PDF-Download über die API antwortet mit 200 und PDF-Inhalt.
  const pdf = await request.get(`/api/finanzierung/darlehen/${darlehenId}/zinsbescheinigung.pdf`, { params: { jahr: 2026 } });
  expect(pdf.status()).toBe(200);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");

  // Der Knopf im Block fragt wegen offener Hinweise zuerst „Trotzdem erstellen?“ und startet dann den Download.
  await block.getByRole("button", { name: "PDF herunterladen" }).click();
  const dialog = page.getByRole("dialog", { name: "Trotzdem erstellen?" });
  await expect(dialog).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    dialog.getByRole("button", { name: "Trotzdem erstellen" }).click(),
  ]);
  expect(download.suggestedFilename()).toContain("zinsbescheinigung");
});
