import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { App } from "../App";
import type { DynamicRequest, DynamicResult, DynSetup } from "../api/types";
import { dynReadout } from "../components/dynamic/readouts";
import whatIfSetupJson from "./whatif.setup.fixture.json";
import resultJson from "./dynamic.result.fixture.json";
import setupJson from "./dynamic.setup.fixture.json";
import { jsonResponse, renderApp, status } from "./helpers";

const setup = setupJson as unknown as DynSetup;
const result = resultJson as unknown as DynamicResult;
const whatIfSetup = whatIfSetupJson;
const labels = setup.window.month_labels;

type Call = { method: string; path: string; body: DynamicRequest | null };
function api(over: Record<string, (b: DynamicRequest | null) => Response | Promise<Response>> = {}) {
  const calls: Call[] = [];
  const handlers: Record<string, (b: DynamicRequest | null) => Response | Promise<Response>> = {
    "GET /api/dynamic/setup": () => jsonResponse(setup),
    "POST /api/dynamic/run": (b) => jsonResponse({ ...result, name: b?.name ?? result.name }),
    ...over,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(String(init.body)) as DynamicRequest) : null;
    calls.push({ method, path: url, body });
    const h = handlers[`${method} ${url}`];
    if (!h) throw new Error(`unexpected request ${method} ${url}`);
    return h(body);
  }));
  return calls;
}
async function open() {
  const calls = api();
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /See how your business would behave over time/ });
  return calls;
}
const slider = (label: string) => screen.getByRole("slider", { name: label });
const readout = (label: string) => screen.getByLabelText(`${label} is set to`);
const set = (label: string, v: number) => fireEvent.change(slider(label), { target: { value: String(v) } });
const go = () => userEvent.click(screen.getByRole("button", { name: "Show me month by month" }));
const lab = (key: string) => setup.sliders.find((s) => s.key === key)!.label;

test("the page lives under What-If, offers both views, and explains itself without jargon", async () => {
  await open();
  const tabs = screen.getByRole("navigation", { name: "What-If views" });
  expect(within(tabs).getByRole("link", { name: "Month by month" })).toHaveAttribute("aria-current", "page");
  expect(within(tabs).getByRole("link", { name: "Whole period" })).not.toHaveAttribute("aria-current");
  const section = screen.getByRole("region", { name: /See how your business would behave over time/ });
  expect(within(section).queryByText(/not a forecast/)).toBeNull();                      // the explanation is behind a button, not on the page
  await userEvent.click(within(section).getByRole("button", { name: "How this works" }));
  const guide = within(screen.getByRole("dialog", { name: "How this works" }));
  expect(guide.getAllByText(/not a forecast/).length).toBeGreaterThan(0);
  for (const g of setup.glossary) expect(guide.getByText(g.meaning)).toBeInTheDocument();
});

test("every lever starts at the API default and reads in plain words", async () => {
  await open();
  expect(slider(lab("orders_target_pct"))).toHaveValue("10");
  expect(readout(lab("orders_target_pct"))).toHaveTextContent("10% more orders");
  expect(readout(lab("target_month"))).toHaveTextContent("Month 3: April 2017");
  expect(readout(lab("shock_pct"))).toHaveTextContent("Demand down 10%");
  expect(readout(lab("true_elasticity"))).toHaveTextContent("-2.19");
  expect(readout(lab("lag_months"))).toHaveTextContent("1.5 months");
  expect(screen.getByLabelText("Type of adjuster (PI controller)")).toHaveValue("PI-AW");
  expect(screen.getByRole("option", { name: "Steady corrector that recovers quickly" })).toBeInTheDocument();
});

test("the readout words cover each edge case", () => {
  expect(dynReadout("orders_target_pct", 0, labels)).toBe("Same as plan");
  expect(dynReadout("orders_target_pct", -5, labels)).toBe("5% fewer orders");
  expect(dynReadout("shock_pct", 0, labels)).toBe("No change in demand");
  expect(dynReadout("shock_pct", 15, labels)).toBe("Demand up 15%");
  expect(dynReadout("noise_pct", 0, labels)).toBe("None");
  expect(dynReadout("shock_month", 19, labels)).toBe("Month 19: August 2018");
  expect(dynReadout("target_month", 99, labels)).toBe("Month 99: outside the data");
});

