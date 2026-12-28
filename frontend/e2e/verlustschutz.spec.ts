// „Zurück“ (auch als Trackpad-Geste) darf Eingaben in einem offenen Dialog nicht stillschweigend verwerfen.
import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";

/** Übersicht → Ausgaben → Dialog „Ausgabe erfassen“ mit einer Eingabe. */
async function dialogMitEingabe(page: Page) {
  await page.goto("/");
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Ausgaben", exact: true }).click();
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Ausgabe erfassen" });
  await dialog.getByLabel("Lieferant", { exact: true }).fill("TEST-Lieferant");
  return dialog;
}

// history.back() statt page.goBack(): Letzteres wartet auf eine Navigation, die hier angehalten wird.
const zurueck = (page: Page) => page.evaluate(() => window.history.back());

test("Zurück bei offenem Dialog fragt nach und behält die Eingaben", async ({ page }) => {
  const dialog = await dialogMitEingabe(page);
  const frage = page.getByRole("dialog", { name: "Seite verlassen?" });
  // Mehrfach: Nach dem Abbrechen muss die nächste Geste wieder angehalten werden.
  for (const weiter of ["Knopf", "Esc"]) {
    await zurueck(page);
    await expect(frage).toContainText("„Ausgabe erfassen“ ist noch offen");
    if (weiter === "Knopf") await frage.getByRole("button", { name: "Weiter bearbeiten" }).click();
    else await page.keyboard.press("Escape");
    await expect(frage).toBeHidden();
    await expect(page).toHaveURL(/\/ausgaben/);
    await expect(dialog.getByLabel("Lieferant", { exact: true })).toHaveValue("TEST-Lieferant");
  }
  await zurueck(page);
  await frage.getByRole("button", { name: "Verwerfen und verlassen" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("Zurück ohne offenen Dialog fragt nicht nach", async ({ page }) => {
  const dialog = await dialogMitEingabe(page);
  await dialog.getByRole("button", { name: "Dialog schließen" }).click();
  await expect(dialog).toBeHidden();
  await zurueck(page);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("Verwerfen schließt den Dialog auch, wenn die Seite dieselbe bleibt", async ({ page }) => {
  await page.goto("/ausgaben");
  // Zweiter Verlaufseintrag derselben Seite
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "Ausgaben", exact: true }).click();
  await page.evaluate(() => {
    window.history.pushState({ ...window.history.state, idx: window.history.state.idx + 1, key: "test" }, "", "/ausgaben?suche=TEST");
    window.dispatchEvent(new PopStateEvent("popstate", { state: window.history.state }));
  });
  await page.getByRole("button", { name: "Ausgabe erfassen", exact: true }).click();
  await zurueck(page);
  await page.getByRole("dialog", { name: "Seite verlassen?" }).getByRole("button", { name: "Verwerfen und verlassen" }).click();
  await expect(page).toHaveURL(/\/ausgaben$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("Neuladen bei offenem Dialog löst die Warnung des Browsers aus", async ({ page }) => {
  const dialog = await dialogMitEingabe(page);
  const warnung = page.waitForEvent("dialog");
  void page.evaluate(() => window.location.reload());
  const browserfrage = await warnung;
  expect(browserfrage.type()).toBe("beforeunload");
  await browserfrage.dismiss();
  await expect(dialog.getByLabel("Lieferant", { exact: true })).toHaveValue("TEST-Lieferant");
});
