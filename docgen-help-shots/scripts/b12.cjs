const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/overview", 4000);
  const sel = p.locator("main select", { has: p.locator("option", { hasText: "The whole project" }) }).first();
  await sel.selectOption({ label: "quarter: Q4 2026 (ends 31 Dec 2026)" });
  await p.locator("main button", { hasText: /^Forecast$/ }).click(); await p.waitForTimeout(4000);
  await L.shoot(p, "d19-forecast", { clip: { from: ["main h2", "Delivery forecast"], to: ["main h3", "Range of 2,000 simulated futures"], toTop: true, pad: 30, padB: 10 } });
  await L.shoot(p, "d23-monte-carlo", { clip: { from: ["main h3", "Range of 2,000 simulated futures"], to: ["main svg[aria-label*='simulated']"], pad: 30, padB: 60 },
    marks: [{ sel: "main h3", text: "Range of 2,000 simulated futures", n: 1, pad: 3 }, { sel: "main *", re: "^Half of them done by", n: 2, pad: 3 }, { sel: "main svg text", text: "85%", n: 3, pad: 3, side: "right" }] });
  const num = (lab) => p.locator("main label", { hasText: lab }).locator("xpath=following-sibling::input[1] | .//input").first();
  const nameIn = p.locator("main input[placeholder^='e.g. one more']");
  await num("Capacity change (%)").fill("20"); await nameIn.fill("One more developer");
  await p.locator("main button", { hasText: /^Compare$/ }).click(); await p.waitForTimeout(2500);
  await num("Capacity change (%)").fill(""); await num("Work added (h)").fill("40"); await nameIn.fill("40 h more work");
  await p.locator("main button", { hasText: /^Compare$/ }).click(); await p.waitForTimeout(2500);
  await p.evaluate(() => document.querySelector("main .di-whatif table")?.setAttribute("data-wi", "1"));
  await L.shoot(p, "d18-what-if", { clip: { from: ["main h3", "What if…"], to: ["main [data-wi]"], pad: 30, padB: 30 },
    marks: [{ sel: "main h3", text: "What if…", n: 1, pad: 3 }, { sel: "main label", text: "Work added (h)", n: 2, pad: 3 }, { sel: "main td", text: "40 h more work", up: 1, n: 3, pad: 2, wide: true }] });
  await p.locator("main button", { hasText: /^Clear$/ }).click().catch(() => {}); await p.waitForTimeout(800);
  await num("Work added (h)").fill("");
  await p.locator("main input[placeholder^='work item keys']").fill("DDMD-18");
  const ps = p.locator("main select", { has: p.locator("option", { hasText: "Someone new" }) }).first();
  await ps.selectOption({ index: 1 });
  await p.locator("main button", { hasText: /^Add$/ }).click(); await p.waitForTimeout(500);
  await nameIn.fill("Without DDMD-18, one leaves");
  await p.locator("main button", { hasText: /^Compare$/ }).click(); await p.waitForTimeout(2500);
  await p.evaluate(() => document.querySelector("main .di-whatif table")?.setAttribute("data-wi", "1"));
  await L.shoot(p, "d24-what-if-people", { clip: { from: ["main h3", "What if…"], to: ["main [data-wi]"], pad: 30, padB: 30 },
    marks: [{ sel: "main input[placeholder^='work item keys']", n: 1, pad: 3 }, { sel: "main *", re: "^demo\\.dev\\s*[−-]100%", n: 2, pad: 3, side: "right" }, { sel: "main td", text: "Without DDMD-18, one leaves", up: 1, n: 3, pad: 2, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
