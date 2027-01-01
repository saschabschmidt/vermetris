import { expect, test } from "./fixtures";

test("Wohnungsgeberbestätigung: Vorbelegung prüfen, Kind ergänzen, PDF herunterladen", async ({ page, request }) => {
  const anlegen = async (pfad: string, data: object) => {
    const r = await request.post(`/api${pfad}`, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return (await r.json()).id as number;
  };
  const objekt = await anlegen("/immobilien/", { name: "TEST-Haus Wohnungsgeber", adresse: "TEST-Straße 12, 12345 TESTstadt" });
  const einheit = await anlegen("/einheiten/", { immobilie_id: objekt, typ: "Wohnung", bezeichnung: "TEST-WE WG", nummer_im_haus: "12" });
  const person = await anlegen("/eigentum/eigentuemer", { name: "TEST-Vermieter", typ: "natuerliche_person", kontakt: "TEST-Weg 2\n12345 TESTstadt" });
  const anteil = await request.post("/api/eigentum/anteile", { data: { eigentuemer_id: person, einheit_ids: [einheit], anteil: "1", gueltig_ab: "2020-01-01" } });
  expect(anteil.ok(), await anteil.text()).toBeTruthy();
  const anna = await anlegen("/miete/mieter", { vorname: "Anna", nachname: "TEST-Einzug" });
  const ben = await anlegen("/miete/mieter", { vorname: "Ben", nachname: "TEST-Einzug" });
  const vertrag = await anlegen("/miete/vertraege", { einheit_id: einheit, startdatum: "2026-02-01", parteien: [{ mieter_id: anna }, { mieter_id: ben, eintritt: "2026-06-15" }] });

  await page.goto(`/vertraege/${vertrag}`);
  await page.getByRole("button", { name: "Wohnungsgeberbestätigung" }).click();
  const dialog = page.getByRole("dialog", { name: "Wohnungsgeberbestätigung" });
  // Zuletzt eingezogen ist Ben; für Anna gilt der Vertragsbeginn.
  await expect(dialog.getByLabel("Tag des Einzugs")).toHaveValue("2026-06-15");
  await dialog.getByLabel("Bestätigung für").selectOption({ label: "01.02.2026: Anna TEST-Einzug" });
  await expect(dialog.getByLabel("Tag des Einzugs")).toHaveValue("2026-02-01");
  const personen = dialog.getByLabel("Eingezogene Personen");
  await expect(personen).toHaveValue("Anna TEST-Einzug");
  await expect(dialog.getByLabel("Wohnungsgeber", { exact: true })).toHaveValue("TEST-Vermieter");
  await expect(dialog.getByLabel("Lage im Haus (optional)")).toHaveValue("Wohnung 12");

  await personen.fill("");
  await dialog.getByRole("button", { name: "PDF herunterladen" }).click();
  await expect(dialog.getByText("Mindestens eine Person ist nötig")).toBeVisible();

  await personen.fill("Anna TEST-Einzug\nKind TEST-Einzug");
  await expect(dialog.getByText("Mindestens eine Person ist nötig")).toBeHidden();
  await dialog.getByLabel("Der Wohnungsgeber ist auch Eigentümer der Wohnung").uncheck();
  await dialog.getByLabel("Name des Eigentümers").fill("TEST-Eigentümer");
  const [anfrage, download] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/wohnungsgeberbestaetigung.pdf")),
    page.waitForEvent("download"),
    dialog.getByRole("button", { name: "PDF herunterladen" }).click(),
  ]);
  expect(anfrage.postDataJSON()).toMatchObject({ einzug: "2026-02-01", personen: ["Anna TEST-Einzug", "Kind TEST-Einzug"], eigentuemer: "TEST-Eigentümer" });
  expect(download.suggestedFilename()).toBe(`wohnungsgeberbestaetigung_vertrag_${vertrag}.pdf`);
  await expect(dialog).toBeHidden();
});
