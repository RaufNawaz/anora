const { chromium } = require("playwright");
setTimeout(() => process.exit(3), 60000);
(async () => {
  for (const args of [[], ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader=false"], ["--use-gl=angle", "--use-angle=metal", "--ignore-gpu-blocklist"]]) {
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
})();
