// The page's side of the network ledger and the Content-Security-Policy (PLAN_1_0 0.3, decision 11;
// src/anora/server/ledger_routes.py).
//
// The policy comes with the page from the server, so the server must know the basemap choice when it serves the
// page; the choice itself lives in this browser (settingsStore.ts). This module tells the server (PUT /api/network)
// whenever the choice changes, and when the page loads (a choice made on another port's page, or imported, is this
// page's to tell). A choice that needs a host the page's own policy does not yet allow (OpenFreeMap chosen) reloads
// the page once, after the server has it, because a policy can only widen with a new page; a choice that narrows it
// needs no reload (the page asks the host no more, and the next page's policy leaves it out).
//
// It also reports to the ledger what only the page sees: requests it made to another host, counted per host by
// countRequest and sent every 30 s and when the page is hidden; and each request its policy refused (the
// securitypolicyviolation event), once a minute per host and directive. Only host names and counts are sent, never a
// path. The policy lets the page reach no other host but an opted-in one, and only the basemap asks one: its style
// (basemap.ts loadBasemap) and everything MapLibre loads for it (MapView's transformRequest, called on this thread for
// each tile, sprite and glyph request, also those its workers then fetch). Their sizes are not shown to the page.
import { request } from "./api";
import { safe, shown, subscribe, type Settings } from "./settingsStore";

export interface LedgerLine {
  t: string; kind: "request" | "page" | "blocked" | "grant" | "may" | "install"; host?: string; method?: string;
  status?: number; error?: string; sent?: number; received?: number; n?: number; on?: boolean; action: string;
}
export interface Ledger {
  lines: LedgerLine[];
  grants: Record<string, boolean>;
  opt_ins: Record<string, { hosts: string[]; label: string; why: string; on: boolean }>;
  may: { program: string; found: boolean }[];
  path: string;
}

const W = { "X-Anora": "1", "Content-Type": "application/json" };
const FLUSH_MS = 30_000;
const BLOCKED_EVERY_MS = 60_000;
/** Set in this tab's session for the one reload a widening choice makes, so a server that will not keep the
 * choice (a project opened read-only refuses every change) never reloads the page twice. */
const RELOADED = "anora.cspReload";

export const ledgerApi = {
  read: () => request<Ledger>("GET", "/api/ledger"),
  grants: () => request<{ grants: Record<string, boolean> }>("GET", "/api/network"),
  grant: (g: Record<string, boolean>) => request<{ grants: Record<string, boolean> }>("PUT", "/api/network", { headers: W, body: JSON.stringify(g) }, null),
  installR: (packages: string[]) => request<{ installed: string[]; missing: string[]; log_tail: string }>(
    "POST", "/api/tools/r/install", { headers: W, body: JSON.stringify({ packages }) }, null),
};

/** What this page's own policy allowed when it was served (asked as the page loads). */
let pagePermits: Record<string, boolean> | null = null;

/** False once it is known that this page's policy refuses OpenFreeMap's host (chosen, and the page about to reload),
 * so the basemap does not ask a host the policy would refuse; true while not yet known. */
export function pagePermitsOpenFreeMap(): boolean {
  return pagePermits?.openfreemap !== false;
}

/** Tell the server the basemap choice; reload when it widens past this page's own policy. */
async function tell(s: Settings) {
  const want = s.basemapSource === "openfreemap";
  try {
    const { grants } = await ledgerApi.grant({ openfreemap: want });
    if (want && grants.openfreemap && pagePermits && !pagePermits.openfreemap && !sessionStorage.getItem(RELOADED)) {
      sessionStorage.setItem(RELOADED, "1");
      window.setTimeout(() => window.location.reload(), 300);
    }
  } catch {
    /* not kept (a read-only project, or no server): the map says OpenFreeMap could not be reached */
  }
}

async function start() {
  try {
    pagePermits = (await ledgerApi.grants()).grants;
  } catch {
    return;
  }
  // This page was served with the choice it shows: the one reload, if any, is spent.
  if (pagePermits.openfreemap === (shown().basemapSource === "openfreemap")) sessionStorage.removeItem(RELOADED);
  if (!safe && pagePermits.openfreemap !== (shown().basemapSource === "openfreemap")) await tell(shown());
  let last = shown().basemapSource;
  subscribe(() => {
    const s = shown();
    if (safe || s.basemapSource === last) return;
    last = s.basemapSource;
    void tell(s);
  });
}

// ---- what only the page sees ---------------------------------------------------------------------------------

const counts = new Map<string, number>();

/** Count one request the page is about to make (another host's only); MapLibre's transformRequest. */
export function countRequest(url: string): { url: string } {
  try {
    const u = new URL(url, window.location.href);
    if (/^https?:$/.test(u.protocol) && u.origin !== window.location.origin) counts.set(u.hostname, (counts.get(u.hostname) ?? 0) + 1);
  } catch {
    /* not a URL: nothing asked */
  }
  return { url };
}

function post(body: object) {
  void fetch("/api/ledger", { method: "POST", headers: W, body: JSON.stringify(body), keepalive: true }).catch(() => {});
}

function flush() {
  for (const [host, n] of counts) post({ kind: "page", host, n });
  counts.clear();
}

function watch() {
  window.setInterval(flush, FLUSH_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") flush();
  });
  const told = new Map<string, number>();
  document.addEventListener("securitypolicyviolation", (e) => {
    let host = "";
    try {
      host = new URL(e.blockedURI).hostname;
    } catch {
      return;                // "inline", "eval": no host was asked
    }
    const key = `${host} ${e.effectiveDirective}`;
    if (!host || Date.now() - (told.get(key) ?? 0) < BLOCKED_EVERY_MS) return;
    told.set(key, Date.now());
    post({ kind: "blocked", host, directive: e.effectiveDirective });
  });
}

watch();
void start();
