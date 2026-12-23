const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1.5);
  await L.go(p, "ws-{ws}/delivery/quality", 3500);
  await p.evaluate(() => {
    const tabs = [...document.querySelectorAll("main table")];
    const tc = tabs.find(t => /Priority/.test(t.querySelector("thead")?.textContent || ""));
    for (const tr of tc.querySelectorAll("tbody tr")) { const k = tr.cells[0].textContent.trim(); if (!/^TC-[1-7]$/.test(k)) tr.style.display = "none"; if (k === "TC-4") tr.cells[[...tc.querySelectorAll("th")].findIndex(th => th.textContent.trim() === "Record")].setAttribute("data-rec", 1); }
    const f = [...document.querySelectorAll("main form")].find(f => f.querySelector("input[placeholder='Test case title']")); f && f.setAttribute("data-tf", 1);
    const up = [...document.querySelectorAll("main *")].find(e => e.children.length > 0 && /^Upload automated results/.test(e.textContent.trim()) && e.textContent.length < 200 && e.querySelector("input[type=file]")); up && up.setAttribute("data-ju", 1);
    const d = [...document.querySelectorAll("main h2, main h3")].find(h => h.textContent.trim() === "Defects"); let n = d; while (n.nextElementSibling && !/^H[23]$/.test(n.nextElementSibling.tagName)) n = n.nextElementSibling; n.setAttribute("data-dend", 1);
    const cq = [...document.querySelectorAll("main *")].find(e => e.children.length > 0 && /^Upload a SonarQube measures export/.test(e.textContent.trim()) && e.querySelector("input[type=file]")); cq && cq.setAttribute("data-cq", 1);
    const feat = tabs.find(t => /Defects/.test(t.querySelector("thead")?.textContent || "") && /Cases/.test(t.querySelector("thead")?.textContent || "")); feat && feat.setAttribute("data-feat", 1);
    const small = (re) => [...document.querySelectorAll("main div")].filter(e => re.test(e.textContent)).sort((a, c) => a.textContent.length - c.textContent.length)[0];
    const exp = small(/Expected by now[\s\S]*Share of the sprint/); exp && exp.setAttribute("data-exp", 1);
    const tc1 = small(/^\s*Test cases[\s\S]*work items in the sprint/); tc1 && tc1.parentElement.setAttribute("data-tiles", 1);
    const dl = [...document.querySelectorAll("main a, main button")].find(x => /Download report/.test(x.textContent)); dl && dl.setAttribute("data-dl", 1);
    const pend = tabs.find(t => /Last result/.test(t.querySelector("thead")?.textContent || "") && /Note/.test(t.querySelector("thead")?.textContent || "")); pend && pend.setAttribute("data-pend", 1);
  });
  await L.shoot(p, "d21-tests", { clip: { from: ["main h2", "Test cases"], to: ["main [data-dend]"], pad: 30, padB: 30 },
    marks: [{ sel: "main [data-tf]", n: 1, pad: 3, wide: true }, { sel: "main [data-rec]", n: 2, pad: 2, wide: true, side: "top" },
            { sel: "main [data-ju]", n: 3, pad: 3, wide: true }, { sel: "main h2, main h3", text: "Defects", n: 4, pad: 3 }] });
  await L.shoot(p, "d23-codequality", { clip: { from: ["main h2", "Code quality"], to: ["main [data-cq]"], pad: 30, padB: 30 } });
  await L.shoot(p, "d33-test-progress", { clip: { from: ["main h2", "Daily test progress"], to: ["main [data-pend]"], pad: 30, padB: 30 },
    marks: [{ sel: "main select", in: "Daily test progress", n: 1, pad: 3 }, { sel: "main [data-tiles]", n: 2, pad: 3, wide: true, side: "bottom" },
            { sel: "main [data-exp]", n: 3, pad: 2, wide: true, side: "top" }, { sel: "main [data-feat]", n: 4, pad: 2, wide: true },
            { sel: "main h3", text: "Blockers", n: 5, pad: 3 }, { sel: "main h3", text: "Pending", n: 5, pad: 3 },
            { sel: "main [data-dl]", n: 6, pad: 3, side: "right" }] });
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
