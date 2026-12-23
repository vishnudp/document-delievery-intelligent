// 11d: the finished manual and the screens, four marks
const L = require("./lib.cjs"); const G = require("./g05.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 1100 }, 1);
  await G.open(p);
  await p.evaluate(() => { const s = [...document.querySelectorAll("main summary")].find((x) => /What Playwright does/.test(x.textContent)); if (s) s.closest("details").open = false; });
  await p.locator("main button", { hasText: /^User Manual\/Gap Analysis with Playwright$/ }).first().click(); await p.waitForTimeout(1200);
  await p.evaluate(() => { const m = document.querySelector("main");
    const h = [...m.querySelectorAll("*")].filter((x) => /^Screens of the portal/.test(x.textContent.trim()) && x.textContent.trim().length < 60).pop(); h.setAttribute("data-scr", 1);
    const sc = [...m.querySelectorAll("summary")].find((x) => /^Screen check/.test(x.textContent.trim())); sc.setAttribute("data-chk", 1); sc.closest("details").open = false; });
  await p.waitForTimeout(1500);
  await L.shoot(p, "11d-result", { clip: { from: ["main h1", "User Manual and Gap Analysis with Playwright"], to: "[data-chk]", pad: 60, padB: 16, max: 1500 }, after: async (p) => p.mouse.move(1470, 5),
    marks: [{ sel: "main button", text: "Open the document", n: 1, pad: 3 }, { sel: "main button", text: "Show in the docs site", n: 2, pad: 3, side: "bottom" },
            { sel: "main button", text: "Make a new version with the newest screens and GAP analysis", n: 3, pad: 3, side: "right" }, { sel: "[data-scr]", to: { sel: "[data-chk]" }, n: 4, pad: 5 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
