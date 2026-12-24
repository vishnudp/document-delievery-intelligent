// rq-stages: a requirement run's step list; home-figures: Home "Across your projects".
const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1280, height: 1000 }, 2);
  const r = await p.request.get(L.BASE + `/api/library/workspaces/${L.WS}/runs?kind=requirements`);
  const runs = (await r.json()).runs || [];
  console.log("runs", runs.map((x) => (x.run_id || x.id) + " " + x.status).join(" | "));
  const pick = runs.find((x) => x.status === "completed") || runs[0];
  if (pick) {
    await L.go(p, `ws-{ws}/requirements/${pick.run_id || pick.id}`, 3500, "nav.rail");
    // open every stage with steps inside it
    for (let i = 0; i < 6; i++) { const c = p.locator("nav.rail .step-part__btn[aria-expanded=false]"); if (!(await c.count())) break; await c.first().click(); await p.waitForTimeout(300); }
    await p.waitForTimeout(500);
    await L.shoot(p, "rq-stages", { element: "nav.rail", marks: [
      { sel: "nav.rail .step-part__btn", text: "Choose the scope", n: 1, pad: 2, side: "top" },
      { sel: "nav.rail li.step", text: "Approve the inputs", n: 2, pad: 2, side: "top" },
      { sel: "nav.rail .step-part__btn", text: "Hand over", n: 3, pad: 2, side: "top" }] });
  } else console.log("NO REQUIREMENT RUN");
  if (process.env.ONLY_RQ) { await L.done(); return; }
  await L.go(p, "", 4000, "section.home-figures");
  await L.shoot(p, "home-figures", { clip: { from: "section.home-figures", pad: 16, padB: 16, max: 1500 } });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
