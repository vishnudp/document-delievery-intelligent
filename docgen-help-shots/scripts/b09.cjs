const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/plan", 3000);
  await p.locator("main button", { hasText: /^Estimation$/ }).click(); await p.waitForTimeout(2000);
  const sub = async (t) => { await p.locator("main button", { hasText: t }).first().click(); await p.waitForTimeout(2000); };
  await sub("Edit estimates");
  await p.locator("main input[placeholder='Key or title']").fill("Payment"); await p.waitForTimeout(1500);
  const row = p.locator("main tr", { has: p.locator("select[aria-label='Size of DDMD-16']") });
  await row.locator("button", { hasText: "Show" }).click(); await p.waitForTimeout(1500);
  await L.shoot(p, "d16b-item-history", { clip: { from: ["main input[placeholder='Key or title']"], to: ["main td", "re-estimate"], pad: 12, padB: 90 },
    marks: [{ sel: "main button", text: "Hide", n: 1, pad: 3, side: "right" }, { sel: "main td", text: "re-estimate", n: 2, pad: 3, side: "right" }] });
  await sub("History by quarter");
  await L.shoot(p, "d16c-history", { clip: { from: ["main th", "Quarter"], to: ["main summary", "Q1 2027"], pad: 16, padB: 10 },
    marks: [{ sel: "main td", text: "Q3 2026", n: 1, pad: 3 }, { sel: "main th", text: "While committed", n: 2, pad: 3, side: "above" }, { sel: "main .di-qbars", n: 3, pad: 4 }, { sel: "main summary", text: "Q4 2026", n: 4, pad: 3 }] });
  await sub("Deviation report");
  await L.shoot(p, "d16d-deviation", { clip: { from: ["main .di-grid"], to: ["main h3", "By item"], pad: 20, toTop: true, padB: 12 },
    marks: [{ sel: "main .di-grid > .card", nth: 1, n: 1, pad: 2 }, { sel: "main .di-grid > .card", nth: 3, n: 2, pad: 2, side: "right" }, { sel: "main button", text: "Download the deviation report (CSV)", n: 3, pad: 3 },
      { sel: "main button.link", text: "Q3 2026", n: 4, pad: 3 }, { sel: "main td", text: "M", n: 5, pad: 3 }] });
  await L.shoot(p, "d16e-deviation-items", { clip: { from: ["main h3", "By item"], to: ["main button.link", "Add a reason"], pad: 20, padB: 420 },
    marks: [{ sel: "main select[aria-label=Show]", n: 1, pad: 3, side: "right" }, { sel: "main th", text: "Deviation", nth: 2, n: 2, pad: 3, side: "above" }, { sel: "main button.link", text: "Add a reason", n: 3, pad: 3, side: "right" }] });
  await sub("By T-shirt size and review");
  await L.shoot(p, "d16-estimation", { clip: { from: ["main .di-grid"], to: ["main button", "Run the estimation review"], pad: 20, padB: 24 },
    marks: [{ sel: "main .di-grid", n: 1, pad: 3, wide: true }, { sel: "main table.di-plan", up: 1, n: 2, pad: 3, wide: true }, { sel: "main button", text: "Run the estimation review", n: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
