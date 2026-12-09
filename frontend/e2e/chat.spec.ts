import { expect, test } from "@playwright/test";

test("une question reçoit une réponse sourcée, et la source s'ouvre", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Question").fill("What's our refund policy?");
  await page.getByRole("button", { name: "Envoyer" }).click();

  const answer = page.getByTestId("answer");
  await expect(answer).toBeVisible({ timeout: 150_000 });
  await expect(answer).not.toContainText("NOT_FOUND");

  await page.getByTestId("citation-1").first().click();
  const panel = page.getByTestId("source-panel");
  await expect(panel).toContainText("Nordivia Refund Policy");
  await expect(panel).toContainText("page");
  await page.screenshot({ path: "e2e/resultats/chat-source.png", fullPage: true });
});

test("une question hors documents est refusée sans citation", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Question").fill("Who won the 2018 World Cup?");
  await page.getByRole("button", { name: "Envoyer" }).click();

  await expect(page.getByTestId("answer")).toContainText("couldn't find", { timeout: 150_000 });
  await expect(page.locator("[data-testid^=citation-]")).toHaveCount(0);
});

test("la page documents liste le corpus et filtre par titre", async ({ page }) => {
  await page.goto("/documents");
  await expect(page.getByText(/\d+ document\(s\)/)).toBeVisible();
  await page.getByLabel("Filtrer par titre").fill("refund");
  await expect(page.getByRole("link", { name: "Nordivia Refund Policy" })).toBeVisible();
  await page.screenshot({ path: "e2e/resultats/documents.png", fullPage: true });
});
