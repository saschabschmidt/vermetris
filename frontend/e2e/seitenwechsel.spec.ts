// Seitenwechsel: Scrollposition, Rückweg, Suche nach Mietern, Umblättern der Ausgaben, Details bei Mieten.
import { expect, test } from "./fixtures";
import type { APIRequestContext, Page } from "@playwright/test";

async function anlegen(request: APIRequestContext, pfad: string, data: Record<string, unknown>) {
  const antwort = await request.post(`/api${pfad}`, { data });
  expect(antwort.ok(), `${pfad}: ${await antwort.text()}`).toBe(true);
  return antwort.json();
}

async function vertragAnlegen(request: APIRequestContext, name: string) {
  const objekt = await anlegen(request, "/immobilien/", { name: `TEST-Haus ${name}`, adresse: "TEST-Weg 5" });
  const einheit = await anlegen(request, "/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: `TEST-Wohnung ${name}` });
  const mieter = await anlegen(request, "/miete/mieter", { vorname: "TEST-Vorname", nachname: name });
  const vertrag = await anlegen(request, "/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2025-01-01", erste_kondition: { kaltmiete: 500 },
  });
  return { objekt, einheit, vertrag };
}

const hoehe = (page: Page) => page.evaluate(() => Math.round(window.scrollY));

test("Neue Seite beginnt oben, Zurück führt an die verlassene Stelle", async ({ page, request }) => {
  const { einheit, vertrag } = await vertragAnlegen(request, "TEST-Scrollname");
  await page.setViewportSize({ width: 1280, height: 600 });
  await page.goto(`/einheiten/${einheit.id}`);
  const link = page.locator(`main a[href="/vertraege/${vertrag.id}"]`).first();
  await expect(link).toBeVisible();
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => window.scrollTo(0, 400));
  await expect.poll(() => hoehe(page)).toBe(400);
  await link.evaluate((a: HTMLElement) => a.click());

  await expect(page).toHaveURL(`/vertraege/${vertrag.id}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect.poll(() => hoehe(page)).toBe(0);

  // Der Rückweg nennt die Seite, von der man kam, nicht die Vertragsliste
  await page.locator("main").getByRole("link", { name: /^← .*TEST-Wohnung TEST-Scrollname/ }).click();
  await expect(page).toHaveURL(`/einheiten/${einheit.id}`);
  await expect.poll(() => hoehe(page)).toBe(400);

  // Direkt geöffnet führt er zur Liste
  await page.goto(`/vertraege/${vertrag.id}`);
  await page.locator("main").getByRole("link", { name: "← Verträge", exact: true }).click();
  await expect(page).toHaveURL("/vertraege");
});

test("Suche findet Mietverträge über den Namen des Mieters", async ({ page, request }) => {
  const { vertrag } = await vertragAnlegen(request, "TEST-Buche");
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("Control+k");
  const suche = page.getByRole("dialog", { name: "Befehlspalette" }).getByLabel("Suche");
  await suche.fill("TEST-Buche");
  await expect(page.getByRole("option").filter({ hasText: "TEST-Vorname TEST-Buche" })).toBeVisible();
  await page.getByRole("option").filter({ hasText: "TEST-Vorname TEST-Buche" }).click();
  await expect(page).toHaveURL(`/vertraege/${vertrag.id}`);
});

test("Ausgaben umblättern, durchsuchen und über Reiter wechseln", async ({ page, request }) => {
  const objekt = await anlegen(request, "/immobilien/", { name: "TEST-Haus Umblättern", adresse: "TEST-Weg 6" });
  for (let i = 1; i <= 52; i++) {
    await anlegen(request, "/ausgaben", {
      datum: "2025-03-10", lieferant: `TEST-Blatt ${String(i).padStart(2, "0")}`, immobilie_id: objekt.id,
      positionen: [{ kategorie: "versicherung", betrag: 10 + i, umlagefaehig: true }],
    });
  }
  await page.goto("/ausgaben");
  await page.getByLabel("Objekt filtern").selectOption({ label: "TEST-Haus Umblättern" });
  const seiten = page.getByRole("group", { name: "Seiten der Ausgaben" });
  await expect(seiten).toContainText("Ausgaben 1–50 von 52");
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(51);
  await seiten.getByRole("button", { name: "Weiter", exact: true }).click();
  await expect(seiten).toContainText("Ausgaben 51–52 von 52");
  await expect(page).toHaveURL(/seite=2/);
  await expect(page.getByLabel("Objekt filtern")).toBeInViewport();
  await page.getByLabel("Ausgaben durchsuchen").fill("blatt 01");
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(2);
  await expect(seiten).toBeHidden();
  await expect(page).not.toHaveURL(/seite=/);

  const reiter = page.getByRole("navigation", { name: "Kosten" });
  for (const titel of ["Wiederkehrende Kosten", "Grundsteuer"]) {
    await reiter.getByRole("link", { name: titel, exact: true }).click();
    await expect(page.getByRole("heading", { name: titel, level: 1 })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Ausgaben", exact: true })).toHaveAttribute("aria-current", "page");
  }
});

test("Mieten: Details öffnen auf dem Tablet im sichtbaren Bereich und schließen mit Esc", async ({ page, request }) => {
  await vertragAnlegen(request, "TEST-Tabletname");
  await page.setViewportSize({ width: 820, height: 1100 });
  await page.goto("/mieten");
  await page.getByRole("button", { name: /TEST-Tabletname/ }).first().click();
  const details = page.getByRole("complementary", { name: /^Details zu .*TEST-Tabletname/ });
  await expect(details.getByRole("form", { name: "Zahlung buchen" })).toBeInViewport();
  await expect(details).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(details).toBeHidden();
});
