// The map's hover tooltip. It keeps its own state, so a mouse move re-renders this element alone,
// not the app (and not the find box's option list). It is placed after it is measured: right of
// and below the pointer, flipped left or up when it would cross the stage's edge, and clamped
// inside the stage. It sits under the sheets (z-index in app.css), and a touch hides it: a tap
// is followed by emulated mouse events that would otherwise leave it stuck on the screen.
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref, type RefObject } from "react";
import type { HoverInfo } from "./types";

export interface TooltipHandle {
  show(h: HoverInfo | null): void;
}

const OFFSET = 14;
const MARGIN = 8;
/** After a touch, hover reports are ignored for this long. */
const TOUCH_QUIET_MS = 800;

/** The map's hover box; callers set it through handle.show (null hides it). */
export default function Tooltip(props: { handle: Ref<TooltipHandle>; stage: RefObject<HTMLElement | null> }) {
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const el = useRef<HTMLDivElement>(null);
  const quietUntil = useRef(0);

  useImperativeHandle(props.handle, () => ({
    show(h) {
      if (h && performance.now() < quietUntil.current) return;
      setHover((prev) => (prev === h ? prev : h));
    },
  }), []);

  useEffect(() => {
    const stage = props.stage.current;
    if (!stage) return;
    const hide = () => setHover(null);
    const touch = (e: PointerEvent | TouchEvent) => {
      if ("pointerType" in e && e.pointerType === "mouse") return;
      quietUntil.current = performance.now() + TOUCH_QUIET_MS;
      setHover(null);
    };
    stage.addEventListener("pointerleave", hide);
    stage.addEventListener("pointerdown", touch, { capture: true });
    stage.addEventListener("pointerup", touch, { capture: true });
    stage.addEventListener("pointercancel", touch, { capture: true });
    stage.addEventListener("touchend", touch, { capture: true });
    return () => {
      stage.removeEventListener("pointerleave", hide);
      stage.removeEventListener("pointerdown", touch, { capture: true });
      stage.removeEventListener("pointerup", touch, { capture: true });
      stage.removeEventListener("pointercancel", touch, { capture: true });
      stage.removeEventListener("touchend", touch, { capture: true });
    };
  }, [props.stage]);

  useLayoutEffect(() => {
    const t = el.current;
    const stage = props.stage.current;
    if (!t || !stage || !hover) return;
    const W = stage.clientWidth;
    const H = stage.clientHeight;
    const w = t.offsetWidth;
    const h = t.offsetHeight;
    let x = hover.x + OFFSET;
    if (x + w > W - MARGIN) x = hover.x - OFFSET - w;
    let y = hover.y + OFFSET;
    if (y + h > H - MARGIN) y = hover.y - OFFSET - h;
    x = Math.max(MARGIN, Math.min(x, W - w - MARGIN));
    y = Math.max(MARGIN, Math.min(y, H - h - MARGIN));
    t.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    t.style.visibility = "visible";
  }, [hover, props.stage]);

  if (!hover) return null;
  return (
    <div ref={el} className="tooltip" aria-hidden="true">
      <div className="tt-title">{hover.title}</div>
      <div className="tt-sub">{hover.subtitle}</div>
      {hover.detail && <div className="tt-sub tt-detail">{hover.detail}</div>}
    </div>
  );
}
