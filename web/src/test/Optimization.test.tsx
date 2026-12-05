import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { ActionsResult, ActionsSetup, PricingSetup } from "../api/types";
import actionsJson from "./actions.fixture.json";
import scenarioJson from "./actions.scenario.fixture.json";
import pricingJson from "./pricing.fixture.json";
import { jsonResponse, mockRoutes, renderApp, status } from "./helpers";

const data = actionsJson as unknown as ActionsSetup;
const scenario = scenarioJson as unknown as ActionsResult;
const pricing = pricingJson as unknown as PricingSetup;
const clone = (): ActionsSetup => JSON.parse(JSON.stringify(data)) as ActionsSetup;

async function open(setup: ActionsSetup = data, extra: Record<string, (body?: unknown) => Response> = {}) {
  const calls = mockRoutes({ "GET /api/optimization/late": () => jsonResponse(setup), "GET /api/optimization/pricing": () => jsonResponse(pricing), ...extra });
  renderApp(<App />, "/optimization");
  await screen.findByRole("heading", { level: 1, name: "Optimization" });
  return calls;
}

test("the lead sentence and the observed evidence label are the API's; the rest and the caveats sit behind 'What to keep in mind'", async () => {
  await open();
  const s = within(screen.getByRole("region", { name: "Where to act on late deliveries" }));
  expect(s.getByText(data.headline[0])).toBeInTheDocument();
  expect(s.getAllByText(data.evidence_observed)[0]).toHaveAttribute("title", data.guide.explain[data.evidence_observed]);
  for (const c of data.caveats) expect(s.queryByText(c)).toBeNull();
  await userEvent.click(s.getByRole("button", { name: "What to keep in mind" }));
  const d = within(screen.getByRole("dialog", { name: "What to keep in mind" }));
  for (const t of data.headline.slice(1)) expect(d.getByText(t)).toBeInTheDocument();
  for (const c of data.caveats) expect(d.getByText(c)).toBeInTheDocument();
  expect(screen.queryByText(/will be added once the evidence/)).toBeNull();
});

test("both groups are bars of extra late orders with the API's numbers, and each row opens its figures", async () => {
  await open();
  const user = userEvent.setup();
  for (const g of data.groups) {
    const box = within(screen.getByRole("group", { name: g.title }));
    expect(box.getByText(g.summary)).toBeInTheDocument();
    expect(box.getByText(g.caption)).toBeInTheDocument();
    const rows = box.getAllByRole("listitem");
    expect(rows).toHaveLength(g.rows.length);
    const top = Math.max(...g.rows.map((r) => r.excess));
    g.rows.forEach((r, i) => {
      expect(within(rows[i]).getByText(r.label)).toBeInTheDocument();
      expect(within(rows[i]).getByText(r.excess_text)).toBeInTheDocument();
      expect(parseFloat((rows[i].querySelector(".bl-fill") as HTMLElement).style.width)).toBeCloseTo((r.excess / top) * 100, 6);
    });
    const r = g.rows[0];
    await user.click(within(rows[0]).getByRole("button"));
    const d = within(screen.getByRole("dialog", { name: r.label }));
    for (const v of [r.rate_text, r.range_text, r.excess_text, r.whole_text, r.orders.toLocaleString("en-US"), r.late.toLocaleString("en-US")]) expect(d.getAllByText(v).length).toBeGreaterThan(0);
    await user.keyboard("{Escape}");
  }
  expect(data.groups.map((g) => g.id)).toEqual(["routes", "sellers"]);
});

test("a group with nothing clearly above typical shows its summary and no bars", async () => {
  const p = clone();
  p.groups[0].rows = []; p.groups[0].clear_count = 0; p.groups[0].summary = "0 routes are clearly above the typical rate. Their extra late orders total about 0 of the 447 late orders.";
  await open(p);
  const box = within(screen.getByRole("group", { name: p.groups[0].title }));
  expect(box.getByText(p.groups[0].summary)).toBeInTheDocument();
  expect(box.queryByRole("list")).toBeNull();
});

