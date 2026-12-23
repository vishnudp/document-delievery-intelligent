const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await L.go(p, "ws-{ws}", 3500, "main h1");
  if (/Source discovery/.test(await p.locator("main h1").first().innerText())) {
    await p.locator("main button", { hasText: "Confirm sources" }).click(); await p.waitForTimeout(6000); }
  for (let i = 0; i < 60; i++) { const t = await p.locator("main").innerText(); if (!/Running for/.test(t)) break; await p.waitForTimeout(5000); }
  await p.waitForTimeout(1500);
  console.log((await p.locator("main").innerText()).slice(0, 2500));
  await p.evaluate(() => {
    const h = [...document.querySelectorAll("main *")].filter(e => e.children.length === 0 && /^Event Hub \(MOCK-101\)/.test(e.textContent.trim()))[0];
    let c = h; while (c && !/Sources/.test(c.textContent) ) c = c.parentElement; c.setAttribute("data-card", 1); });
  await L.shoot(p, "05-approve-sources", { clip: { from: ["body"], to: ["main button", "Approve"], pad: 0, padB: 40 },
    marks: [{ sel: "main [data-card]", n: 1, pad: 4 }, { sel: "main textarea", n: 2, pad: 3 }, { sel: "main button", text: "Approve", n: 3, pad: 3 }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
