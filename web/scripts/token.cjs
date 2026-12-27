// The server's launch token (src/anora/server/token.py), for a check's own requests: the write guard refuses a change
// whose X-Anora header is not it. A program on this machine reads it from the served page, as the page does.
//
//   const token = require("./token.cjs");
//   await fetch(new URL("api/...", url), { method: "POST", headers: { "X-Anora": await token(url) } });
const seen = new Map();

module.exports = async function token(url) {
  const origin = new URL(url).origin;
  if (!seen.has(origin)) {
    const html = await (await fetch(new URL("/", origin))).text();
    const m = /<meta name="anora-token" content="([^"]+)">/.exec(html);
    if (!m) throw new Error(`${origin}/ carries no anora-token meta tag: is it an Anora server?`);
    seen.set(origin, m[1]);
  }
  return seen.get(origin);
};
