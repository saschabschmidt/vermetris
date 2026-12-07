// E2 · Passenden Bankumsatz schon im Ausgabedialog vorgeschlagen bekommen und beim Speichern zuordnen.
import { expect, test } from "./fixtures";

const CSV = [
  "Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID",
  "06.01.2026;-100,00;Reparatur Abgleich GmbH;Reparatur R-101;E2E-AG-1",
].join("\n");

test("E2 · Bankumsatz im Ausgabedialog auswählen, Ausgabe wird zugeordnet und bezahlt", async ({ page, request }) => {
  const name = "TEST-E2-Abgleich";
  await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: "Weg 1" } });
  const konto = await (await request.post("/api/bankkonten", { data: { name: `${name} Giro` } })).json();
  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") };
  const vorschau = await (await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(konto.id), datei } })).json();
  const importiert = await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(konto.id), profil: JSON.stringify(vorschau.profil), datei } });
  expect(importiert.ok()).toBe(true);

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  await dialog.getByLabel("Objekt", { exact: true }).selectOption({ label: `${name} Objekt` });
  await dialog.getByLabel("Rechnungsdatum", { exact: true }).fill("2026-01-05");
  await dialog.getByLabel("Lieferant", { exact: true }).fill("Reparatur Abgleich GmbH");
  await dialog.getByLabel("Betrag (€)").first().fill("100");

  const bereich = dialog.locator("fieldset", { hasText: "Passende Bankumsätze" });
  const vorschlag = bereich.getByRole("radio", { name: /Reparatur Abgleich GmbH/ });
  await expect(vorschlag).toBeVisible({ timeout: 10_000 }); // Debounce + Abfrage
  await expect(bereich).toContainText("Betrag entspricht der Rechnung");
  await vorschlag.check();
  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();

  const zeile = page.getByRole("row").filter({ hasText: "Reparatur Abgleich GmbH" });
  await expect(zeile).toContainText("100,00");
  await expect(zeile).toContainText("06.01.2026"); // bezahlt am Buchungstag

  await page.goto("/bank");
  await page.getByRole("button", { name: new RegExp(name) }).click();
  await page.getByLabel("Status").selectOption("alle"); // zugeordneter Umsatz bleibt sichtbar
  await expect(page.getByRole("row").filter({ hasText: "Reparatur Abgleich GmbH" })).not.toContainText("nicht zugeordnet");
});

test("E2 · Auswahl wird zurückgesetzt, wenn der Umsatz nach Betragsänderung nicht mehr passt", async ({ page, request }) => {
  const name = "TEST-E2-Abgleich-Reset";
  await request.post("/api/immobilien/", { data: { name: `${name} Objekt`, adresse: "Weg 2" } });
  const konto = await (await request.post("/api/bankkonten", { data: { name: `${name} Giro` } })).json();
  const datei = { name: "auszug.csv", mimeType: "text/csv", buffer: Buffer.from(CSV, "utf-8") };
  const vorschau = await (await request.post("/api/bankimporte/vorschau", { multipart: { bankkonto_id: String(konto.id), datei } })).json();
  await request.post("/api/bankimporte", { multipart: { bankkonto_id: String(konto.id), profil: JSON.stringify(vorschau.profil), datei } });
  const umsatz = (await (await request.get("/api/bankumsaetze", { params: { bankkonto_id: konto.id } })).json())[0];

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  await dialog.getByLabel("Objekt", { exact: true }).selectOption({ label: `${name} Objekt` });
  await dialog.getByLabel("Rechnungsdatum", { exact: true }).fill("2026-01-05");
  await dialog.getByLabel("Lieferant", { exact: true }).fill("Reparatur Abgleich GmbH");
  await dialog.getByLabel("Betrag (€)").first().fill("100");
  const bereich = dialog.locator("fieldset", { hasText: "Passende Bankumsätze" });
  await expect(bereich.getByRole("radio", { name: /Reparatur Abgleich GmbH/ })).toBeVisible({ timeout: 10_000 });
  await bereich.getByRole("radio", { name: /Reparatur Abgleich GmbH/ }).check();

  // Betrag so ändern, dass der Umsatz nicht mehr passt (50 < 100): Auswahl wird zurückgesetzt
  await dialog.getByLabel("Betrag (€)").first().fill("50");
  await expect(bereich.getByText("Keine passenden Umsätze.")).toBeVisible({ timeout: 10_000 });
  await expect(bereich.getByRole("radio", { name: "Nicht zuordnen" })).toBeChecked();
  await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(dialog).toBeHidden();

  const danach = await (await request.get(`/api/bankumsaetze/${umsatz.id}`)).json();
  expect(danach.status).toBe("offen"); // Umsatz bleibt unzugeordnet
  const ausgaben = await (await request.get("/api/ausgaben")).json();
  const eigene = ausgaben.find((a: { lieferant: string | null }) => a.lieferant === "Reparatur Abgleich GmbH" && a.summe === 50);
  expect(eigene.bankzugeordnet).toBe(false);
  expect(eigene.bezahlt_am).toBeNull();
});
