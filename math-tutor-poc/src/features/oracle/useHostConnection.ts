/**
 * The React seam of *Connect to TIHS* — order 55 §2.
 *
 * Deliberately thin, like `useOracleUpload.ts`: the whole step is in
 * `hostConnection.ts`. **No effect here calls `connect()`** — the only trigger
 * is the button in `HostConnect.tsx`. A client that asked the host on its own
 * at start would show an error nobody asked for when the host is not running.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { createHostConnection, type HostConnectionState } from "./hostConnection";
import { createOracleClient } from "./oracle-client";

export type UseHostConnection = {
  state: HostConnectionState;
  /** The explicit user action. Three requests to the host, nothing paid. */
  connect: () => void;
};

/**
 * `acceptCatalog` comes from the caller and not from an import here: the
 * catalog's home is `src/lib/symbols/`, and no module of this directory
 * reaches it. `App.tsx` is the seam, as it is for the symbol classes of the
 * chosen subexercise. Only the function of the first render is used.
 */
export function useHostConnection(acceptCatalog: (delivered: unknown) => void): UseHostConnection {
  const connection = useMemo(
    () => createHostConnection({ client: createOracleClient(), acceptCatalog }),
    // The connection is created once per page, like the client it wraps.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const [state, setState] = useState<HostConnectionState>(() => connection.getState());

  useEffect(() => {
    setState(connection.getState());
    return connection.subscribe(setState);
  }, [connection]);

  return {
    state,
    connect: useCallback(() => void connection.connect(), [connection]),
  };
}
