import { useEffect, useState } from "react";
import type { Column } from "./api";

export type Route =
  | { page: "login"; expired: boolean }
  | { page: "home" }
  | { page: "cases"; stage: Column | "all" }
  | { page: "case"; id: string }
  | { page: "suppliers" }
  | { page: "history" }
  | { page: "team" }
  | { page: "design-system" };

const STAGES = new Set(["request", "rfq", "quotes", "comparison", "po", "done"]);

export function parse(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const params = new URLSearchParams(query);
  if (path.startsWith("/login")) return { page: "login", expired: params.get("expired") === "1" };
  if (path.startsWith("/design-system")) return { page: "design-system" };
  if (path.startsWith("/suppliers")) return { page: "suppliers" };
  if (path.startsWith("/history")) return { page: "history" };
  if (path.startsWith("/team")) return { page: "team" };
  const one = /^\/cases\/(.+)$/.exec(path);
  if (one) return { page: "case", id: decodeURIComponent(one[1]) };
  if (path.startsWith("/cases")) {
    const stage = params.get("stage") ?? "all";
    return { page: "cases", stage: STAGES.has(stage) ? (stage as Column) : "all" };
  }
  return { page: "home" };
}

export const href = {
  home: "#/",
  cases: (stage: Column | "all" = "all") => (stage === "all" ? "#/cases" : `#/cases?stage=${stage}`),
  case: (id: string) => `#/cases/${encodeURIComponent(id)}`,
  suppliers: "#/suppliers",
  history: "#/history",
  team: "#/team",
};

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(location.hash));
  useEffect(() => {
    const update = () => {
      setRoute(parse(location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}

const TITLES: Record<Exclude<Route["page"], "case" | "cases">, string> = {
  login: "Sign in",
  home: "Cases",
  suppliers: "Suppliers",
  history: "Purchase history",
  team: "Team",
  "design-system": "Design system",
};

/** The browser tab: "PR-26-9302 · QUOMP", "Suppliers · QUOMP", "Sign in · QUOMP". */
export function pageTitle(route: Route, signedIn: boolean): string {
  if (!signedIn && route.page !== "design-system") return "Sign in · QUOMP";
  const name = route.page === "case" ? route.id : route.page === "cases" ? "All cases" : TITLES[route.page];
  return `${name} · QUOMP`;
}
