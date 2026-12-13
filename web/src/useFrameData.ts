// The frame the map draws from: each level's unit names, its geometry and the hexagon grid, loaded
// as the page needs them and then, once the first level is drawn, the rest in idle time.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Grid, type Project, type UnitFeatureCollection, type UnitRow } from "./api";
import { message } from "./format";
import { whenIdle } from "./geo";

export function useFrameData(project: Project | null, needGeometry: number[], needGrid: boolean, firstDrawn: boolean) {
  const [names, setNames] = useState<Record<number, Map<string, UnitRow>>>({});
  const [geometry, setGeometry] = useState<Record<number, UnitFeatureCollection>>({});
  const [geometryErrors, setGeometryErrors] = useState<Record<number, string>>({});
  const [grid, setGrid] = useState<Grid | null>(null);
  const [gridError, setGridError] = useState<string | null>(null);
  /** Requests for geometry and the grid under way, by key ("geometry:2", "grid"), so that none is
   * made twice (a prefetch and the level asked for). */
  const inflight = useRef(new Map<string, Promise<void>>());

  useEffect(() => {
    if (!project) return;
    // Names are a convenience (tooltips fall back to ids), but find needs them: two more tries.
    const loadNames = (level: number, tries: number) => api.units(level).then((rows) => {
      setNames((prev) => ({ ...prev, [level]: new Map(rows.map((r) => [r.unit_id, r])) }));
    }).catch(() => { if (tries > 0) setTimeout(() => loadNames(level, tries - 1), 5000); });
    for (const lv of project.levels) loadNames(lv.level, 2);
  }, [project]);

  // What is loaded, and what the page needs now, as of this render (read by the loaders below,
  // which also run from the idle-time prefetch).
  const have = useRef({ geometry, geometryErrors, grid, gridError });
  have.current = { geometry, geometryErrors, grid, gridError };
  const needed = useRef(new Set<string>());
  needed.current = new Set([...needGeometry.map((l) => `geometry:${l}`), ...(needGrid ? ["grid"] : [])]);

  /** Fetch a level's geometry unless it is here, has failed, or is on its way (then its request
   * is returned). A failure is kept (and shown) only if the level is needed when it fails; a
   * prefetch that fails is dropped, and the level is asked for again when it is needed. */
  const loadGeometry = useCallback((l: number): Promise<void> | null => {
    const key = `geometry:${l}`;
    const running = inflight.current.get(key);
    if (running) return running;
    if (have.current.geometry[l] || have.current.geometryErrors[l]) return null;
    const p = api.geometry(l)
      .then((fc) => setGeometry((prev) => ({ ...prev, [l]: fc })))
      .catch((e) => {
        if (needed.current.has(key)) setGeometryErrors((prev) => ({ ...prev, [l]: message(e) }));
      })
      .finally(() => inflight.current.delete(key));
    inflight.current.set(key, p);
    return p;
  }, []);

  const loadGrid = useCallback((): Promise<void> | null => {
    const running = inflight.current.get("grid");
    if (running) return running;
    if (have.current.grid || have.current.gridError) return null;
    const p = api.grid()
      .then(setGrid)
      .catch((e) => {
        if (needed.current.has("grid")) setGridError(message(e));
      })
      .finally(() => inflight.current.delete("grid"));
    inflight.current.set("grid", p);
    return p;
  }, []);

  useEffect(() => {
    for (const l of needGeometry) void loadGeometry(l);
  }, [needGeometry, geometry, geometryErrors, loadGeometry]);

  useEffect(() => {
    if (needGrid) void loadGrid();
  }, [needGrid, grid, gridError, loadGrid]);

  // Once the first level is drawn: every other level's geometry and the grid, one request at a
  // time, each in idle time, so that a later switch is only a switch. No pill for these.
  useEffect(() => {
    if (!firstDrawn || !project) return;
    const queue: (() => Promise<void> | null)[] = [
      ...project.levels.map((l) => () => loadGeometry(l.level)),
      () => loadGrid(),
    ];
    let stopped = false;
    let cancel = () => {};
    const step = () => {
      if (stopped) return;
      cancel = whenIdle(() => {
        while (!stopped && queue.length) {
          const p = queue.shift()!();
          if (p) {
            void p.finally(step);
            return;
          }
        }
      }, 3000, 200);
    };
    step();
    return () => {
      stopped = true;
      cancel();
    };
  }, [firstDrawn, project, loadGeometry, loadGrid]);

  /** Forget the failures, so the loaders ask again (the pills' Try again). */
  const retryAll = useCallback(() => {
    setGeometryErrors({});
    setGridError(null);
  }, []);
  const retryGrid = useCallback(() => setGridError(null), []);

  return { names, geometry, geometryErrors, grid, gridError, retryAll, retryGrid };
}
