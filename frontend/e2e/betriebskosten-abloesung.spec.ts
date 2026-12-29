// Wirksame Ablösung: Abrechnung übernommen, danach Zahlung per „Monat ändern"
// zuordnen; „Saldo veraltet“-Hinweis erscheint und verschwindet nach Neu berechnen + Übernehmen.
import { expect, reiterOeffnen, test } from "./fixtures";

test("Zahlung nach Abrechnungsübernahme per Monat ändern zuordnen; Saldo-veraltet-Hinweis", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "ABL E2E", adresse: "Weg 9", bundesland: "NW" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE ABL", flaeche: 60 } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "ABL", nachname: "Mieter" } })).json();
  const vResp = await request.post("/api/miete/vertraege", { data: {
    einheit_id: e.id, mieter_id: m.id, startdatum: "2023-01-01",
    nebenkosten_art: "vorauszahlung", erste_kondition: { kaltmiete: 800, nk_vorauszahlung: 100 },
  } });
  expect(vResp.status()).toBe(201);
  const v = await vResp.json();
  await request.post(`/api/miete/vertraege/${v.id}/sollstellung?bis_monat=2025-06-01`);

  // Externe Abrechnung 2023 erfassen (Zugang 20.11.2024) und per UI übernehmen
  const aResp = await request.post(`/api/betriebskosten/vertraege/${v.id}`, { data: {
    von: "2023-01-01", bis: "2023-12-31",
    fassung: { saldo: 480, zugegangen_am: "2024-11-20", faellig_am: "2024-11-20", fehlende_belege: "Historische PDFs fehlen." },
  } });
  expect(aResp.status()).toBe(201);

  await page.goto(`/vertraege/${v.id}?reiter=betriebskosten`);
  const zeile = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Betriebs- und Heizkosten/ }) });
  await zeile.getByRole("button", { name: "Fassung übernehmen" }).click();
  const uebernahme = page.getByRole("dialog", { name: "Abrechnung ins Mietkonto übernehmen" });
  await uebernahme.getByRole("button", { name: "Im Mietkonto übernehmen" }).click();
  await expect(uebernahme).toBeHidden();
  await expect(page.getByText(/Saldo veraltet/)).toHaveCount(0);

  // Zahlung nach der Übernahme buchen (Zahlungsdatum 06.01.2024 liegt vor dem Zugang)
  const zResp = await request.post("/api/miete/zahlungen", { data: {
    mietvertrag_id: v.id, datum: "2024-01-06", betrag: 900, status: "bezahlt",
  } });
  expect(zResp.status()).toBe(201);
  const z = await zResp.json();

  // UI: Monat ändern auf März 2023 – Kaltmiete und NK landen im selben Monat
  await page.reload();
  await reiterOeffnen(page, "Mietkonto");
  await page.getByRole("button", { name: "Monat ändern", exact: true }).click();
  const monatDialog = page.getByRole("dialog", { name: "Monat ändern" });
  await monatDialog.getByLabel("Mietmonat").fill("2023-03");
  await monatDialog.getByRole("button", { name: "Monat übernehmen" }).click();
  await expect(monatDialog).toBeHidden();
  const zahlungen = page.getByRole("region", { name: "Zahlungen" });
  await expect(zahlungen.getByText(/März 2023/)).toHaveCount(2);
  const konto = await (await request.get(`/api/miete/vertraege/${v.id}/mietkonto`)).json();
  const zahlung = konto.zahlungen.find((x: { id: number }) => x.id === z.id);
  expect(zahlung.zuordnungen.map((x: { monat: string; typ: string }) => [x.monat, x.typ]).sort()).toEqual(
    [["2023-03-01", "kaltmiete"], ["2023-03-01", "nk_vorauszahlung"]].sort(),
  );
  expect(zahlung.rest).toBe(0);

  // Hinweis „Saldo veraltet“ erscheint an Abrechnung und Mietkonto
  await expect(page.getByText(/Saldo veraltet/).first()).toBeVisible();
  await reiterOeffnen(page, "Betriebskosten");
  await expect(page.getByText(/Saldo veraltet/).first()).toBeVisible();
  const abrechnung1 = (await (await request.get(`/api/betriebskosten/vertraege/${v.id}`)).json())[0];
  expect(abrechnung1.saldo_veraltet).toEqual({ jahr: 2023, betrag: 100 });

  // Neu berechnen (korrigierter Saldo 380) und per UI übernehmen – Hinweis verschwindet
  const letzte = abrechnung1.fassungen.at(-1);
  const fassung = Object.fromEntries(Object.entries(letzte).filter(([k]) =>
    !["id", "nummer", "erstellt_am", "uebernommen_am", "kondition_id", "abloesungen", "berechnung"].includes(k)));
  fassung.saldo = 380;
  fassung.korrekturgrund = "Nachträglich zugeordnete Vorauszahlung eingerechnet.";
  const fResp = await request.post(`/api/betriebskosten/${abrechnung1.id}/fassungen`, { data: fassung });
  expect(fResp.status()).toBe(201);

  await page.reload();
  const zeile2 = page.getByRole("article").filter({ has: page.getByRole("heading", { name: /Betriebs- und Heizkosten/ }) });
  await zeile2.getByRole("button", { name: "Fassung übernehmen" }).click();
  const uebernahme2 = page.getByRole("dialog", { name: "Abrechnung ins Mietkonto übernehmen" });
  await uebernahme2.getByRole("button", { name: "Im Mietkonto übernehmen" }).click();
  await expect(uebernahme2).toBeHidden();
  await expect(page.getByText(/Saldo veraltet/)).toHaveCount(0);
  const abrechnung2 = (await (await request.get(`/api/betriebskosten/vertraege/${v.id}`)).json())[0];
  expect(abrechnung2.saldo_veraltet).toBeNull();
  expect(abrechnung2.offen).toBe(380);
});
