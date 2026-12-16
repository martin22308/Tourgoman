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
  const p = await b.newPage({ viewport: { width: 1360, height: 920 } });
  if(process.env.NO_COOKIES) await p.route('**/auth/guest', async route=>{const response=await route.fetch();const headers=response.headers();delete headers['set-cookie'];await p.context().clearCookies();await route.fulfill({response,headers})});
  p.on("pageerror", console.error);
  p.on("response", (r) => {
    if (r.status() > 401) console.warn(r.status(), r.url());
  });
  await p.goto(process.env.TEST_URL || "http://127.0.0.1:8000", {
    waitUntil: "networkidle",
  });
  await p.screenshot({ path: "/tmp/start.png" });
  await p.getByText("ترجمة كتاب كامل", { exact: true }).click();
  await p.screenshot({ path: "/tmp/upload.png" });
  await p
    .locator(".volumes input[type=file]")
    .setInputFiles("samples/English.pdf");
  await p.getByText("بدء ترجمة الكتاب", { exact: true }).click();
  await p.locator(".vreader").waitFor();
  await p.getByText("DOCX", { exact: true }).waitFor({ timeout: 180000 });
  console.log(
    "page1",
    await p.locator(".vreader textarea").last().inputValue(),
  );
  await p.getByTitle("التالي").click();
  await p.waitForTimeout(500);
  console.log(
    "page2",
    await p.locator(".vreader textarea").last().inputValue(),
  );
  await p.screenshot({ path: "/tmp/result.png" });
  const [d] = await Promise.all([
    p.waitForEvent("download"),
    p.getByText("DOCX", { exact: true }).click(),
  ]);
  await d.saveAs("/tmp/download.docx");
} finally {
  await b.close();
}
