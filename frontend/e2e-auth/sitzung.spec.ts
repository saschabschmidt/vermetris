import { expect, test } from "@playwright/test";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const dialogTitel = "Sitzung abgelaufen – bitte erneut anmelden";
const leerlaufHeader = "x-sitzung-leerlauf-bis";
const absolutHeader = "x-sitzung-gueltig-bis";

test.use({ extraHTTPHeaders: { "X-Real-IP": "192.0.2.83" } });

async function anmelden(formular: Page | Locator, benutzername?: string, passwort = testPasswort) {
  if (benutzername) await formular.getByLabel("Benutzername").fill(benutzername);
  await formular.getByLabel("Passwort", { exact: true }).fill(passwort);
  await formular.getByRole("button", { name: "Anmelden", exact: true }).click();
}

async function erwerbEingeben(page: Page) {
  await page.getByLabel("Bezeichnung", { exact: true }).fill("Test-Erwerb mit Entwurf");
  await page.getByLabel("Übergang (Nutzen und Lasten)").fill("2026-03-01");
  await page.getByLabel("Kaufpreis (€)").fill("250.000,00");
  const weiter = page.getByRole("button", { name: "Weiter", exact: true });
  await weiter.click();
  const objekt = page.getByRole("group", { name: "Objekt 1" });
  await objekt.getByLabel("Name", { exact: true }).fill("Test-Objekt Sitzungswechsel");
  await objekt.getByLabel("Adresse", { exact: true }).fill("Teststraße 2");
  await objekt.getByLabel("Bezeichnung").fill("Test-Wohnung");
  await weiter.click(); // Eigentümer
  await weiter.click(); // Nebenkosten
  await weiter.click(); // Steuer und Darlehen
  await page.getByRole("button", { name: "Neues Darlehen anlegen" }).click();
  await page.getByLabel("Kreditgeber").fill("Test-Kreditgeber Sitzung");
  await page.getByLabel("Darlehensbetrag (€)").fill("200.000,00");
  await page.getByLabel("Zinssatz (% p. a.)").fill("3,5");
  await page.getByLabel("Anfängliche Tilgung (%)").fill("2");
}

async function sitzungWiderrufen(page: Page) {
  const status = await page.request.get("/api/auth/status");
  expect(status.status()).toBe(200);
  const liste = await page.request.get("/api/auth/sitzungen");
  expect(liste.status()).toBe(200);
  const sitzung = (await liste.json()).find((eintrag: { aktuell: boolean }) => eintrag.aktuell);
  const beendet = await page.request.delete(`/api/auth/sitzungen/${sitzung.referenz}`, {
    headers: { "X-Vermetris-CSRF": (await status.json()).csrf_token },
  });
  expect(beendet.status()).toBe(204);
}

async function kontoAnlegen(page: Page, request: APIRequestContext, login: string, passwort: string) {
  const status = await page.request.get("/api/auth/status");
  expect(status.status()).toBe(200);
  const konto = await page.request.post("/api/benutzer", {
    headers: { "X-Vermetris-CSRF": (await status.json()).csrf_token },
    data: { login, anzeigename: login, rolle: "eigentuemer" },
  });
  expect(konto.status()).toBe(201);
  const reset = await request.post("/api/auth/ruecksetzung", {
    data: { token: (await konto.json()).token, neues_passwort: passwort },
  });
  expect(reset.status()).toBe(204);
}

