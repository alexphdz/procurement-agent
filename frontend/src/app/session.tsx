import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, getBoard, getMe, logout, SESSION_ENDED, type Board, type Me } from "./api";
import { changed } from "./cases";

// ---- Session (§13) -------------------------------------------------------------------------

type SessionState =
  | { status: "loading" }
  | { status: "out"; ended: boolean }
  | { status: "in"; me: Me };

interface SessionApi {
  state: SessionState;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionApi | null>(null);

export function useSession(): SessionApi {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession needs a <SessionProvider>");
  return value;
}

/** The signed-in member, for screens that only render when signed in. */
export function useMe(): Me {
  const { state } = useSession();
  if (state.status !== "in") throw new Error("useMe outside a signed-in screen");
  return state.me;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" });
  const signedIn = useRef(false);

  useEffect(() => {
    let retry: ReturnType<typeof setTimeout> | undefined;
    const check = () =>
      getMe()
        .then((me) => {
          signedIn.current = true;
          setState({ status: "in", me });
        })
        .catch((error) => {
          // Only the server saying "no session" means signed out; a network failure is retried.
          if (error instanceof ApiError && error.status === 401) setState({ status: "out", ended: false });
          else retry = setTimeout(check, 2000);
        });
    check();
    // The server ended the session while the app was open (expired, or logged out elsewhere).
    const ended = () => {
      if (!signedIn.current) return;
      signedIn.current = false;
      setState({ status: "out", ended: true });
    };
    window.addEventListener(SESSION_ENDED, ended);
    return () => {
      clearTimeout(retry);
      window.removeEventListener(SESSION_ENDED, ended);
    };
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logout();
    } catch {
      // signed out anyway
    }
    signedIn.current = false;
    setState({ status: "out", ended: false });
    location.hash = "#/login";
  }, []);

  return <SessionContext.Provider value={{ state, signOut }}>{children}</SessionContext.Provider>;
}

// ---- Live board (polled every 2 s, §1 rule 3) ---------------------------------------------

interface BoardState {
  board: Board | null;
  /** Time of the last successful update, when the data stopped updating; null when live. */
  offlineSince: Date | null;
  /** Cases whose stage or status just changed. */
  justChanged: Set<string>;
  refresh: () => void;
}

const BoardContext = createContext<BoardState | null>(null);

export function useBoard(): BoardState {
  const value = useContext(BoardContext);
  if (!value) throw new Error("useBoard needs a <BoardProvider>");
  return value;
}

const POLL_MS = 2000;
const CHANGED_MS = 8000;

export function BoardProvider({ children }: { children: ReactNode }) {
  const [board, setBoard] = useState<Board | null>(null);
  const [offlineSince, setOfflineSince] = useState<Date | null>(null);
  const [justChanged, setJustChanged] = useState<Set<string>>(new Set());
  const last = useRef<{ board: Board | null; at: Date | null; key: string }>({ board: null, at: null, key: "" });

  const refresh = useCallback(async () => {
    try {
      const next = await getBoard();
      const key = JSON.stringify(next);
      const moved = changed(last.current.board, next);
      if (moved.size) {
        setJustChanged((old) => new Set([...old, ...moved]));
        setTimeout(() => setJustChanged((old) => new Set([...old].filter((id) => !moved.has(id)))), CHANGED_MS);
      }
      if (key !== last.current.key) setBoard(next); // identical refreshes do not re-render
      last.current = { board: next, at: new Date(), key };
      setOfflineSince(null);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return; // the session handles it
      setOfflineSince(last.current.at ?? new Date());
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  return <BoardContext.Provider value={{ board, offlineSince, justChanged, refresh }}>{children}</BoardContext.Provider>;
}
