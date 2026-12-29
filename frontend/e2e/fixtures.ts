// Gemeinsame Test-Basis: Jeder Test schlägt fehl, wenn im Browser ein
// JavaScript-Fehler auftritt oder eine Seite in der Fehlergrenze landet.
// Hintergrund: Beim Pi-Test zeigte die Oberfläche nach dem
// Anlegen einer Einheit eine weiße Seite, ohne dass das Backend etwas loggte.
import { expect, test as basis } from "@playwright/test";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { testLogin, testPasswort } from "./test-zugang";

type Anmeldung = {
  storageState: Awaited<ReturnType<APIRequestContext["storageState"]>>;
  csrf: string;
};

export const test = basis.extend<{ browserFehler: string[] }, { anmeldung: Anmeldung }>({
  anmeldung: [async ({ playwright }, bereitstellen, workerInfo) => {
    const anmeldung = await playwright.request.newContext({ baseURL: workerInfo.project.use.baseURL });
    try {
      const antwort = await anmeldung.post("/api/auth/login", {
        data: { benutzername: testLogin, passwort: testPasswort },
      });
      expect(antwort.ok(), "Anmeldung am synthetischen Browser-Testkonto").toBe(true);
      const { csrf_token } = await antwort.json() as { csrf_token: string };
      await bereitstellen({ storageState: await anmeldung.storageState(), csrf: csrf_token });
    } finally {
      await anmeldung.dispose();
    }
  }, { scope: "worker" }],
  storageState: async ({ anmeldung }, bereitstellen) => {
    await bereitstellen(anmeldung.storageState);
  },
  request: async ({ playwright, baseURL, anmeldung }, bereitstellen) => {
    const client = await playwright.request.newContext({
      baseURL,
      storageState: anmeldung.storageState,
      extraHTTPHeaders: { "X-Vermetris-CSRF": anmeldung.csrf },
    });
    try {
      await bereitstellen(client);
    } finally {
      await client.dispose();
    }
  },
  browserFehler: [
    async ({ page }, use) => {
      const fehler: string[] = [];
      page.on("pageerror", (e) => fehler.push(`${page.url()} – ${e.name}: ${e.message}`));
      page.on("console", (m) => {
        if (m.type() === "error" && m.text().includes("Vermetris: Darstellungsfehler")) fehler.push(`${page.url()} – ${m.text()}`);
      });
      await use(fehler);
      expect(fehler, "Fehler in der Oberfläche").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** Reiter einer langen Seite öffnen, z. B. „Mietkonto“ beim Vertrag. */
export const reiterOeffnen = (page: Page, titel: string) =>
  page.getByRole("navigation", { name: "Bereiche der Seite" }).getByRole("link", { name: titel, exact: true }).click();

/** Erster Tag des übernächsten Monats in der Zeitzone der Tests, wie beim Vorschlag für die Vorauszahlung. */
export function uebernaechsterMonat() {
  const [jahr, monat] = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" }).split("-").map(Number);
  return new Date(Date.UTC(jahr, monat + 1, 1)).toISOString().slice(0, 10);
}

/** Beschränkt die Grafiken einer Seite auf ein Objekt, damit Daten anderer Tests nicht mitzählen. */
export async function nurObjekt(page: import("@playwright/test").Page, immobilieId: number) {
  await page.route(/\/api\/analytics\//, (route) => {
    const url = new URL(route.request().url());
    url.searchParams.set("immobilie_id", String(immobilieId));
    return route.continue({ url: url.href });
  });
}

/** Schließt die nach einem Bankimport automatisch geöffnete Sammelprüfung. */
export async function sammelpruefungSchliessen(page: import("@playwright/test").Page) {
  const dialog = page.getByRole("dialog", { name: /Sammelpr\u00fcfung/ });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Schlie\u00dfen", exact: true }).click();
  await expect(dialog).toBeHidden();
}

export async function tabellenzellen(tabelle: Locator) {
  const kopf = tabelle.getByRole("columnheader");
  await expect(kopf.first()).toBeVisible();
  const spalten = await kopf.allTextContents();
  return (zeile: Locator, name: string) => {
    const spalte = spalten.indexOf(name);
    expect(spalte, `Tabellenspalte „${name}“ fehlt`).toBeGreaterThanOrEqual(0);
    return zeile.getByRole("cell").nth(spalte);
  };
}
