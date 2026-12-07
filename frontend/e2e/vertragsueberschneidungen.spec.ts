import type { APIRequestContext } from "@playwright/test";
import { expect, test } from "./fixtures";

async function stamm(request: APIRequestContext, name: string) {
  const objekt = await request.post("/api/immobilien/", { data: { name, adresse: `TEST-Adresse ${name}` } });
  expect(objekt.ok()).toBeTruthy();
  const einheit = await request.post("/api/einheiten/", { data: { immobilie_id: (await objekt.json()).id, typ: "Wohnung", bezeichnung: name } });
  expect(einheit.ok()).toBeTruthy();
  const mieter = await request.post("/api/miete/mieter", { data: { vorname: "TEST-Mieter", nachname: name } });
  expect(mieter.ok()).toBeTruthy();
  return { einheit_id: (await einheit.json()).id as number, mieter_id: (await mieter.json()).id as number };
}

async function vertraege(request: APIRequestContext, basis: Awaited<ReturnType<typeof stamm>>) {
  const alt = await request.post("/api/miete/vertraege", { data: { ...basis, startdatum: "2026-01-01", enddatum: "2026-06-30" } });
  expect(alt.status()).toBe(201);
  const neu = await request.post("/api/miete/vertraege", { data: { ...basis, startdatum: "2026-07-01" } });
  expect(neu.status()).toBe(201);
  return [(await alt.json()).id as number, (await neu.json()).id as number];
}

test("Vertragsmaske zeigt Überschneidungen beim Anlegen und Bearbeiten", async ({ page, request }) => {
  const name = "TEST-Vertragsüberschneidung-Speichern";
  const basis = await stamm(request, name);
  const [alt, neu] = await vertraege(request, basis);
  const meldung = `Die Einheit „${name}“ ist am 30.06.2026 bereits durch Mietvertrag #${alt} belegt.`;

  const pruefliste = page.waitForResponse("**/api/miete/vertraege/ueberschneidungen");
  await page.goto("/vertraege");
  expect(await (await pruefliste).json()).toEqual([]);
  await expect(page.getByRole("region", { name: "Vertragsüberschneidungen prüfen" })).toHaveCount(0);

  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();
  await page.getByLabel("Objekt", { exact: true }).selectOption({ label: name });
  await page.getByLabel("Einheit", { exact: true }).selectOption(String(basis.einheit_id));
  await page.getByRole("radio", { name: "Bestehender Mieter" }).check();
  await page.getByRole("combobox", { name: "Mieter", exact: true }).selectOption(String(basis.mieter_id));
  await page.getByLabel("Beginn", { exact: true }).fill("2026-06-30");
  await page.getByLabel("Ende", { exact: true }).fill("2026-06-30");
  await page.getByLabel("Kaltmiete (€)", { exact: true }).fill("520");
  await page.getByRole("button", { name: "Mietvertrag anlegen" }).click();
  await expect(page.getByRole("alert").filter({ hasText: meldung })).toBeVisible();

  await page.goto(`/vertraege/${neu}`);
  await page.getByRole("button", { name: "Vertrag bearbeiten" }).click();
  const dialog = page.getByRole("dialog", { name: "Vertrag bearbeiten" });
  await dialog.getByLabel("Beginn", { exact: true }).fill("2026-06-30");
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await expect(dialog.getByRole("alert")).toContainText(meldung);
});

for (const thema of ["hell", "dunkel"] as const) {
  test(`Bestandskonflikte mit Tastatur öffnen (${thema})`, async ({ page, request }) => {
    const name = `TEST-Vertragsüberschneidung-Prüfliste-${thema}`;
    const basis = await stamm(request, name);
    const [alt, neu] = await vertraege(request, basis);
    // Bestandskonflikte werden im Backend mit realen Altverträgen geprüft.
    await page.route("**/api/miete/vertraege/ueberschneidungen", (route) => route.fulfill({ json: [{
      einheit_id: basis.einheit_id, einheit_bezeichnung: name, vertrag_ids: [alt, neu],
      von: "2026-07-01", bis: "2026-07-15",
    }] }));
    await page.addInitScript((t) => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/vertraege");
    const panel = page.getByRole("region", { name: "Vertragsüberschneidungen prüfen" });
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    await expect(panel).toContainText(name);
    await expect(panel).toContainText("01.07.2026 bis 15.07.2026");
    const ersterLink = panel.getByRole("link", { name: `Vertrag #${alt}`, exact: true });
    await expect(ersterLink).toHaveAttribute("href", `/vertraege/${alt}`);
    await ersterLink.focus();
    await page.keyboard.press("Tab");
    await expect(panel.getByRole("link", { name: `Vertrag #${neu}`, exact: true })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/vertraege/${neu}$`));
  });
}
