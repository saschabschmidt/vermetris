// zwei synthetische Darlehen, eine Bewertung, beide Themen.
import { expect, test } from "./fixtures";

for (const thema of ["hell", "dunkel"] as const) {
  test("Finanzierungsübersicht " + thema, async ({ page, request }) => {
    const posten = async (url: string, data: object) => {
      const r = await request.post(url, { data });
      expect(r.ok(), await r.text()).toBeTruthy();
      return r.json();
    };
    const o = await posten("/api/immobilien/", { name: "AN5 Test " + thema, adresse: "Testweg" });
    await posten("/api/bewertungen", { immobilie_id: o.id, datum: "2020-01-01", methode: "gutachten", betrag: 200000 });
    for (const [kreditgeber, restschuld, end_zinsbindung] of [["Testbank A", 50000, "2030-01-01"], ["Testbank B", 30000, "2032-01-01"]] as const) {
      await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber, ursprungsbetrag: restschuld, restschuld, end_zinsbindung, laufzeit_beginn: "2020-01-01", zinssatz: 2 });
    }
    await page.addInitScript(t => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/");
    await page.getByRole("link", { name: "Analysen" }).first().click();
    await expect(page.locator('[data-theme="' + thema + '"]').first()).toBeVisible();
    await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: "AN5 Test " + thema });
    const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Finanzierungsübersicht", exact: true }) });
    await expect(panel.getByText("40,0 % (G)", { exact: true }).first()).toBeVisible();  // LTV mit Kürzel der Grundlage
    await expect(panel.getByText("80.000,00 €", { exact: true }).first()).toBeVisible();
    await expect(panel.getByText("Nächste auslaufende Zinsbindung", { exact: true })).toBeVisible();
    await expect(panel.getByText(/Bewertung:.*veraltet/)).toBeVisible();
    await expect(panel.getByText(/DSCR .*Zahlungsfluss/).first()).toBeVisible();
    await panel.getByRole("group", { name: "DSCR-Sicht" }).getByRole("button", { name: "Nettokaltmiete" }).click();
    await expect(panel.getByText(/DSCR .*Nettokaltmiete/).first()).toBeVisible();
    // Zeitstrahl nach Laufzeitbeginn, Name mit Zweck statt laufender Nummer (06.12.2026)
    const strahl = panel.getByRole("figure", { name: "Zinsbindungs-Zeitstrahl, nach Laufzeitbeginn sortiert" });
    await expect(strahl).toContainText("Testbank A · AN5 Test " + thema);
    await expect(strahl).not.toContainText("#");
    await panel.getByRole("button", { name: "Restschuld-Tabelle" }).click();
    await expect(panel.getByRole("row").filter({ hasText: "Testbank A" }).first()).toContainText("50.000,00");
    await panel.getByRole("button", { name: "Zinsbindungs-Tabelle" }).click();
    await expect(panel.getByRole("row").filter({ hasText: "Testbank B" }).last()).toContainText("01.01.2032");
  });
}

