// Szenarien: Ergebnis und Annahmen je Szenario, Ereignisse, Jahrestabelle; Änderungen bleiben im Browser.
import type { APIRequestContext } from "@playwright/test";
import { expect, test } from "./fixtures";

const JAHR = new Date().getFullYear();

async function bestand(request: APIRequestContext, name: string) {
  const senden = async (pfad: string, data: object) => {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return await antwort.json() as { id: number };
  };
  const o = await senden("/immobilien/", { name, adresse: "TEST-Weg 1" });
  const mieter = await senden("/miete/mieter", { vorname: "TEST", nachname: "Mieter" });
  const e: number[] = [];
  for (const [i, kaltmiete] of [820, 640, 910].entries()) {
    const einheit = await senden("/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: `TEST-WE${i + 1}`, flaeche: 60 + i * 10 });
    e.push(einheit.id);
    await senden("/miete/vertraege", {
      einheit_id: einheit.id, mieter_id: mieter.id, startdatum: `${JAHR - 2}-01-01`, erste_kondition: { kaltmiete, nk_vorauszahlung: 180 },
      ...(i === 2 ? { enddatum: `${JAHR + 3}-06-30` } : {}),
    });
  }
  const darlehen = { immobilie_id: o.id, art: "annuitaet", laufzeit_beginn: `${JAHR - 5}-01-01` };
  await senden("/finanzierung/darlehen", { ...darlehen, kreditgeber: "TEST-Bank", ursprungsbetrag: 160000, zinssatz: 1.2, rate: 620, end_zinsbindung: `${JAHR + 4}-12-31` });
  await senden("/finanzierung/darlehen", { ...darlehen, kreditgeber: "TEST-Kasse", ursprungsbetrag: 90000, zinssatz: 3.4, rate: 480, end_zinsbindung: `${JAHR + 8}-06-30` });
  await senden("/bewertungen", { immobilie_id: o.id, datum: `${JAHR}-01-01`, methode: "schaetzung", betrag: 480000 });
  return { objekt: o.id, einheiten: e };
}

test("Szenarien rechnen, Annahmen ändern und wiederherstellen", async ({ page, request }) => {
  const b = await bestand(request, "TEST-Szenarienhaus");
  await page.goto("/");
  await page.getByRole("link", { name: "Szenarien", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Szenarien", level: 1 })).toBeVisible();
  await page.getByRole("combobox", { name: "Bestand" }).selectOption(`objekt:${b.objekt}`);
  await expect(page).toHaveURL(new RegExp(`objekt=${b.objekt}`));

  const ergebnis = page.getByRole("table", { name: "Ergebnis je Szenario" });
  await expect(ergebnis.getByRole("row", { name: new RegExp(`Überschuss ${JAHR + 1}`) })).toContainText("€");
  await expect(page.getByRole("figure", { name: "Überschuss je Jahr nach Zins und Tilgung" }).locator(".recharts-line")).toHaveCount(3);
  await expect(page.getByRole("figure", { name: "Wert und Restschuld am Jahresende" }).locator(".recharts-line")).toHaveCount(2);
  await expect(page.getByText(/Vertrag endet, 3 Monate Leerstand, danach Neuvermietung zur letzten Miete/)).toBeVisible();
  await expect(page.getByText(/Zinsbindung endet, Restschuld .* Rate 620 €/)).toBeVisible();
  await expect(page.getByText(/Instandhaltung für 3 Einheiten: Richtwert 14,40 €/)).toBeVisible();

  await page.getByRole("group", { name: "Szenario für die Einzelheiten" }).getByRole("button", { name: "Vorsichtig" }).click();
  await expect(page.getByText(/Vertrag endet, 6 Monate Leerstand/)).toBeVisible();
  await page.getByRole("button", { name: "Tabelle anzeigen" }).click();
  await expect(page.getByRole("cell", { name: String(JAHR + 15), exact: true })).toBeVisible();

  // Eine geänderte Annahme ändert das Ergebnis und bleibt nach dem Neuladen erhalten
  const summe = ergebnis.getByRole("row", { name: /Summe bis/ }).getByRole("cell").nth(1);
  const vorher = await summe.textContent();
  const zins = page.getByLabel("Anschlusszins, Basis");
  await expect(zins).toHaveValue("4,1");
  await zins.fill("7,5");
  await expect(summe).not.toHaveText(vorher ?? "");
  const nachher = await summe.textContent();
  await zins.fill("abc");
  await expect(zins).toHaveAttribute("aria-invalid", "true");
  await page.reload();
  await expect(zins).toHaveValue("7,5");
  await expect(summe).toHaveText(nachher ?? "");
  await page.getByRole("button", { name: "Vorgaben wiederherstellen" }).click();
  await expect(zins).toHaveValue("4,1");
  await expect(summe).toHaveText(vorher ?? "");

  await page.getByRole("combobox", { name: "Bestand" }).selectOption(`einheit:${b.einheiten[0]}`);
  await page.getByLabel("Zeitraum").selectOption("5");
  await expect(ergebnis.getByRole("row", { name: new RegExp(`Summe bis ${JAHR + 5}`) })).toBeVisible();
  await expect(page.getByText(/ganzes Darlehen/).first()).toBeVisible();
});

test("Szenarien ohne Daten zeigen einen Hinweis statt leerer Grafiken", async ({ page, request }) => {
  const antwort = await request.post("/api/immobilien/", { data: { name: "TEST-Leer", adresse: "TEST-Weg 2" } });
  const { id } = await antwort.json() as { id: number };
  await page.goto(`/szenarien?objekt=${id}`);
  await expect(page.getByText("Noch keine Prognose möglich")).toBeVisible();
  await expect(page.locator(".recharts-line")).toHaveCount(0);
});
