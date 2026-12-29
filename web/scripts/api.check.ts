// node web/scripts/api.check.ts — every address of Anora's own API in the front end goes through apiUrl (src/api.ts),
// which resolves it against the page's base: "/" under `anora open` and on the start screen, "/p/<id>/" when the
// launcher mounts the project (docs/SPEC_LAUNCHER.md). A string or template holding "/api/" anywhere else in src/
// (a fetch, an <a href>, an <img src>, a download link) would reach the launcher's root, not the project, so it fails
// here, named with its file and line. Comments and JSX text are not addresses and are not read. The parser is Vite's
// own (oxc, through `parseSync`), since TypeScript 7 has no JavaScript API.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseSync } from "vite";

const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const HELPER = "apiUrl";

type Node = { type: string; start: number; [k: string]: unknown };

/** True when the string node holds an address of the API. */
function holdsApi(n: Node): boolean {
  if (n.type === "Literal") return typeof n.value === "string" && n.value.includes("/api/");
  if (n.type === "TemplateLiteral") return (n.quasis as { value: { raw: string } }[]).some((q) => q.value.raw.includes("/api/"));
  return false;
}

/** True when the node is apiUrl's first argument. */
function given(n: Node, parent: Node | null): boolean {
  if (!parent || parent.type !== "CallExpression") return false;
  const callee = parent.callee as Node;
  return callee.type === "Identifier" && callee.name === HELPER && (parent.arguments as Node[])[0] === n;
}

function files(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((d) => {
    const p = path.join(dir, d.name);
    if (d.isDirectory()) return files(p);
    return /\.(ts|tsx)$/.test(d.name) ? [p] : [];
  });
}

const bad: string[] = [];
let seen = 0;
for (const file of files(SRC)) {
  const text = fs.readFileSync(file, "utf8");
  const { program, errors } = parseSync(file, text, { lang: file.endsWith(".tsx") ? "tsx" : "ts" });
  if (errors.length) { bad.push(`${file}: not parsed (${errors[0].message})`); continue; }
  const lineOf = (pos: number) => text.slice(0, pos).split("\n").length;
  const walk = (n: Node, parent: Node | null) => {
    if (holdsApi(n)) {
      seen++;
      if (!given(n, parent)) bad.push(`${path.relative(path.join(SRC, ".."), file)}:${lineOf(n.start)}: ${text.slice(n.start, n.start + 70)}`);
    }
    for (const v of Object.values(n)) {
      for (const c of Array.isArray(v) ? v : [v]) {
        if (c && typeof c === "object" && typeof (c as Node).type === "string") walk(c as Node, n);
      }
    }
  };
  walk(program as unknown as Node, null);
}
if (bad.length) {
  console.error(`api: ${bad.length} address(es) of /api/ not given to ${HELPER}() (src/api.ts); they would miss a project under /p/<id>/:`);
  for (const b of bad) console.error(`  ${b}`);
  process.exit(1);
}
console.log(`api: all ${seen} addresses of /api/ go through ${HELPER}()`);
