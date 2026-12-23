const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  await p.evaluate(() => { const r = [...document.querySelectorAll("main table tbody tr")].find(x => /SRS/.test(x.textContent)); r.setAttribute("data-srs", 1); });
  await p.locator("main [data-srs] button", { hasText: /^Edit$/ }).click(); await p.waitForTimeout(3000);
  const d = p.locator("dialog[open], [role=dialog]").first();
  await d.locator("button, a", { hasText: /^Edit$/ }).first().click(); await p.waitForTimeout(1500);
  await p.evaluate(() => { const dd = document.querySelector("dialog[open]") || document.querySelector("[role=dialog]");
    const s = [...dd.querySelectorAll("button")].find(b => b.textContent.trim() === "Save as draft"); s.parentElement.setAttribute("data-save", 1);
    const nav = [...dd.querySelectorAll("button")].find(b => b.textContent.trim() === "Introduction and scope"); nav.setAttribute("data-sec", 1); });
  await L.shoot(p, "08b-edit", { element: "dialog[open], [role=dialog]",
    marks: [{ sel: "[data-sec]", n: 1, pad: 3 }, { sel: "dialog textarea, [role=dialog] textarea", n: 2, pad: 3 }, { sel: "dialog button, [role=dialog] button", text: "Apply", n: 3, pad: 3 }, { sel: "dialog button, [role=dialog] button", text: "Save as draft", to: { sel: "dialog button, [role=dialog] button", text: "Save and approve" }, n: 4, pad: 3, side: "top" }] });
  await d.locator("button", { hasText: /^Cancel$/ }).first().click().catch(() => {}); await p.waitForTimeout(500);
  await d.locator("button", { hasText: /^Close$/ }).first().click(); await p.waitForTimeout(1000);
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
