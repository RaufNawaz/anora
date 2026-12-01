const { chromium } = require("playwright");
const HARD = setTimeout(() => process.exit(3), 60000);
(async () => {
  for (const args of [[], [...require("./gpu_args.cjs"), "--enable-unsafe-swiftshader=false"], ["--use-gl=angle", ...require("./gpu_args.cjs")]]) {
    const b = await chromium.launch({ args });
    const p = await b.newPage();
    const r = await p.evaluate(() => {
      const gl = document.createElement("canvas").getContext("webgl2");
      if (!gl) return "no webgl2";
      const ext = gl.getExtension("WEBGL_debug_renderer_info");
      return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    });
    console.log(JSON.stringify(args), "=>", r);
    await b.close();
  }
  clearTimeout(HARD);
})();
