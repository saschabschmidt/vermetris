import { createHmac } from "node:crypto";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { testLogin, testPasswort } from "../e2e/test-zugang";

const quelle = { "X-Real-IP": "192.0.2.57" };
test.use({ extraHTTPHeaders: quelle });

function zeitcode(base32: string, versatz = 0) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = Array.from(base32, (c) => alphabet.indexOf(c).toString(2).padStart(5, "0")).join("");
  const schluessel = Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const zeit = Buffer.alloc(8);
  zeit.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + versatz));
  const mac = createHmac("sha1", schluessel).update(zeit).digest();
  const offset = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function anmelden(seite: Page, login: string, passwort: string, code?: string) {
  await seite.getByLabel("Benutzername").fill(login);
  await seite.getByLabel("Passwort", { exact: true }).fill(passwort);
  if (code) {
    const ausklappen = seite.getByRole("button", { name: "Zweiten Faktor eingeben" });
    if (await ausklappen.isVisible()) await ausklappen.click();
    await seite.getByLabel("Zeit- oder Wiederherstellungscode").fill(code);
  }
  await seite.getByRole("button", { name: "Anmelden", exact: true }).click();
}

test("Eigentümer richtet TOTP ein und ersetzt den Faktor mit einem Wiederherstellungscode", async ({ page, browser, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  const login = "TEST-Totp-Eigentuemer";
  const passwort = "TEST-Totp-Passwort-lang-genug";
  const admin = await page.request.post("/api/auth/login", { data: { benutzername: testLogin, passwort: testPasswort } });
  expect(admin.status()).toBe(200);
  const konto = await page.request.post("/api/benutzer", {
    headers: { Origin: origin, "X-Vermetris-CSRF": (await admin.json()).csrf_token },
    data: { login, anzeigename: login, rolle: "eigentuemer" },
  });
  expect(konto.status()).toBe(201);
  const context = await browser.newContext({ baseURL, extraHTTPHeaders: quelle });
  try {
    const reset = await context.request.post("/api/auth/ruecksetzung", {
      headers: { Origin: origin }, data: { token: (await konto.json()).token, neues_passwort: passwort },
    });
    expect(reset.status()).toBe(204);
    const seite = await context.newPage();
    await seite.goto("/");
    await anmelden(seite, login, passwort);
    await seite.getByRole("link", { name: "Mein Konto", exact: true }).click();
    await seite.getByLabel("Passwort zur Einrichtung").fill(passwort);
    await seite.getByRole("button", { name: "Einrichtung beginnen" }).click();
    const schluessel = seite.locator('code[aria-label="Einrichtungsschlüssel"]');
    await expect(schluessel).toHaveText(/^[A-Z2-7]{32}$/);
    const base32 = (await schluessel.textContent())!;
    await seite.getByLabel("Code aus der Authenticator-App").fill(zeitcode(base32));
    await seite.getByRole("button", { name: "Code bestätigen" }).click();
    const codes = seite.getByRole("list", { name: "Wiederherstellungscodes" }).getByRole("listitem");
    await expect(codes).toHaveCount(8);
    const code = (await codes.first().textContent())!;
    const speicher = await seite.evaluate(() => JSON.stringify([localStorage, sessionStorage]));
    expect(speicher).not.toContain(base32);
    expect(speicher).not.toContain(code);
    await seite.getByRole("button", { name: "Codes ausgeblendet" }).click();
    await expect(seite.getByText(/Aktiv\. Verbleibende Wiederherstellungscodes: 8/)).toBeVisible();
    await seite.getByRole("button", { name: "Abmelden", exact: true }).click();
    await expect(seite.getByRole("heading", { name: "Vermetris – Anmeldung" })).toBeVisible();
    await anmelden(seite, login, passwort);
    await expect(seite.getByText("Anmeldung fehlgeschlagen.")).toBeVisible();
    await anmelden(seite, login, passwort, zeitcode(base32, 1));
    await expect(seite.getByRole("heading", { name: "Mein Konto", exact: true })).toBeVisible();
    await seite.getByRole("button", { name: "Abmelden", exact: true }).click();
    await anmelden(seite, login, passwort, code);
    await expect(seite.getByRole("heading", { name: "Authenticator ersetzen" })).toBeVisible();
    expect((await context.request.get("/api/auth/status")).status()).toBe(401);
    expect((await context.request.get("/api/immobilien")).status()).toBe(401);
    const neu = (await schluessel.textContent())!;
    expect(neu).toMatch(/^[A-Z2-7]{32}$/);
    expect(neu).not.toBe(base32);
    await seite.getByLabel("Code aus der Authenticator-App").fill(zeitcode(neu));
    await seite.getByRole("button", { name: "Code bestätigen" }).click();
    await expect(codes).toHaveCount(8);
    const neuerCode = (await codes.first().textContent())!;
    const neuerSpeicher = await seite.evaluate(() => JSON.stringify([location.href, localStorage, sessionStorage]));
    expect(neuerSpeicher).not.toContain(neu);
    expect(neuerSpeicher).not.toContain(neuerCode);
    await seite.getByRole("button", { name: "Weiter zum Konto" }).click();
    await expect(codes).toHaveCount(0);
    await expect(seite.getByRole("heading", { name: "Mein Konto", exact: true })).toBeVisible();
    await expect(seite.getByText(/Aktiv\. Verbleibende Wiederherstellungscodes: 8/)).toBeVisible();
    await seite.getByRole("button", { name: "Wiederherstellungscodes erneuern" }).click();
    const formular = seite.getByRole("form", { name: "Wiederherstellungscodes erneuern" });
    await formular.getByLabel("Aktuelles Passwort").fill(passwort);
    await formular.getByLabel("Frischer Code aus der Authenticator-App").fill(zeitcode(neu, 1));
    await formular.getByRole("button", { name: "Neue Codes ausstellen" }).click();
    await expect(codes).toHaveCount(8);
    await expect(codes.first()).not.toHaveText(neuerCode);
    await seite.getByRole("button", { name: "Codes ausgeblendet" }).click();
    await seite.getByRole("button", { name: "Abmelden", exact: true }).click();
    await anmelden(seite, login, passwort, neuerCode);
    await expect(seite.getByText("Anmeldung fehlgeschlagen.")).toBeVisible();
  } finally {
    await context.close();
  }
});