test("the scenario has no preselected effect and the button waits for a choice", async () => {
  await open();
  const s = within(screen.getByRole("region", { name: /What if a fix works/ }));
  expect(s.getByText(data.evidence_assumption)).toHaveAttribute("title", data.guide.explain[data.evidence_assumption]);
  expect(s.getByRole("button", { name: "Show this scenario" })).toBeDisabled();
  const radios = s.getAllByRole("radio");
  expect(radios.map((r) => r.closest("label")!.textContent!.trim())).toEqual(data.effect_options.map((o) => o.label));
  expect(radios.some((r) => (r as HTMLInputElement).checked)).toBe(false);
  await userEvent.setup().click(radios[1]);
  expect(s.getByRole("button", { name: "Show this scenario" })).toBeEnabled();
});

test("running a scenario sends the chosen group and effect and shows the API's answer and its note", async () => {
  const calls = await open(data, { "POST /api/optimization/late-scenario": () => jsonResponse(scenario) });
  const s = within(screen.getByRole("region", { name: /What if a fix works/ }));
  const user = userEvent.setup();
  await user.selectOptions(s.getByLabelText("Fix which?"), "sellers");
  await user.click(s.getByLabelText("A fix removes 50% of the extra late orders"));
  await user.click(s.getByRole("button", { name: "Show this scenario" }));
  const res = within(await s.findByRole("region", { name: "Scenario result" }));
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({ kind: "sellers", effect: 0.5 });
  expect(res.getByText(scenario.headline)).toBeInTheDocument();
  expect(res.getByText(scenario.note)).toBeInTheDocument();
  const rows = within(res.getByRole("list", { name: "Late orders avoided by each fix, in order" })).getAllByRole("listitem");
  expect(rows).toHaveLength(scenario.steps.length);
  const top = Math.max(...scenario.steps.map((x) => x.avoided));
  scenario.steps.forEach((st, i) => {
    const r = within(rows[i]);
    expect(r.getByText(`${st.rank}. ${st.label}`)).toBeInTheDocument();
    expect(r.getByText(`${st.avoided_text} · running total ${st.cumulative_text}`)).toBeInTheDocument();
    expect(parseFloat((rows[i].querySelector(".bl-fill") as HTMLElement).style.width)).toBeCloseTo((st.avoided / top) * 100, 6);
  });
});

test("a scenario with no steps shows only the sentence", async () => {
  const empty: ActionsResult = { ...scenario, steps: [], headline: "No seller is clearly above the typical late rate, so there is nothing to fix first." };
  await open(data, { "POST /api/optimization/late-scenario": () => jsonResponse(empty) });
  const s = within(screen.getByRole("region", { name: /What if a fix works/ }));
  const user = userEvent.setup();
  await user.click(s.getAllByRole("radio")[0]);
  await user.click(s.getByRole("button", { name: "Show this scenario" }));
  const res = within(await s.findByRole("region", { name: "Scenario result" }));
  expect(res.getByText(empty.headline)).toBeInTheDocument();
  expect(res.queryByRole("list")).toBeNull();
});

test("a refusal from the API is shown in its own words", async () => {
  await open(data, { "POST /api/optimization/late-scenario": () => jsonResponse({ detail: "share must be above 0 and at most 1" }, 422) });
  const s = within(screen.getByRole("region", { name: /What if a fix works/ }));
  const user = userEvent.setup();
  await user.click(s.getAllByRole("radio")[0]);
  await user.click(s.getByRole("button", { name: "Show this scenario" }));
  expect(await s.findByRole("alert")).toHaveTextContent("share must be above 0 and at most 1");
  expect(s.queryByRole("region", { name: "Scenario result" })).toBeNull();
});

test("preparing, failure with retry and an unreachable API are handled", async () => {
  let n = 0;
  mockRoutes({ "GET /api/optimization/pricing": () => jsonResponse(pricing), "GET /api/optimization/late": () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(data)) });
  const { unmount } = renderApp(<App />, "/optimization");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your optimization"));
  await screen.findByRole("heading", { level: 1, name: "Optimization" }, { timeout: 5000 });
  unmount();
  let m = 0;
  mockRoutes({ "GET /api/optimization/pricing": () => jsonResponse(pricing), "GET /api/optimization/late": () => (m++ === 0 ? jsonResponse(status("failed", "boom"), 500) : jsonResponse(data)) });
  renderApp(<App />, "/optimization");
  expect(await screen.findByText("The optimization could not be prepared")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByRole("heading", { level: 1, name: "Optimization" });
}, 15000);
