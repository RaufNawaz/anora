// The optional AI's routes (src/anora/server/ai_routes.py). The key is sent once, in connect, and never comes back:
// the connection says only where the key comes from.
import { apiUrl, get, send } from "./api";

export interface AiConnection {
  provider: "anthropic" | "openai";
  model: string;
  base_url: string;
  /** Where the key comes from: the OS keychain, ai.json in the settings folder (a system with no keychain), the
   * provider's environment variable, or none (a local model). */
  key_from: "keychain" | "file" | "environment" | null;
  /** The system's keychain by name ("the macOS Keychain", ...), or null when ai.json must hold a key. */
  keychain: string | null;
  env: string;
  /** The researcher has read the notice for this provider and address. */
  noticed: boolean;
  notice: string;
}

/** One tool call the AI asked for, and what was sent back to it (granted null: not yet answered). */
export interface AiCall {
  id: string;
  tool: string;
  args: Record<string, unknown> | null;
  kind: number | null;
  granted: boolean | null;
  sent: string | null;
  error: boolean;
}

export type AiStep =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; note: string | null; calls: AiCall[] }
  | { role: "note"; text: string };

/** What the AI asks for and waits on: the kind of access, and for code the file (kind 6 its diff; kind 7 its text). */
export interface AiPending {
  id: string;
  tool: string;
  kind: number;
  text: string;
  args: Record<string, unknown>;
  dataset: string | null;
  scopes: AiScope[];
  warning: string | null;
  file: { path: string; text: string | null; diff: string | null; error: string | null } | null;
}

export type AiScope = "once" | "session" | "always";

export interface AiGrant { kind: number; dataset: string | null; scope: "session" | "always"; text: string }

export interface AiState {
  connection: AiConnection | null;
  /** Where a key saved now goes: the system's keychain by name, or null for ai.json in the settings folder. */
  keychain: string | null;
  providers: { key: AiConnection["provider"]; label: string; default_url: string; env: string }[];
  kinds: Record<string, { text: string; scopes: AiScope[] }>;
  grants: AiGrant[];
  steps: AiStep[];
  pending: AiPending | null;
  /** The model or a tool is still running: poll. */
  busy: boolean;
  /** A limit (a 429, the network) being waited out before the turn is asked again: seconds left, of how many tries. */
  waiting?: { wait: number; why: "rate" | "network"; try: number; of: number } | null;
  /** A turn a limit stopped: Resume asks it again (PLAN_1_0 RESUME). */
  resumable?: boolean;
}

export interface AiConnect { provider: string; model: string; base_url: string | null; key: string | null }

export const aiApi = {
  state: () => get<AiState>(apiUrl("/api/ai")),
  connect: (b: AiConnect) => send<AiState>("POST", apiUrl("/api/ai/connect"), b),
  disconnect: () => send<AiState>("POST", apiUrl("/api/ai/disconnect")),
  notice: () => send<AiState>("POST", apiUrl("/api/ai/notice")),
  models: () => send<{ models: string[] }>("POST", apiUrl("/api/ai/models")),
  message: (text: string) => send<AiState>("POST", apiUrl("/api/ai/message"), { text }),
  answer: (choice: AiScope | "refuse") => send<AiState>("POST", apiUrl("/api/ai/answer"), { choice }),
  revoke: (kind: number, dataset: string | null) => send<AiState>("POST", apiUrl("/api/ai/revoke"), { kind, dataset }),
  clear: () => send<AiState>("POST", apiUrl("/api/ai/clear")),
  resume: () => send<AiState>("POST", apiUrl("/api/ai/resume")),
  stop: () => send<AiState>("POST", apiUrl("/api/ai/stop")),
};
