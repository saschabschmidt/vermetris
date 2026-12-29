// Wer speichert, während eine Liste noch zum ersten Mal lädt, sieht den neuen Eintrag trotzdem,
// und die Grafiken der Seite rechnen danach mit den neuen Daten.
import { expect, reiterOeffnen, test } from "./fixtures";

test("Darlehen erscheint auch, wenn die Liste beim Speichern noch lädt; Restschuldverlauf zieht nach", async ({ page, request }) => {
  const name = "TEST Ladehaus";
  expect((await request.post("/api/immobilien/", { data: { name, adresse: "Testweg 2" } })).ok()).toBeTruthy();

  // Die erste Antwort der Liste (Stand vor dem Speichern) kommt erst nach dem Speichern an.
  let freigeben = () => {};
  const gespeichert = new Promise<void>((fertig) => { freigeben = fertig; });
  let erste = true;
  await page.route(/\/api\/finanzierung\/darlehen(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET" || !erste) return route.continue();
    erste = false;
    const antwort = await route.fetch();
    await gespeichert;
    await route.fulfill({ response: antwort }).catch(() => undefined); // Anfrage kann schon verworfen sein
  });
  await page.goto("/finanzierung?reiter=verlauf");
  const verlauf = page.locator("section").filter({ has: page.getByRole("heading", { name: "Restschuldverlauf", exact: true }) }).last();
  await expect(verlauf.getByText("Wird geladen")).toHaveCount(0);

  await reiterOeffnen(page, "Darlehen");
  await page.getByRole("button", { name: "Darlehen anlegen" }).first().click();
  const formular = page.getByRole("form", { name: "Darlehen anlegen" });
  await formular.getByLabel("Objekt", { exact: true }).selectOption({ label: name });
  await formular.getByLabel("Kreditgeber", { exact: true }).fill("Testbank Ladezeit");
  await formular.getByLabel("Darlehensbetrag (€)").fill("50000");
  await formular.getByLabel("Zinssatz (% p. a.)").fill("3");
  await formular.getByLabel("Rate je Monat (€)").fill("400");
  await formular.getByLabel("Auszahlung", { exact: true }).fill("2025-01-01");
  const antwort = page.waitForResponse((r) => r.url().endsWith("/api/finanzierung/darlehen") && r.request().method() === "POST");
  await formular.getByRole("button", { name: "Anlegen" }).click();
  expect((await antwort).ok()).toBeTruthy();
  await page.waitForTimeout(300);
  freigeben();
  await expect(page.getByRole("region", { name: "Tilgungsplan der Bank" })).toBeVisible();
  await reiterOeffnen(page, "Verlauf");
  // Der Name steht im Diagramm als Titel (Hinweis beim Zeigen), deshalb nicht „sichtbar“.
  await expect(verlauf.getByText(/Testbank Ladezeit/).first()).toBeAttached();
});

test("Grafik in einem verlassenen Reiter zeigt nach dem Speichern den neuen Stand, auch wenn sie noch lud", async ({ page, request }) => {
  const name = "TEST Ladereiter";
  const objekt = await (await request.post("/api/immobilien/", { data: { name, adresse: "Testweg 3" } })).json();

  // Die erste Antwort für die Grafik entsteht vor dem Speichern und kommt erst danach an.
  let freigeben = () => {};
  const gespeichert = new Promise<void>((fertig) => { freigeben = fertig; });
  let angehalten = () => {};
  const unterwegs = new Promise<void>((fertig) => { angehalten = fertig; });
  let erste = true;
  await page.route(/\/api\/analytics\/finanzierung(\?.*)?$/, async (route) => {
    if (!erste) return route.continue();
    erste = false;
    const antwort = await route.fetch();
    angehalten();
    await gespeichert;
    await route.fulfill({ response: antwort }).catch(() => undefined);
  });
  await page.goto("/finanzierung?reiter=verlauf");
  await unterwegs;
  await reiterOeffnen(page, "Darlehen");
  await page.getByRole("button", { name: "Darlehen anlegen" }).first().click();
  const formular = page.getByRole("form", { name: "Darlehen anlegen" });
  await formular.getByLabel("Objekt", { exact: true }).selectOption(String(objekt.id));
  await formular.getByLabel("Kreditgeber", { exact: true }).fill("Testbank Ladereiter");
  await formular.getByLabel("Darlehensbetrag (€)").fill("50000");
  await formular.getByLabel("Zinssatz (% p. a.)").fill("3");
  await formular.getByLabel("Rate je Monat (€)").fill("400");
  await formular.getByLabel("Auszahlung", { exact: true }).fill("2025-01-01");
  await formular.getByRole("button", { name: "Anlegen" }).click();
  await expect(page.getByRole("region", { name: "Tilgungsplan der Bank" })).toBeVisible();
  freigeben();
  await page.waitForTimeout(300);
  await reiterOeffnen(page, "Verlauf");
  const verlauf = page.locator("section").filter({ has: page.getByRole("heading", { name: "Restschuldverlauf", exact: true }) }).last();
  await expect(verlauf.getByText(/Testbank Ladereiter/).first()).toBeAttached();
});
