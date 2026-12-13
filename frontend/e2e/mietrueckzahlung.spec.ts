import { expect, test } from "./fixtures";

test("Überzahlung im Mahnvorgang zurückzahlen und im Mietkonto stornieren", async ({ page, request }) => {
  async function erfassen(pfad: string, data: object) {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBe(true);
    return antwort.json();
  }

  const objekt = await erfassen("/immobilien/", { name: "TEST-Objekt Rückzahlung", adresse: "Testweg 8" });
  const einheit = await erfassen("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung" });
  const mieter = await erfassen("/miete/mieter", { vorname: "TEST", nachname: "Rückzahlung" });
  const vertrag = await erfassen("/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01",
  });
  const vorgang = await erfassen(`/miete/vertraege/${vertrag.id}/mahnvorgaenge`, { bezeichnung: "Testakte Rückzahlung" });
  const pfad = `/mahnwesen/vorgaenge/${vorgang.id}`;
  const stufe = await erfassen(`${pfad}/stufen`, { art: "urteil", datum: "2026-02-01" });
  await erfassen(`/mahnwesen/stufen/${stufe.id}/posten`, {
    art: "hauptforderung", bezeichnung: "Testforderung", betrag: 100,
  });
  const zahlung = await erfassen("/miete/zahlungen", {
    mietvertrag_id: vertrag.id, datum: "2026-02-02", betrag: 150, status: "bezahlt", zuordnungen: [],
  });
  await erfassen(`${pfad}/zahlungen`, { datum: "2026-02-02", betrag: 150, zahlung_id: zahlung.id });

  await page.goto(pfad);
  await page.getByRole("button", { name: "Rückzahlung an den Mieter erfassen" }).click();
  const dialog = page.getByRole("dialog", { name: "Rückzahlung an den Mieter erfassen" });
  await expect(dialog.getByLabel("Betrag (€)")).toHaveValue("50,00");
  await dialog.getByLabel("Ausgezahlt am").fill("2026-02-03");
  await dialog.getByRole("button", { name: "Rückzahlung speichern" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Rückzahlung an Mieter", { exact: false })).toBeVisible();

  await page.getByRole("link", { name: "Zum Mietvertrag" }).click();
  const rueckzahlungen = page.getByRole("region", { name: "Rückzahlungen" });
  await expect(rueckzahlungen.getByText("Überzahlung im Mahnvorgang")).toBeVisible();
  await rueckzahlungen.getByRole("button", { name: "Stornieren", exact: true }).click();
  const storno = page.getByRole("dialog", { name: "Rückzahlung stornieren" });
  await storno.getByLabel("Stornogrund").fill("Testkorrektur");
  await storno.getByRole("button", { name: "Rückzahlung stornieren" }).click();
  await expect(rueckzahlungen.getByText("Überzahlung im Mahnvorgang")).toHaveCount(0);
});
