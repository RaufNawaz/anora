// A note under code/notes/ as HTML: Markdown (markdown-it) with $...$ and $$...$$ typeset by KaTeX.
// Safe to set as innerHTML: markdown-it with html off writes any HTML in the note as text, and its link check
// refuses javascript:, vbscript:, file: and data: addresses; KaTeX with trust off (its default) refuses \href,
// \url and \htmlClass. web/scripts/notes.check.ts holds both to it.
import katex from "katex";
import MarkdownIt from "markdown-it";

const md = new MarkdownIt({ html: false, linkify: false, typographer: false });

// $...$ inline, $$...$$ shown on its own (Pandoc's rule for single dollars: no space just inside, no digit just after
// the closing one, so "$5 and $10" stays text). After markdown-it's escape rule, so \$ is a dollar sign, and code
// spans and blocks are never read as maths.
md.inline.ruler.after("escape", "math", (state, silent) => {
  const src = state.src, start = state.pos;
  if (src[start] !== "$") return false;
  const display = src[start + 1] === "$";
  const mark = display ? "$$" : "$";
  if (!display && /\s/.test(src[start + 1] ?? " ")) return false;
  let end = start + mark.length;
  while ((end = src.indexOf(mark, end)) !== -1) {
    const bad = src[end - 1] === "\\" || (!display && (/\s/.test(src[end - 1]!) || /\d/.test(src[end + 1] ?? "")));
    if (!bad) break;
    end++;
  }
  const tick = src.indexOf("`", start);                // never across a code span: `d$y` is R, not maths
  if (end === -1 || end === start + mark.length || (tick !== -1 && tick < end)) return false;
  if (!silent) {
    const t = state.push("math", "", 0);
    t.content = src.slice(start + mark.length, end);
    t.markup = mark;
  }
  state.pos = end + mark.length;
  return true;
});
md.renderer.rules.math = (tokens, i) =>
  katex.renderToString(tokens[i]!.content, { displayMode: tokens[i]!.markup === "$$", throwOnError: false });

/** The note's HTML. */
export function renderNote(text: string): string {
  return md.render(text);
}
