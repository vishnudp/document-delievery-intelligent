const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/features", 3500, "main h1");
  await p.locator("main button", { hasText: "Features from Jira" }).click(); await p.waitForTimeout(3000);
  await p.locator("main label", { hasText: "Event Hub" }).locator("input").check(); await p.waitForTimeout(500);
  await p.locator("main button", { hasText: /^Create documents/ }).click(); await p.waitForTimeout(8000);
  console.log(p.url());
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log((await p.locator("main").innerText()).slice(0, 2000));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
