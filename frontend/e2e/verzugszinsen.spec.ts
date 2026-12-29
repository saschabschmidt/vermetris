// Verzugszinsen im Mietkonto: nur bei offener Forderung, Früheres getrennt, Hinweis auf nicht zugeordnete Zahlungen.
import { expect, test } from "./fixtures";

test("Verzugszinsen erscheinen nur bei offener Forderung", async ({ page, request }) => {
  const immo = await (await request.post("/api/immobilien/", { data: { name: "TEST Verzugshaus", adresse: "Testweg 1, 12345 Musterstadt", bundesland: "NW" } })).json();
  const einheit = await (await request.post("/api/einheiten/", { data: { immobilie_id: immo.id, typ: "Wohnung", bezeichnung: "TEST WE V" } })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "Test", nachname: "Verzug" } })).json();
  const vertrag = await (await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01", enddatum: "2025-03-31", nebenkosten_art: "vorauszahlung",
    erste_kondition: { kaltmiete: 6000, nk_vorauszahlung: 0 },
  } })).json();
  for (const gueltig_ab of ["2025-01-01", "2025-07-01", "2026-01-01", "2026-07-01"]) {
    expect((await request.post("/api/zinsen/basiszins", { data: { gueltig_ab, satz: "2" } })).ok()).toBeTruthy();
  }
  const konto = await (await request.get(`/api/miete/vertraege/${vertrag.id}/mietkonto`)).json();
  type F = { id: number; monat: string; typ: string; faellig_am: string };
  const zahlen = async (monat: string, datum: string | null, zugeordnet = true) => {
    const f = konto.forderungen.find((x: F) => x.monat === monat && x.typ === "kaltmiete") as F;
    const antwort = await request.post("/api/miete/zahlungen", { data: {
      mietvertrag_id: vertrag.id, datum: datum ?? f.faellig_am, betrag: "6000", status: "bezahlt",
      zuordnungen: zugeordnet ? [{ forderung_id: f.id, betrag: "6000" }] : [],
    } });
    expect(antwort.ok()).toBeTruthy();
  };
  await zahlen("2025-01-01", null);
  await zahlen("2025-02-01", "2025-03-20");

  await page.goto(`/vertraege/${vertrag.id}?reiter=mietkonto`);
  const verzug = page.getByRole("region", { name: "Zahlungsverzug" });
  await expect(verzug.getByText(/Verzugszinsen ohne Mahnvorgang/)).toBeVisible();

  // März pünktlich bezahlt, aber nicht zugeordnet: keine Zinsen, sondern ein Hinweis.
  await zahlen("2025-03-01", null, false);
  await page.reload();
  await expect(verzug.getByText("Zahlung nicht zugeordnet")).toBeVisible();
  await expect(verzug.getByText(/Verzugszinsen ohne Mahnvorgang/)).toHaveCount(0);
  await expect(verzug.getByText("Mietrückstand von einer Monatsmiete")).toHaveCount(0);
  await verzug.getByText("Frühere verspätete Zahlungen").click();
  await expect(verzug.getByText("Kaltmiete 02/2025")).toBeVisible();
});
