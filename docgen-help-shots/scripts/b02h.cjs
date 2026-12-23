const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/overview", 3000);
  await p.locator("main h2", { hasText: "Project data health" }).waitFor();
  const sec = p.locator("main section, main .panel, main div", { has: p.locator("h2", { hasText: "Project data health" }) }).last();
  await sec.locator("button", { hasText: /Check now/ }).first().click(); await p.waitForTimeout(5000);
  console.log(await p.evaluate(() => { const h = [...document.querySelectorAll("main h2")].find((x) => /Project data health/.test(x.textContent)); return h.parentElement.parentElement.innerText.slice(0, 300); }));
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
