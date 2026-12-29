// Menü-Aufräumen: Gruppen im Hauptmenü, Reiter statt Untermenüpunkten,
// Darstellung in den Einstellungen, Einklapp-Griff auf der Trennlinie.
import { expect, test } from "./fixtures";

test("Hauptmenü mit Gruppen und Fußzeile", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Hauptnavigation" });
  await expect(nav.getByRole("link", { name: "Übersicht", exact: true })).toBeVisible();
  for (const gruppe of ["Bestand", "Laufend", "Auswertung"]) {
    await expect(nav.getByText(gruppe, { exact: true })).toBeVisible();
  }
  for (const eintrag of ["Einheiten", "Erwerbe", "Verträge", "Mieten", "Ausgaben", "Bankumsätze", "Finanzierung", "Steuer", "Szenarien"]) {
    await expect(nav.getByRole("link", { name: eintrag, exact: true })).toBeVisible();
  }
  // Objekte führen über Einheiten und Erwerbe
  await expect(nav.getByRole("link", { name: "Objekte", exact: true })).toHaveCount(0);
  // Grafiken stehen auf den Fachseiten; das alte Lesezeichen führt zur Übersicht
  await expect(nav.getByRole("link", { name: "Analysen", exact: true })).toHaveCount(0);
  // Instandhaltung und Steuer je Beteiligtem sind keine Menüeinträge mehr
  await expect(nav.getByRole("link", { name: "Instandhaltung", exact: true })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Steuer je Beteiligtem", exact: true })).toHaveCount(0);
  // Über dem Menü: Suche und „Erfassen“
  const leiste = page.locator("aside");
  const oben = await nav.boundingBox();
  for (const name of [/^Suchen/, "Erfassen"]) {
    const knopf = await leiste.getByRole("button", { name }).boundingBox();
    expect(knopf!.y + knopf!.height).toBeLessThanOrEqual(oben!.y);
  }
  // Fußzeile: Änderungen, Einstellungen, Mein Konto – ohne Thema/Dichte/Design-System/Einklappen
  await expect(leiste.getByRole("link", { name: /^Änderungen(\s|$)/ })).toBeVisible();
  await expect(leiste.getByRole("link", { name: "Einstellungen", exact: true })).toBeVisible();
  await expect(leiste.getByRole("link", { name: "Mein Konto", exact: true })).toBeVisible();
  await expect(leiste.getByRole("link", { name: "Design-System", exact: true })).toHaveCount(0);
  await expect(leiste.getByRole("button", { name: /Dichte/ })).toHaveCount(0);
});

test("Altes Lesezeichen „Analysen“ führt zu den Grafiken der Übersicht", async ({ page }) => {
  await page.goto("/analysen");
  await expect(page).toHaveURL("/?reiter=ergebnis");
  await expect(page.getByRole("heading", { name: "Einnahmen, Ausgaben und Überschuss", exact: true }).first()).toBeVisible();
});

