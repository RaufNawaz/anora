// High Contrast in Chromium (docs/PLAN_1_0.md, P5's screen-reader and High Contrast passes, and 0.4's design gate:
// Windows High Contrast, `forced-colors`): the page rendered with forced colours, once on a light system palette and once
// on a dark one (Playwright's forcedColors "active" with colorScheme light, then dark; Chromium then draws every colour
// in its system colours, as Windows High Contrast does), at 1440x900, on the views verify_a11y.cjs visits: the map with
// the left rail and no section open, Browse (the key "b" on the map), and each section of the rail (Data, Explore, Plan,
// Test, Code, Paper, AI, Settings). On each:
//   axe-core finds no serious or critical rule (an absolute bar here, not verify_a11y's baseline);
//   every control shown (button, input, select, textarea, link, summary) can be seen: it has a boundary of its own (a
//     border or an outline that is not none, 0 wide or transparent; a background, or a ::before or ::after mark, in a
//     colour other than what is behind it), or the system draws it (a checkbox, radio or other native input, a select
//     left in its native look), or it is underlined text (a link), or it is one of a bordered set (a group, toolbar,
//     tab list or nav, such as the level switcher and the rail, whose own boundary shows), or its parent or grandparent
//     draws a border round it or under it (MapLibre's attribution strip, a table's heading rule), or it is a row of a
//     list (the only control in its item; the Code view's files); and its words or its icon (an SVG's stroke or fill, an
//     image, a background image) are not drawn in a transparent colour or in the colour behind them;
//   the pressed or current item of each set (aria-pressed, aria-current, aria-selected: the selected rail item, the
//     level switcher, the segmented views, the Code view's open file, which the check opens) differs from a sibling of
//     its class in something forced colours keep (a border, an outline, a background or mark in another colour, an
//     underline, the weight);
//   the focus after each of the first Tab presses (up to TABS; from the page's start, or from a section's heading) has a
//     ring: an outline that is not none, 0 wide or transparent, or a border wider or in another style than its
//     unfocused self's;
//   no text is drawn in a transparent colour (color, or -webkit-text-fill-color).
// Read-only: it opens views and changes nothing. A screenshot of each view in the folder. Exits 1 on any failure.
//
//   NODE_PATH=tools/browser/node_modules node web/scripts/verify_forced_colors.cjs <server url> <screenshot folder>
//
// axe-core comes from tools/browser as for verify_a11y.cjs. tools/ci/browser_checks.sh runs it on the CI project with
// the fixture's datasets imported (fixture.cjs), as verify_a11y.cjs is.
const launch = require("./launch.cjs");
const fs = require("fs");
const path = require("path");

const [url, outDir] = process.argv.slice(2);
if (!url || !outDir) {
  console.error("usage: node verify_forced_colors.cjs <server url> <screenshot folder>");
  process.exit(2);
}
fs.mkdirSync(outDir, { recursive: true });
let AXE;
try {
  AXE = require.resolve("axe-core/axe.min.js");
} catch {
  console.error("axe-core not found: npm ci --prefix tools/browser, then NODE_PATH=tools/browser/node_modules");
  process.exit(2);
}
const AXE_VERSION = require("axe-core/package.json").version;
const VIEWS = ["none", "browse", "data", "explore", "plan", "test", "code", "paper", "ai", "settings"];
const SCHEMES = ["light", "dark"];
const TABS = 8;
const failures = [];
const fail = (ctx, msg) => { failures.push(`${ctx}: ${msg}`); console.log(`  FAIL ${msg}`); };
const ok = (msg) => console.log(`  ok   ${msg}`);

/** Open a view: the map with no section open, Browse from the map's key, or a section from the rail. */
async function openView(page, id) {
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".rail-item", { timeout: 60000 });
  await page.waitForTimeout(1000);
  const close = page.locator("#section-panel:not([hidden]) .sheet-head button[aria-label^='Close']");
  if (id === "none" || id === "browse") {
    if (await close.count()) await close.first().click();
    if (id === "browse") {
      await page.locator("body").focus();
      await page.keyboard.press("b");
      await page.waitForSelector("#browse-title", { state: "attached", timeout: 30000 });
    }
  } else {
    if (!(await page.locator(`#section-panel[data-section=${id}]:not([hidden])`).count())) await page.click(`.rail-item[data-section=${id}]`);
    await page.waitForSelector(`#section-panel[data-section=${id}]:not([hidden])`, { timeout: 30000 });
    // The Code view with a file open, so its tree has a current file (opening one only reads it).
    if (id === "code") {
      await page.locator(".code-node:not(.code-dir)").first().click();
      await page.waitForSelector(".code-node[aria-current=true]", { timeout: 30000 });
    }
  }
  await page.waitForFunction(() => !document.querySelector(".skeleton"), null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(500);
}

