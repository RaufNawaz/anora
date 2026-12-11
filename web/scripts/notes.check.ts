// node web/scripts/notes.check.ts — a note's preview (src/noteHtml.ts) typesets its maths and runs none of its HTML.
import { renderNote } from "../src/noteHtml.ts";

let bad = 0;
const expect = (name: string, ok: boolean, html: string) => { if (!ok) { bad++; console.error(`${name}: ${html}`); } };

// HTML in a note is text (escaped, so harmless): no element, no handler, no javascript: link survives
for (const note of ['<script>alert(1)</script>', '<img src=x onerror="alert(1)">', '[x](javascript:alert(1))',
  '<a href="javascript:alert(1)">x</a>', '$\\href{javascript:alert(1)}{x}$', '![x](data:text/html,<script>alert(1)</script>)']) {
  const html = renderNote(note);
  expect(note, !/<(script|img|a)\b|\son\w+="|href="javascript/i.test(html), html);
}
// maths: inline and on its own; dollars as money and inside code stay as written
const m = renderNote("Gap $\\frac{a}{b}$ and\n\n$$x^2$$\n\ncosts $5 and $10; `d$y` and \\$1");
expect("inline", m.includes('<span class="katex">'), m);
expect("display", m.includes('class="katex-display"'), m);
expect("money", m.includes("costs $5 and $10"), m);
expect("code", m.includes("<code>d$y</code>") && m.includes("and $1"), m);
expect("markdown", renderNote("# Title\n\n- **one**").includes("<strong>one</strong>"), renderNote("# Title\n\n- **one**"));

if (bad) { console.error(`${bad} note check(s) failed`); process.exit(1); }
console.log("notes: HTML is text, maths typeset");
