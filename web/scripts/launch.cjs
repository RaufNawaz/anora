// One switch for the browser engine of every check script (docs/PLAN_1_0.md, F4).
//
//   VERIFY_ENGINE=chromium|webkit node web/scripts/verify.cjs ...   (default chromium)
//
// launch({ gpu }) starts the engine the switch names; the real-GPU flags (tools/perf/gpu_args.cjs) are Chromium's
// and are passed only to Chromium, only when gpu is true. The engine, its version and the WebGL2 renderer the page
// gets are printed first, before any check, and kept in launch.renderer for scripts that read them. Every context the
// browser makes holds the cookie of the server the check was given (token.cjs: the first argument's), so its pages can
// change the project as the page the one-time link opened can.
const playwright = require("playwright");
const token = require("./token.cjs");

const ENGINES = ["chromium", "webkit"];
const ENGINE = process.env.VERIFY_ENGINE || "chromium";

async function launch({ gpu = false } = {}) {
  if (!ENGINES.includes(ENGINE)) throw new Error(`VERIFY_ENGINE must be one of ${ENGINES.join(", ")}, not ${JSON.stringify(ENGINE)}`);
  const args = ENGINE === "chromium" && gpu ? require("../../tools/perf/gpu_args.cjs") : [];
  const browser = token.browser(await playwright[ENGINE].launch(args.length ? { args } : {}));
  if (/^https?:/.test(process.argv[2] || "")) {
    await token.session(process.argv[2]).catch((e) => console.log(`note: ${e.message}; its pages can only read`));
  }
  const p = await browser.newPage();
  launch.renderer = await p.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    const ext = gl && gl.getExtension("WEBGL_debug_renderer_info");
    return gl ? String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : "no WebGL2";
  });
  await p.close();
  console.log(`engine: ${ENGINE} ${browser.version()}`);
  console.log(`renderer: ${launch.renderer}`);
  return browser;
}
launch.ENGINE = ENGINE;
launch.renderer = "";
// The clipboard permissions a context is granted: WebKit's Playwright knows "clipboard-read" but no "clipboard-write"
// (it throws "Unknown permission" when the context makes its page), so WebKit's pages write it on the click's gesture
// alone; whether Copy passes so is the first WebKit run's to say (docs/findings/webkit_2027-01.md).
launch.clipboard = ENGINE === "webkit" ? ["clipboard-read"] : ["clipboard-read", "clipboard-write"];

module.exports = launch;
