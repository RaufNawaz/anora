// The course's calls (src/anora/server/course_routes.py, anora.course; PLAN_1_0 0.4 COURSE): the student's tasks and
// Hand in, the lecturer's course folder, the students' project and Grade. Kept out of api.ts, as paperApi.ts is, so
// parallel lanes do not edit the same lines.
import { get, send } from "./api";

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
  | { role: "student"; sees: string; title: string; tasks: CourseTask[]; sheet: string }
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

export const courseApi = {
  state: () => get<CourseState>("/api/course"),
  make: (title: string) => send<CourseState>("POST", "/api/course", { title }),
  task: (test: string, prompt: string, points: number) =>
    send<{ task: CourseTask; course: CourseFolder }>("POST", "/api/course/task", { test, prompt, points }),
  pack: (out: string) => send<{ out: string; left_out: { what: string; why: string }[] }>("POST", "/api/course/pack", { out }),
  grade: (folder: string) => send<Graded>("POST", "/api/course/grade", { folder }),
  handIn: () => send<HandedIn>("POST", "/api/course/handin"),
};
