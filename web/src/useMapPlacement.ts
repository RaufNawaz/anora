// Where the map stands around the open sheets: a fit that keeps the selection clear of them, a
// clicked point moved out from under the card it opens, and the selection re-centred when a sheet
// grows, opens or closes.
import { useEffect, useRef, type RefObject } from "react";
import type { Grid, UnitCard } from "./api";
import { cellBBox } from "./geo";
import { sameSelection } from "./hash";
import type { MapHandle } from "./MapView";
import { isNarrow, SNAPS, snapHeights, type Snap } from "./sheet";
import { prefersReducedMotion } from "./theme";
import type { BBox, Selection } from "./types";

/** A clicked point kept at least this far (px) from the edge of a sheet that covers the map. */
const REVEAL_MARGIN = 72;

/** How long the phone's sheet takes to glide to a new height (app.css: --dur-3), else 0. */
export function glideMs(): number {
  return isNarrow() && !prefersReducedMotion() ? 280 : 0;
}

interface Placement {
  stage: RefObject<HTMLElement | null>;
  mapHandle: RefObject<MapHandle | null>;
  cardTitle: RefObject<HTMLHeadingElement | null>;
  /** Fit the map to the selection once its card is ready; move focus to the card's title then. */
  pendingFit: RefObject<boolean>;
  pendingFocus: RefObject<boolean>;
  /** A point clicked on the map, to be moved out from under the card that opens for it. */
  pendingReveal: RefObject<[number, number] | null>;
  selection: Selection;
  selCard: UnitCard | null;
  cardError: string | null;
  grid: Grid | null;
  gridError: string | null;
  snap: Snap;
  checksOpen: boolean;
}

