// Einheit oder ganzes Objekt: bewusste Wahl bei Eigentumswohnungen und gesammeltes Zuordnen vorhandener Ausgaben.
import { expect, test } from "./fixtures";

test("Ausgaben: Einheit bewusst wählen und vorhandene Ausgaben gesammelt zuordnen", async ({ page, request }) => {
  const name = `TEST-AE-${Date.now()}`;
  const post = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const weg = await post("/api/immobilien/", { name: `${name} WEG`, adresse: "TEST-Weg 1" });
  const einzel = await post("/api/immobilien/", { name: `${name} Einzelwohnung`, adresse: "TEST-Weg 2" });
  const we = [];
  for (const i of [1, 2]) we.push(await post("/api/einheiten/", { immobilie_id: weg.id, typ: "Wohnung", bezeichnung: `${name} WE ${i}`, mea_zaehler: 100, mea_nenner: 1000 }));
  const einzige = await post("/api/einheiten/", { immobilie_id: einzel.id, typ: "Wohnung", bezeichnung: `${name} WE A` });
  for (const lieferant of ["Maler", "Dachdecker", "Klempner"]) await post("/api/ausgaben", {
    immobilie_id: weg.id, datum: "2026-03-01", bezahlt_am: "2026-03-02", lieferant: `${name} ${lieferant}`,
    positionen: [{ kategorie: "instandhaltung", betrag: 100 }] });

  await page.goto("/ausgaben");
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  const einheit = dialog.getByLabel("Einheit", { exact: true });
  await expect(einheit).toBeDisabled();
  // Einzige Einheit ist vorbelegt, bei Eigentumswohnungen bleibt die Wahl offen
  await dialog.getByLabel("Objekt", { exact: true }).selectOption(String(einzel.id));
  await expect(einheit).toHaveValue(String(einzige.id));
  await dialog.getByLabel("Objekt", { exact: true }).selectOption(String(weg.id));
  await expect(einheit).toHaveValue("");
  await expect(dialog.getByText("Bitte die Einheit oder das ganze Objekt wählen.")).toBeVisible();
  await einheit.selectOption("objekt");
  await expect(dialog.getByText("Bitte die Einheit oder das ganze Objekt wählen.")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Abbrechen", exact: true }).click();

  await page.getByLabel("nur ohne Einheit").check();
  await expect(page.getByText("Wähle oben ein Objekt")).toBeVisible();
  await page.getByLabel("Objekt filtern").selectOption(String(weg.id));
  const zeile = (lieferant: string) => page.getByRole("row").filter({ hasText: `${name} ${lieferant}` });
  await zeile("Maler").getByRole("checkbox").check();
  await zeile("Klempner").getByRole("checkbox").check();
  await expect(page.getByRole("button", { name: "2 Ausgaben zuordnen" })).toBeDisabled();
  await page.getByLabel("Zur Einheit").selectOption(String(we[1].id));
  if (process.env.BILD) await page.screenshot({ path: process.env.BILD });
  await page.getByRole("button", { name: "2 Ausgaben zuordnen" }).click();
  await expect(page.getByText("2 Ausgaben zugeordnet.")).toBeVisible();
  await expect(zeile("Maler")).toHaveCount(0);
  await expect(zeile("Dachdecker")).toBeVisible();
  await page.getByLabel("nur ohne Einheit").uncheck();
  await expect(zeile("Klempner")).toContainText(`${name} WE 2`);
  await expect(zeile("Dachdecker")).toContainText("ganzes Objekt");
});
