// Opens the real dashboard in Chrome and prints what it calculates, for comparison with SQL (tests/test_all.py).
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROME || undefined,
    args: ["--no-sandbox"],
  });
  const p = await b.newPage({
    viewport: { width: +(process.argv[3] || 1280), height: 900 },
    colorScheme: process.argv[4] || "light",
  });
  const err = [];
  p.on("pageerror", (e) => err.push(e.message));
  p.on("console", (m) => m.type() === "error" && !/ERR_|Failed to load/.test(m.text()) && err.push(m.text()));
  await p.goto("file://" + process.argv[2]);
  await p.waitForFunction("window.zipptoReady", { timeout: 30000 });
  const cases = JSON.parse(process.env.CASES || "[]");
  const out = await p.evaluate((cs) => cs.map((c) => zippto.calc(c)), cases);
  const sims = await p.evaluate(() => {
    const P = zippto.PRE();
    return [...P, { ...P[1], full: true }].map((s) => zippto.simulate(s).rows.map((r) => r.profit));
  });
  const lifts = await p.evaluate(() => [-1, 0, 1, 2, 3].map((c) => zippto.lift(c)));
  if (process.argv[5]) {
    await p.waitForTimeout(300);
    await p.screenshot({ path: process.argv[5], fullPage: true });
  }
  // drive the UI: filter, drill down, back out, reset
  await p.selectOption("#grp", "1");
  await p.selectOption("#w0", "13");
  await p.click("#db button >> nth=1");
  const lvl1 = await p.textContent("#dh");
  await p.click("#db button >> nth=0");
  const lvl2 = await p.textContent("#dh");
  const st = await p.evaluate(() => zippto.state());
  const kpi = await p.textContent("#k");
  await p.click("#b1");
  await p.selectOption("#spl", "c");
  await p.selectOption("#met", "4");
  await p.click("#b0");
  await p.selectOption("#band", "0");
  await p.selectOption("#w0", "1");
  await p.click("#reset");
  await p.selectOption("#w1", "3");
  const empty = await p.textContent("#k");
  await p.click("#reset");
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  console.log(
    JSON.stringify({
      out,
      lifts,
      sims,
      err,
      lvl1,
      lvl2,
      st,
      kpi,
      wide,
      final: await p.textContent("#k"),
      empty,
    }),
  );
  await b.close();
})();
