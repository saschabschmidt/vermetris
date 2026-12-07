// MM-PR 3, Abnahmefall 5: Eigentümer sieht keine Mieternamen (Parteien) – weder in den
// Eigentümeransichten noch über Admin-Routen. Läuft im isolierten Auth-Projekt (eigene DB).
// Eigene synthetische Quelle (X-Real-IP): Die Login-Drossel zählt je Quelle (IP) über alle
// Login-Namen (app/services/benutzer.py, _versuch_beginnen), damit dieser Spec die 429-Grenze
// der anderen Auth-Specs ohne eigene Quelle nicht mitverbraucht.
// Namen eindeutig (Suffix), synthetische Testdaten.
import { expect, test } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.59" };
test.use({ extraHTTPHeaders: quelle });

test("Eigentümer sieht keine Vertragsparteien-Namen", async ({ playwright, page, browser, baseURL }) => {
  const s = "MM3e";
  const origin = new URL(baseURL!).origin;
  const login = await page.request.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
  expect(login.ok(), "Admin-Anmeldung im Auth-Testprojekt").toBe(true);
  const headers = { Origin: origin, "X-Vermetris-CSRF": (await login.json() as { csrf_token: string }).csrf_token };
  const post = async (pfad: string, data: unknown) => {
    const r = await page.request.post(`/api${pfad}`, { data, headers });
    expect(r.ok(), pfad).toBe(true);
    return r.json() as Promise<Record<string, number>>;
  };

  const haus = await post("/immobilien/", { name: `TEST-Haus ${s}`, adresse: "TEST-Weg 1" });
  const wohnung = await post("/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `TEST-WE ${s}` });
  const c = await post("/miete/mieter", { vorname: "TEST", nachname: `${s}-C` });
  const d = await post("/miete/mieter", { vorname: "TEST", nachname: `${s}-D` });
  await post("/miete/vertraege", {
    einheit_id: wohnung.id,
    parteien: [{ mieter_id: c.id }, { mieter_id: d.id }],
    startdatum: "2026-01-01",
    erste_kondition: { kaltmiete: 500 },
  });
  const eig = await post("/eigentum/eigentuemer", { name: `TEST-Eig ${s}`, typ: "natuerliche_person" });
  await post("/eigentum/anteile", { eigentuemer_id: eig.id, einheit_ids: [wohnung.id], anteil: "1", gueltig_ab: "2026-01-01" });
  const neu = await post("/benutzer", { login: `TEST-Eig-${s}`, anzeigename: `TEST-Eig ${s}`, rolle: "eigentuemer" });
  await post(`/benutzer/${neu.benutzer_id}/eigentuemer`, { eigentuemer_id: eig.id, gueltig_ab: "2026-01-01" });
  // Rücksetzung in einem eigenen Request-Kontext: Die Antwort leert das Session-Cookie des
  // rufenden Kontexts (app/api/auth.py, _cookie_loeschen) – nicht die Admin-Session von page.request.
  const passwort = "TEST-Eig-Passwort-lang-genug-e2e";
  const resetKontext = await playwright.request.newContext({ baseURL, extraHTTPHeaders: quelle });
  const rueck = await resetKontext.post("/api/auth/ruecksetzung", {
    data: { token: (neu as { token: string }).token, neues_passwort: passwort },
    headers: { Origin: origin },
  });
  expect(rueck.status(), "Passwort per Rücksetzung setzen").toBe(204);
  await resetKontext.dispose();

  // Eigentümer-Anmeldung: Admin-Routen müssen 403 liefern
  const api = await playwright.request.newContext({ baseURL, extraHTTPHeaders: quelle });
  const eigLogin = await api.post("/api/auth/login", { data: { benutzername: `TEST-Eig-${s}`, passwort } });
  expect(eigLogin.ok(), "Anmeldung Eigentümer-Testkonto").toBe(true);
  const antwort = await api.get("/api/miete/vertraege");
  expect(antwort.status(), "Admin-Route /miete/vertraege für Eigentümer gesperrt").toBe(403);
  const state = await api.storageState();
  await api.dispose();

  const kontext = await browser.newContext({ storageState: state, extraHTTPHeaders: quelle });
  const eigPage = await kontext.newPage();
  for (const pfad of ["/", "/mieten", "/einheiten", "/objekte", "/bank"]) {
    await eigPage.goto(pfad);
    const text = await eigPage.locator("body").innerText();
    expect(text, `keine Mieternamen auf ${pfad}`).not.toContain(`${s}-C`);
    expect(text, `keine Mieternamen auf ${pfad}`).not.toContain(`${s}-D`);
  }
  await kontext.close();
});