test("Finanzierungsübersicht: Bankplan-Lücke bleibt sichtbar", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name: "AN5 Lücke", adresse: "Testweg" });
  await posten("/api/bewertungen", { immobilie_id: o.id, datum: "2020-01-01", methode: "gutachten", betrag: 200000 });
  await posten("/api/finanzierung/darlehen", {
    immobilie_id: o.id, kreditgeber: "Testbank Plan", ursprungsbetrag: 100000, restschuld: 90000,
    art: "annuitaet", laufzeit_beginn: "2020-01-01", laufzeitende: "2040-01-01", zinssatz: 2, rate: 800, end_zinsbindung: "2030-01-01",
  });
  const b = await posten("/api/finanzierung/darlehen", {
    immobilie_id: o.id, kreditgeber: "Testbank Lücke", ursprungsbetrag: 100000, restschuld: 95000,
    laufzeit_beginn: "2020-01-01", end_zinsbindung: "2032-01-01",
  });
  // Bankplan lückenhaft: ein Monat (vor 3 Monaten) fehlt vollständig.
  const jetzt = new Date();
  const monatsende = (offset: number) =>
    new Date(Date.UTC(jetzt.getUTCFullYear(), jetzt.getUTCMonth() + offset + 1, 0)).toISOString().slice(0, 10);
  const anzahl = jetzt.getUTCFullYear() * 12 + jetzt.getUTCMonth() - (2020 * 12 + 1);
  const zeilen = [];
  for (let k = 0, offset = -anzahl; offset <= 0; offset++) {
    if (offset === -3) continue;
    zeilen.push({ datum: monatsende(offset), rate: 500, restschuld: 95000 - k * 10 });
    k++;
  }
  const put = await request.put(`/api/finanzierung/darlehen/${b.id}/bankplan`, { data: zeilen });
  expect(put.ok(), await put.text()).toBeTruthy();
  // Ausgelassener Monat (vor 3 Monaten) als "MM/JJJJ" – Zielfeld der Prüfung.
  const luecke = new Date(Date.UTC(jetzt.getUTCFullYear(), jetzt.getUTCMonth() - 3, 1));
  const lueckenText = `${String(luecke.getUTCMonth() + 1).padStart(2, "0")}/${luecke.getUTCFullYear()}`;
  await page.goto("/");
  await page.getByRole("link", { name: "Analysen" }).first().click();
  await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: "AN5 Lücke" });
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Finanzierungsübersicht", exact: true }) });
  const grafik = page.getByRole("img", { name: /Restschuldverlauf/ });
  await expect(grafik).toBeVisible();
  // Im ausgelassenen Monat: sichtbarer Einzelpunkt des vollständigen Darlehens, keine Stapelfläche.
  const einzelTitel = grafik.locator("circle title", { hasText: "einzeln, nicht gestapelt" }).filter({ hasText: lueckenText });
  await expect(einzelTitel.first()).toBeAttached();
  expect(await grafik.locator("polygon title", { hasText: lueckenText }).count()).toBe(0);
  // Bekannter Einzelverlauf im Lückenabschnitt als Linie.
  await expect(grafik.locator("polyline").first()).toBeVisible();
  await expect(panel.getByText(/In Lücken \(Monatssaldo fehlt\)/)).toBeVisible();
  await expect(panel.locator("figcaption").getByText("Testbank Plan")).toBeVisible();
  await expect(panel.locator("figcaption").getByText("Testbank Lücke")).toBeVisible();
});

test("Finanzierungsübersicht: Darlehen mit, ohne Laufzeitende und endfällig bleiben gestapelt", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name: "AN5 Planende", adresse: "Testweg" });
  // A: Annuität mit Laufzeitende und Restschuld, B: endfällig ohne erfasste Rückzahlung,
  // C: Annuität ohne Laufzeitende bis zur vollständigen Tilgung (läuft am längsten).
  await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber: "TEST-Bank A", art: "annuitaet",
    ursprungsbetrag: 100000, laufzeit_beginn: "2020-01-01", laufzeitende: "2030-01-01", zinssatz: 2, rate: 500 });
  await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber: "TEST-Bank B", art: "endfaellig",
    ursprungsbetrag: 50000, laufzeit_beginn: "2021-01-01", laufzeitende: "2031-01-01", zinssatz: 3 });
  await posten("/api/finanzierung/darlehen", { immobilie_id: o.id, kreditgeber: "TEST-Bank C", art: "annuitaet",
    ursprungsbetrag: 80000, laufzeit_beginn: "2022-01-01", zinssatz: 2, rate: 600 });
  await page.goto("/");
  await page.getByRole("link", { name: "Analysen" }).first().click();
  await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: "AN5 Planende" });
  const grafik = page.getByRole("img", { name: /Restschuldverlauf/ });
  await expect(grafik).toBeVisible();
  // Nach den Laufzeitenden von A und B bleibt die Fläche gestapelt (fortgeschriebene, offene Restschuld) …
  expect(await grafik.locator('polygon[data-offen="ja"]').count()).toBeGreaterThan(0);
  // … und es entstehen keine Lückenlinien, weil die Gesamtsumme bekannt bleibt.
  await expect(grafik.locator("polyline")).toHaveCount(0);
  await expect(grafik.locator("polygon").filter({ hasText: "TEST-Bank C" }).last()).toContainText("0,00");
});
