const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  const ta = p.locator("main textarea");
  await ta.nth(0).fill("https://github.com/mock-org/igot-portal"); await p.locator("main button", { hasText: "Add repository" }).nth(0).click(); await p.waitForTimeout(2500);
  await ta.nth(1).fill("https://github.com/mock-org/event-service"); await p.locator("main button", { hasText: "Add repository" }).nth(1).click(); await p.waitForTimeout(2500);
  await L.shoot(p, "04a-repositories", { clip: { from: ["body"], to: ["main button", "Discover sources"], pad: 0, padB: 40 },
    marks: [{ sel: "main textarea", n: 1, pad: 3 }, { sel: "main button", text: "Add repository", n: 2, pad: 3 }, { sel: "main button", text: "Discover sources", n: 3, pad: 3 }] });
  await p.locator("main button", { hasText: "Discover sources" }).click(); await p.waitForTimeout(6000);
  for (let i = 0; i < 100; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(5000); }
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log((await p.locator("main").innerText()).slice(0, 4000));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
