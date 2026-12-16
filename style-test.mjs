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
const b = await chromium.launch(opts);
try {
  const p = await b.newPage();
  p.on("pageerror", console.error);
  await p.goto(process.env.TEST_URL || "http://127.0.0.1:8000", {
    waitUntil: "networkidle",
  });
  const click = (s) =>
    p.getByText(s, { exact: true }).first().click({ timeout: 6000 });
  await click("مكتبتي");
  await click("رفع كتاب");
  await p.locator("input[type=file]").setInputFiles("samples/style-ar.txt");
  await click("رفع وفهرسة");
  await p.locator(".bookstyle summary").waitFor({ timeout: 20000 });
  await click("ترجمة الكتب");
  const toggle = p.getByRole("switch");
  assert.equal(await toggle.getAttribute("aria-checked"), "true");
  await p.locator(".stylelink summary").click();
  assert.match(await p.locator(".stylelink").innerText(), /ومع ذلك/);
  await p
    .locator(".volumes input[type=file]")
    .setInputFiles("samples/style-en.txt");
  await click("بدء ترجمة الكتاب");
  await p
    .getByText("دليل الصياغة المُرسل لهذا المقطع")
    .waitFor({ timeout: 130000 });
  const result = await p.locator(".stylelink").last().innerText();
  console.log(result);
  assert.match(result, /ومع ذلك/);
  assert.doesNotMatch(result, /ومن ثمّ/);
} finally {
  await b.close();
}
