const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "projects", 3000, "main h1");
  await L.shoot(p, "01a-projects", { clip: { from: ["header"], to: ["main p", "No projects yet"], pad: 0, padB: 120 },
    marks: [{ sel: "main button", text: "Create project", n: 1, pad: 3 }] });
  await p.locator("main button", { hasText: "Create project" }).click(); await p.waitForTimeout(2500);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/_p.png", fullPage: true });
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h1,main h2,main h3,main label,main button, main input, main select, main legend")].map(e => e.tagName + " | " + (e.getAttribute("aria-label") || e.placeholder || e.textContent).trim().slice(0, 70)).join("\n")));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