/** axe on the page as it is: its serious and critical rules, each with how many elements it names. */
async function grave(page) {
  if (!(await page.evaluate(() => typeof window.axe === "object"))) await page.addScriptTag({ path: AXE });
  return page.evaluate(async () => (await window.axe.run(document, { resultTypes: ["violations"] })).violations
    .filter((x) => x.impact === "serious" || x.impact === "critical")
    .map((x) => `${x.id} (${x.impact}, ${x.nodes.length}: ${x.nodes.slice(0, 3).map((n) => n.target.join(" ")).join("; ")})`));
}

/** In the page: what forced colours left unseen. {controls, unseen, sets, unmarked, clear}. */
function inspect() {
  const css = getComputedStyle;
  const rgba = (c) => {
    const m = /rgba?\(([^)]+)\)/.exec(c || "");
    if (!m) return c === "transparent" ? [0, 0, 0, 0] : [0, 0, 0, 1];
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const clear = (c) => rgba(c)[3] === 0;
  const same = (a, b) => { const x = rgba(a), y = rgba(b); return x.slice(0, 3).every((v, i) => Math.abs(v - y[i]) < 8); };
  const probe = document.createElement("span");
  document.body.append(probe);
  probe.style.color = "Canvas";
  const CANVAS = css(probe).color;
  probe.style.color = "LinkText";
  const LINK = css(probe).color;
  probe.remove();
  /** The colour behind an element: its nearest ancestor's background that is not transparent. */
  const behind = (el) => {
    for (let e = el.parentElement; e; e = e.parentElement) { const b = css(e).backgroundColor; if (!clear(b)) return b; }
    return CANVAS;
  };
  const shows = (s, back) => ["Top", "Right", "Bottom", "Left"].some((k) => parseFloat(s[`border${k}Width`]) > 0 &&
    !["none", "hidden"].includes(s[`border${k}Style`]) && !clear(s[`border${k}Color`]) && !same(s[`border${k}Color`], back));
  const ring = (s, back) => parseFloat(s.outlineWidth) > 0 && s.outlineStyle !== "none" && !clear(s.outlineColor) && !same(s.outlineColor, back);
  const fill = (b, back) => !clear(b) && !same(b, back);
  const mark = (el, back) => ["::before", "::after"].some((p) => {
    const s = css(el, p);
    return s.content !== "none" && s.display !== "none" && (fill(s.backgroundColor, back) || shows(s, back));
  });
  /** A boundary of its own: a border, an outline, a background or a mark in a colour other than what is behind it. */
  const own = (el) => { const s = css(el), back = behind(el); return shows(s, back) || ring(s, back) || fill(s.backgroundColor, back) || mark(el, back); };
  const visible = (el) => {
    const r = el.getBoundingClientRect(), s = css(el);
    return r.width > 1 && r.height > 1 && s.visibility !== "hidden" && !el.closest("[hidden], [inert], [aria-hidden=true]") &&
      r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth && Number(s.opacity) > 0;
  };
  const describe = (el) => {
    const name = (el.getAttribute("aria-label") || el.textContent || el.getAttribute("title") || el.value || "").trim().replace(/\s+/g, " ").slice(0, 40);
    return `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).join(".") : ""} "${name}"`;
  };
  const native = (el) => {
    const s = css(el);
    if (el.tagName === "SELECT") return s.appearance !== "none";
    return el.tagName === "INPUT" && ["checkbox", "radio", "range", "color", "file"].includes(el.type) && s.appearance !== "none";
  };
  const underlined = (el) => css(el).textDecorationLine.includes("underline") || (el.tagName === "A" && same(css(el).color, LINK));
  const SET = "[role=group], [role=toolbar], [role=tablist], [role=radiogroup], [role=tree], [role=menubar], nav, fieldset, .maplibregl-ctrl-group";
  /** One of a bordered set: the nearest group, toolbar, tab list or nav around it shows a boundary of its own. */
  const inSet = (el) => { const g = el.parentElement?.closest(SET); return !!g && (own(g) || shows(css(g), behind(g))); };
  /** In a box drawn round it or on a rule it sits on: its parent or grandparent shows a border of its own. */
  const boxed = (el) => [el.parentElement, el.parentElement?.parentElement].some((g) => g && g !== document.body && shows(css(g), behind(g)));
  /** A row of a list: the only control in its item, in a list of three rows or more. */
  const row = (el) => { const li = el.parentElement?.closest("li"); return !!li && li.querySelectorAll(CONTROLS).length === 1 && (li.parentElement?.children.length ?? 0) >= 3; };
  /** Its words or its icon are drawn in a colour that shows. */
  const content = (el) => {
    const s = css(el), back = behind(el);
    const words = (el.textContent || "").trim() || el.value;
    if (words && !clear(s.color) && !same(s.color, back)) return true;
    for (const g of [el, ...el.querySelectorAll("*")]) if (/url\(/.test(css(g).backgroundImage)) return true;
    for (const g of el.querySelectorAll("svg path, svg line, svg rect, svg circle, svg polyline, svg polygon, svg text, img")) {
      if (g.tagName === "IMG") return true;
      const t = css(g);
      if ((t.stroke !== "none" && !clear(t.stroke) && !same(t.stroke, back)) || (t.fill !== "none" && !clear(t.fill) && !same(t.fill, back))) return true;
    }
    return false;
  };
  const CONTROLS = "button, input:not([type=hidden]), select, textarea, a[href], summary, [role=button], [role=tab], [role=link]";
  const controls = [...document.querySelectorAll(CONTROLS)].filter(visible);
  const unseen = [];
  for (const el of controls) {
    const s = css(el);
    if (el.tagName === "INPUT" && ["checkbox", "radio"].includes(el.type) && s.appearance === "none" && !own(el)) { unseen.push(`${describe(el)}: no boundary`); continue; }
    if (native(el)) continue;
    const bounded = own(el) || underlined(el) || inSet(el) || boxed(el) || row(el);
    if (!bounded) unseen.push(`${describe(el)}: no border, outline, background or underline that shows, in no bordered set or box, and no row of a list`);
    else if (!["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) && !content(el)) unseen.push(`${describe(el)}: its words and icon are drawn in a colour that does not show`);
  }
  // The pressed or current item of each set, against a sibling that is not.
  const sig = (el) => {
    const s = css(el), back = behind(el);
    const marks = ["::before", "::after"].map((p) => { const m = css(el, p); return m.content !== "none" && m.display !== "none" && (fill(m.backgroundColor, back) || shows(m, back)) ? `${m.backgroundColor}|${m.borderTopWidth}|${m.borderTopColor}` : ""; });
    return JSON.stringify([shows(s, back) ? ["Top", "Right", "Bottom", "Left"].map((k) => `${s[`border${k}Width`]} ${s[`border${k}Style`]} ${s[`border${k}Color`]}`) : "",
      ring(s, back) ? `${s.outlineWidth} ${s.outlineStyle} ${s.outlineColor}` : "", fill(s.backgroundColor, back) ? s.backgroundColor : "",
      marks, s.textDecorationLine, s.fontWeight, s.color]);
  };
  const STATE = "[aria-pressed=true], [aria-current=true], [aria-current=page], [aria-selected=true]";
  const sets = [];
  const unmarked = [];
  for (const el of controls.filter((e) => e.matches(STATE))) {
    const box = (e) => e.parentElement?.closest(`${SET}, ul, ol, [role=list]`) ?? e.parentElement;
    const others = controls.filter((e) => e !== el && box(e) === box(el) && e.className === el.className && !e.matches(STATE) && !e.disabled);
    if (!others.length) continue;
    sets.push(describe(el));
    if (sig(el) === sig(others[0])) unmarked.push(`${describe(el)} looks as ${describe(others[0])} does: its ${el.matches("[aria-pressed=true]") ? "pressed" : el.matches("[aria-selected=true]") ? "selected" : "current"} state is lost`);
  }
  // No text in a transparent colour.
  const clearText = [];
  for (const el of document.querySelectorAll("body *")) {
    if (!visible(el) || ![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const s = css(el);
    if (clear(s.color) || clear(s.webkitTextFillColor)) clearText.push(describe(el));
  }
  return { controls: controls.length, unseen, sets, unmarked, clearText };
}

/** The element focused now and whether it shows a ring its unfocused self does not. */
function focusRing() {
  const el = document.activeElement;
  if (!el || el === document.body) return { name: "nothing", ring: false, why: "nothing has the focus" };
  const css = getComputedStyle;
  const clear = (c) => /rgba\([^)]*,\s*0\)$/.test(c) || c === "transparent";
  const s = css(el);
  const name = `${el.tagName.toLowerCase()}${typeof el.className === "string" && el.className ? "." + el.className.trim().split(/\s+/)[0] : ""} "${(el.getAttribute("aria-label") || el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 30)}"`;
  if (parseFloat(s.outlineWidth) > 0 && s.outlineStyle !== "none" && !clear(s.outlineColor)) return { name, ring: true, why: `outline ${s.outlineWidth} ${s.outlineStyle}` };
  // Widths and styles only: forced colours draw a border's colour change in the same system colour, and a colour can be
  // read mid-transition.
  const now = ["Top", "Right", "Bottom", "Left"].map((k) => `${s[`border${k}Width`]} ${s[`border${k}Style`]}`).join();
  return { name, ring: false, why: `no outline (outline ${s.outlineWidth} ${s.outlineStyle}) and no border its unfocused self lacks (${now})`, border: now };
}

(async () => {
  const browser = await launch();
  let views = 0;
  try {
    for (const scheme of SCHEMES) {
      // bypassCSP: axe is injected as a script of the check's own, which the served page's policy rightly refuses.
      const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: scheme, bypassCSP: true });
      const page = await context.newPage();
      await page.emulateMedia({ forcedColors: "active", colorScheme: scheme });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      for (const view of VIEWS) {
        const ctx = `forced-${scheme}-${view}`;
        console.log(ctx);
        try {
          await openView(page, view);
          if (!(await page.evaluate(() => matchMedia("(forced-colors: active)").matches))) { fail(ctx, "the page does not match (forced-colors: active)"); continue; }
          views++;
          const axe = await grave(page);
          if (axe.length) fail(ctx, `axe finds ${axe.length} serious or critical rules: ${axe.join("; ")}`);
          else ok(`axe-core ${AXE_VERSION}: no serious or critical rule`);
          const r = await page.evaluate(inspect);
          if (r.unseen.length) fail(ctx, `${r.unseen.length} of ${r.controls} controls cannot be seen: ${r.unseen.slice(0, 6).join("; ")}`);
          else ok(`every one of ${r.controls} controls has a boundary that shows (its own, the system's, an underline or its set's) and words or an icon that show`);
          if (r.unmarked.length) fail(ctx, r.unmarked.join("; "));
          else if (r.sets.length) ok(`the pressed or current item stands out from its set: ${r.sets.join(", ")}`);
          if (r.clearText.length) fail(ctx, `text drawn in a transparent colour: ${r.clearText.slice(0, 6).join("; ")}`);
          else ok("no text in a transparent colour");
          // The rail's current item is the open section's (Browse is in Data), and none with no section open.
          const want = view === "browse" ? "data" : view;
          const current = await page.locator(".rail-item[aria-current=true]").evaluateAll((l) => l.map((e) => e.dataset.section));
          if (JSON.stringify(current) !== JSON.stringify(view === "none" ? [] : [want])) fail(ctx, `the rail's current item is ${current.join(", ") || "none"}`);
          // The focus after each Tab, from the top of the page (or, for a section, from its sheet's heading).
          await page.evaluate(() => { document.activeElement?.blur?.(); });
          const start = view === "none" || view === "browse" ? null : page.locator(`#section-panel[data-section=${view}] h2`).first();
          if (start && (await start.count())) await start.focus().catch(() => {});
          const lost = [];
          const seen = [];
          for (let i = 0; i < TABS; i++) {
            await page.keyboard.press("Tab");
            await page.waitForTimeout(60);
            const f = await page.evaluate(focusRing);
            if (f.name === "nothing") continue;
            seen.push(f.name);
            if (!f.ring) {
              // A border that the unfocused element does not have is a ring too.
              const was = await page.evaluate(() => { const el = document.activeElement; el.blur(); const s = getComputedStyle(el);
                const b = ["Top", "Right", "Bottom", "Left"].map((k) => `${s[`border${k}Width`]} ${s[`border${k}Style`]}`).join(); el.focus({ focusVisible: true }); return b; });
              if (was === f.border) lost.push(`${f.name}: ${f.why}`);
            }
          }
          if (lost.length) fail(ctx, `the focus ring is lost on ${lost.length} of ${seen.length} Tab stops: ${lost.join("; ")}`);
          else ok(`the focus shows a ring on each of ${seen.length} Tab stops`);
          await page.screenshot({ path: path.join(outDir, `${ctx}.png`) });
        } catch (e) {
          fail(ctx, e.message.split("\n")[0]);
        }
      }
      if (errors.length) fail(`forced-${scheme}`, `page errors: ${errors.slice(0, 3).join("; ")}`);
      await context.close();
    }
  } finally {
    await browser.close();
  }
  console.log(`\n${views} views in forced colours (${SCHEMES.join(" and ")} system palettes), axe-core ${AXE_VERSION}`);
  console.log(failures.length ? `\n${failures.length} failed:\n${failures.join("\n")}` : `\nall passed; screenshots in ${outDir}`);
  process.exit(failures.length ? 1 : 0);
})();
