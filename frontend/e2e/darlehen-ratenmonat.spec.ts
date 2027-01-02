// Ratenmonat: Darlehensrate einem anderen Ratenmonat zuordnen – im Bankdialog
// und nachträglich bei den Ist-Zahlungen des Darlehens. Nur synthetische TEST-Daten.
import { expect, test } from "./fixtures";

const MONATE_KURZ = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."];

function monate() {
  const jetzt = new Date();
  const buchungsmonat = `${jetzt.getFullYear()}-${String(jetzt.getMonth() + 1).padStart(2, "0")}`;
  const vormonatDate = new Date(Date.UTC(jetzt.getFullYear(), jetzt.getMonth() - 1, 1));
  const vormonat = `${vormonatDate.getUTCFullYear()}-${String(vormonatDate.getUTCMonth() + 1).padStart(2, "0")}`;
  return { buchungstag: `02.${String(jetzt.getMonth() + 1).padStart(2, "0")}.${jetzt.getFullYear()}`, buchungsmonat, vormonat };
}

function monatText(monat: string) {
  const [j, m] = monat.split("-");
  return `${MONATE_KURZ[Number(m) - 1]} ${j}`;
}

async function darlehenAnlegen(request: import("@playwright/test").APIRequestContext, name: string) {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await posten("/api/immobilien/", { name, adresse: "Testweg" });
  return posten("/api/finanzierung/darlehen", {
    immobilie_id: o.id, kreditgeber: `TEST-RM ${name}`, ursprungsbetrag: 100000, zinssatz: 3.0, art: "annuitaet",
    rate: 500, laufzeit_beginn: "2026-01-01", zinsmethode: "30/360",
  });
}

async function umsatzUeberApi(request: import("@playwright/test").APIRequestContext, buchungstag: string) {
  const k = await (await request.post("/api/bankkonten", { data: { name: "E2E RM-Konto", iban: "DE02 1203 0000 0000 2020 51" } })).json();
  const csv = `Buchungstag;Valuta;Betrag;Waehrung;Name;IBAN;Verwendungszweck;Transaktions-ID\n${buchungstag};${buchungstag};-500,00;EUR;TEST-RM Bank;;Rate;E2E-RM-1\n`;
  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") };
  const vorschau = await (await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(k.id), datei } })).json();
  await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(k.id), profil: JSON.stringify(vorschau.profil), datei } });
  const umsaetze = await (await request.get(`/api/bankumsaetze?bankkonto_id=${k.id}`)).json();
  return { umsatzId: umsaetze[0].id, kontoId: k.id };
}

