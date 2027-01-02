// Reiter auf langen Seiten: Wechsel, Adresse, Neuladen, Anker, Rückweg und unbekannte Reiter.
import { expect, reiterOeffnen, test } from "./fixtures";

type Request = import("@playwright/test").APIRequestContext;
type Page = import("@playwright/test").Page;

async function vertragAnlegen(request: Request, name: string) {
  const post = async (pfad: string, data: object) => {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  };
  const objekt = await post("/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const einheit = await post("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: `${name} WE` });
  const mieter = await post("/miete/mieter", { vorname: "TEST", nachname: name });
  const vertrag = await post("/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 500, nk_vorauszahlung: 50 } });
  return { einheit, vertrag };
}

const leiste = (page: Page) => page.getByRole("navigation", { name: "Bereiche der Seite" });
const aktiv = (page: Page) => leiste(page).locator('[aria-current="page"]');

test("Vertrag: Reiter wechseln, neu laden und zurückgehen", async ({ page, request }) => {
  const { einheit, vertrag } = await vertragAnlegen(request, "TEST-Reiter Vertrag");
  await page.goto(`/einheiten/${einheit.id}`);
  await page.locator(`main a[href="/vertraege/${vertrag.id}"]`).first().click();
  await expect(leiste(page).getByRole("link")).toHaveText(["Überblick", "Mietkonto", "Betriebskosten", "Kaution", "Übergabe", "Unterlagen"]);
  await expect(aktiv(page)).toHaveText("Überblick");
  await expect(page.locator('[data-block="mietkonto"]')).toHaveCount(0);

  await reiterOeffnen(page, "Mietkonto");
  await expect(page).toHaveURL(`/vertraege/${vertrag.id}?reiter=mietkonto`);
  await expect(page.locator('[data-block="mietkonto"]')).toBeVisible();
  await expect(page.locator('[data-block="konditionen"]')).toHaveCount(0);
  await page.reload();
  await expect(aktiv(page)).toHaveText("Mietkonto");
  await reiterOeffnen(page, "Kaution");
  await expect(page.locator('[data-block="kaution"]')).toBeVisible();

  // Reiterwechsel füllt den Verlauf nicht: „Zurück“ verlässt den Vertrag
  await page.goBack();
  await expect(page).toHaveURL(`/einheiten/${einheit.id}`);

  // Unbekannter Reiter: der erste
  await page.goto(`/vertraege/${vertrag.id}?reiter=gibtesnicht`);
  await expect(aktiv(page)).toHaveText("Überblick");
});

test("Ein Anker öffnet den Reiter mit seinem Block", async ({ page, request }) => {
  const { einheit } = await vertragAnlegen(request, "TEST-Reiter Anker");
  await page.goto(`/einheiten/${einheit.id}#block-ruecklagen-titel`);
  await expect(aktiv(page)).toHaveText("Einnahmen und Kosten");
  await expect(page.locator('[data-block="ruecklagen"]')).toBeInViewport();
  await reiterOeffnen(page, "Überblick");
  await expect(aktiv(page)).toHaveText("Überblick");
  await expect(page.locator('[data-block="stammdaten"]')).toBeVisible();
});

test("Finanzierung: Bankunterlagen und Zinsszenarien liegen in derselben Leiste", async ({ page }) => {
  await page.goto("/finanzierung");
  await reiterOeffnen(page, "Unterlagen für die Bank");
  await expect(page).toHaveURL("/finanzierung/bankunterlagen");
  await expect(aktiv(page)).toHaveText("Unterlagen für die Bank");
  await reiterOeffnen(page, "Zinsszenarien");
  await expect(page).toHaveURL("/finanzierung/zinsszenario");
  await reiterOeffnen(page, "Darlehen");
  await expect(page).toHaveURL("/finanzierung?reiter=darlehen");
  await expect(aktiv(page)).toHaveText("Darlehen");
});

test("Tablet und Telefon: Leiste bleibt beim Scrollen sichtbar, Seite läuft nicht über", async ({ page, request }) => {
  const { vertrag } = await vertragAnlegen(request, "TEST-Reiter Tablet");
  for (const [breite, hoehe] of [[820, 1180], [390, 844]] as const) {
    await page.setViewportSize({ width: breite, height: hoehe });
    await page.goto(`/vertraege/${vertrag.id}?reiter=mietkonto`);
    await expect(page.locator('[data-block="mietkonto"]')).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await expect(aktiv(page)).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  }
});
