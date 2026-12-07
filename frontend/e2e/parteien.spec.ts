// MM-PR 3a: Vertragsparteien in der Oberfläche – Vertrag mit mehreren Mietern anlegen
// (sendet parteien statt mieter_id) und WG-Wechsel (Ein-/Austritt ohne Beleg nur mit Notiz).
// Namen je Test eindeutig (Suffix), da die E2E-Tests dieselbe Datenbank nutzen.
import { expect, test } from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function testDatenAnlegen(request: APIRequestContext, suffix: string) {
  const haus = await (await request.post("/api/immobilien/", { data: { name: `TEST-Haus ${suffix}`, adresse: "TEST-Weg 1" } })).json();
  const wohnung = await (await request.post("/api/einheiten/", { data: { immobilie_id: haus.id, typ: "Wohnung", bezeichnung: `TEST-WE ${suffix}` } })).json();
  return { haus, wohnung };
}

test("Vertrag mit zwei Mietern anlegen; Anzeige in der Vertragsliste", async ({ page, request }) => {
  const s = "MM3a";
  await testDatenAnlegen(request, s);
  const a = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-Alpha` } })).json();
  const b = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-Beta` } })).json();

  await page.goto("/vertraege/neu");
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: `TEST-Haus ${s}` });
  await page.getByLabel("Einheit", { exact: true }).selectOption({ label: `TEST-WE ${s} (Wohnung)` });
  await page.getByLabel("Bestehender Mieter").check();
  await page.getByLabel("Mieter", { exact: true }).selectOption({ label: `TEST ${s}-Alpha` });
  await page.getByRole("button", { name: "Zur Liste hinzufügen" }).click();
  await page.getByLabel("Mieter", { exact: true }).selectOption({ label: `TEST ${s}-Beta` });
  await page.getByRole("button", { name: "Zur Liste hinzufügen" }).click();
  const liste = page.getByRole("list", { name: "Parteien des Vertrags" });
  await expect(liste).toContainText(`TEST ${s}-Alpha`);
  await expect(liste).toContainText(`TEST ${s}-Beta`);
  // Reihenfolge änderbar: Beta nach oben verschieben
  await page.getByRole("button", { name: "Partei 2 nach oben verschieben" }).click();
  await expect(liste.locator("li").first()).toContainText(`TEST ${s}-Beta`);

  await page.getByLabel("Beginn", { exact: true }).fill("2026-01-01");
  await page.getByLabel("Kaltmiete (€)", { exact: true }).fill("500");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();

  await expect(page).toHaveURL(/\/vertraege\/\d+/);
  const vid = Number(page.url().split("/").pop());
  const vertrag = await (await request.get(`/api/miete/vertraege/${vid}`)).json();
  expect(vertrag.parteien.map((p: { mieter_id: number }) => p.mieter_id)).toEqual([b.id, a.id]);
  expect(vertrag.parteien.map((p: { reihenfolge: number }) => p.reihenfolge)).toEqual([1, 2]);
  expect(vertrag.mieter_id).toBe(b.id); // deprecated, abgeleitet aus parteien

  await page.goto("/vertraege");
  const zeile = page.getByRole("row").filter({ hasText: `TEST-WE ${s}` });
  await expect(zeile).toContainText(`TEST ${s}-Beta / TEST ${s}-Alpha`); // Vollnamen, " / " verbunden
});

test("WG-Wechsel: Austritt und Eintritt ohne Beleg nur mit Notiz", async ({ page, request }) => {
  const s = "MM3b";
  const { wohnung } = await testDatenAnlegen(request, s);
  const c = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-C` } })).json();
  const d = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-D` } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: { einheit_id: wohnung.id, parteien: [{ mieter_id: c.id }], startdatum: "2026-01-01", erste_kondition: { kaltmiete: 500 } },
  })).json();

  await page.goto(`/vertraege/${v.id}`);
  await expect(page.getByRole("row").filter({ hasText: `${s}-C` })).toBeVisible();

  // D tritt am 01.07.2026 ein: ohne Beleg und ohne Notiz erscheint die Regel als Fehler
  await page.getByRole("button", { name: "Mieter tritt ein", exact: true }).click();
  const eintritt = page.getByRole("dialog", { name: "Mieter tritt ein" });
  await eintritt.getByLabel("Mieter", { exact: true }).selectOption({ label: `TEST ${s}-D` });
  await eintritt.getByLabel("Eintritt", { exact: true }).fill("2026-07-01");
  await eintritt.getByRole("button", { name: "Eintritt speichern" }).click();
  await expect(eintritt.locator("span.text-danger")).toContainText("mindestens 5 Zeichen");
  await expect(eintritt).toBeVisible();
  await eintritt.getByLabel("Notiz", { exact: true }).fill(`TEST-Wechsel ${s} D ein`);
  await eintritt.getByRole("button", { name: "Eintritt speichern" }).click();
  await expect(eintritt).toBeHidden({ timeout: 10_000 });
  await expect(page.getByRole("row").filter({ hasText: `${s}-D` })).toContainText("01.07.2026");

  // C tritt am 30.06.2026 aus: erst ohne Notiz (Fehler), dann mit Notiz
  const zeileC = page.getByRole("row").filter({ hasText: `${s}-C` });
  await zeileC.getByRole("button", { name: "Austritt erfassen" }).click();
  const austritt = page.getByRole("dialog", { name: /Austritt erfassen/ });
  await austritt.getByLabel("Austritt", { exact: true }).fill("2026-06-30");
  await austritt.getByRole("button", { name: "Austritt speichern" }).click();
  await expect(austritt.locator("span.text-danger")).toContainText("mindestens 5 Zeichen");
  await austritt.getByLabel("Notiz", { exact: true }).fill(`TEST-Wechsel ${s} C aus`);
  await austritt.getByRole("button", { name: "Austritt speichern" }).click();
  await expect(austritt).toBeHidden({ timeout: 10_000 });
  await expect(page.getByRole("row").filter({ hasText: `${s}-C` })).toContainText("30.06.2026");

  const neu = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  const parteiC = neu.parteien.find((p: { mieter_id: number }) => p.mieter_id === c.id);
  const parteiD = neu.parteien.find((p: { mieter_id: number }) => p.mieter_id === d.id);
  expect(parteiC.austritt).toBe("2026-06-30");
  expect(parteiC.austritt_notiz).toBe(`TEST-Wechsel ${s} C aus`);
  expect(parteiD.eintritt).toBe("2026-07-01");
  expect(parteiD.reihenfolge).toBe(2);
  expect(parteiD.eintritt_notiz).toBe(`TEST-Wechsel ${s} D ein`);
});