test("Der Erwerbsassistent behält seine Eingaben bei einer Neuanmeldung und speichert erst nach erneutem Klick", async ({ page }) => {
  await page.goto("/erwerbe/neu");
  await anmelden(page, testLogin);
  await erwerbEingeben(page);
  await sitzungWiderrufen(page);

  const speichern = page.getByRole("button", { name: "Zwischenspeichern", exact: true });
  const antwort = page.waitForResponse((response) =>
    response.request().method() === "PATCH" && /\/api\/erwerbe\/\d+$/.test(response.url()));
  await speichern.click();
  expect((await antwort).status()).toBe(401);
  const dialog = page.getByRole("dialog", { name: dialogTitel });
  await expect(dialog).toHaveCount(1);
  await expect(dialog.getByLabel("Benutzername")).toHaveValue(testLogin);
  await expect(dialog.getByLabel("Benutzername")).toHaveJSProperty("readOnly", true);
  await expect(page.getByLabel("Kreditgeber")).toBeAttached();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();

  await anmelden(dialog, undefined, "TEST-Falsches-Passwort");
  await expect(dialog.getByText("Anmeldung fehlgeschlagen.")).toBeVisible();
  await anmelden(dialog);
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Wieder angemeldet" })).toBeVisible();
  await expect(page.getByLabel("Kreditgeber")).toHaveValue("Test-Kreditgeber Sitzung");
  const darlehenVorher = await page.request.get("/api/finanzierung/darlehen");
  expect(await darlehenVorher.json()).not.toContainEqual(expect.objectContaining({ kreditgeber: "Test-Kreditgeber Sitzung" }));

  const gespeichert = page.waitForResponse((response) => /\/api\/finanzierung\/erwerbe\/\d+\/assistent$/.test(response.url()));
  await speichern.click();
  expect((await gespeichert).status()).toBe(204);
  await expect(page.getByText("Schritt gespeichert.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Weiter", exact: true }).click();
  await page.getByRole("button", { name: "Erwerb abschließen" }).click();
  await expect(page.getByRole("heading", { name: "Test-Objekt Sitzungswechsel", level: 1 })).toBeVisible();
  await page.goto("/erwerbe/neu");
  await expect(page.getByLabel("Bezeichnung", { exact: true })).toHaveValue("");
});

test("Die Anmeldung eines anderen Benutzers lädt die Seite vollständig neu", async ({ page, request }) => {
  const login = "TEST-Sitzungswechsel";
  const passwort = "TEST-Passwort-Sitzungswechsel";
  await page.goto("/erwerbe/neu");
  await anmelden(page, testLogin);
  await expect(page.getByLabel("Kaufpreis (€)")).toBeVisible();
  await kontoAnlegen(page, request, login, passwort);

  await erwerbEingeben(page);
  await sitzungWiderrufen(page);
  await page.getByRole("button", { name: "Zwischenspeichern", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: dialogTitel });
  await dialog.getByRole("link", { name: "Als anderer Benutzer anmelden" }).click();
  const neuladen = page.waitForRequest((anfrage) => anfrage.isNavigationRequest() && anfrage.url() === page.url());
  await anmelden(dialog, login, passwort);
  await neuladen;
  await expect(dialog).toHaveCount(0);
  await page.getByRole("link", { name: "Mein Konto", exact: true }).click();
  await expect(page.getByText(login, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => JSON.stringify(sessionStorage))).not.toContain("Test-Objekt Sitzungswechsel");
});

test.describe("Wechsel des Benutzers", () => {
  // Eigene Quelle: Die Login-Drossel zählt die Anmeldungen je IP über alle Tests.
  test.use({ extraHTTPHeaders: { "X-Real-IP": "192.0.2.84" } });

  test("Ein offener Dialog hält das Neuladen beim Wechsel des Benutzers nicht auf", async ({ page, request }) => {
    const login = "TEST-Sitzungswechsel-Dialog";
    const passwort = "TEST-Passwort-Sitzungswechsel";
    await page.goto("/ausgaben");
    await anmelden(page, testLogin);
    await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
    await page.getByRole("dialog", { name: "Ausgabe erfassen" }).getByLabel("Lieferant", { exact: true }).fill("TEST-Lieferant");
    await kontoAnlegen(page, request, login, passwort);
    await sitzungWiderrufen(page);
    await page.evaluate(() => window.dispatchEvent(new Event("vermetris:unauthorized")));

    const browserfragen: string[] = [];
    page.on("dialog", (d) => { browserfragen.push(d.type()); void d.dismiss(); });
    const dialog = page.getByRole("dialog", { name: dialogTitel });
    await dialog.getByRole("link", { name: "Als anderer Benutzer anmelden" }).click();
    await anmelden(dialog, login, passwort);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.getByRole("link", { name: "Mein Konto", exact: true }).click();
    await expect(page.getByText(login, { exact: true })).toBeVisible();
    expect(browserfragen).toEqual([]);
  });
});

