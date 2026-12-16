import { chromium } from "playwright";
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
  await p.locator("input[type=file]").setInputFiles("samples/book.pdf");
  await click("رفع وفهرسة");
  await p.getByText(/2 مقطع · مفهرس/).waitFor({ timeout: 18000 });
  await click("المترجم");
  await p
    .locator("textarea")
    .first()
    .fill("Knowledge is the key to a better future.");
  await click("ترجمة");
  await p.getByText("مراجعة الترجمة").waitFor({ timeout: 120000 });
  console.log(await p.locator(".output textarea").inputValue());
  await click("اعتماد وحفظ في الذاكرة");
  await p.getByText("تم الاعتماد والحفظ في ذاكرة الترجمة").waitFor();
  await click("ذاكرة الترجمة");
  console.log(await p.locator("article").innerText());
} finally {
  await b.close();
}
