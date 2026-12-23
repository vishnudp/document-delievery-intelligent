const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.pm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/import", 3000);
  console.log(await p.evaluate(() => [...document.querySelectorAll("main h2")].map(h => h.textContent + " | parent " + h.parentElement.tagName + "." + h.parentElement.className + " kids " + h.parentElement.children.length + " | gp " + h.parentElement.parentElement.className).join("\n")));
  await L.done();
})();