test("Fortsetzen stellt ungespeicherte Eingaben wieder her, Verwerfen lädt den gespeicherten Stand", async ({ page }) => {
  await page.goto("/erwerbe/neu");
  await anmelden(page, testLogin);
  await erwerbEingeben(page);

  await page.reload();
  await page.getByRole("button", { name: "Fortsetzen", exact: true }).click();
  await expect(page.getByRole("button", { name: "5. Steuer und Darlehen" })).toHaveAttribute("aria-current", "step");
  await expect(page.getByLabel("Kreditgeber")).toHaveValue("Test-Kreditgeber Sitzung");
  await expect(page.getByLabel("Darlehensbetrag (€)")).toHaveValue(/200[.\s]?000,00/);
  await page.getByRole("button", { name: "1. Vertrag", exact: true }).click();
  await expect(page.getByLabel("Bezeichnung", { exact: true })).toHaveValue("Test-Erwerb mit Entwurf");

  await page.reload();
  await page.getByRole("button", { name: "Verwerfen", exact: true }).click();
  await expect(page.getByLabel("Bezeichnung", { exact: true })).toHaveValue("Test-Erwerb mit Entwurf");
  await page.reload();
  await expect(page.getByLabel("Bezeichnung", { exact: true })).toHaveValue("Test-Erwerb mit Entwurf");
  await page.getByRole("button", { name: "5. Steuer und Darlehen" }).click();
  await expect(page.getByLabel("Kreditgeber")).toHaveCount(0);
});

test("Die Leerlaufwarnung stellt ohne Klick keine Anfrage und Angemeldet bleiben verlängert", async ({ page }) => {
  const fristen: number[] = [];
  page.on("response", (antwort) => {
    const frist = Date.parse(antwort.headers()[leerlaufHeader] ?? "");
    if (Number.isFinite(frist)) fristen.push(frist);
  });
  await page.clock.install();
  await page.goto("/erwerbe/neu");
  const geladen = Promise.all([
    "/immobilien/", "/einheiten/", "/eigentum/eigentuemer", "/finanzierung/darlehen", "/objektaenderungen",
  ].map((pfad) => page.waitForResponse((antwort) => new URL(antwort.url()).pathname === "/api" + pfad)));
  await anmelden(page, testLogin);
  await geladen;
  await expect(page.getByLabel("Kaufpreis (€)")).toBeVisible();
  const vorher = Math.max(...fristen);
  const anzahl = fristen.length;
  expect(vorher - Date.now()).toBeGreaterThan(240_000);

  await page.clock.fastForward(vorher - await page.evaluate(() => Date.now()) - 119_500);
  const warnung = page.getByText("Deine Sitzung läuft in 2 Minuten ab");
  await expect(warnung).toBeVisible();
  expect(fristen).toHaveLength(anzahl);

  // Die Browseruhr hat die Wartezeit vorgezogen, die Serveruhr läuft in Echtzeit.
  await page.clock.setSystemTime(new Date());
  const status = page.waitForResponse("**/api/auth/status");
  await page.getByRole("button", { name: "Angemeldet bleiben" }).click();
  const verlaengert = await status;
  expect(verlaengert.ok()).toBeTruthy();
  expect(Date.parse(verlaengert.headers()[leerlaufHeader])).toBeGreaterThan(vorher);
  await expect(warnung).toBeHidden();
});

test("Die absolute Frist nennt die Endzeit und bietet keine Verlängerung an", async ({ page }) => {
  const ende = new Date(Date.now() + 90_000).toISOString();
  // Die feste Frist wird ausschließlich für die Anzeige in diesem Browser vorgezogen.
  await page.route("**/api/**", async (route) => {
    const antwort = await route.fetch();
    const header = antwort.headers();
    if (header[absolutHeader]) header[absolutHeader] = ende;
    await route.fulfill({ response: antwort, headers: header });
  });
  await page.goto("/erwerbe/neu");
  await anmelden(page, testLogin);
  await expect(page.getByText(/Sitzung endet um \d{2}:\d{2} – danach neu anmelden/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Angemeldet bleiben" })).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
});
