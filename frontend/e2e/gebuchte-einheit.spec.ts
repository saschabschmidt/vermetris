// Punkt 5 (06.12.2026): Bei gleich hohen Zahlungen an denselben Empfänger für verschiedene
// Einheiten zeigt der Bankdialog, welche Einheit tatsächlich gebucht ist; Korrektur über den Beleg.
import { expect, sammelpruefungSchliessen, test } from "./fixtures";

test("Bankdialog zeigt die gebuchte Einheit, Korrektur über den Beleg", async ({ page, request }) => {
  const name = `TEST-GE-${Date.now()}`;
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const o = await post("/api/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  await post("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 1" });
  const we2 = await post("/api/einheiten/", { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 2" });
  // Ausgabe für WE 2 mit demselben Lieferanten und Betrag wie für WE 1 (Grundsteuer)
  const a2 = await post("/api/ausgaben", { datum: "2025-02-15", lieferant: `${name} Stadtkasse`, immobilie_id: o.id, einheit_id: we2.id,
    positionen: [{ kategorie: "grundsteuer", betrag: 120 }] });
  const konto = await post("/api/bankkonten", { name: `${name} Konto` });
  expect(konto.id).toBeTruthy();

  await page.goto("/bank");
  await page.getByRole("button", { name: new RegExp(`${name} Konto`) }).click();
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({
    name: `${name}.csv`, mimeType: "text/csv", buffer: Buffer.from([
      "Buchungstag;Betrag;Name;Transaktions-ID",
      `15.02.2025;-120,00;${name} Stadtkasse;${name}-1`,
    ].join("\n")),
  });
  await page.getByRole("button", { name: "1 Umsatz importieren", exact: true }).click();
  await sammelpruefungSchliessen(page);
  await page.getByRole("row").filter({ hasText: `${name} Stadtkasse` }).getByRole("button", { name: /zuordnen/ }).click();
  const bank = page.getByRole("dialog", { name: "Bankumsatz zuordnen", exact: true });
  await bank.getByLabel("Ziel", { exact: true }).selectOption("ausgabe");
  const auswahl = bank.getByLabel("Ausgabe", { exact: true });
  // Schon in der Auswahl steht die Einheit
  const option = auswahl.locator("option").filter({ hasText: `${name} Stadtkasse` });
  await expect(option).toContainText("WE 2");
  await auswahl.selectOption(String(a2.id));
  await bank.getByRole("button", { name: "Zuordnung bestätigen", exact: true }).click();

  const ziel = bank.getByRole("list", { name: "Zuordnungen", exact: true }).getByRole("group", { name: "Gebuchtes Ziel", exact: true });
  await expect(ziel).toContainText("Grundsteuer");
  await expect(ziel).toContainText(`${name} Haus · WE 2`);

  // Korrektur: Beleg öffnen und auf WE 1 umstellen
  await ziel.getByRole("button", { name: "Beleg öffnen", exact: true }).click();
  const beleg = page.getByRole("dialog", { name: /Ausgabe bearbeiten/ });
  await beleg.getByLabel("Einheit", { exact: true }).selectOption({ label: "WE 1 (Wohnung)" });
  await beleg.getByRole("button", { name: "Speichern", exact: true }).click();
  await expect(beleg).toBeHidden();
  await expect(ziel).toContainText(`${name} Haus · WE 1`);

  await page.goto("/ausgaben");
  await expect(page.getByRole("row").filter({ hasText: `${name} Stadtkasse` })).toContainText("WE 1 (Wohnung)");
});
