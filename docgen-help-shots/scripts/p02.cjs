const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "projects", 3000, "main h1"); await p.locator("main button", { hasText: "Create project" }).click(); await p.waitForTimeout(2000);
  await p.locator("main input[placeholder^='e.g. Citizen']").fill("Learning portal");
  await p.locator("main input[placeholder^='e.g. iGOT']").fill("iGOT Karmayogi");
  await p.locator("main input[placeholder='Who the work is for']").fill("State IT Department");
  const rel = p.locator("main select", { has: p.locator("option", { hasText: "Q14" }) }).first(); await rel.selectOption("Q7");
  await p.locator("main input[placeholder^='https://']").fill("https://kb-igot.github.io/igot-docs/");
  await p.evaluate(() => { const s = [...document.querySelectorAll("main select")].find(s => [...s.options].some(o => o.text === "Q14")); s.setAttribute("data-rel", 1); });
  await L.shoot(p, "01b-new", { clip: { from: ["main h1"], to: ["main button", "Create project"], pad: 30, padB: 30 },
    marks: [{ sel: "main input[placeholder^='e.g. Citizen']", n: 1, pad: 3 }, { sel: "main [data-rel]", n: 2, pad: 3 }, { sel: "main button", text: "Create project", n: 3, pad: 3 }] });
  await p.locator("main button", { hasText: "Create project" }).click(); await p.waitForTimeout(4000);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log(p.url());
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
