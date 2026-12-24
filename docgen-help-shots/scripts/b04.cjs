const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dev", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/work", 3000);
  await p.locator("main tr", { hasText: "Sprint 3" }).first().locator("button", { hasText: "Change scope" }).click(); await p.waitForTimeout(1500);
  for (const t of ["DDMD-23 SMS alerts", "DDMD-25 Search services", "DDMD-19 Upload size limits"]) await p.locator("main label", { hasText: t }).locator("input").check();
  await p.locator("main textarea").first().fill("SMS alerts and search are needed for the pilot; upload size limits can wait for Sprint 4.");
  await p.locator("main button", { hasText: /^\s*Propose$/ }).click(); await p.waitForTimeout(2500);
  console.log((await p.locator("main .notice").allTextContents()).join(" | ").slice(0, 300));
  await L.go(p, "ws-{ws}/delivery/decisions", 3000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_a.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
