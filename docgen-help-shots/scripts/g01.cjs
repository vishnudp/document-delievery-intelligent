// 10a: the GAP analysis form of a feature, filled in, five marks
const L = require("./lib.cjs");
module.exports.open = async (p) => {
  await L.go(p, "ws-{ws}/pipeline", 3500, "main h1");
  await p.locator("button", { hasText: /GAP analysisOptional/ }).first().click(); await p.waitForTimeout(2500);
  await p.locator("main details summary, main button", { hasText: /Event Hub/ }).first().click(); await p.waitForTimeout(2000);
};
if (require.main === module) (async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 950 }, 1);
  await module.exports.open(p);
  await p.getByRole("radio", { name: /Without Playwright/ }).first().check(); await p.waitForTimeout(400);
  const repos = p.locator("main input[type=checkbox]");
  for (let i = 0; i < await repos.count(); i++) { const c = repos.nth(i); if (!(await c.isChecked())) await c.click(); }
  await p.waitForTimeout(500);
  const br = p.locator("main input[aria-label*=ranch], main label:has-text('Branch') input");
  for (let i = 0; i < await br.count(); i++) { if (!(await br.nth(i).inputValue())) await br.nth(i).fill("develop"); }
  await p.getByRole("radio", { name: /All requirements with matching code/ }).first().check(); await p.waitForTimeout(800);
  await p.evaluate(() => {
    const m = document.querySelector("main");
    const box = (re) => { const t = [...m.querySelectorAll("fieldset, legend, h3, h4, p, strong")].find((e) => re.test(e.textContent.trim())); return t && (t.closest("fieldset") || t.parentElement); };
    box(/^With or without Playwright\?/)?.setAttribute("data-g1", 1);
    const repo = [...m.querySelectorAll("*")].filter((e) => /mock-org\/igot-portal/.test(e.textContent) && /mock-org\/event-service/.test(e.textContent) && /Branch/.test(e.textContent) && !/Words to look/.test(e.textContent));
    repo.sort((a, b) => a.textContent.length - b.textContent.length); repo[0]?.setAttribute("data-g2", 1);
    [...m.querySelectorAll("input")].find((i) => /Words|words/.test((i.closest("label")?.textContent || "") + (i.getAttribute("aria-label") || "") + (i.placeholder || "")))?.setAttribute("data-g3", 1);
    box(/^How much should the model check\?/)?.setAttribute("data-g4", 1);
  });
  await L.shoot(p, "10a-gap", { clip: { from: ["main h1", "GAP analysis"], to: ["main button", "Generate GAP analysis"], pad: 70, padB: 60 },
    marks: [{ sel: "[data-g1]", n: 1, pad: 3 }, { sel: "[data-g2]", n: 2, pad: 3 }, { sel: "[data-g3]", n: 3, pad: 3 }, { sel: "[data-g4]", n: 4, pad: 3 },
            { sel: "main button", text: "Generate GAP analysis", n: 5, pad: 3, side: "right" }], after: async (p) => p.mouse.move(1470, 940) });
  if (process.env.RUN) {
    await p.locator("main select").filter({ hasText: /Automatic/ }).first().selectOption({ label: process.env.RUN });
    await p.locator("main button", { hasText: /^Generate GAP analysis/ }).first().click(); await p.waitForTimeout(3000);
    console.log(await p.evaluate(() => document.querySelector("main").innerText.slice(0, 1500)));
  }
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
