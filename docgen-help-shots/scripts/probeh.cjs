const L = require("./lib.cjs");
(async () => {
  const p = await L.page("demo.dm", { width: 1280, height: 900 }, 1);
  await L.go(p, "ws-{ws}/delivery/overview", 2000);
  console.log(await p.evaluate(() => { const e=[...document.querySelectorAll("body *")].filter(x=>x.children.length===0&&x.textContent.includes("Dina"))[0]; const o=[];let x=e;for(let i=0;i<5&&x;i++){o.push(x.tagName+"."+x.className);x=x.parentElement;}return o.join(" < ");}));
  await L.done();
})();
