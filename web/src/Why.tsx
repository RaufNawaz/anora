// The voice of a form (docs/VISION_1_0.md, "Voice: the fact first, the reason one click away"): at most one sentence
// before the form's first control, the rest behind an inline "Why", a button whose aria-expanded says whether the
// reason is shown. The reason stays in the page while hidden (the hidden attribute), so aria-controls always names it.
import { useId, useState, type ReactNode } from "react";

/** <Lead>: the one sentence, then "Why", then the rest when asked. id names the sentence's paragraph (a form's
 * aria-describedby points at it). */
export function Lead(props: { id?: string; className?: string; children: ReactNode; why: ReactNode }) {
  const [open, setOpen] = useState(false);
  const rest = `${useId()}-why`;
  return (
    <>
      <p id={props.id} className={`note lead ${props.className ?? ""}`.trim()}>{props.children}{" "}
        <button type="button" className="link why" aria-expanded={open} aria-controls={rest}
          onClick={() => setOpen((o) => !o)}>Why</button></p>
      <p id={rest} className="note why-text" hidden={!open}>{props.why}</p>
    </>
  );
}
