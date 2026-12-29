// The course's calls (src/anora/server/course_routes.py, anora.course; PLAN_1_0 0.4 COURSE): the student's tasks and
// Hand in, the lecturer's course folder, the students' project and Grade. Kept out of api.ts, as paperApi.ts is, so
// parallel lanes do not edit the same lines.
import { apiUrl, get, send, type Curve, type Entry } from "./api";

/** A task as course.toml holds it; a student's sheet carries only id, prompt and points. */
export interface CourseTask {
  id: string; prompt: string; points: number;
  unit?: string; y?: string; tf_y?: string; term?: string; tf_term?: string; sign?: string | null; b?: number; tol?: number; from_test?: string;
}

/** The lecturer's course folder (course/ in the project), its sheet as Markdown. */
export interface CourseFolder { title: string; tasks: CourseTask[]; sheet: string; lab?: string | null }

/** GET /api/course: a student's project, any other project (the lecturer's), or a bare frame. `sees` is the sentence
 * the sheet starts with and the log shows beside Hide. */
export type CourseState =
  | { role: "student"; sees: string; title: string; tasks: CourseTask[]; lab?: string | null; sheet: string }
  | { role: "lecturer"; sees: string; course: CourseFolder | null }
  | { role: "none"; sees: string };

export interface CourseCheck { check: string; result: "PASS" | "FAIL" | "WARN" | "SKIP"; detail: string }
export interface HandedIn { ok: true; name: string; download: string; checks: CourseCheck[] }

/** POST /api/course/grade: each zip graded by refitting its answers on the course project (no submitted code run). */
export interface Graded {
  results: { submission: string; authors: string[]; verified: boolean; points: number; max: number }[];
  shared: Record<string, string[]>;
  table: { columns: string[]; rows: Record<string, string>[] };
  csv: string;
}

/** One student's tries at the lab's outcome (course.tries): the first p below 0.05 and what BH made of it, read from the log. */
export interface LabRow {
  submission: string; read: boolean; why?: string; authors?: string[]; tries?: number; hidden?: number; m?: number;
  first?: { id: string; before: number; p: number; p_bh: number | null; m: number; term: string; tf: string; hidden: boolean } | null;
}

/** POST /api/course/debrief: the lab's debrief and the class's specification curve (the curve's own code). */
export interface Debrief { outcome: string; rows: LabRow[]; curve: Curve | null; entry: Entry | null }

export const courseApi = {
  debrief: (folder: string) => send<Debrief>("POST", apiUrl("/api/course/debrief"), { folder }),
  state: () => get<CourseState>(apiUrl("/api/course")),
  make: (title: string) => send<CourseState>("POST", apiUrl("/api/course"), { title }),
  task: (test: string, prompt: string, points: number) =>
    send<{ task: CourseTask; course: CourseFolder }>("POST", apiUrl("/api/course/task"), { test, prompt, points }),
  pack: (out: string) => send<{ out: string; left_out: { what: string; why: string }[] }>("POST", apiUrl("/api/course/pack"), { out }),
  grade: (folder: string) => send<Graded>("POST", apiUrl("/api/course/grade"), { folder }),
  handIn: () => send<HandedIn>("POST", apiUrl("/api/course/handin")),
};
