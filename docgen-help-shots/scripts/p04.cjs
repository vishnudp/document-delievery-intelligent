const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}/features", 3500, "main h1");
  await p.locator("main button", { hasText: "Features from Jira" }).click(); await p.waitForTimeout(3000);
  await p.locator("main label", { hasText: "Event Hub" }).locator("input").check(); await p.waitForTimeout(500);
  await p.evaluate(() => { const h = [...document.querySelectorAll("main *")].find(e => e.children.length === 0 && e.textContent.trim() === "Features from Jira" && !e.closest("button")); const box = h.closest("section, div.panel, div.card") || h.parentElement.parentElement; box.setAttribute("data-fj", 1);
    const q = [...box.querySelectorAll("label")].find(l => /^Quarter/.test(l.textContent)); q.setAttribute("data-q", 1);
    const r = [...box.querySelectorAll("label")].find(l => /Event Hub/.test(l.textContent)); r.setAttribute("data-r", 1); });
  await L.shoot(p, "02-features", { clip: { from: ["main h1"], to: ["main [data-fj]"], pad: 30, padB: 20 },
    marks: [{ sel: "main button", text: "Features from Jira", n: 1, pad: 3 }, { sel: "main [data-q]", n: 2, pad: 3 }, { sel: "main [data-r]", n: 3, pad: 3, wide: true }, { sel: "main [data-fj] button", re: "^Create documents", n: 4, pad: 3 }] });
  await p.locator("main [data-fj] button", { hasText: "Create documents" }).click(); await p.waitForTimeout(6000);
  console.log(p.url());
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
