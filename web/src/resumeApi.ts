// Checkpoints and Resume (PLAN_1_0 RESUME; docs/SPEC_LAUNCHER.md, "Checkpoints and Resume"): the project's tests and
// runs a stopped server left (src/anora/server/resume_routes.py), and the words both the start screen and the Test
// section use for why a job stopped and when it goes on.
import { apiUrl, get, send } from "./api";

/** A checkpoint of a job not running now (anora.resume.Checkpoint.view). */
export interface Unfinished {
  id: string;
  kind: string;
  steps: string[];
  splittable: boolean;
  why: "rate" | "network" | "stopped";
  error: string | null;
  created: string | null;
  updated: string | null;
  args: Record<string, unknown>;
}

/** A limit a job is waiting out (anora.analysis.jobs: status()["limit"]), with the tries it is allowed. */
export interface Limit { why: "rate" | "network"; wait: number | null; status: number | null; of: number }

export const resumeApi = {
  unfinished: () => get<{ jobs: Unfinished[] }>(apiUrl("/api/unfinished")),
  resume: (id: string) => send<{ job: string }>("POST", apiUrl(`/api/jobs/${encodeURIComponent(id)}/resume`)),
  discard: (id: string) => send<{ discarded: string }>("POST", apiUrl(`/api/jobs/${encodeURIComponent(id)}/discard`)),
};

/** Why a job stopped, in words. */
export function whyStopped(why: string): string {
  return why === "rate" ? "the host asked Anora to wait (too many requests)"
    : why === "network" ? "the network dropped" : "Anora stopped before it finished";
}

/** A job waiting out a limit: what it waits for and the countdown, "trying again in 12 s (try 1 of 3)". */
export function waitingText(limit: Limit | null | undefined, wait: number | null | undefined, tries: number | undefined): string {
  const what = limit?.why === "rate" ? "The host asked Anora to wait (too many requests)" : "The network dropped";
  return `${what}: trying again in ${Math.ceil(wait ?? 0)} s (try ${tries ?? 1} of ${limit?.of ?? 3})`;
}

/** When the checkpoint was last written, as the person's clock reads it. */
export function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString() : "";
}