test("Instandhaltung als Reiter neben Ausgaben erreichbar", async ({ page }) => {
  await page.goto("/ausgaben");
  await expect(page.getByRole("heading", { name: "Ausgaben", level: 1 })).toBeVisible();
  await page.getByRole("navigation", { name: "Kosten" }).getByRole("link", { name: "Instandhaltung", exact: true }).click();
  await expect(page).toHaveURL(/\/instandhaltung/);
  await expect(page.getByRole("heading", { name: "Instandhaltung", level: 1 })).toBeVisible();
  // Der Menüpunkt Ausgaben bleibt auf beiden Adressen aktiv
  await expect(page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Ausgaben", exact: true })).toHaveAttribute("aria-current", "page");
  await page.getByRole("navigation", { name: "Kosten" }).getByRole("link", { name: "Ausgaben", exact: true }).click();
  await expect(page).toHaveURL(/\/ausgaben/);
  await expect(page.getByRole("heading", { name: "Ausgaben", level: 1 })).toBeVisible();
});

test("Steuer je Beteiligtem als Reiter neben Steuer erreichbar", async ({ page }) => {
  await page.goto("/steuer");
  await expect(page.getByRole("heading", { name: "Steuer", level: 1 })).toBeVisible();
  await page.getByRole("navigation", { name: "Steuer" }).getByRole("link", { name: "Steuer je Beteiligtem", exact: true }).click();
  await expect(page).toHaveURL(/\/steuer\/beteiligte/);
  await expect(page.getByRole("heading", { name: "Steuer je Beteiligtem", level: 1 })).toBeVisible();
  // Der Menüpunkt Steuer bleibt auf beiden Adressen aktiv
  await expect(page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Steuer", exact: true })).toHaveAttribute("aria-current", "page");
});

test("Darstellung in den Einstellungen umschalten", async ({ page }) => {
  await page.goto("/einstellungen?reiter=darstellung");
  await expect(page.getByLabel("Thema")).toHaveValue("hell");
  await page.getByLabel("Thema").selectOption("dunkel");
  await expect(page.locator("[data-theme='dunkel']").first()).toBeVisible();
  await page.getByLabel("Dichte").selectOption("kompakt");
  await expect(page.locator("[data-density='kompakt']").first()).toBeVisible();
  await page.getByLabel("Seitenleiste").selectOption("schmal");
  await expect(page.locator("aside[data-leiste='schmal']")).toBeVisible();
  // Das Design-System gibt es nur im Entwicklungsbuild; die Tests laufen gegen den Produktionsbuild.
  await expect(page.getByRole("link", { name: "Design-System ansehen" })).toHaveCount(0);
});

test("Griff auf der Trennlinie klappt die Leiste ein und aus", async ({ page }) => {
  await page.goto("/");
  const griff = page.getByRole("button", { name: "Navigation einklappen" });
  await expect(griff).toHaveAttribute("aria-expanded", "true");
  await griff.click();
  await expect(page.locator("aside[data-leiste='schmal']")).toBeVisible();
  const ausklappen = page.getByRole("button", { name: "Navigation ausklappen" });
  await expect(ausklappen).toHaveAttribute("aria-expanded", "false");
  await ausklappen.click();
  await expect(page.locator("aside[data-leiste='breit']")).toBeVisible();
});

test("Leiste ist auf Tablets schmal, bis jemand sie umschaltet", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.goto("/");
  await expect(page.locator("aside[data-leiste='schmal']")).toBeVisible();
  // Ohne eigene Wahl folgt sie der Breite, etwa beim Drehen
  await page.setViewportSize({ width: 1180, height: 820 });
  await expect(page.locator("aside[data-leiste='breit']")).toBeVisible();
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.getByRole("button", { name: "Navigation ausklappen" }).click();
  await expect(page.locator("aside[data-leiste='breit']")).toBeVisible();
  await page.reload();
  await expect(page.locator("aside[data-leiste='breit']")).toBeVisible();
});

test("Alle Menüpunkte passen auf ein 13-Zoll-Notebook", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 700 });
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Hauptnavigation" });
  await expect(nav.getByRole("link", { name: "Szenarien", exact: true })).toBeInViewport({ ratio: 1 });
  expect(await nav.evaluate((n) => n.scrollHeight - n.clientHeight)).toBeLessThanOrEqual(0);
});

test("Unterseiten markieren den Menüpunkt per Präfix (Objektdetail → Einheiten aktiv)", async ({ page, request }) => {
  const haus = await (await request.post("/api/immobilien/", { data: { name: "Nav-Testhaus", adresse: "Weg 1" } })).json();
  await page.goto(`/objekte/${haus.id}`);
  await expect(page.getByRole("heading", { name: "Nav-Testhaus", level: 1 })).toBeVisible();
  const hauptnav = page.getByRole("navigation", { name: "Hauptnavigation" });
  await expect(hauptnav.getByRole("link", { name: "Einheiten", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(hauptnav.getByRole("link", { name: "Erwerbe", exact: true })).not.toHaveAttribute("aria-current", "page");
});

test("Objektliste ist über Einheiten und Erwerbe erreichbar", async ({ page }) => {
  for (const seite of ["/einheiten", "/erwerbe"]) {
    await page.goto(seite);
    await page.getByRole("main").getByRole("link", { name: "Objekte", exact: true }).click();
    await expect(page).toHaveURL(/\/objekte$/);
    await expect(page.getByRole("heading", { name: "Objekte", level: 1 })).toBeVisible();
  }
});

test("Fußzeilen-Seiten sind auf dem Handy in der waagerechten Leiste erreichbar", async ({ page }) => {
  await page.goto("/");
  await page.setViewportSize({ width: 390, height: 844 });
  const nav = page.getByRole("navigation", { name: "Hauptnavigation" });
  await expect(nav.getByRole("link", { name: /^Änderungen(\s|$)/ })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Einstellungen", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Mein Konto", exact: true })).toBeVisible();
  await nav.getByRole("link", { name: "Mein Konto", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Mein Konto", level: 1 })).toBeVisible();
});