/** Returns fit(box): the map fitted to a box, clear of the open sheets. */
export function useMapPlacement({ stage, mapHandle, cardTitle, pendingFit, pendingFocus, pendingReveal, selection, selCard, cardError, grid, gridError, snap, checksOpen }: Placement) {
  /** Map padding that keeps a fitted box clear of the open sheets. */
  function clearOfSheets(): { top: number; right: number; bottom: number; left: number } {
    const s = stage.current;
    if (!s) return { top: 32, right: 32, bottom: 32, left: 32 };
    const r = s.getBoundingClientRect();
    const pad = { top: 32, right: 32, bottom: 32, left: 32 };
    if (isNarrow()) {
      Object.assign(pad, { top: 24, right: 24, left: 24, bottom: 24 });
      // The dock, not the sheet: the sheet may still be sliding in (a transform). The open
      // section's panel stands over the map too, from outside it.
      const sheet = document.querySelector("#section-panel:not([hidden])") ?? s.querySelector(".dock");
      if (sheet) pad.bottom = Math.round(r.bottom - sheet.getBoundingClientRect().top) + 24;
    } else {
      const right = s.querySelector(".dock-right");
      const left = s.querySelector(".dock-left");
      if (right) pad.right = Math.round(r.right - right.getBoundingClientRect().left) + 24;
      if (left) pad.left = Math.round(left.getBoundingClientRect().right - r.left) + 24;
    }
    // MapLibre refuses a fit whose padding leaves no room; keep at least 40 px of map.
    if (pad.top + pad.bottom > r.height - 40) pad.bottom = Math.max(0, r.height - 40 - pad.top);
    if (pad.left + pad.right > r.width - 40) pad.left = Math.max(0, r.width - 40 - pad.right);
    return pad;
  }

  function fit(b: BBox) {
    mapHandle.current?.fitBounds(b, clearOfSheets());
  }

  // After each render: once the selection's card is on screen, fit to it and move focus to its
  // title (never while the title still reads "Loading"; a failed card takes focus too, so its
  // message is read).
  useEffect(() => {
    if (!pendingFit.current && !pendingFocus.current) return;
    let box: BBox | null = null;
    let settled = false;
    if (selection?.kind === "unit") {
      if (selCard) {
        box = selCard.unit.bbox;
        settled = true;
      } else if (cardError) {
        settled = true;
      }
    } else if (selection?.kind === "cell") {
      if (grid) {
        box = cellBBox(selection.id);
        settled = true;
      } else if (gridError) {
        settled = true;
      }
    } else {
      pendingFit.current = false;
      pendingFocus.current = false;
      return;
    }
    if (!settled) return;
    if (pendingFit.current && box) fit(box);
    pendingFit.current = false;
    if (pendingFocus.current) cardTitle.current?.focus();
    pendingFocus.current = false;
  });

  // A unit clicked on the map: if its card now covers the clicked point, move the map so the
  // point is clear of it.
  useEffect(() => {
    const pt = pendingReveal.current;
    pendingReveal.current = null;
    const s = stage.current;
    if (!pt || !selection || !s) return;
    const r = s.getBoundingClientRect();
    let dx = 0;
    let dy = 0;
    if (isNarrow()) {
      const coverTop = r.height - snapHeights(r.height)[snap];
      if (pt[1] > coverTop - REVEAL_MARGIN) dy = pt[1] - Math.max(REVEAL_MARGIN, coverTop - REVEAL_MARGIN);
    } else {
      const dock = s.querySelector(".dock-right");
      if (dock) {
        const edge = dock.getBoundingClientRect().left - r.left;
        if (pt[0] > edge - REVEAL_MARGIN) dx = pt[0] - Math.max(REVEAL_MARGIN, edge - REVEAL_MARGIN);
      }
    }
    if (dx || dy) mapHandle.current?.panBy(Math.round(dx), Math.round(dy));
    // Only when the selection changes; a sheet that grows, opens or closes is the next effect's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selection]);

  /** The selection's centre (its box's), when it is known. */
  function selectionCentre(): [number, number] | null {
    let b: BBox | null = null;
    if (selection?.kind === "unit") {
      if (selCard) b = selCard.unit.bbox;
    } else if (selection?.kind === "cell") {
      b = cellBBox(selection.id);
    }
    return b && b.every(Number.isFinite) ? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] : null;
  }

  /** Move the map so the selection's centre is in the middle of the map left uncovered by the
   * sheets (the same room clearOfSheets gives a fit). */
  function centreSelection() {
    const c = selectionCentre();
    const s = stage.current;
    const pt = c ? mapHandle.current?.project(c) : null;
    if (!pt || !s) return;
    const r = s.getBoundingClientRect();
    const pad = clearOfSheets();
    const tx = pad.left + (r.width - pad.left - pad.right) / 2;
    const ty = pad.top + (r.height - pad.top - pad.bottom) / 2;
    const dx = Math.round(pt[0] - tx);
    const dy = Math.round(pt[1] - ty);
    if (Math.abs(dx) > 1 || Math.abs(dy) > 1) mapHandle.current?.panBy(dx, dy);
  }

  // A bottom sheet grown, or a sheet opened or closed, with the same selection present: the
  // selection is centred in the map left uncovered. (A new selection is fitted or revealed above.)
  const sheetsBefore = useRef<{ checksOpen: boolean; snap: Snap; selection: Selection }>({ checksOpen, snap, selection });
  useEffect(() => {
    const prev = sheetsBefore.current;
    sheetsBefore.current = { checksOpen, snap, selection };
    if (!selection || !sameSelection(prev.selection, selection) || pendingFit.current) return;
    const grew = isNarrow() && SNAPS.indexOf(snap) > SNAPS.indexOf(prev.snap);
    if (!grew && prev.checksOpen === checksOpen) return;
    // Measured once the phone's sheet has glided to its new height.
    const wait = grew ? glideMs() : 0;
    if (!wait) {
      centreSelection();
      return;
    }
    const t = window.setTimeout(centreSelection, wait);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checksOpen, snap, selection]);

  return fit;
}
