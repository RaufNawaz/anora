// The bar above the map: the study area's name and facts, and the checks, palette and theme buttons.
import type { RefObject } from "react";
import { Moon, Search, Sun } from "lucide-react";
import { StatusIcon, type summariseChecks } from "./Panels";
import { MAC } from "./Palette";

/** The page's header: the study area's name and facts, the frame checks' chip, the palette's button and the theme's. */
export default function Header(props: {
  title: string;
  /** The study area's own label from anora.toml, if it has one (then title is it). */
  ownLabel: boolean;
  facts: string[];
  summary: ReturnType<typeof summariseChecks>;
  checksError: string | null;
  checksOpen: boolean;
  checksButton: RefObject<HTMLButtonElement | null>;
  onChecks: () => void;
  onPalette: () => void;
  theme: string;
  onTheme: () => void;
}) {
  const { summary, theme } = props;
  return (
    <header className="top">
      <div className="ident">
        <div className="title-row">
          <h1>{props.title}</h1>
          {props.ownLabel && <span className="own-label" title="Your label for the study area, from anora.toml; the boundary file does not use it">your label</span>}
        </div>
        <p className="meta">
          {props.facts.map((f) => <span key={f}>{f}</span>)}
        </p>
      </div>
      <div className="actions">
        <button ref={props.checksButton} type="button" className={`chip chip-${summary.worst?.toLowerCase() ?? "none"}`}
          aria-expanded={props.checksOpen} aria-controls="checks-panel" onClick={props.onChecks}
          title={summary.worst && summary.worst !== "pass" ? `${summary.text} (${summary.tally})` : undefined}>
          {summary.worst && summary.worst !== "pass" ? <StatusIcon result={summary.worst} /> : null}
          {summary.name ? (
            <span className="chip-text">
              <span className="chip-name">{summary.name}</span><span className="chip-verdict">{summary.text.slice(summary.name.length)}</span>
            </span>
          ) : <span>{summary.worst === null ? (props.checksError ? "Checks unavailable" : "Checks: running") : summary.text}</span>}
        </button>
        <button type="button" className="palette-open" onClick={props.onPalette}
          aria-keyshortcuts={MAC ? "Meta+K" : "Control+K"} aria-label={`Go to a level, a place, a column or an action (${MAC ? "Cmd" : "Ctrl"}+K)`}
          title={`Go to anything (${MAC ? "⌘K" : "Ctrl+K"})`}>
          <Search size={15} aria-hidden="true" /><kbd>{MAC ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        <button type="button" className="icon-btn" onClick={props.onTheme}
          aria-label={theme === "dark" ? "Use the light theme" : "Use the dark theme"}
          title={theme === "dark" ? "Use the light theme" : "Use the dark theme"}>
          {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
        </button>
      </div>
    </header>
  );
}
