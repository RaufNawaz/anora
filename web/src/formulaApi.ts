// The formula box's calls (src/anora/server/formula_routes.py). Both are POST behind the write guard: a formula
// names data, and the preview shows its values.
import { apiUrl, send } from "./api";

export type Language = "stata" | "r" | "python";

export interface FormulaCheck {
  ok: boolean;
  name: string | null;
  uses: string[];
  /** The formula typeset, as KaTeX reads it; null when it cannot be read. */
  latex: string | null;
  /** The line (Stata: lines) that makes the variable in each language; null when it cannot be read. */
  code: Record<Language, string> | null;
  /** What is wrong, and the character it points at (0 is the first). */
  error: { message: string; at: number | null } | null;
}

export interface FormulaPreview {
  n: number; missing: number; min: number | null; mean: number | null; max: number | null;
  bins: { lo: number; hi: number; n: number }[];
}

export const formulaApi = {
  check: (text: string, unit: string) => send<FormulaCheck>("POST", apiUrl("/api/formula/check"), { text, unit }),
  /** Refused (403, the reason as the error) while the formula names a blinded outcome. */
  preview: (text: string, unit: string) => send<FormulaPreview>("POST", apiUrl("/api/formula/preview"), { text, unit }),
};
