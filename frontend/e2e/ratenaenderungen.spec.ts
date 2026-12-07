import { expect, test } from "./fixtures";

test("Tilgungsaussetzung anlegen: Vorschau zeigt das neue Laufzeitende, die Plantabelle markiert die Monate", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Ratenänderung", adresse: "TEST-Adresse" } });
  expect(objekt.ok(), await objekt.text()).toBeTruthy();
  const { id } = await objekt.json();
  const dar = await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: id, kreditgeber: "TEST-Raten Bank", ursprungsbetrag: 100000, art: "annuitaet",
    zinssatz: 3, rate: 500, laufzeit_beginn: "2026-01-01",
  } });
  expect(dar.ok(), await dar.text()).toBeTruthy();

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Raten Bank/ }).click();
  const bereich = page.getByRole("region", { name: "Ratenänderungen", exact: true });
  await expect(bereich).toBeVisible();

  await bereich.getByRole("button", { name: "Tilgung aussetzen", exact: true }).click();
  const form = bereich.getByRole("form", { name: "Tilgung aussetzen" });
  await form.getByLabel(/Ab \(erster betroffener Ratentermin\)/).fill("2027-03-01");
  await form.getByLabel(/Bis \(letzter betroffener Ratentermin\)/).fill("2027-08-01");

  await form.getByRole("button", { name: "Vorschau" }).click();
  const vorschau = form.getByRole("region", { name: "Vorschau der Ratenänderung" });
  await expect(vorschau.getByText(/Rate danach: 500,00\s*€/)).toBeVisible();
  await expect(vorschau.getByText(/Laufzeitende neu: \d{2}\.\d{2}\.\d{4}/)).toBeVisible();

  await form.getByRole("button", { name: "Speichern" }).click();
  await expect(bereich.getByText(/Tilgung aussetzen · 01\.03\.2027 – 01\.08\.2027/)).toBeVisible();

  await expect(page.getByText("Tilgungsaussetzung 03/2027–08/2027")).toBeVisible();  // Plan-Hinweis im Darlehensdetail
  const plan = page.getByRole("region", { name: "Tilgungsplan", exact: true });
  await plan.getByRole("checkbox", { name: "monatlich" }).check();
  for (const monat of ["01.03.2027", "01.08.2027"]) {
    await expect(plan.getByRole("row").filter({ hasText: monat }).first()).toContainText("Tilgungsaussetzung");
  }
  await expect(plan.getByRole("row").filter({ hasText: "01.09.2027" }).first()).not.toContainText("Tilgungsaussetzung");
});

test("Ratenaussetzung: Vorschau zeigt zugeschlagene Zinsen, Planzeilen sind als Aussetzung markiert", async ({ page, request }) => {
  const objekt = await request.post("/api/immobilien/", { data: { name: "TEST-Ratenaussetzung", adresse: "TEST-Adresse" } });
  expect(objekt.ok(), await objekt.text()).toBeTruthy();
  const { id } = await objekt.json();
  const dar = await request.post("/api/finanzierung/darlehen", { data: {
    immobilie_id: id, kreditgeber: "TEST-Aussetz Bank", ursprungsbetrag: 100000, art: "annuitaet",
    zinssatz: 3, rate: 500, laufzeit_beginn: "2026-01-01",
  } });
  expect(dar.ok(), await dar.text()).toBeTruthy();

  await page.goto("/finanzierung");
  await page.getByRole("button", { name: /TEST-Aussetz Bank/ }).click();
  const bereich = page.getByRole("region", { name: "Ratenänderungen", exact: true });
  await bereich.getByRole("button", { name: "Raten aussetzen", exact: true }).click();
  const form = bereich.getByRole("form", { name: "Raten aussetzen" });
  await form.getByLabel(/Ab \(erster betroffener Ratentermin\)/).fill("2027-01-01");
  await form.getByLabel(/Bis \(letzter betroffener Ratentermin\)/).fill("2027-03-01");
  await form.getByLabel(/Rate danach/).fill("600,00");

  await form.getByRole("button", { name: "Vorschau" }).click();
  const vorschau = form.getByRole("region", { name: "Vorschau der Ratenänderung" });
  await expect(vorschau.getByText(/Rate danach: 600,00\s*€/)).toBeVisible();
  await expect(vorschau.getByText(/Zugeschlagene Zinsen: [\d.]+,\d{2}\s*€/)).toBeVisible();

  await form.getByRole("button", { name: "Speichern" }).click();
  await expect(bereich.getByText(/Raten aussetzen/)).toBeVisible();
  await expect(bereich).toContainText("01.01.2027");
  await expect(bereich).toContainText("01.03.2027");
  await expect(bereich).toContainText("600,00");

  const plan = page.getByRole("region", { name: "Tilgungsplan", exact: true });
  await plan.getByRole("checkbox", { name: "monatlich" }).check();
  for (const monat of ["01.01.2027", "01.03.2027"]) {
    await expect(plan.getByRole("row").filter({ hasText: monat }).first()).toContainText("Ratenaussetzung");
  }
});
