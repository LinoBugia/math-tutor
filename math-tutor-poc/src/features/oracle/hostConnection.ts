/**
 * *Connect to TIHS* — the first step of the client flow (order 55 §2).
 *
 * ```text
 * explicit user action ("Connect to TIHS", bottom left)
 *   → GET /health/ready        is the host up and able to serve?
 *   → GET /api/instance        which instance is it? (its label is shown)
 *   → GET /api/symbol-catalog  its symbol catalog (order 49b)
 *   → connected: the choice of a sheet opens, the palette shows the catalog
 * ```
 *
 * **The catalog is part of connecting, not a step after it** (order 49b §1).
 * There are two states of the palette and no third: not connected — the quick
 * building blocks; connected — the catalog of this host. A host whose catalog
 * cannot be read is a failed attempt with its own sentence, and the button to
 * try again. The host itself hands out no shorter catalog and does not start
 * without one, so "connected, but with something left out" would be a state
 * only this client could invent.
 *
 * The answer is handed to `acceptCatalog` **as it came**. This module does not
 * know what a catalog is and does not import the module that does: no file of
 * this directory reaches `src/lib/symbols/`. Whoever accepts it throws when it
 * is none — that is a failed attempt too, and the store it would have gone to
 * stays as it was.
 *
 * Nothing before this step talks to the host. The canvas works without it, and
 * a failed attempt leaves the canvas exactly as usable as before: this module
 * holds a state, it does not own anything on the page.
 *
 * **Only on a user action**, like the upload and the list: no effect, no timer,
 * no retry of its own. A host that is not running is a message and a button to
 * try again, not a loop that asks it every second.
 *
 * **Connected stays connected.** There is no way back to "not connected" in this
 * module: the host being gone later shows up at the call that needs it (the
 * upload, the list, the token), with that call's message. A second place that
 * decided "the host is gone" would be a second truth about the same thing.
 *
 * **Not reachable, or blocked?** (order 56, addendum of 2026-10-04) A failed
 * `GET /health/ready` without any status is, in a browser, one of two things:
 * no host, or a host whose reply the browser refused because the page runs under
 * an address `TIH_CORS_ALLOW_ORIGINS` does not allow. Both are a `TypeError`.
 * An opaque probe (`probeHostResponds`) separates them, and the message names
 * the allowed address instead of asking whether the host is running.
 *
 * Framework-free with an injected client, like `uploadSession.ts`: every path
 * here runs in the Node test run against a fake of the two routes.
 */
import type { InstanceView } from "./contract";
import { OracleRequestError, type OracleClient } from "./oracle-client";
import { fehlerAus, type OracleUploadError } from "./uploadSession";

/**
 * The client's own reason for "the answer was no catalog" — next to the three
 * the host can name for its `503`. `fehlertext.ts` has one sentence for all of
 * them.
 */
export const CATALOG_UNUSABLE = "symbol_catalog_unusable";

/**
 * The client's reason for "the host responds, but the browser blocks its reply"
 * (order 56, addendum of 2026-10-04). Lino lost time on 2026-10-04 because Vite
 * ran on another port and the message said "cannot be reached": the host was
 * there, CORS refused the page's address. Told apart by `probeHostResponds()`.
 */
export const BLOCKED_BY_BROWSER = "blocked_by_browser";

export type HostConnectionPhase = "idle" | "checking" | "connected" | "failed";

/**
 * The state of the connection — **closed**, like the upload's.
 *
 * `tests/client-flow.test.ts` holds its field set as an equality.
 */
export type HostConnectionState = {
  phase: HostConnectionPhase;
  /** The instance the host named, once connected; `null` before. */
  instance: InstanceView | null;
  error: OracleUploadError | null;
};

export type HostConnectionDeps = {
  client: Pick<OracleClient, "checkReady" | "fetchInstance" | "fetchSymbolCatalog"> &
    Partial<Pick<OracleClient, "probeHostResponds">>;
  /**
   * Takes what the catalog route delivered and makes it the catalog of this
   * page. Throws when it is no catalog.
   */
  acceptCatalog: (delivered: unknown) => void;
};

const START: HostConnectionState = { phase: "idle", instance: null, error: null };

export function createHostConnection(deps: HostConnectionDeps) {
  let state: HostConnectionState = { ...START };
  const listeners = new Set<(state: HostConnectionState) => void>();
  let running = false;

  function publish(next: Partial<HostConnectionState>): void {
    state = { ...state, ...next };
    for (const listener of listeners) listener(state);
  }

  /**
   * Ask the host whether it is there, which one it is, and for its catalog.
   *
   * Two quick clicks are one attempt. Once connected, a further click changes
   * nothing — see the module head.
   */
  async function connect(): Promise<HostConnectionState> {
    if (running || state.phase === "connected") return state;
    running = true;
    publish({ phase: "checking", error: null });
    try {
      try {
        await deps.client.checkReady();
      } catch (caught) {
        // No status at all: nothing responded — or something did and the browser
        // blocked it. One opaque request tells which, and names the right remedy.
        if (!(caught instanceof OracleRequestError) && (await deps.client.probeHostResponds?.())) {
          throw new OracleRequestError("The host responds, but the browser blocks its reply.", null, null, BLOCKED_BY_BROWSER);
        }
        throw caught;
      }
      const instance = await deps.client.fetchInstance();
      const catalog = await deps.client.fetchSymbolCatalog();
      try {
        deps.acceptCatalog(catalog);
      } catch {
        // What answered is no catalog this client can compute with. The cause
        // is not shown and not passed on: it is about the shape of host data.
        throw new OracleRequestError("The symbol catalog is not usable.", null, "contract_mismatch", CATALOG_UNUSABLE);
      }
      publish({ phase: "connected", instance, error: null });
    } catch (caught) {
      publish({ phase: "failed", instance: null, error: fehlerAus(caught) });
    } finally {
      running = false;
    }
    return state;
  }

  return {
    connect,
    getState: (): HostConnectionState => state,
    subscribe(listener: (state: HostConnectionState) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export type HostConnection = ReturnType<typeof createHostConnection>;
