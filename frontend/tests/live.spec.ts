import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
test("real signup, chat, cart, approval, ordering and tracking", async ({
  page,
}, info) => {
  const email = "web-" + randomUUID() + "@example.com",
    password = randomUUID();
  await page.goto("/");
  await page
    .getByRole("button", { name: "New here? Create an account" })
    .click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "What sounds good today?" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-welcome.png",
    fullPage: true,
  });
  const mobile = info.project.name === "mobile";
  async function menu() {
    if (mobile)
      await page
        .getByRole("button", { name: "Open menu", exact: true })
        .click();
  }
  await menu();
  await page.getByRole("button", { name: "Your preferences" }).click();
  await page.getByLabel("Default budget").fill("1000");
  await page.getByLabel("Delivery address").fill("Test delivery address");
  await page.getByRole("button", { name: "Save preferences" }).click();
  if (mobile)
    await page.getByRole("button", { name: "Close menu", exact: true }).click();
  async function send(text: string) {
    await page.getByLabel("Message Genie").fill(text);
    await page
      .getByRole("button", { name: "Send message", exact: true })
      .click();
    await expect(page.getByText("Finding your next good bite…")).toBeHidden({
      timeout: 90000,
    });
  }
  await send("Recommend Mysore Masala Dosa from Chaat Hub 1");
  await expect(page.locator(".food-card").first()).toBeVisible();
  await send("Add the first option to my cart");
  if (mobile)
    await page.getByRole("button", { name: "Open cart", exact: true }).click();
  await expect(page.locator(".cart-item")).toHaveCount(1);
  if (mobile)
    await page.getByRole("button", { name: "Close cart", exact: true }).click();
  await send("Make it two");
  if (mobile)
    await page.getByRole("button", { name: "Open cart", exact: true }).click();
  await expect(page.locator(".quantity span")).toHaveText("2");
  await page.getByRole("button", { name: /Decrease / }).click();
  await expect(page.locator(".quantity span")).toHaveText("1");
  await page.getByRole("button", { name: "Review order", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Pending approval" }),
  ).toBeVisible({ timeout: 90000 });
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Pending approval" }),
  ).toHaveCount(0, { timeout: 30000 });
  await send("Preview my order for checkout");
  await expect(
    page.getByRole("region", { name: "Pending approval" }),
  ).toBeVisible({ timeout: 90000 });
  await page.screenshot({
    path: "test-results/" + info.project.name + "-approval.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: /Approve ₹/ }).click();
  await expect(page.getByText("Finding your next good bite…")).toBeHidden({
    timeout: 30000,
  });
  await menu();
  await page.getByRole("button", { name: /Your orders/ }).click();
  await expect(page.locator(".order-card")).toHaveCount(1);
  await expect(page.locator(".order-card .badge")).toContainText(
    /placed|accepted/,
  );
  await page.screenshot({
    path: "test-results/" + info.project.name + "-orders.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Cancel order", exact: true }).click();
  await page
    .getByRole("button", { name: "Confirm cancellation", exact: true })
    .click();
  await expect(page.locator(".order-card .badge")).toHaveText("cancelled");
  await menu();
  await page.getByRole("button", { name: "Log out", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "What sounds good today?" }),
  ).toBeVisible();
  await menu();
  await page.getByRole("button", { name: /Conversation 1/ }).click();
  await expect(page.locator(".message.assistant")).not.toHaveCount(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeVisible();
});

test("budget and high-value approvals remain separate", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("button", { name: "New here? Create an account" })
    .click();
  await page
    .getByLabel("Email", { exact: true })
    .fill("web-" + randomUUID() + "@example.com");
  await page.getByLabel("Password", { exact: true }).fill(randomUUID());
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await expect(page.locator(".welcome")).toBeVisible();
  const mobile = await page
    .getByRole("button", { name: "Open menu", exact: true })
    .isVisible();
  if (mobile)
    await page.getByRole("button", { name: "Open menu", exact: true }).click();
  await page.getByRole("button", { name: "Your preferences" }).click();
  await page.getByLabel("Default budget").fill("100");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  if (mobile)
    await page.getByRole("button", { name: "Close menu", exact: true }).click();
  await page
    .getByLabel("Message Genie")
    .fill("Order seven Mysore Masala Dosa from Chaat Hub 1");
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  const approval = page.getByRole("region", { name: "Pending approval" });
  await expect(approval.getByRole("heading")).toHaveText("budget override", {
    timeout: 90000,
  });
  await approval.getByRole("button", { name: /Approve/ }).click();
  await expect(page.getByText("Finding your next good bite…")).toBeHidden({
    timeout: 30000,
  });
  if (!(await approval.isVisible())) {
    await page
      .getByLabel("Message Genie")
      .fill("Preview my order for checkout");
    await page
      .getByRole("button", { name: "Send message", exact: true })
      .click();
  }
  await expect(approval.getByRole("heading")).toHaveText("place order", {
    timeout: 30000,
  });
  await approval.getByRole("button", { name: /Approve/ }).click();
  await expect(approval.getByRole("heading")).toHaveText("high value order", {
    timeout: 30000,
  });
  await approval.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(approval).toHaveCount(0);
  if (mobile)
    await page.getByRole("button", { name: "Open cart", exact: true }).click();
  await page.getByRole("button", { name: /Remove Mysore/ }).click();
  await expect(page.locator(".cart-item")).toHaveCount(0);
  if (mobile)
    await page.getByRole("button", { name: "Close cart", exact: true }).click();
  // Forward to the real backend with an invalid credential. No response is mocked.
  await page.route("**/api/chat/conversations/**/messages", (route) =>
    route.continue({
      headers: {
        ...route.request().headers(),
        authorization: "Bearer invalid",
      },
    }),
  );
  await page.getByLabel("Message Genie").fill("Show my cart");
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("session has expired");
});