test("Bankdialog: Darlehensrate dem Vormonat zuordnen", async ({ page, request }) => {
  const { buchungstag, vormonat } = monate();
  const d = await darlehenAnlegen(request, "Bankdialog");
  const { kontoId } = await umsatzUeberApi(request, buchungstag);

  // Konto per URL vorwählen, damit im Vollauflauf nicht ein anderes Konto aktiv ist
  await page.goto(`/bank?konto=${kontoId}`);
  await expect(page.getByRole("heading", { name: "Bankumsätze", level: 1 })).toBeVisible();
  const zeile = page.getByRole("row").filter({ hasText: "TEST-RM Bank" });
  await zeile.getByRole("button", { name: /zuordnen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Bankumsatz zuordnen" });
  await dialog.getByLabel("Ziel", { exact: true }).selectOption("darlehensrate");
  await dialog.getByLabel("Darlehen", { exact: true }).selectOption(String(d.id));
  await dialog.getByRole("button", { name: "Vormonat" }).click();
  await expect(dialog.getByLabel("Ratenmonat", { exact: true })).toHaveValue(vormonat);
  await dialog.getByRole("button", { name: "Zuordnung bestätigen" }).click();
  await expect(dialog.getByText("Dieser Umsatz ist vollständig zugeordnet.")).toBeVisible();
  await dialog.getByRole("button", { name: "Schließen", exact: true }).click();

  await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finanzierung", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /TEST-RM Bankdialog/ }).click();
  const bereich = page.getByRole("region", { name: "Gezahlte Raten" });
  await expect(bereich.getByRole("list", { name: "Ist-Zahlungen" })).toContainText(`Ratenmonat ${monatText(vormonat)}`);
  expect(d.id).toBeTruthy();
});

test("Nachträgliche Änderung des Ratenmonats bei den Ist-Zahlungen", async ({ page, request }) => {
  const { buchungstag, vormonat } = monate();
  const d = await darlehenAnlegen(request, "Nachträglich");
  const { umsatzId: u } = await umsatzUeberApi(request, buchungstag);
  const z = await request.post(`/api/bankumsaetze/${u}/zuordnungen`, { data: { anteile: [{ ziel: "darlehensrate", darlehen_id: d.id }] } });
  expect(z.ok(), await z.text()).toBeTruthy();

  await page.goto("/");
  await page.getByRole("link", { name: "Finanzierung", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finanzierung", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /TEST-RM Nachträglich/ }).click();
  const bereich = page.getByRole("region", { name: "Gezahlte Raten" });
  const zahlung = bereich.getByRole("list", { name: "Ist-Zahlungen" }).locator("li").first();
  const label = `Ratenmonat ${monatText(vormonat)}`;
  await expect(zahlung).not.toContainText(label);
  await zahlung.getByRole("button", { name: "Ratenmonat ändern" }).click();
  await zahlung.getByLabel("Ratenmonat", { exact: true }).fill(vormonat);
  await zahlung.getByRole("button", { name: "Ratenmonat speichern" }).click();
  await expect(zahlung).toContainText(label);
});

test("Übernommene Aufteilung passt nach geänderter Zinsmethode nicht mehr zum Plan und wird neu übernommen", async ({ page, request }) => {
  // Februarrate des Vorjahrs: 30 Zinstage nach 30/360 (250,00 €), 31 nach act/365 (254,79 €).
  const jahr = new Date().getFullYear() - 1;
  const o = await (await request.post("/api/immobilien/", { data: { name: "Veraltet", adresse: "Testweg" } })).json();
  const d = await (await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: o.id, kreditgeber: "TEST-RM Veraltet", ursprungsbetrag: 100000, zinssatz: 3.0, art: "annuitaet",
    rate: 500, laufzeit_beginn: `${jahr}-01-01`, zinsmethode: "30/360",
  } })).json();
  const z = await (await request.post(`/api/finanzierung/darlehen/${d.id}/ist-zahlungen`, { data: { datum: `${jahr}-02-01`, betrag: 500 } })).json();
  expect((await request.patch(`/api/finanzierung/ist-zahlungen/${z.id}`, { data: { aus_plan: true } })).ok()).toBeTruthy();

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-RM Veraltet/ }).click();
  const bereich = page.getByRole("region", { name: "Gezahlte Raten" });
  await bereich.getByLabel("Jahr der gezahlten Raten").selectOption(String(jahr));
  const zahlung = bereich.getByRole("list", { name: "Ist-Zahlungen" }).locator("li").first();
  await expect(zahlung).toContainText("Zins 250,00 € · Tilgung 250,00 € (aus dem Plan übernommen)");
  await expect(zahlung).not.toContainText("seit der Übernahme geändert");

  // Ohne Neuladen: Nach dem Speichern der Konditionen erscheint der Hinweis von selbst.
  const konditionen = page.getByRole("region", { name: "Konditionen", exact: true });
  await konditionen.getByLabel("Zinsmethode").selectOption("act/365");
  await konditionen.getByRole("button", { name: "Konditionen speichern", exact: true }).click();
  await expect(zahlung).toContainText("Er ergibt jetzt Zins 254,79 € · Tilgung 245,21 €.");
  await zahlung.getByRole("button", { name: "Neu aus Plan übernehmen" }).click();
  await expect(zahlung).toContainText("Zins 254,79 € · Tilgung 245,21 € (aus dem Plan übernommen)");
  await expect(zahlung).not.toContainText("seit der Übernahme geändert");
});
