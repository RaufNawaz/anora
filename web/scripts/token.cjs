// A working session on an Anora server for a check (src/anora/server/token.py): a change needs the cookie the server's
// one-time link gives a browser, and the header X-Anora: 1. A check gets the cookie the way a person does, from the
// link the server printed, and from nowhere else: no file, no route hands it out.
//
//   const token = require("./token.cjs");
//   await fetch(new URL("api/...", url), { method: "POST", headers: { ...(await token(url)) } });   // X-Anora and Cookie
//   const browser = token.browser(await chromium.launch());   // each of its contexts holds the cookie (launch.cjs does it)
//
// Where the cookie comes from, for the server at url's port:
//   VERIFY_SESSION  "anora_<port>=<secret>" (several separated by spaces): what this file prints when run as
//                   `node web/scripts/token.cjs <one-time link>`, which opens the link once (tools/ci/browser_checks.sh
//                   does it with the link its server printed, then runs fixture.cjs and the check with it);
//   VERIFY_LINK     a one-time link the server printed (`anora open --no-browser` prints it), opened here once: for a
//                   single script run by hand;
//   token.link(text) a one-time link in a server's printed output, for a server the check started itself;
//   token.keep(url, pair) a cookie the check's own browser got by opening such a link (verify_settings_file does).
const sessions = new Map();     // port -> "anora_<port>=<secret>"
const contexts = new Set();     // every context token.browser made, to which a session learned later is added too

const portOf = (url) => new URL(url).port || "80";

function cookieOf(pair, url) {
  const [name, ...rest] = pair.split("=");
  return { name, value: rest.join("="), url: new URL("/", url).href, httpOnly: true, sameSite: "Strict" };
}

async function learn(port, pair) {
  sessions.set(port, pair);
  for (const c of contexts) await c.addCookies([cookieOf(pair, `http://127.0.0.1:${port}/`)]).catch(() => {});
  return pair;
}

/** Open a one-time link once; its cookie ("anora_<port>=<secret>"), kept for that port. */
async function redeem(link) {
  const r = await fetch(link, { redirect: "manual" });
  const set = (r.headers.getSetCookie ? r.headers.getSetCookie() : [r.headers.get("set-cookie") || ""]).find((c) => c.startsWith("anora"));
  if (r.status !== 303 || !set) throw new Error(`${link} gave no cookie (${r.status}): a one-time link is good once, for two minutes`);
  return learn(portOf(link), set.split(";")[0]);
}

/** The cookie for the server at url ("anora_<port>=<secret>"), from what this check was given. */
async function session(url) {
  const port = portOf(url);
  if (sessions.has(port)) return sessions.get(port);
  const given = (process.env.VERIFY_SESSION || "").split(/\s+/).find((p) => p.startsWith(`anora_${port}=`));
  if (given) return learn(port, given);
  const link = process.env.VERIFY_LINK;
  if (link && portOf(link) === port) return redeem(link);
  throw new Error(`no session for ${new URL(url).origin}: set VERIFY_SESSION to what \`node web/scripts/token.cjs <link>\` prints for the one-time link the server printed, or VERIFY_LINK to that link`);
}

/** The headers of a change from this script: X-Anora and the cookie. */
async function token(url) {
  return { "X-Anora": "1", Cookie: await session(url) };
}

/** The first one-time link in a server's printed output, opened once; its cookie. */
token.link = async (text) => {
  const m = /http:\/\/[^\s]+\?once=[A-Za-z0-9_-]+/.exec(text);
  if (!m) throw new Error(`no one-time link in: ${text}`);
  return redeem(m[0]);
};

token.session = session;

/** Keep a cookie a check's own browser got from a link ("anora_<port>=<secret>") for the server at url. */
token.keep = (url, pair) => learn(portOf(url), pair);

/** The browser, its new contexts (and the pages it makes with their own) holding every session this check knows. */
token.browser = (browser) => {
  const hold = async (context) => {
    contexts.add(context);
    context.on("close", () => contexts.delete(context));
    const cookies = [...sessions].map(([port, pair]) => cookieOf(pair, `http://127.0.0.1:${port}/`));
    if (cookies.length) await context.addCookies(cookies);
    return context;
  };
  const newContext = browser.newContext.bind(browser);
  const newPage = browser.newPage.bind(browser);
  browser.newContext = async (...a) => hold(await newContext(...a));
  browser.newPage = async (...a) => { const p = await newPage(...a); await hold(p.context()); return p; };
  return browser;
};

module.exports = token;

if (require.main === module) {      // node web/scripts/token.cjs <one-time link>: prints the cookie for VERIFY_SESSION
  redeem(process.argv[2]).then((pair) => console.log(pair), (e) => { console.error(e.message); process.exit(1); });
}
