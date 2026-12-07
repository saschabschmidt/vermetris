import { Buffer } from "node:buffer";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

test("Kontoinhaber lesen Umsätze ihres Zeitraums und verlieren den Zugriff nach Widerruf", async ({
  page, playwright, baseURL,
}) => {
  const admin = await playwright.request.newContext({ baseURL });
  try {
    const login = await admin.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
    expect(login.ok()).toBeTruthy();
    const headers = { "X-Vermetris-CSRF": (await login.json()).csrf_token, Origin: new URL(baseURL!).origin };
    async function post(pfad: string, data: Record<string, unknown>) {
      const antwort = await admin.post(`/api${pfad}`, { headers, data });
      expect(antwort.ok()).toBeTruthy();
      return antwort.json();
    }

    const bankkonto = await post("/bankkonten", { name: "TEST-Aktuelle-Kontobezeichnung", art: "gemischt" });
    const csv = [
      "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID",
      "10.01.2025;22,50;TEST-Gegenseite;TEST-Zu-früh;TEST-ID-1",
      "11.02.2025;123,45;TEST-Gegenseite;TEST-Freigegebene-Buchung;TEST-ID-2",
      "16.02.2025;99,90;TEST-Gegenseite;TEST-Zweite-Buchung;TEST-ID-3",
      "01.03.2025;230,90;TEST-Gegenseite;TEST-Zu-spät;TEST-ID-4",
    ].join("\n");
    const datei = { name: "TEST-Bankauszug.csv", mimeType: "text/csv", buffer: Buffer.from(csv) };
    const multipart = { bankkonto_id: String(bankkonto.id), datei };
    const vorschau = await admin.post("/api/bankimporte/vorschau", { headers, multipart });
    expect(vorschau.ok()).toBeTruthy();
    const importiert = await admin.post("/api/bankimporte", {
      headers, multipart: { ...multipart, profil: JSON.stringify((await vorschau.json()).profil) },
    });
    expect(importiert.status()).toBe(201);
    const abruf = await admin.get(`/api/bankumsaetze?bankkonto_id=${bankkonto.id}`);
    expect(abruf.ok()).toBeTruthy();
    const umsaetze = await abruf.json();
    const umsatz = umsaetze.find((u: { bank_id: string }) => u.bank_id === "TEST-ID-2");
    await post(`/bankumsaetze/${umsatz.id}/zuordnungen`, { anteile: [{ ziel: "privat", betrag: 123.45 }] });
    const person = await post("/eigentum/eigentuemer", { name: "TEST-Kontoinhaber" });
    const inhaberschaften = `/bankkonten/${bankkonto.id}/inhaberschaften`;
    const inhaberschaft = await post(inhaberschaften, {
      eigentuemer_id: person.id, von: "2025-02-01", bis: "2025-02-28", grundlage: "TEST-Kontobeleg",
    });
    const benutzername = "TEST-Kontoinhaber";
    const konto = await post("/benutzer", { login: benutzername, anzeigename: benutzername, rolle: "eigentuemer" });
    await post(`/benutzer/${konto.benutzer_id}/eigentuemer`, { eigentuemer_id: person.id, gueltig_ab: "2025-01-01" });
    const passwort = "TEST-Kontoinhaber-Passwort-lang";
    expect((await page.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: headers.Origin }, data: { token: konto.token, neues_passwort: passwort },
    })).status()).toBe(204);

    await page.goto("/");
    await page.getByLabel("Benutzername").fill(benutzername);
    await page.getByLabel("Passwort").fill(passwort);
    await page.getByRole("button", { name: "Anmelden" }).click();
    await page.getByRole("link", { name: "Bankumsätze", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Bankumsätze", exact: true })).toBeVisible();
    const kontowahl = page.getByRole("combobox", { name: "Konto" });
    await expect(kontowahl.getByRole("option", { name: `Konto ${bankkonto.id}`, exact: true })).toBeAttached();
    await expect(kontowahl.getByRole("option", { name: "TEST-Aktuelle-Kontobezeichnung" })).toHaveCount(0);
    await expect(page.getByText("TEST-Freigegebene-Buchung", { exact: true })).toBeVisible();
    await expect(page.getByText("TEST-Zweite-Buchung", { exact: true })).toBeVisible();
    await expect(page.getByText(/TEST-Zu-früh|TEST-Zu-spät/)).toHaveCount(0);

    await page.getByLabel("Von", { exact: true }).fill("2025-02-11");
    await page.getByLabel("Bis", { exact: true }).fill("2025-02-11");
    await page.getByRole("button", { name: "Anzeigen" }).click();
    await expect(page.getByText("TEST-Zweite-Buchung", { exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "Buchung vom 11.02.2025 ansehen" }).click();
    const detail = page.getByRole("dialog", { name: "Bankumsatz" });
    await expect(detail.getByText(/privat \(nicht Immobilie\).*Bestätigt/)).toBeVisible();
    await expect(detail.getByRole("button", { name: /Stornieren|Zuordnen/ })).toHaveCount(0);
    await detail.getByRole("button", { name: "Schließen", exact: true }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: "Umsätze als CSV" }).click();
    const dateidownload = await download;
    expect(dateidownload.suggestedFilename()).toBe(`bankumsaetze-konto-${bankkonto.id}.csv`);
    const inhalt = await readFile((await dateidownload.path())!, "utf8");
    expect(inhalt).toContain("TEST-Freigegebene-Buchung");
    expect(inhalt).not.toMatch(/TEST-Zweite-Buchung|TEST-Zu-früh|TEST-Zu-spät/);

    const widerruf = await admin.post(`/api${inhaberschaften}/${inhaberschaft.id}/widerrufen`, { headers });
    expect(widerruf.status()).toBe(204);
    await page.getByRole("button", { name: "Buchung vom 11.02.2025 ansehen" }).click();
    await expect(detail.getByText("Bankumsatz nicht gefunden", { exact: false })).toBeVisible();
    expect((await page.request.get(`/api/bankumsaetze/export.csv?bankkonto_id=${bankkonto.id}`)).status()).toBe(404);
    await page.reload();
    await expect(page.getByText("Keine Bankkonten freigegeben.", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Bankumsätze", exact: true })).toHaveCount(0);
  } finally {
    await admin.dispose();
  }
});