test("running sends exactly what was set, and shows the sentences and cards the API wrote", async () => {
  const calls = await open();
  set(lab("orders_target_pct"), 15);
  set(lab("shock_month"), 12);
  set(lab("assumed_elasticity"), -1.5);
  set(lab("true_elasticity"), -3);
  set(lab("lag_months"), 2.5);
  set(lab("dead_time_months"), 1);
  set(lab("noise_pct"), 4);
  set(lab("shock_pct"), 8);
  set(lab("target_month"), 5);
  await userEvent.click(screen.getByLabelText(/announced in advance/));
  await userEvent.selectOptions(screen.getByLabelText("Type of adjuster (PI controller)"), "PI-FF");
  await userEvent.clear(screen.getByLabelText("Give this scenario a name"));
  await userEvent.type(screen.getByLabelText("Give this scenario a name"), "Test A");
  await go();
  const results = await screen.findByRole("region", { name: "Results" });
  const sent = calls.find((c) => c.path === "/api/dynamic/run")!.body!;
  expect(sent).toMatchObject({ name: "Test A", orders_target_pct: 15, shock_month: 12, shock_announced: true, controller: "PI-FF", rule: "SIMC", target_month: 5, shock_pct: 8, assumed_elasticity: -1.5, true_elasticity: -3, lag_months: 2.5, dead_time_months: 1, noise_pct: 4 });
  expect(within(results).getByRole("heading", { level: 2, name: "Test A" })).toBeInTheDocument();
  expect(within(results).getByText(result.headline[0])).toBeInTheDocument();
  expect(within(results).queryByText(result.headline[1])).toBeNull();
  await userEvent.click(within(results).getByRole("button", { name: "About this result" }));
  const about = within(screen.getByRole("dialog", { name: "About this result" }));
  for (const h of result.headline.slice(1)) expect(about.getByText(h)).toBeInTheDocument();
  expect(about.getByText(result.controller_text)).toBeInTheDocument();
  for (const c of result.caveats) expect(about.getByText(c)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Close" }));
  for (const c of result.cards) {
    const card = within(results).getByRole("article", { name: c.label });
    expect(within(card).getByText(c.value_text)).toBeInTheDocument();
    expect(within(card).getByText(c.help)).toBeInTheDocument();
  }
});

test("stepping through the months shows that month's figures and the replay walks forward", async () => {
  await open();
  await go();
  await screen.findByRole("region", { name: "Results" });
  const pick = screen.getByLabelText(/Pick a month/);
  fireEvent.change(pick, { target: { value: "3" } });
  const m = result.months[3];
  const figures = screen.getByRole("group", { name: `Figures for ${"April 2017"}` });
  expect(within(figures).getByText(`${m.discount_pct.toFixed(1)}%`, { exact: false })).toBeInTheDocument();
  expect(within(figures).getByText(m.orders_index.toFixed(2), { exact: false })).toBeInTheDocument();
  expect(screen.getByText("Pick a month: April 2017")).toBeInTheDocument();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    await userEvent.click(screen.getByRole("button", { name: "Replay month by month" }));
    expect(screen.getByText("Pick a month: January 2017")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Pick a month: August 2018")).toBeInTheDocument(), { timeout: 12000 });
  } finally { vi.useRealTimers(); }
}, 20000);

test("a limit hit by the adjuster is flagged in words in the month figures", async () => {
  api({ "POST /api/dynamic/run": () => jsonResponse({ ...result, months: result.months.map((r, i) => (i === 5 ? { ...r, discount_pinned: true } : r)) }) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /See how your business would behave over time/ });
  await go();
  await screen.findByRole("region", { name: "Results" });
  fireEvent.change(screen.getByLabelText(/Pick a month/), { target: { value: "5" } });
  expect(within(screen.getByRole("group", { name: /Figures for/ })).getByText(/at your limit/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/Pick a month/), { target: { value: "6" } });
  expect(within(screen.getByRole("group", { name: /Figures for/ })).queryByText(/at your limit/)).toBeNull();
});

test("changing a setting after a run marks the result as out of date, changing it back clears that", async () => {
  await open();
  await go();
  await screen.findByRole("region", { name: "Results" });
  expect(screen.queryByText(/You changed a setting after this result/)).toBeNull();
  set(lab("noise_pct"), 4);
  expect(screen.getByText(/You changed a setting after this result/)).toBeInTheDocument();
  set(lab("noise_pct"), 2);
  expect(screen.queryByText(/You changed a setting after this result/)).toBeNull();
});

test("warnings from the API are shown as alerts, and a rejected run says why", async () => {
  api({ "POST /api/dynamic/run": () => jsonResponse({ ...result, warnings: ["The demand change arrives before the target starts."] }) });
  const { unmount } = renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /See how your business would behave over time/ });
  await go();
  expect(await screen.findByRole("alert")).toHaveTextContent("The demand change arrives before the target starts.");
  unmount();
  api({ "POST /api/dynamic/run": () => jsonResponse({ detail: "Choose months inside the 20-month window (month 0 to 19)." }, 422) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /See how your business would behave over time/ });
  await go();
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not run this scenario: Choose months inside the 20-month window");
  expect(screen.queryByRole("region", { name: "Results" })).toBeNull();
});

test("the sources table and limits are on the page, with the window in plain months", async () => {
  await open();
  const how = screen.getByRole("region", { name: "How this works and what it cannot tell you" });
  expect(within(how).getByText(/January 2017 to August 2018 \(20 months\)/)).toBeInTheDocument();
  for (const s of setup.sources) expect(within(how).getByText(s.item)).toBeInTheDocument();
  for (const l of setup.limits) expect(within(how).getByText(l)).toBeInTheDocument();
  expect(within(how).getAllByText("Assumption").length).toBeGreaterThanOrEqual(2);
});

test("while the API loads the data the page says so, then shows the simulator; failures are handled", async () => {
  let n = 0;
  api({ "GET /api/dynamic/setup": () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(setup)) });
  const first = renderApp(<App />, "/what-if/over-time");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your month-by-month simulator"));
  await screen.findByRole("heading", { name: /See how your business would behave over time/ }, { timeout: 5000 });
  first.unmount();
  api({ "GET /api/dynamic/setup": () => jsonResponse(status("failed", "FileNotFoundError: Olist file not found: x.csv"), 500) });
  renderApp(<App />, "/what-if/over-time");
  expect(await screen.findByText("The month-by-month simulator could not be prepared")).toBeInTheDocument();
}, 15000);

test("the whole-period page links to this view and keeps its own heading", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(whatIfSetup)));
  renderApp(<App />, "/what-if");
  expect(await screen.findByRole("link", { name: "Month by month" })).toHaveAttribute("href", "/what-if/over-time");
  expect(screen.getByRole("link", { name: "Whole period" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByRole("heading", { level: 1, name: "What-If Simulation" })).toBeInTheDocument();
});
