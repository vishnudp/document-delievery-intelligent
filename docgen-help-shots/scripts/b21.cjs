const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/devops", 3000);
  await p.locator("main select[aria-label='Release to check']").selectOption({ index: 1 }); await p.waitForTimeout(2500);
  await p.evaluate(() => {
    const tabs = [...document.querySelectorAll("main table")];
    const g = tabs.find(t => /Needed/.test(t.querySelector("thead")?.textContent || "")); g.setAttribute("data-gates", 1);
    const d = tabs.find(t => /Environment/.test(t.querySelector("thead")?.textContent || "") && /Build/.test(t.querySelector("thead")?.textContent || ""));
    [...d.querySelectorAll("tbody tr")].forEach((tr, i) => { if (i > 3) tr.style.display = "none"; });
    const f = [...document.querySelectorAll("main form")].find(f => f.querySelector("input[placeholder^='Build']") || /Record/.test(f.textContent) && f.querySelector("input[placeholder='Version']")); f && f.setAttribute("data-dep", 1);
    const u = [...document.querySelectorAll("main h3")].find(h => h.textContent === "UAT sign-off"); u.nextElementSibling.setAttribute("data-uat", 1);
  });
  await L.shoot(p, "d22-readiness", { clip: { from: ["main h2", "Release readiness"], to: ["main [data-dep]"], pad: 30, padB: 20 },
    marks: [{ sel: "main [data-gates]", n: 1, pad: 2, wide: true }, { sel: "main button", text: "Check and propose the release", n: 2, pad: 3 },
            { sel: "main [data-uat]", n: 3, pad: 3, wide: true }, { sel: "main [data-dep]", n: 4, pad: 3, wide: true }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
