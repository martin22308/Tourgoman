import { chromium } from "playwright";
import assert from "node:assert/strict";
const opts = {};
if (process.env.CHROMIUM_MODULE) {
  const { default: c } = await import(process.env.CHROMIUM_MODULE);
  Object.assign(opts, {
    args: c.args,
    executablePath: await c.executablePath(),
  });
}
const browser = await chromium.launch(opts);
try {
  const p = await browser.newPage({ viewport: { width: 1360, height: 940 } });
  p.on("pageerror", console.error);
  await p.goto(process.env.TEST_URL || "http://127.0.0.1:8000", {
    waitUntil: "networkidle",
  });
  const toggle = p.getByRole("switch", { name: "لاهوت مسيحي" });
  await toggle.click();
  await p
    .locator("textarea")
    .first()
    .fill("The Word became flesh (John 1:14).");
  await p.locator(".translate").click();
  await p.locator(".faithReview").waitFor({ timeout: 10000 });
  assert.equal(
    await p.locator(".output textarea").inputValue(),
    "الكلمة صار جسدًا (يوحنا 1:14).",
  );
  await p.screenshot({ path: "/tmp/bible-desktop.jpg", fullPage: true });
  await p.setViewportSize({ width: 390, height: 880 });
  await p.waitForTimeout(350);
  await p.screenshot({ path: "/tmp/bible-mobile.jpg", fullPage: true });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth === innerWidth),
  );
  await p.setViewportSize({ width: 1360, height: 940 });
  await p.getByText("ترجمة الكتب", { exact: true }).first().click();
  assert.equal(await toggle.getAttribute("aria-checked"), "true");
  console.log("OK");
} finally {
  await browser.close();
}
