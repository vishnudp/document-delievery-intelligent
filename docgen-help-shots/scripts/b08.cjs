const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/plan", 3000);
  await p.locator("main button", { hasText: /^By epic$/ }).click(); await p.waitForTimeout(2000);
  await p.evaluate(() => { for (const [t, a] of [["DDMD-1 Citizen sign-in and profile", "data-e1"], ["DDMD-2 Document upload", "data-e2"]]) {
    const h = [...document.querySelectorAll("main *:not(option):not(select)")].filter((e) => e.textContent.trim().startsWith(t) && !e.querySelector("table")).pop();
    let c = h; while (c && !c.querySelector("table")) c = c.parentElement; c.setAttribute(a, "1"); } });
  await L.shoot(p, "d15-epics", { clip: { from: ["[data-e1]"], to: ["[data-e2]"], pad: 16, toTop: true, padB: 16 },
    marks: [{ sel: "[data-e1] .pill", text: "XL = 80 h", n: 1, pad: 3, side: "above" }, { sel: "[data-e1] *", re: "^Stories against the epic's size", up: 2, wide: true, n: 2, pad: 3 }, { sel: "[data-e1] .pill", text: "Parts below size", n: 3, pad: 3, side: "above" }] });
  await p.locator("main button", { hasText: /^Estimation$/ }).click(); await p.waitForTimeout(2000);
  const sub = async (t) => { await p.locator("main button", { hasText: t }).first().click(); await p.waitForTimeout(2000); };
  const q = await L.page("demo.dm", { width: 1440, height: 900 }, 1.5);
  await L.go(q, "ws-{ws}/delivery/plan", 3000);
  await q.locator("main button", { hasText: /^Estimation$/ }).click(); await q.waitForTimeout(1500);
  await q.locator("main button", { hasText: "Edit estimates" }).first().click(); await q.waitForTimeout(1500);
  await q.locator("main input[placeholder='Key or title']").fill("Payment"); await q.waitForTimeout(1500);
  const r17 = q.locator("main tr", { has: q.locator("select[aria-label='Size of DDMD-17']") });
  await r17.evaluate((r) => r.setAttribute("data-r17", "1"));
  await r17.locator("select[aria-label='Size of DDMD-17']").selectOption({ label: "L (40 h)" }); await q.waitForTimeout(800);
  const why = q.locator("main label", { hasText: "Why the estimate changes" }).locator("select");
  await why.selectOption({ index: 2 }); await q.locator("main input[placeholder='What changed']").fill("Receipts must also go out by SMS");
  await L.shoot(q, "d16a-edit", { clip: { from: ["main button", "Edit estimates"], to: ["main tr[data-r17]"], pad: 20, padB: 150 },
    marks: [{ sel: "main th", text: "Estimate now h", n: 1, pad: 3, side: "above", to: { sel: "main th", text: "Effort h" } }, { sel: "main select", text: "All quarters", up: 1, wide: true, n: 2, pad: 3 },
      { sel: "[data-r17] select", n: 3, pad: 3, side: "above" }, { sel: "[data-r17] input", nth: 0, n: 4, pad: 3, side: "above", to: { sel: "[data-r17] input", nth: 1 } },
      { sel: "main label", text: "Why the estimate changes", n: 5, pad: 3, wide: true }, { sel: "[data-r17] button", text: "Save", n: 6, pad: 3, side: "above", to: { sel: "[data-r17] button", text: "Undo" } }] });
  await L.shoot(p, "_ed", { clip: "full" });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
