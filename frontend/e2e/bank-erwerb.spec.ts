// Kauf über das Bankkonto verbuchen (04.12.2026): Erwerb mit Grunderwerbsteuer (Schätzung) und
// Notar Grundschuld; zwei TEST-Bankumsätze; Zuordnung mit „Betrag laut Bank übernehmen“;
// Erwerbsansicht zeigt „bezahlt am“; Steueransicht zeigt die Notarkosten im Zahlungsjahr.
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

const CSV = [
  "Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID",
  "20.01.2026;20.01.2026;-6450,00;EUR;Finanzamt Musterstadt;;Grunderwerbsteuer Bescheid 2026;TEST-GST",
  "25.01.2026;25.01.2026;-1500,00;EUR;Notar Dr. Beispiel;;Notarrechnung Grundschuld;TEST-NOTAR",
].join("\n");

test("Erwerbsnebenkosten über Bankumsätze buchen und in der Steuer ausweisen", async ({ page, request }) => {
  // Stammdaten: Objekt, Einheit, Erwerb mit Grunderwerbsteuer (Schätzung) und Notar Grundschuld
  const o = await (await request.post("/api/immobilien/", { data: { name: "E2E Kaufobjekt", adresse: "Kaufweg 1", bundesland: "NW" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Kauf" } })).json();
  const erwerb = await (await request.post("/api/erwerbe", {
    data: {
      bezeichnung: "E2E Kauf", datum: "2026-01-10", vertragsdatum: "2025-12-15", art: "kauf", kaufpreis: 100000,
      einheit_ids: [e.id],
      nebenkosten_positionen: [
        { art: "grunderwerbsteuer", betrag: 6500, status: "schaetzung", traeger: "kaeufer", steuer: "anschaffung" },
        { art: "notar_grundschuld", betrag: 1500, status: "rechnung", traeger: "kaeufer", steuer: "finanzierung" },
      ],
    },
  })).json();

  // Bankkonto und zwei TEST-Umsätze importieren
  await page.goto("/");
  await page.getByRole("link", { name: "Bankumsätze", exact: true }).first().click();
  await page.getByRole("button", { name: "Neues Konto", exact: true }).click();
  const form = page.getByRole("form", { name: "Bankkonto anlegen" });
  await form.getByLabel("Name", { exact: true }).fill("E2E Geschäftskonto");
  await form.getByRole("button", { name: "Konto anlegen" }).click();
  await expect(page.getByRole("list", { name: "Bankkonten" })).toContainText("E2E Geschäftskonto");
  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") };
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles(datei);
  await expect(page.getByRole("group", { name: "Vorschau" })).toContainText("Umsätze in der Datei");
  await page.getByRole("button", { name: "2 Umsätze importieren" }).click();
  await expect(page.getByText("2 Umsätze importiert.")).toBeVisible();
  await sammelpruefungSchliessen(page); // Sammelpruefung oeffnet sich nach dem Import

  // Grunderwerbsteuer zuordnen: Ziel "Kauf / Erwerbsnebenkosten", Position Grunderwerbsteuer,
  // Checkbox "Betrag laut Bank als Rechnungsbetrag übernehmen" (Standard an)
  await page.getByRole("row").filter({ hasText: "Finanzamt Musterstadt" }).getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("erwerb");
  const erwerbSelect = dialog.getByLabel("Erwerb", { exact: true });
  await expect(erwerbSelect.locator(`option[value="${erwerb.id}"]`)).toContainText("E2E Kauf");
  await erwerbSelect.selectOption(String(erwerb.id));
  const gstId = erwerb.nebenkosten_positionen.find((p: { art: string }) => p.art === "grunderwerbsteuer").id;
  async function kontoId(req: typeof request): Promise<number> {
    return (await (await req.get("/api/bankkonten")).json())[0].id;
  }
  const positionSelect = dialog.getByLabel("Position", { exact: true });
  await expect(positionSelect.locator(`option[value="${gstId}"]`)).toContainText("Grunderwerbsteuer");
  await positionSelect.selectOption(String(gstId));
  // Checkbox ist standardmäßig NICHT gesetzt (AfA-Bemessungsgrundlage!)
  const uebernehmen = dialog.getByLabel(/Betrag laut Bank als Rechnungsbetrag übernehmen/);
  await expect(uebernehmen).not.toBeChecked();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();
  // Ohne Haken bleibt der Schätzbetrag unverändert
  let gst = await (await request.get(`/api/erwerbe/${erwerb.id}`)).json();
  let posGst = gst.nebenkosten_positionen.find((p: { art: string }) => p.art === "grunderwerbsteuer");
  expect(posGst.status).toBe("schaetzung");
  expect(posGst.betrag).toBe(6500);
  expect(posGst.bezahlt_am).toBeNull(); // 6.450 < 6.500: nicht voll gedeckt ohne Uebernahme
  // Storno, dann mit Haken erneut zuordnen: Betrag laut Bank wird uebernommen
  const detail = await (await request.get(`/api/bankumsaetze?bankkonto_id=${await kontoId(request)}`)).json();
  const umsatzGst = detail.find((x: { bank_id: string }) => x.bank_id === "TEST-GST");
  const zuordnung = (await (await request.get(`/api/bankumsaetze/${umsatzGst.id}`)).json()).zuordnungen[0];
  await request.post(`/api/bankzuordnungen/${zuordnung.id}/stornieren`, { data: { grund: "erneut mit Uebernahme" } });
  await page.reload(); // Storno lief per API; UI aktualisieren
  await page.getByRole("row").filter({ hasText: "Finanzamt Musterstadt" }).getByRole("button", { name: /zuordnen|ansehen/ }).click();
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("erwerb");
  await dialog.getByLabel("Erwerb", { exact: true }).selectOption(String(erwerb.id));
  await dialog.getByLabel("Position", { exact: true }).selectOption(String(gstId));
  await expect(dialog.getByLabel(/Betrag laut Bank als Rechnungsbetrag übernehmen/)).not.toBeChecked();
  await dialog.getByLabel(/Betrag laut Bank als Rechnungsbetrag übernehmen/).check();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  // Notar Grundschuld zuordnen (Vorschlag übernehmen)
  await page.getByRole("row").filter({ hasText: "Notar Dr. Beispiel" }).getByRole("button", { name: /zuordnen/ }).click();
  await expect(dialog.getByRole("group", { name: "Vorschläge" })).toContainText("Notar");
  await dialog.getByRole("button", { name: "Übernehmen" }).first().click();
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  // Erwerbsansicht: "bezahlt am" ist gesetzt (Grunderwerbsteuer durch Bank voll gedeckt)
  gst = await (await request.get(`/api/erwerbe/${erwerb.id}`)).json();
  posGst = gst.nebenkosten_positionen.find((p: { art: string }) => p.art === "grunderwerbsteuer");
  const posNotar = gst.nebenkosten_positionen.find((p: { art: string }) => p.art === "notar_grundschuld");
  expect(posGst.status).toBe("rechnung");
  expect(posGst.betrag).toBe(6450);
  expect(posGst.bezahlt_am).toBe("2026-01-20");
  expect(posNotar.bezahlt_am).toBe("2026-01-25");

  await page.goto(`/objekte/${o.id}`);
  await page.getByRole("button", { name: "Bearbeiten", exact: true }).first().click();
  const erwerbDialog = page.getByRole("dialog", { name: "Erwerb bearbeiten" });
  await expect(erwerbDialog.getByLabel("Grunderwerbsteuer: bezahlt am")).toHaveValue("2026-01-20");
  await expect(erwerbDialog.getByRole("group", { name: "Kaufpreis über Bankkonten" })).toContainText("0,00");
  await erwerbDialog.getByRole("button", { name: "Abbrechen" }).click();

  // Steueransicht: Notarkosten (Finanzierungskosten) im Zahlungsjahr 2026
  await page.goto("/steuer");
  const aufstellung = await (await request.get("/api/steuer/aufstellung", { params: { immobilie_id: o.id, jahr: 2026 } })).json();
  const zeilen = aufstellung.werbungskosten.flatMap((g: { posten: { zeile: string; betrag: number }[] }) => g.posten);
  expect(zeilen.find((z: { zeile: string }) => z.zeile === "Finanzierungs- und sofort abziehbare Kosten aus dem Erwerb")?.betrag).toBe(1500);
});
