import { expect, test } from "./fixtures";

test("Admin pflegt Teilvaluten nach und sieht sie getrennt von der Tilgung", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Teilvaluta", adresse: "TEST-Adresse" } });
  expect(objekt.ok(), await objekt.text()).toBeTruthy();
  const { id } = await objekt.json();
  const dar = await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: id, kreditgeber: "TEST-Teilvaluta Bank", ursprungsbetrag: 200000, art: "annuitaet",
    zinssatz: 4, rate: 800, laufzeit_beginn: "2026-01-15", erste_rate_am: "2026-02-15",
  } });
  expect(dar.ok(), await dar.text()).toBeTruthy();

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Teilvaluta Bank/ }).click();
  const auszahlungen = page.getByRole("region", { name: "Auszahlungen", exact: true });
  await expect(auszahlungen.getByText(/einmaligen Vollauszahlung/)).toBeVisible();
  const erfassen = auszahlungen.getByRole("button", { name: "Auszahlung erfassen" });

  await erfassen.click();
  let dialog = page.getByRole("dialog", { name: "Auszahlung erfassen" });
  await dialog.getByLabel("Valutadatum").fill("2026-01-15");
  await dialog.getByLabel("Auszahlungsbetrag (€)").fill("120000,00");
  await dialog.getByRole("button", { name: "Auszahlung speichern" }).click();
  await expect(auszahlungen).toContainText(/Ausgezahlt\s+120\.000,00\s*€\s+von\s+200\.000,00/);

  await erfassen.click();
  dialog = page.getByRole("dialog", { name: "Auszahlung erfassen" });
  await dialog.getByLabel("Valutadatum").fill("2026-07-15");
  await dialog.getByLabel("Auszahlungsbetrag (€)").fill("80000,01");
  await dialog.getByRole("button", { name: "Auszahlung speichern" }).click();
  await expect(dialog.getByText(/übersteigen den Darlehensbetrag/)).toBeVisible();
  await expect(dialog.getByLabel("Auszahlungsbetrag (€)")).toHaveValue("80000,01");
  await dialog.getByLabel("Auszahlungsbetrag (€)").fill("79999,00");
  await dialog.getByRole("button", { name: "Auszahlung speichern" }).click();
  const zweite = auszahlungen.getByRole("listitem").filter({ hasText: "15.07.2026" });
  await zweite.getByRole("button", { name: "Bearbeiten" }).click();
  dialog = page.getByRole("dialog", { name: "Auszahlung bearbeiten" });
  await dialog.getByLabel("Auszahlungsbetrag (€)").fill("80000,00");
  await dialog.getByRole("button", { name: "Auszahlung speichern" }).click();
  await expect(auszahlungen).toContainText(/Ausgezahlt\s+200\.000,00\s*€\s+von\s+200\.000,00/);

  const plan = page.getByRole("region", { name: "Tilgungsplan", exact: true });
  const jahr = plan.getByRole("row").filter({ has: page.getByRole("cell", { name: "2026", exact: true }) });
  await expect(jahr.getByRole("cell").nth(4)).toHaveText("200.000,00");
  await expect(jahr.getByRole("cell").nth(2)).toHaveText("3.131,81");
  await plan.getByRole("checkbox", { name: "monatlich" }).check();
  const juli = plan.getByRole("row").filter({ hasText: "15.07.2026" });
  await expect(juli.nth(0)).toContainText("117.579,92");
  await expect(juli.nth(1)).toContainText("Auszahlung");
  await expect(juli.nth(1)).toContainText("197.579,92");
  await expect(plan.getByRole("row").filter({ hasText: "15.08.2026" })).toContainText("197.438,52");

  await zweite.getByRole("button", { name: "Löschen", exact: true }).click();
  await page.getByRole("dialog", { name: "Auszahlung löschen" }).getByRole("button", { name: "Auszahlung löschen" }).click();
  await expect(zweite).toHaveCount(0);
  await auszahlungen.getByRole("button", { name: "Löschen", exact: true }).click();
  const letzte = page.getByRole("dialog", { name: "Auszahlung löschen" });
  await expect(letzte.getByText(/einmaligen Vollauszahlung/)).toBeVisible();
  await letzte.getByRole("button", { name: "Auszahlung löschen" }).click();
  await expect(auszahlungen.getByText(/Keine Auszahlungen erfasst/)).toBeVisible();
  await expect(plan.getByRole("columnheader", { name: "Auszahlung", exact: true })).toHaveCount(0);
});
