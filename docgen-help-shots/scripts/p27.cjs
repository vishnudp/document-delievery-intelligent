const L = require("./lib.cjs");
(async () => {
  const p = await L.page(null, { width: 1300, height: 560 }, 1);
  await p.goto("http://localhost:5192/public/asha-digital/learning-portal/", { waitUntil: "networkidle" }); await p.waitForTimeout(2000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/12f-public.png" }); console.log(p.url(), (await p.locator("body").innerText()).slice(0, 300));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
