const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/docs", 5000, "body");
  await p.locator("a, button", { hasText: /^Choose versions/ }).first().click(); await p.waitForTimeout(3000);
  const d = p.locator("dialog[open], [role=dialog]");
  const root = (await d.count()) ? d.first() : p.locator("body");
  console.log((await root.innerText()).slice(0, 1500));
  console.log(await root.evaluate(r => [...r.querySelectorAll("button, select, input")].map(e => e.tagName + ":" + (e.textContent.trim() || e.type).slice(0, 40)).join(" | ")));
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
