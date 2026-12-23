const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/overview", 4000);
  const H = (t) => ["main h2", t];
  await L.shoot(p, "d17a-dashboard", { clip: { from: ["main .di-tiles"], to: ["main svg[aria-label^='Committed and finished']"], pad: 20, padB: 50 },
    marks: [{ sel: "main .di-tiles", n: 1, pad: 4 }, { sel: "main h2", text: "Sprints: committed and finished", n: 2, pad: 3 }, { sel: "main .di-viz__toggle", n: 3, pad: 3, side: "right" }] });
  await L.shoot(p, "d17c-status-deploys", { clip: { from: H("Work by status"), to: ["main .di-viz", "Deployments, last 30 days"], pad: 40, padB: 20 },
    marks: [{ sel: "main h2", text: "Work by status", n: 1, pad: 3 }, { sel: "main h2", text: "Deployments, last 30 days", n: 2, pad: 3, side: "above" }, { sel: "main h2", text: "Code quality", n: 3, pad: 3, side: "above" }] });
  // tooltip of one sprint bar
  const bar = p.locator("main svg[aria-label^='Committed and finished'] g.di-viz__hit").nth(3);
  await bar.scrollIntoViewIfNeeded(); await bar.hover(); await p.waitForTimeout(800);
  await L.shoot(p, "d17b-sprint-tooltip", { after: async (p) => { await p.locator("main svg[aria-label^='Committed and finished'] g.di-viz__hit").nth(3).hover(); }, clip: { from: ["main h2", "Sprints: committed and finished"], to: ["main svg[aria-label^='Committed and finished']"], pad: 75, padB: 40 } });
  await L.shoot(p, "d22-burndown", { clip: { from: H("Sprint burndown"), to: ["main svg[aria-label^='Remaining and ideal']"], pad: 30, padB: 30 },
    marks: [{ sel: "main p.muted.small", re: "^Sprint 3: ", n: 1, pad: 3 }, { sel: "main select", in: "Sprint burndown", n: 2, pad: 3 }, { sel: "main button", text: "Burndown", up: 1, n: 3, pad: 3, side: "right" }] });
  await p.locator("main button", { hasText: "Burn-up" }).click(); await p.waitForTimeout(1500);
  await L.shoot(p, "d22b-burnup", { clip: { from: H("Sprint burn-up"), to: ["main svg[aria-label*='per working day']"], pad: 30, padB: 60 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
