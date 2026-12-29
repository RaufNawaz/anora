// The page's side of the network ledger and the Content-Security-Policy (PLAN_1_0 0.3, decision 11;
// src/anora/server/ledger_routes.py).
//
// The policy comes with the page from the server, so the server must know the basemap choice when it serves the
// page. The browser keeps settings per origin, so per port, while the server's grant (network.json) is one file for
// every port's page: the grant is the choice of record. This module tells the server (PUT /api/network) only when the
// person changes the choice (in Settings, or by importing settings), never when a page loads; a page that loads with
// another choice than the server's follows the server's, writing no grant. A choice that needs a host the page's own
// policy does not yet allow (OpenFreeMap chosen) reloads the page once, after the server has it, because a policy can
// only widen with a new page; a choice that narrows it needs no reload (the page asks the host no more, and the next
// page's policy leaves it out). Until the page knows what its policy allows, the basemap asks no other host.
//
// It also reports to the ledger what only the page sees: requests it made to another host, counted per host by
// countRequest and sent every 30 s and when the page is hidden (only hosts the page's policy allows: a request it
// refuses never left the machine); and each request its policy refused (the
// securitypolicyviolation event), once a minute per host and directive. Only host names and counts are sent, never a
// path. The policy lets the page reach no other host but an opted-in one, and only the basemap asks one: its style
// (basemap.ts loadBasemap) and everything MapLibre loads for it (MapView's transformRequest, called on this thread for
// each tile, sprite and glyph request, also those its workers then fetch). Their sizes are not shown to the page.
import { apiUrl, request, WRITE_TOKEN } from "./api";
import { safe, setSettings, shown, subscribe, type Settings } from "./settingsStore";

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

const W = { "X-Anora": WRITE_TOKEN, "Content-Type": "application/json" };
const FLUSH_MS = 30_000;
const BLOCKED_EVERY_MS = 60_000;
/** Set in this tab's session for the one reload a widening choice makes, so a server that does not keep the
 * choice never reloads the page twice. */
const RELOADED = "anora.cspReload";

export const ledgerApi = {
  read: () => request<Ledger>("GET", apiUrl("/api/ledger")),
  grants: () => request<{ grants: Record<string, boolean>; hosts: string[] }>("GET", apiUrl("/api/network")),
  grant: (g: Record<string, boolean>) => request<{ grants: Record<string, boolean> }>("PUT", apiUrl("/api/network"), { headers: W, body: JSON.stringify(g) }, null),
  installR: (packages: string[]) => request<{ installed: string[]; missing: string[]; log_tail: string }>(
    "POST", apiUrl("/api/tools/r/install"), { headers: W, body: JSON.stringify({ packages }) }, null),
};

/** What this page's own policy allowed when it was served (asked as the page loads), and the hosts it allows. */
let pagePermits: Record<string, boolean> | null = null;
let pageHosts = new Set<string>();
let known: (g: Record<string, boolean> | null) => void = () => {};
const permitsKnown = new Promise<Record<string, boolean> | null>((r) => { known = r; });

/** Whether this page's policy allows OpenFreeMap's host, once known (the basemap waits for it rather than asking a
 * host the policy may refuse); false when the server could not say. */
export async function pagePermitsOpenFreeMap(): Promise<boolean> {
  return (await permitsKnown)?.openfreemap === true;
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
    /* not kept (no server, or the settings folder not writable): the map says OpenFreeMap could not be reached */
  }
}

async function start() {
  try {
    const got = await ledgerApi.grants();
    pagePermits = got.grants;
    pageHosts = new Set(got.hosts ?? []);
  } catch {
    known(null);
    return;
  }
  known(pagePermits);
  // The server's grant is the choice of record: a page served with another choice than this browser's follows it.
  if (!safe && pagePermits.openfreemap !== (shown().basemapSource === "openfreemap")) {
    setSettings({ basemapSource: pagePermits.openfreemap ? "openfreemap" : "bundled" });
  }
  // This page was served with the choice it shows: the one reload, if any, is spent.
  if (pagePermits.openfreemap === (shown().basemapSource === "openfreemap")) sessionStorage.removeItem(RELOADED);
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

/** Count one request the page is about to make to another host its policy allows (one it refuses is reported as
 * blocked, never as made); MapLibre's transformRequest. */
export function countRequest(url: string): { url: string } {
  try {
    const u = new URL(url, window.location.href);
    if (/^https?:$/.test(u.protocol) && u.origin !== window.location.origin && pageHosts.has(u.hostname)) {
      counts.set(u.hostname, (counts.get(u.hostname) ?? 0) + 1);
    }
  } catch {
    /* not a URL: nothing asked */
  }
  return { url };
}

function post(body: object) {
  void fetch(apiUrl("/api/ledger"), { method: "POST", headers: W, body: JSON.stringify(body), keepalive: true }).catch(() => {});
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

// `anora start`'s page has no project server behind it (no /api/network, no /api/ledger): nothing to tell or count.
if (document.querySelector('meta[name="anora-start"]') === null) {
  watch();
  void start();
}
