// Einstellungen: Seite mit Reitern; ohne Geheimnisschlüssel erklärt die Datensicherung die Einrichtung.
import { expect, test } from "./fixtures";

test("Einstellungen erreichbar, Datensicherung und System", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Datensicherung noch nicht eingerichtet")).toBeVisible();
  await expect(page.getByRole("link", { name: /Datensicherung\s*fehlt/ })).toBeVisible();
  await page.getByRole("link", { name: "Einstellungen → Datensicherung" }).click();
  await expect(page.getByRole("heading", { name: "Einstellungen" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Datensicherung" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("VERMETRIS_GEHEIM_SCHLUESSEL").first()).toBeVisible();
  await page.getByRole("tab", { name: "System" }).click();
  await expect(page.getByText("Datenbankstand (Migration)")).toBeVisible();
  await page.getByRole("tab", { name: "Darstellung" }).click();
  await expect(page.getByLabel("Thema")).toHaveValue("hell");
  await expect(page.getByLabel("Dichte")).toHaveValue("standard");
  await expect(page.getByLabel("Seitenleiste")).toHaveValue("breit");
  await expect(page.getByRole("link", { name: "Design-System ansehen" })).toHaveCount(0);  // nur im Entwicklungsbuild
});
