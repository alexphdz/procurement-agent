import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

interface AssistantState {
  open: boolean;
  toggle: () => void;
  close: () => void;
}

const AssistantContext = createContext<AssistantState>({ open: false, toggle: () => undefined, close: () => undefined });

export const useAssistant = () => useContext(AssistantContext);

const KEY = "assistant-open";

/** Whether the assistant is open; it stays as the buyer left it (per browser, a convenience). */
export function AssistantProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(KEY) === "1";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    document.body.classList.toggle("chat-open", open);
    try {
      localStorage.setItem(KEY, open ? "1" : "0");
    } catch {
      // storage unavailable: it just won't be remembered
    }
    return () => document.body.classList.remove("chat-open");
  }, [open]);
  const toggle = useCallback(() => setOpen((o) => !o), []);
  const close = useCallback(() => setOpen(false), []);
  return <AssistantContext.Provider value={{ open, toggle, close }}>{children}</AssistantContext.Provider>;
}