test("Partei hinzufügen: Neuer Mieter wird beim Eintritt direkt angelegt", async ({ page, request }) => {
  const s = "MM3c";
  const { wohnung } = await testDatenAnlegen(request, s);
  const a = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-A` } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: { einheit_id: wohnung.id, parteien: [{ mieter_id: a.id }], startdatum: "2026-01-01", enddatum: "2026-12-31", erste_kondition: { kaltmiete: 500 } },
  })).json();

  await page.goto(`/vertraege/${v.id}`);
  await expect(page.getByRole("row").filter({ hasText: `${s}-A` })).toBeVisible();

  await page.getByRole("button", { name: "Mieter tritt ein", exact: true }).click();
  const eintritt = page.getByRole("dialog", { name: "Mieter tritt ein" });
  await eintritt.getByLabel("Neuer Mieter").check();
  await eintritt.getByLabel("Vorname", { exact: true }).fill("TEST-Vorname");
  await eintritt.getByLabel("Nachname", { exact: true }).fill("TEST-Nachname");
  await eintritt.getByLabel("Eintritt", { exact: true }).fill("2026-07-01");
  await eintritt.getByLabel("Notiz", { exact: true }).fill(`TEST-Neuer Mieter ${s} tritt ein`);
  await eintritt.getByRole("button", { name: "Eintritt speichern" }).click();
  await expect(eintritt).toBeHidden({ timeout: 10_000 });
  await expect(page.getByRole("row").filter({ hasText: "TEST-Vorname TEST-Nachname" })).toContainText("01.07.2026");

  const neu = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  const parteiNeu = neu.parteien.find((p: { name: string }) => p.name === "TEST-Vorname TEST-Nachname");
  expect(parteiNeu).toBeTruthy();
  expect(parteiNeu.eintritt).toBe("2026-07-01");
  expect(parteiNeu.reihenfolge).toBe(2);
  const mieter = await (await request.get("/api/miete/mieter", { params: { limit: 1000 } })).json();
  expect(mieter.some((m: { vorname: string; nachname: string }) => m.vorname === "TEST-Vorname" && m.nachname === "TEST-Nachname")).toBe(true);
});

test("Mieterdaten bearbeiten: Name einer Partei ändern, Vertragsseite zeigt den neuen Vollnamen", async ({ page, request }) => {
  const s = "MM3d";
  const { wohnung } = await testDatenAnlegen(request, s);
  const a = await (await request.post("/api/miete/mieter", { data: { vorname: "TEST", nachname: `${s}-Alt` } })).json();
  const v = await (await request.post("/api/miete/vertraege", {
    data: { einheit_id: wohnung.id, parteien: [{ mieter_id: a.id }], startdatum: "2026-01-01", erste_kondition: { kaltmiete: 500 } },
  })).json();

  await page.goto(`/vertraege/${v.id}`);
  const zeile = page.getByRole("row").filter({ hasText: `TEST ${s}-Alt` });
  await expect(zeile).toBeVisible();

  await zeile.getByRole("button", { name: "Mieterdaten bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: /Mieterdaten bearbeiten/ });
  await expect(dialog.getByText(/bereits abgelegte Dokumente bleiben unverändert/)).toBeVisible();
  await dialog.getByLabel("Nachname", { exact: true }).fill(`${s}-Neu`);
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog).toBeHidden({ timeout: 10_000 });

  await expect(page.getByRole("row").filter({ hasText: `TEST ${s}-Neu` })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: `TEST ${s}-Alt` })).toHaveCount(0);

  const neu = await (await request.get(`/api/miete/vertraege/${v.id}`)).json();
  expect(neu.parteien[0].name).toBe(`TEST ${s}-Neu`);
  const mieter = await (await request.get("/api/miete/mieter", { params: { limit: 1000 } })).json();
  expect(mieter.find((m: { id: number }) => m.id === a.id).nachname).toBe(`${s}-Neu`);
});
