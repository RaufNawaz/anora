// A note's preview: Markdown with $...$ and $$...$$ typeset by KaTeX (src/noteHtml.ts makes the HTML safe to set).
import { useMemo } from "react";
import "katex/dist/katex.min.css";
import { renderNote } from "./noteHtml";
import "./formula.css";

export function NotesPreview({ text }: { text: string }) {
  const html = useMemo(() => renderNote(text), [text]);
  return <div className="notes-preview" dangerouslySetInnerHTML={{ __html: html }} />;
}
