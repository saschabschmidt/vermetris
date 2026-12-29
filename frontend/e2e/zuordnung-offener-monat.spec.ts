// Zahlung zuordnen: Rest einem beliebigen offenen Monat zuordnen statt nur dem vorgeschlagenen. Nur synthetische TEST-Daten.
import { expect, test } from "./fixtures";

test("Rest einer Zahlung einem anderen offenen Monat zuordnen", async ({ page, request }) => {
  const immo = await (await request.post("/api/immobilien/", { data: { name: "TEST Zuordnungshaus", adresse: "Testweg 2, 12345 Musterstadt", bundesland: "NW" } })).json();
  const einheit = await (await request.post("/api/einheiten/", { data: { immobilie_id: immo.id, typ: "Wohnung", bezeichnung: "TEST WE Z" } })).json();
  const mieter = await (await request.post("/api/miete/mieter", { data: { vorname: "Test", nachname: "Zuordnung" } })).json();
  const vertrag = await (await request.post("/api/miete/vertraege", { data: {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2026-06-01", enddatum: "2026-12-31", nebenkosten_art: "vorauszahlung",
    erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  } })).json();
  // Kaltmiete zum 01.11. um 50 € erhöht
  const [alt] = await (await request.get(`/api/miete/vertraege/${vertrag.id}/konditionen`)).json();
  expect((await request.patch(`/api/miete/konditionen/${alt.id}`, { data: { gueltig_bis: "2026-10-31" } })).ok()).toBeTruthy();
  expect((await request.post("/api/miete/kondition", { data: {
    mietvertrag_id: vertrag.id, gueltig_ab: "2026-11-01", kaltmiete: 850, nk_vorauszahlung: 100,
  } })).ok()).toBeTruthy();
  expect((await request.post(`/api/miete/vertraege/${vertrag.id}/sollstellung`)).ok()).toBeTruthy();

  const zahlen = async (datum: string, betrag: number, mietmonat?: string) => {
    const z = await (await request.post("/api/miete/zahlungen", { data: { mietvertrag_id: vertrag.id, datum, betrag, status: "bezahlt" } })).json();
    if (mietmonat) expect((await request.post(`/api/miete/zahlungen/${z.id}/mietmonat`, { data: { mietmonat } })).ok()).toBeTruthy();
  };
  type F = { monat: string; typ: string; offen: number };
  const offen = async () => {
    const konto = await (await request.get(`/api/miete/vertraege/${vertrag.id}/mietkonto`)).json();
    return Object.fromEntries(konto.forderungen.map((f: F) => [`${f.monat.slice(0, 7)} ${f.typ}`, f.offen]));
  };
  await zahlen("2026-11-02", 900, "2026-11-01"); // noch die alte Miete; offen bleiben 50 € der NK-Vorauszahlung
  await zahlen("2026-12-01", 1000, "2026-12-01"); // neue Miete und Differenz für November

  // Vorgeschlagen wird der älteste offene Monat, gewählt wird November.
  await page.goto(`/vertraege/${vertrag.id}?reiter=mietkonto`);
  await page.getByRole("button", { name: /^50,00\s€ zuordnen$/ }).click();
  const dialog = page.getByRole("dialog", { name: "Zahlung zuordnen" });
  const liste = dialog.getByRole("list", { name: "Zuordnungen" });
  const monat = dialog.getByLabel("Anderer offener Monat");
  await expect(liste).toContainText("Juni 2026 · Kaltmiete");
  await monat.selectOption("2026-11-01");
  await dialog.getByRole("button", { name: "Monat hinzufügen" }).click();
  await expect(liste.getByRole("listitem")).toHaveCount(1);
  await expect(liste.getByLabel("Betrag für Nov. 2026 · NK-Vorauszahlung")).toHaveValue("50,00");
  await expect(monat.locator("option", { hasText: "Nov. 2026" })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog).toBeHidden();
  expect(await offen()).toMatchObject({ "2026-11 kaltmiete": 0, "2026-11 nk_vorauszahlung": 0, "2026-12 kaltmiete": 0, "2026-06 kaltmiete": 800 });

  // Selbst eingetragene Beträge bleiben beim Hinzufügen unverändert, der freie Rest geht an den neuen Monat.
  await zahlen("2026-12-15", 100);
  await page.reload();
  await page.getByRole("button", { name: /^100,00\s€ zuordnen$/ }).click();
  await liste.getByLabel("Betrag für Juni 2026 · Kaltmiete").fill("60");
  await monat.selectOption("2026-10-01");
  await dialog.getByRole("button", { name: "Monat hinzufügen" }).click();
  await expect(liste.getByLabel("Betrag für Juni 2026 · Kaltmiete")).toHaveValue("60");
  await expect(liste.getByRole("listitem")).toHaveCount(3);
  await expect(dialog).toContainText(/Zugeordnet: 100,00\s€/);
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog).toBeHidden();
  const danach = await offen();
  expect(danach["2026-06 kaltmiete"]).toBe(740);
  expect(danach["2026-10 kaltmiete"] + danach["2026-10 nk_vorauszahlung"]).toBe(860);
});
