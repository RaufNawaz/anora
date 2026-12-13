// What the figure sheet draws from the map on screen: its key, its shown level as vectors, and the
// boundaries' credit.
import type { RefObject } from "react";
import type { Project, UnitFeatureCollection } from "./api";
import { cssVar } from "./basemap";
import { kindsFigureKey, type KindsMap } from "./Crosswalk";
import type { useDataLayer } from "./Data";
import { over, type VectorLevel } from "./figure";
import type { FigureSource } from "./FigureSheet";
import type { LevelKey, MapKey } from "./hash";
import { multiFigureKey, residualFigureKey, singleFigureKey, type FigureKey, type Multi, type ResidualMap } from "./Maps";
import type { Choropleth, ContextLevel, MapHandle } from "./MapView";

const PROVIDER_LABEL: Record<string, string> = { gadm: "GADM", ocha: "OCHA COD-AB", local: "local files" };

/** The boundary file's provider, as the header and the credit name it. */
export function providerLabel(project: Project): string {
  return PROVIDER_LABEL[project.provider] ?? project.provider;
}

/** The boundaries' credit for the map's credit line, on every screenshot: the source and version,
 * and the licence's short name, or that the project records them as not redistributable. */
export function boundaryCredit(project: Project): string {
  const b = project.boundaries;
  const terms = !b ? "" : !b.redistributable ? ", not for redistribution"
    : `, ${b.licence.match(/\(([^()]+)\)\s*$/)?.[1] ?? b.licence}`;
  return `Boundaries: ${providerLabel(project)} ${project.version}${terms}`;
}

interface Shown {
  map: RefObject<MapHandle | null>;
  project: Project;
  /** The layers drawn, of which the first present wins: kinds, then a residual map, then compare or composite, then the column. */
  kinds: KindsMap | null;
  residual: ResidualMap | null;
  residualMap: Choropleth | null;
  multiKey: MapKey | null;
  multiDrawn: Multi | null;
  drawn: ReturnType<typeof useDataLayer>["drawn"];
  choropleth: Choropleth | null;
  level: LevelKey;
  geometry: Record<number, UnitFeatureCollection>;
  context: ContextLevel[];
}

export function figureSource(s: Shown): FigureSource {
  const { kinds, residual, residualMap, multiKey, multiDrawn, drawn, choropleth, level: drawLevel, geometry } = s;
  return {
    map: s.map,
    boundaries: boundaryCredit(s.project),
    name: `anora-${(s.project.country || "map").toLowerCase()}`,
    figureKey: (): FigureKey | null => {
      const colour = (v: string) => cssVar(v);
      if (kinds) return kindsFigureKey(kinds, colour);
      if (residual && residualMap) return residualFigureKey(residual.id, residualMap, colour);
      if (multiKey) return multiDrawn ? multiFigureKey(multiDrawn, colour) : null;
      return drawn?.classes ? singleFigureKey(drawn.dataset, drawn.shown.column, drawn.classes, colour) : null;
    },
    vector: (): VectorLevel[] | null => {
      if (typeof drawLevel !== "number") return null;
      const land = cssVar("--map-plain");
      const line = over(cssVar("--map-line"), land, Number(cssVar("--map-line-opacity")) || 0.6);
      const ch = choropleth && choropleth.level === drawLevel ? choropleth : null;
      const fillOf = new Map<string, string>();
      if (ch) {
        const op = Number(cssVar("--data-opacity")) || 0.88;
        ch.units.forEach((ids, k) => { const c = over(cssVar(`--${ch.palette ?? "data"}-${ch.steps[k]}`), land, op); for (const id of ids) fillOf.set(id, c); });
      }
      const plain = over(cssVar("--map-fill"), land, Number(cssVar("--map-fill-opacity")) || 0.05);
      const none = new Set(ch?.noData ?? []);
      const shown = geometry[drawLevel];
      if (!shown) return null;
      return [
        { fc: shown, fill: (id) => (ch ? fillOf.get(id) ?? null : plain), hatch: (id) => none.has(id), stroke: line, sw: drawLevel <= 0 ? 1.2 : drawLevel === 1 ? 0.8 : 0.4 },
        ...s.context.map((c) => ({ fc: c.geometry, fill: () => null, hatch: () => false, stroke: line, sw: c.level === 0 ? 1.2 : 0.9 })),
      ];
    },
  };
}
