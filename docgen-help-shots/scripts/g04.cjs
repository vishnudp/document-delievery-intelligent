// 11f: sign in to the portal inside the app, three marks; then really sign in and save
const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.admin", { width: 1475, height: 1120 }, 1);
  await L.go(p, "ws-{ws}/settings/portals", 3000, "main h1");
  await p.locator("main button", { hasText: /^Sign in( again)?$/ }).first().click();
  const d = p.locator("dialog[open], [role=dialog]").first();
  await d.waitFor({ timeout: 30000 }); await p.waitForTimeout(12000);
  const ins = d.locator("input"); await ins.nth(0).fill("demo.dev"); await ins.nth(1).fill("Demo-pass-2026");
  await d.locator("button", { hasText: /^Fill in$/ }).click(); await p.waitForTimeout(5000);
  const img = await d.locator("img").first().boundingBox(); const db = await d.boundingBox();
  // the Log in button of the portal inside the picture (portal layout at this size, measured on the picture)
  const bx = img.x + img.width * 0.666, by = img.y + 329, bw = img.width * 0.25, bh = 31;
  await p.evaluate(([x, y, w, h]) => { const dd = document.querySelector("dialog[open], [role=dialog]"); if (getComputedStyle(dd).position === "static") dd.style.position = "relative";
    const r = dd.getBoundingClientRect(); const m = document.createElement("div"); m.setAttribute("data-login", 1);
    Object.assign(m.style, { position: "absolute", left: (x - r.left) + "px", top: (y - r.top) + "px", width: w + "px", height: h + "px", pointerEvents: "none" }); dd.appendChild(m);
    const f = [...dd.querySelectorAll("input")][0]; let row = f.parentElement; while (row && ![...row.querySelectorAll("button")].some((b) => b.textContent.trim() === "Fill in")) row = row.parentElement; row.setAttribute("data-fill", 1); }, [bx, by, bw, bh]);
  await L.shoot(p, "11f-sign-in", { element: "dialog[open], [role=dialog]", after: async (p) => p.mouse.move(1470, 5), wait: 800,
    marks: [{ sel: "[data-fill]", n: 1, pad: 3 }, { sel: "[data-login]", n: 2, pad: 4 }, { sel: "dialog button, [role=dialog] button", re: "^3\\. Save the sign-in$", n: 3, pad: 3, side: "right" }] });
  await d.locator("button", { hasText: /Cancel/ }).first().click();
  await L.done();
})().catch((e) => { console.error(e); process.exit(1); });
