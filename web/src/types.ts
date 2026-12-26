export type Selection =
  | { kind: "unit"; id: string; level: number }
  | { kind: "cell"; id: string }
  | null;

export interface HoverInfo {
  x: number;
  y: number;
  title: string;
  subtitle: string;
  /** A third line: a unit's values in compare two or a composite. */
  detail?: string;
}

/** "fallback": OpenFreeMap was chosen but could not be fetched, so the bundled basemap is shown. */
export type BasemapStatus = "loading" | "loaded" | "unavailable" | "fallback";

export type BBox = [number, number, number, number];
