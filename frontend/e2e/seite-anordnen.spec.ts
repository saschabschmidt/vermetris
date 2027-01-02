// Blöcke anordnen und einklappen: je Benutzer serverseitig gespeichert.
// Objekt-, Einheit- und Bankseite: per Tastatur verschieben, neu laden, Reihenfolge bleibt;
// Einklappen und Standard wiederherstellen auf der Objektseite.
import { expect, reiterOeffnen, test } from "./fixtures";

type Request = import("@playwright/test").APIRequestContext;
type Page = import("@playwright/test").Page;

async function objektAnlegen(request: Request) {
  const antwort = await request.post("/api/immobilien/", { data: { name: "Anordnungshaus", adresse: "Anordnungsweg 1" } });
  expect(antwort.ok()).toBeTruthy();
  const o = await antwort.json();
  await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE 1" } });
  return o as { id: number };
}

async function blockReihenfolge(page: Page): Promise<string[]> {
  return page.locator("main [data-block]").evaluateAll((els) =>
    els.map((e) => e.getAttribute("data-block") ?? "").filter(Boolean),
  );
}

function block(page: Page, id: string) {
  return page.locator(`main [data-block="${id}"]`);
}

function speicherePut(page: Page, schluessel: string) {
  return page.waitForResponse((r) => r.url().includes(`/api/konto/einstellungen/${schluessel}`) && r.request().method() === "PUT");
}

/** Block per Tastatur eine Position nach oben verschieben (Griff fokussieren, Leertaste, Pfeil, Leertaste). */
async function blockHochziehen(page: Page, schluessel: string, id: string) {
  // Erst wenn alle Abfragen geantwortet haben, ändern sich die Blockhöhen nicht mehr während
  // des Ziehens. Sonst kann dnd-kit nach dem Pfeil wieder den Block selbst als Ziel sehen,
  // das Ablegen ändert nichts und es folgt kein PUT.
  await page.waitForLoadState("networkidle");
  await page.getByRole("button", { name: "Anordnen", exact: true }).click();
  const griff = block(page, id).getByRole("button", { name: "Block verschieben" });
  const ansage = page.locator('[id^="DndLiveRegion"]');
  await griff.focus();
  await page.keyboard.press("Space");
  await expect(griff).toHaveAttribute("aria-pressed", "true");
  // dnd-kit hängt den Tastatur-Listener erst in einem setTimeout nach dem Anheben an;
  // ein zu früher Pfeil geht verloren. Danach ablegen erst, wenn die Ansage einen anderen
  // Block als Ziel nennt („„A“ über „B“.“), sonst den Pfeil wiederholen.
  const zielGewechselt = async () => {
    const treffer = /„([^“]+)“ über „([^“]+)“/.exec((await ansage.textContent()) ?? "");
    return treffer !== null && treffer[1] !== treffer[2];
  };
  await page.evaluate(() => new Promise((fertig) => setTimeout(() => setTimeout(fertig, 0), 0)));
  for (let versuch = 0; versuch < 3 && !(await zielGewechselt()); versuch++) {
    await page.keyboard.press("ArrowUp");
    await expect.poll(zielGewechselt, { timeout: 2_000 }).toBe(true).catch(() => undefined);
  }
  expect(await zielGewechselt()).toBe(true);
  const gespeichert = speicherePut(page, schluessel);
  await page.keyboard.press("Space");
  await expect(ansage).toContainText("verschoben");
  await page.getByRole("button", { name: "Fertig", exact: true }).click();
  await gespeichert;
}

test("Objektseite: Block per Tastatur nach oben verschieben, Einklappen und Standard bleiben nach Neuladen gespeichert", async ({ page, request }) => {
  const o = await objektAnlegen(request);
  await page.goto(`/objekte/${o.id}`);
  await expect(page.getByRole("heading", { name: "Anordnungshaus", level: 1 })).toBeVisible();
  const schluessel = "seite.objekt.bloecke";

  // Standardreihenfolge: Kennzahlen vor Einheiten
  let reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge.indexOf("kennzahlen")).toBeLessThan(reihenfolge.indexOf("einheiten"));

  // Einheiten-Block per Tastatur über Kennzahlen verschieben
  await blockHochziehen(page, schluessel, "einheiten");

  // Nach Neuladen bleibt die neue Reihenfolge (Einstellung wird asynchron geladen)
  await page.reload();
  await expect(page.getByRole("heading", { name: "Anordnungshaus", level: 1 })).toBeVisible();
  await expect.poll(async () => (await blockReihenfolge(page)).indexOf("einheiten")).toBe(0);
  reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge.indexOf("kennzahlen")).toBe(1);

  // Block einklappen: nur die Titelzeile bleibt, auch nach Neuladen
  const einklappen = speicherePut(page, schluessel);
  await block(page, "einheiten").getByRole("button", { name: "Block einklappen" }).click();
  await einklappen;
  await expect(block(page, "einheiten").getByRole("button", { name: "Block aufklappen" })).toHaveAttribute("aria-expanded", "false");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Anordnungshaus", level: 1 })).toBeVisible();
  await expect(block(page, "einheiten").getByRole("button", { name: "Block aufklappen" })).toHaveAttribute("aria-expanded", "false");
  // Der Inhalt des eingeklappten Blocks ist nicht sichtbar
  await expect(page.getByRole("row").filter({ hasText: "WE 1" })).toBeHidden();

  // Standard wiederherstellen: Kennzahlen wieder vor Einheiten, Einklappen bleibt
  await page.getByRole("button", { name: "Anordnen", exact: true }).click();
  const reset = speicherePut(page, schluessel);
  await page.getByRole("button", { name: "Standard wiederherstellen" }).click();
  await page.getByRole("button", { name: "Fertig", exact: true }).click();
  await reset;
  await page.reload();
  await expect(page.getByRole("heading", { name: "Anordnungshaus", level: 1 })).toBeVisible();
  await expect.poll(async () => (await blockReihenfolge(page)).indexOf("kennzahlen")).toBe(0);
  await expect(block(page, "einheiten").getByRole("button", { name: "Block aufklappen" })).toHaveAttribute("aria-expanded", "false");
});

