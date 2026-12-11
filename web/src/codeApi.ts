// The Code view's calls (Code.tsx): every /api/code route of src/anora/server/code_routes.py, typed as
// docs/PLAN_WORKBENCH_CONTRACT.md fixes them. Reads go through api.ts's get, changes through its send
// (the X-Anora header the server's write guard asks for); DELETE, which send does not take, is below.
import { get, send, SERVER_DID_NOT_ANSWER } from "./api";

export type CodeLanguage = "stata" | "r" | "python";

/** A unit level that code can work on, and its main file (code/main_<unit><ext>). */
export interface CodeUnit {
  key: string;
  name: string;
  plural: string;
  main: string;
  main_exists: boolean;
}

/** GET /api/code/state: the project's language (null until chosen), the programs found, and the levels. */
export interface CodeState {
  language: CodeLanguage | null;
  available: CodeLanguage[];
  ext: string;
  units: CodeUnit[];
}

/** One row of the file tree (anora.workbench.files.tree); paths are POSIX, relative to the project folder. */
export interface CodeEntry {
  path: string;
  kind: "file" | "dir";
  writable: boolean;
  size: number;
}

/** A file as read (anora.workbench.files.read); `unit` is the level a code file works on, null for others. */
export interface CodeFile {
  path: string;
  text: string;
  sha256: string;
  writable: boolean;
  unit: string | null;
}

/** A numeric column a run made: its summary, and whether a variable of that name exists (and with the same values). */
export interface NewVariable {
  name: string;
  n: number;
  missing: number;
  min: number | null;
  mean: number | null;
  max: number | null;
  exists: boolean;
  same: boolean;
  /** The file that owns the existing variable, if any. */
  owner: string | null;
}

/** A run of a file (anora.workbench.run.run_file), as GET /api/code/runs/{id} returns it. */
export interface CodeRun {
  id: string;
  path: string;
  unit: string | null;
  language: CodeLanguage;
  state: "running" | "done" | "failed";
  ok: boolean;
  seconds: number | null;
  /** The end of the program's output. */
  output: string;
  error: string | null;
  /** Units handed to the file, and how many the script dropped (they get no value for a new variable). */
  units: number | null;
  dropped: number | null;
  new: NewVariable[];
  refused: { name: string; why: string }[];
}

/** POST /api/code/add-to-main: the level's main file before and after the conjecture file's body is appended. */
export interface MainDiff {
  main: string;
  before: string;
  after: string;
  /** The main file's SHA-256 (see addToMain). */
  sha256: string;
}

export interface Pick {
  name: string;
  label: string;
  replace: boolean;
}

/** DELETE with the write guard's header; the answer is 204, which api.ts's request would try to read as JSON. */
async function del(path: string): Promise<void> {
  let r: Response;
  try {
    r = await fetch(path, { method: "DELETE", headers: { "X-Anora": "1", Accept: "application/json" } });
  } catch (e) {
    console.error(`DELETE ${path} failed:`, e);
    throw new Error(SERVER_DID_NOT_ANSWER);
  }
  if (r.ok) return;
  const body = (await r.json().catch(() => null)) as { detail?: unknown } | null;
  throw new Error(typeof body?.detail === "string" && body.detail ? body.detail : `the server answered ${r.status}`);
}

const q = encodeURIComponent;

/** Every /api/code route by name. */
export const codeApi = {
  state: () => get<CodeState>("/api/code/state"),
  setLanguage: (language: CodeLanguage) => send<CodeState>("PUT", "/api/code/language", { language }),
  tree: () => get<{ entries: CodeEntry[] }>("/api/code/tree"),
  read: (path: string) => get<CodeFile>(`/api/code/file?path=${q(path)}`),
  /** Refused (409) when `base_sha256` is not the file's hash on disk now; null writes regardless. */
  write: (path: string, text: string, base_sha256: string | null) =>
    send<{ path: string; sha256: string }>("PUT", "/api/code/file", { path, text, base_sha256 }),
  /** A new file with its table lines written for `unit`; `unit` null makes a note. */
  create: (path: string, unit: string | null) => send<CodeFile>("POST", "/api/code/file", { path, unit }),
  rename: (from: string, to: string) => send<{ path: string }>("POST", "/api/code/rename", { from, to }),
  remove: (path: string) => del(`/api/code/file?path=${q(path)}`),
  run: (path: string) => send<{ id: string }>("POST", "/api/code/run", { path }),
  runResult: (id: string) => get<CodeRun>(`/api/code/runs/${q(id)}`),
  keep: (run: string, picks: Pick[]) => send<{ kept: string[] }>("POST", "/api/code/keep", { run, picks }),
  /** With `write` false nothing is written: the diff to show. With `write` true, `base_sha256` is the main
   * file's hash the diff was made against, so a change on disk in between is refused. */
  addToMain: (path: string, write: boolean, base_sha256: string | null) =>
    send<MainDiff>("POST", "/api/code/add-to-main", { path, write, base_sha256 }),
  runAll: () => send<{ ids: string[] }>("POST", "/api/code/run-all"),
};

/** Ask after a run until it is done or failed (or `stop` says the asker is gone: null). */
export async function pollRun(id: string, onTick: (r: CodeRun) => void, stop: () => boolean): Promise<CodeRun | null> {
  for (;;) {
    if (stop()) return null;
    const r = await codeApi.runResult(id);
    if (stop()) return null;
    onTick(r);
    if (r.state !== "running") return r;
    await new Promise((ok) => setTimeout(ok, 600));
  }
}
