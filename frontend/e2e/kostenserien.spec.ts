import { expect, sammelpruefungSchliessen, test } from "./fixtures";

test("Hausgeldserie anlegen, fällige Monate erfassen und importierte Zahlungen bestätigen", async ({ page, request }) => {
  const name = "TEST-Serienhaus";
  const empfaenger = "TEST-Serienverwaltung";
  const objekt = await request.post("/api/immobilien/", { data: { name, adresse: "TEST-Serienstraße" } });
  expect(objekt.ok()).toBe(true);
  const einheit = await request.post("/api/einheiten/", { data: {
    immobilie_id: (await objekt.json()).id, typ: "Wohnung", bezeichnung: "TEST-Serienwohnung",
  } });
  expect(einheit.ok()).toBe(true);
  const konto = await request.post("/api/bankkonten", { data: {
    name: "TEST-Serienkonto", einheit_ids: [(await einheit.json()).id],
  } });
  expect(konto.ok()).toBe(true);

  await page.goto("/bank");
  const tage = await page.evaluate(() => {
    const heute = new Date();
    return [-2, -1, 0, 1, 2].map((delta) => {
      const d = new Date(heute.getFullYear(), heute.getMonth() + delta, 1);
      const monat = String(d.getMonth() + 1).padStart(2, "0");
      return { iso: `${d.getFullYear()}-${monat}-01`, csv: `01.${monat}.${d.getFullYear()}` };
    });
  });
  await page.getByRole("button", { name: /TEST-Serienkonto/ }).click();
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({
    name: "TEST-Serienkonto.csv", mimeType: "text/csv", buffer: Buffer.from([
      "Buchungstag;Betrag;Name;Transaktions-ID",
      ...tage.slice(0, 2).map((tag, i) => `${tag.csv};-137,00;${empfaenger};TEST-Serie-${i}`),
    ].join("\n")),
  });
  await page.getByRole("button", { name: "2 Umsätze importieren", exact: true }).click();
  await sammelpruefungSchliessen(page);

  await page.goto("/ausgaben/wiederkehrend");
  await page.getByRole("button", { name: "Vorlage anlegen", exact: true }).click();
  const vorlage = page.getByRole("dialog", { name: "Vorlage anlegen", exact: true });
  await vorlage.getByLabel("Bezeichnung", { exact: true }).fill("TEST-Hausgeld");
  await vorlage.getByLabel("Objekt", { exact: true }).selectOption({ label: name });
  await vorlage.getByLabel("Einheit", { exact: true }).selectOption({ label: "TEST-Serienwohnung (Wohnung)" });
  await expect(vorlage.getByLabel("Bankkonto", { exact: true }).locator("option:checked")).toHaveText("TEST-Serienkonto");
  await vorlage.getByLabel("Lieferant", { exact: true }).fill(empfaenger);
  await vorlage.getByLabel("Erster Termin", { exact: true }).fill(tage[0].iso);
  await vorlage.getByLabel("Letzter Termin", { exact: true }).fill(tage[4].iso);
  await vorlage.getByLabel("Betrag (€)", { exact: true }).fill("137");
  await vorlage.getByRole("button", { name: "Speichern", exact: true }).click();

  const termine = page.getByRole("dialog", { name: "Termine · TEST-Hausgeld", exact: true });
  await expect(termine.getByRole("row")).toHaveCount(5);
  await expect(termine.getByText("Geplant", { exact: true })).toHaveCount(1);
  await expect(termine.getByText(/Betrag entspricht der Rechnung/)).toHaveCount(2);
  expect(await (await request.get("/api/ausgaben")).json()).toEqual(expect.not.arrayContaining([
    expect.objectContaining({ lieferant: empfaenger }),
  ]));

  await termine.getByRole("button", { name: "Ausgewählte Termine erfassen (3)", exact: true }).click();
  await expect(termine.getByText("Offen", { exact: true })).toHaveCount(3);
  await termine.getByRole("button", { name: "Eindeutige Treffer auswählen", exact: true }).click();
  await termine.getByRole("button", { name: "Zahlungen bestätigen (2)", exact: true }).click();
  await expect(termine.getByText("Bezahlt", { exact: true })).toHaveCount(2);
  await expect(termine.getByText("Offen", { exact: true })).toHaveCount(1);
  await termine.getByRole("button", { name: "Schließen", exact: true }).last().click();

  const ausgaben = (await (await request.get("/api/ausgaben")).json()).filter((a: { lieferant: string }) => a.lieferant === empfaenger);
  expect(ausgaben).toHaveLength(3);
  expect(ausgaben.filter((a: { bankzugeordnet: boolean }) => a.bankzugeordnet)).toHaveLength(2);
});

test("Löschen einer Vorlage fragt nach", async ({ page, request }) => {
  const objekt = await (await request.post("/api/immobilien/", { data: { name: "TEST-Rückfrage", adresse: "TEST-Weg 15" } })).json();
  const vorlage = await request.post("/api/vorlagen", { data: {
    bezeichnung: "TEST-Rückfrage-Versicherung", immobilie_id: objekt.id, turnus: "jaehrlich", erster_termin: "2026-01-01",
    positionen: [{ kategorie: "versicherung", betrag: 120, umlagefaehig: true }],
  } });
  expect(vorlage.status()).toBe(201);

  await page.goto("/ausgaben/wiederkehrend");
  const eintrag = page.getByRole("list", { name: "Vorlagen" }).getByRole("listitem").filter({ hasText: "TEST-Rückfrage-Versicherung" });
  await eintrag.getByRole("button", { name: "löschen" }).click();
  const frage = page.getByRole("dialog", { name: "Wiederkehrende Kosten löschen" });
  await expect(frage).toContainText("Schon erfasste Ausgaben bleiben erhalten");
  await frage.getByRole("button", { name: "Abbrechen" }).click();
  await expect(frage).toBeHidden();
  await expect(eintrag).toBeVisible();

  await eintrag.getByRole("button", { name: "löschen" }).click();
  await frage.getByRole("button", { name: "Löschen", exact: true }).click();
  await expect(frage).toBeHidden();
  await expect(eintrag).toHaveCount(0);
  expect(await (await request.get(`/api/vorlagen?immobilie_id=${objekt.id}`)).json()).toEqual([]);
});
