const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1300, height: 860 }, 1);
  await L.go(p, "organisation/general", 3000, "main");
  await p.locator("main input[type=text], main input:not([type])").nth(1).fill("asha-digital"); await p.locator("main button", { hasText: /^Save$/ }).click(); await p.waitForTimeout(2500);
  await L.go(p, "platform/organisations", 3000, "main");
  await p.locator("main button", { hasText: "Add organisation" }).click(); await p.waitForTimeout(1500);
  console.log(await p.evaluate(() => { const d = document.querySelector("dialog[open], [role=dialog]") || document.querySelector("main"); return d.innerText.slice(0, 1500) + "\nINPUTS:" + [...d.querySelectorAll("input,select,textarea")].map(e => (e.name || e.placeholder || e.type) + "=" + (e.closest("label")?.innerText.split("\n")[0] || "")).join(" ; "); }));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
