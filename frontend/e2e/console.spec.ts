import { expect, test } from "@playwright/test";

test("la landing abre la consola y el historial filtra", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Prueba tus agentes");
  await page.goto("/app/runs");
  await expect(page.getByRole("navigation", { name: "breadcrumb" })).toContainText("Ejecuciones");
  await expect(page.getByRole("main").getByRole("combobox", { name: "Agente" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Modo" })).toBeVisible();
  await expect(page.getByLabel("Desde")).toBeVisible();
  await page.getByRole("button", { name: "Plegar menú" }).click();
  await expect(page.getByRole("button", { name: "Desplegar menú" })).toBeVisible();
});
