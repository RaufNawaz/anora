import { useEffect, useState } from "react";
import { api, type UnitCard } from "./api";
import { message } from "./format";
import type { Selection } from "./types";

/** The card for the selected unit (GET /api/units/{id}), with its error and a retry. */
export function useUnitCard(selection: Selection) {
  const [card, setCard] = useState<UnitCard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const selUnitId = selection?.kind === "unit" ? selection.id : null;
  const selUnitLevel = selection?.kind === "unit" ? selection.level : null;
  // cancelled drops the answer for a unit no longer selected.
  useEffect(() => {
    if (selUnitId === null || selUnitLevel === null) {
      setCard(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.unit(selUnitId, selUnitLevel).then((c) => {
      if (!cancelled) setCard(c);
    }).catch((e) => {
      if (cancelled) return;
      setCard(null);
      setError(message(e));
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [selUnitId, selUnitLevel, attempt]);
  // The card only while it is the selected unit's: an earlier unit's stays in state until the next lands.
  const selCard = card && selection?.kind === "unit" && card.unit.unit_id === selection.id && card.unit.level === selection.level ? card : null;
  return { selCard, error, loading, retry: () => setAttempt((n) => n + 1) };
}
