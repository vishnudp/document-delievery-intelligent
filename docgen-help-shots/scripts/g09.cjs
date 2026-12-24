// 11e: one screen in the manual
const L = require("./lib.cjs"); const G = require("./g05.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await G.open(p);
  await p.locator("main button", { hasText: /^User Manual\/Gap Analysis with Playwright$/ }).first().click(); await p.waitForTimeout(1000);
  await p.locator("main button", { hasText: /^Open the document$/ }).first().click(); await p.waitForTimeout(3500);
  await p.addStyleTag({ content: ".as-fab{display:none!important}" });
  const box = await p.evaluate(() => { const dd = document.querySelector("dialog[open], [role=dialog]");
    const hs = [...dd.querySelectorAll("h2,h3,h4")]; const a = hs.find((h) => h.textContent.trim() === "Screen: Event Hub"), b = hs.find((h) => h.textContent.trim() === "Screen: Help");
    a.scrollIntoView({ block: "center" }); const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(); const body = a.parentElement.getBoundingClientRect();
    return { x: Math.max(0, body.left - 16), y: ra.top - 16, width: Math.min(800, body.width + 32), height: rb.top - ra.top + 4 }; });
  console.log(JSON.stringify(box));
  await p.mouse.move(2, 2); await p.waitForTimeout(800);
  await p.screenshot({ path: "/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/out/11e-manual.png", clip: box });
  console.log("shot 11e-manual");
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