test("Einheitseite (Admin): Block in Fragment-Zweig verschieben bleibt nach Neuladen gespeichert", async ({ page, request }) => {
  const o = await objektAnlegen(request);
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE Anordnen" } })).json();
  await page.goto(`/einheiten/${e.id}`);
  await expect(page.getByRole("heading", { name: "WE Anordnen (Wohnung)", level: 1 })).toBeVisible();
  const schluessel = "seite.einheit.bloecke";

  let reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge).toEqual(["offen", "stammdaten", "zaehler", "vertraege", "eigentum"]);

  // eigentum über vertraege verschieben (Blöcke stecken im istAdmin-Fragment)
  await blockHochziehen(page, schluessel, "eigentum");
  await page.reload();
  await expect(page.getByRole("heading", { name: "WE Anordnen (Wohnung)", level: 1 })).toBeVisible();
  await expect.poll(async () => (await blockReihenfolge(page)).indexOf("eigentum")).toBe(3);
  reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge.indexOf("vertraege")).toBe(4);

  // Die übrigen Reiter behalten ihre Reihenfolge
  await reiterOeffnen(page, "Einnahmen und Kosten");
  await expect.poll(() => blockReihenfolge(page)).toEqual(["bewirtschaftung", "ueberschuss", "mietentwicklung", "weg", "ruecklagen"]);
  await reiterOeffnen(page, "Finanzierung und Wert");
  await expect.poll(() => blockReihenfolge(page)).toEqual(["rendite", "finanzierung", "finanzierungsverlauf", "bewertung", "mietwert"]);
  await reiterOeffnen(page, "Unterlagen");
  await expect.poll(() => blockReihenfolge(page)).toEqual(["dokumente", "grundriss", "bilder"]);
});

test("Bankseite: Block verschieben bleibt nach Neuladen gespeichert", async ({ page, request }) => {
  await request.post("/api/bankkonten", { data: { name: "Anordnungskonto" } });
  await page.goto("/bank");
  await expect(page.getByRole("heading", { name: "Bankumsätze", level: 1 })).toBeVisible();
  await page.locator('main [data-block="import"]').waitFor();
  const schluessel = "seite.bank.bloecke";

  let reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge).toEqual(["import", "umsaetze", "abgleich"]);

  // Umsätze über Import verschieben
  await blockHochziehen(page, schluessel, "umsaetze");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Bankumsätze", level: 1 })).toBeVisible();
  await expect.poll(async () => (await blockReihenfolge(page)).indexOf("umsaetze")).toBe(0);
  reihenfolge = await blockReihenfolge(page);
  expect(reihenfolge.indexOf("import")).toBe(1);
});

test("Außerhalb des Anordnen-Modus ist nichts verschiebbar", async ({ page, request }) => {
  const o = await objektAnlegen(request);
  await page.goto(`/objekte/${o.id}`);
  await expect(page.getByRole("heading", { name: "Anordnungshaus", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "Block verschieben" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Anordnen", exact: true })).toBeVisible();
});

test("Umgeordnete Blöcke behalten Eingaben, wenn die Reihenfolge erst danach geladen ist", async ({ page, request }) => {
  const schluessel = "seite.bank.bloecke";
  const vorher = await (await request.get(`/api/konto/einstellungen/${schluessel}`)).json();
  const konto = await (await request.post("/api/bankkonten", { data: { name: "TEST-Konto Anordnen" } })).json();
  const speichern = (wert: unknown) => request.put(`/api/konto/einstellungen/${schluessel}`, { data: wert });
  expect((await speichern({ reihenfolge: ["umsaetze", "import", "abgleich"], eingeklappt: [] })).ok()).toBeTruthy();
  let freigeben = () => {};
  const warten = new Promise<void>((fertig) => { freigeben = fertig; });
  await page.route(`**/api/konto/einstellungen/${schluessel}`, async (route) => { await warten; await route.continue(); });

  await page.goto(`/bank?konto=${konto.id}`);
  const csv = "Buchungstag;Betrag;Name;Verwendungszweck\n02.01.2026;-20,00;TEST-Anbieter;TEST-Beitrag\n";
  await page.getByLabel("Kontoauszüge auswählen").setInputFiles({ name: "TEST.csv", mimeType: "text/csv", buffer: Buffer.from(csv, "utf-8") });
  const knopf = page.getByRole("button", { name: "1 Umsatz importieren" });
  await expect(knopf).toBeVisible();
  expect(await blockReihenfolge(page)).toEqual(["import", "umsaetze", "abgleich"]);
  freigeben();
  await expect.poll(() => blockReihenfolge(page)).toEqual(["umsaetze", "import", "abgleich"]);
  await expect(knopf).toBeVisible();
  await speichern(vorher?.wert ?? { reihenfolge: [], eingeklappt: [] });
});
