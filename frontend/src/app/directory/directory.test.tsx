import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { ToastProvider } from "../../design-system";
import type { Supplier } from "./api";
import { History } from "./History";
import { Suppliers, categoryLabel, filterSuppliers } from "./Suppliers";
import { Team } from "./Team";

const supplier = (over: Partial<Supplier>): Supplier => ({
  id: "SUP-0112", name: "Empaques Acme", email: "cotizaciones@empaquesacme.com", country: "MX", city: "Monterrey",
  categories: ["packaging"], lead_time_days: 6, currency: "MXN", active: true, ...over,
});

type Route = (url: string, init?: RequestInit) => unknown;

/** A fake API: answers each call from the routes; records what was sent. */
function serve(routes: Record<string, Route>) {
  const calls: Array<{ url: string; method: string; body: unknown }> = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method, body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(routes).find((k) => `${method} ${url}`.startsWith(k));
    if (!key) return new Response("{}", { status: 404 });
    const out = routes[key](url, init);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200 });
  });
  return calls;
}

const wrap = async (ui: React.ReactNode) => {
  await act(async () => {
    render(<ToastProvider>{ui}</ToastProvider>);
  });
};

afterEach(() => vi.restoreAllMocks());

describe("suppliers (SUP-01…08)", () => {
  test("category names read like words; search covers name, email, city and ID", () => {
    expect(categoryLabel("industrial_mro")).toBe("Industrial MRO");
    expect(categoryLabel("it_hardware_software")).toBe("IT hardware software");
    const list = [supplier({}), supplier({ id: "SUP-0119", name: "Distribuidora Ruiz", city: "Saltillo", categories: ["safety_ppe"] })];
    expect(filterSuppliers(list, "saltillo", "").map((s) => s.id)).toEqual(["SUP-0119"]);
    expect(filterSuppliers(list, "", "packaging").map((s) => s.id)).toEqual(["SUP-0112"]);
    expect(filterSuppliers(list, "sup-0112", "").map((s) => s.id)).toEqual(["SUP-0112"]);
  });

  test("an empty directory invites to import", async () => {
    serve({ "GET /api/suppliers": () => ({ suppliers: [], categories: ["packaging"] }) });
    await wrap(<Suppliers />);
    expect(screen.getByText(/No suppliers/)).toBeInTheDocument();
    expect(screen.getByText("Import Excel or CSV")).toBeInTheDocument();
  });

  test("totals, no results, and an edit that sends only the editable fields", async () => {
    const calls = serve({
      "GET /api/suppliers": () => ({ suppliers: [supplier({}), supplier({ id: "SUP-0104", name: "Envolturas", active: false })], categories: ["packaging", "industrial_mro"] }),
      "PATCH /api/suppliers/SUP-0112": () => supplier({ lead_time_days: 5 }),
    });
    await wrap(<Suppliers />);
    expect(screen.getByText("active · the agent only invites these").previousSibling).toHaveTextContent("1");
    fireEvent.change(screen.getByLabelText("Search name, email, city or ID"), { target: { value: "tijuana" } });
    expect(screen.getByText("No supplier matches “tijuana”")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search name, email, city or ID"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Edit or deactivate Empaques Acme" }));
    const dialog = screen.getByRole("dialog", { name: "Empaques Acme" });
    fireEvent.change(within(dialog).getByLabelText("Lead time"), { target: { value: "5" } });
    fireEvent.change(within(dialog).getByLabelText("Categories"), { target: { value: "Packaging, Industrial MRO" } });
    await act(async () => fireEvent.click(within(dialog).getByRole("button", { name: "Save" })));
    expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({
      email: "cotizaciones@empaquesacme.com",
      categories: ["packaging", "industrial_mro"],
      lead_time_days: 5,
      active: true,
    });
  });
});

describe("history (HIST-01…06)", () => {
  test("empty history explains what is remembered", async () => {
    serve({ "GET /api/memory/stats": () => ({ by_source: {} }) });
    await wrap(<History />);
    expect(screen.getByText(/Nothing remembered/)).toBeInTheDocument();
  });

  test("a search shows the median and the matches; demo prices are labelled", async () => {
    serve({
      "GET /api/memory/stats": () => ({ by_source: { quote: 3, import: 10 } }),
      "GET /api/memory/search": () => ({
        unit: "roll",
        currency: "MXN",
        stats: { n: 2, median: 41.8, min: 36.2, max: 47.9, last: { unit_price: 40.5, date: "2026-11-21", supplier: "Distribuidora Ruiz" } },
        matches: [
          { date: "2026-11-21", description: "Cinta canela 48 mm", specifications: "", supplier: "Distribuidora Ruiz", unit_price: 40.5, currency: "MXN", unit: "roll", source: "po", bought: true, case_id: "PR-26-9180", similarity: 0.97 },
          { date: "2026-09-12", description: "Cinta canela", specifications: "", supplier: "Proveedor Demo 4", unit_price: 39.75, currency: "MXN", unit: "roll", source: "demo", bought: false, case_id: null, similarity: 0.95 },
        ],
        not_comparable: 0,
      }),
    });
    await wrap(<History />);
    expect(screen.getByText("prices remembered").previousSibling).toHaveTextContent("13");
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "cinta canela" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Search" })));
    expect(screen.getByText("Median")).toBeInTheDocument();
    expect(screen.getByText("41.80")).toBeInTheDocument();
    expect(screen.getByText("PO · bought")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PR-26-9180" })).toHaveAttribute("href", "#/cases/PR-26-9180");
    expect(screen.getAllByText("Demo").length).toBeGreaterThan(0);
  });
});

describe("team (TEAM-01…06)", () => {
  const members = [
    { id: "m1", name: "Alexis", email: "alexphyt@gmail.com", role: "admin", active: true },
    { id: "m2", name: "Sofía", email: "sofia@x.mx", role: "buyer", active: false },
  ];

  test("buyers see the list only", async () => {
    serve({ "GET /api/team": () => ({ is_admin: false, me: "m2", members }) });
    await wrap(<Team />);
    expect(screen.getByText("Only admins can invite people and change roles.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send the invitation" })).toBeNull();
    expect(screen.queryByText("Deactivate")).toBeNull();
  });

  test("admins change roles and see why a change was refused", async () => {
    serve({
      "GET /api/team": () => ({ is_admin: true, me: "m1", members }),
      "POST /api/team/m1": () => new Response(JSON.stringify({ detail: "The company needs at least one active admin" }), { status: 409 }),
    });
    await wrap(<Team />);
    expect(screen.getByText("(you)")).toBeInTheDocument();
    await act(async () => fireEvent.change(screen.getByLabelText("Role of Alexis"), { target: { value: "buyer" } }));
    expect(await screen.findByText("The company needs at least one active admin")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Activate" })).toBeInTheDocument();
  });

  test("an invitation with a member's email shows the server's reason", async () => {
    serve({
      "GET /api/team": () => ({ is_admin: true, me: "m1", members }),
      "POST /api/team/invite": () => new Response(JSON.stringify({ detail: "sofia@x.mx is already a member of this company" }), { status: 409 }),
    });
    await wrap(<Team />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Sofía" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "sofia@x.mx" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Send the invitation" })));
    expect(screen.getByText("sofia@x.mx is already a member of this company")).toBeInTheDocument();
  });
});
