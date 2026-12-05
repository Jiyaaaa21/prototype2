import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Predictive } from "../api/types";
import predJson from "./predictive.fixture.json";
import type { Late } from "../api/types";
import lateJson from "./late.fixture.json";
import { jsonResponse, mockFetch, mockRoutes, renderApp, status } from "./helpers";

const late = lateJson as unknown as Late;
const routes = (pred: unknown) => ({ "GET /api/predictive": () => jsonResponse(pred), "GET /api/predictive/late": () => jsonResponse(late) });

const data = predJson as unknown as Predictive;
const clone = (): Predictive => JSON.parse(JSON.stringify(data)) as Predictive;

async function open(payload: Predictive = data) {
  mockRoutes(routes(payload));
  renderApp(<App />, "/predictive");
  await screen.findByRole("heading", { level: 1, name: "Predictive Insights" });
}

test("the lead sentence is the API's, with the evidence label and its meaning; the rest sits behind 'How reliable is this?'", async () => {
  await open();
  const section = screen.getByRole("region", { name: /Next month's orders/ });
  expect(within(section).getByText(data.orders.headline[0])).toBeInTheDocument();
  expect(within(section).queryByText(data.orders.headline[1])).toBeNull();
  const tag = within(section).getByText(data.orders.evidence);
  expect(tag).toHaveAttribute("title", data.guide.explain[data.orders.evidence]);
});

test("how it was tested, the test-result sentence, the recent note and every caveat open from the forecast", async () => {
  await open();
  await userEvent.click(within(screen.getByRole("region", { name: /Next month's orders/ })).getByRole("button", { name: "How reliable is this?" }));
  const d = within(screen.getByRole("dialog", { name: "How reliable is this?" }));
  expect(d.getByText(data.orders.headline[1])).toBeInTheDocument();
  expect(d.getByText(data.orders.how)).toBeInTheDocument();
  expect(d.getByText(data.orders.recent_note!)).toBeInTheDocument();
  for (const c of data.orders.caveats) expect(d.getByText(c)).toBeInTheDocument();
});

test("every tested method is a bar with the API's miss, the one used is marked, and a shorter bar is the better method", async () => {
  await open();
  const list = screen.getByRole("list", { name: "Average miss by method" });
  const rows = within(list).getAllByRole("listitem");
  expect(rows).toHaveLength(data.orders.methods.length);
  const widths = rows.map((r) => parseFloat((r.querySelector(".bl-fill") as HTMLElement).style.width));
  const top = Math.max(...data.orders.methods.map((m) => m.avg_miss_value));
  data.orders.methods.forEach((m, i) => {
    expect(within(rows[i]).getByText(m.label)).toBeInTheDocument();
    expect(within(rows[i]).getByText(m.avg_miss)).toBeInTheDocument();
    expect(Boolean(within(rows[i]).queryByText("Used"))).toBe(m.chosen);
    expect(widths[i]).toBeCloseTo((m.avg_miss_value / top) * 100, 6);
  });
  expect(screen.getAllByText("Used")).toHaveLength(1);
});

test("switching to recent months redraws the bars with the recent misses", async () => {
  await open();
  const user = userEvent.setup();
  await user.click(within(screen.getByRole("group", { name: "Tests shown" })).getByRole("button", { name: "Recent months" }));
  const rows = within(screen.getByRole("list", { name: "Average miss by method" })).getAllByRole("listitem");
  const top = Math.max(...data.orders.methods.map((m) => m.recent_miss_value!));
  data.orders.methods.forEach((m, i) => {
    expect(within(rows[i]).getByText(m.recent_miss!)).toBeInTheDocument();
    expect(parseFloat((rows[i].querySelector(".bl-fill") as HTMLElement).style.width)).toBeCloseTo((m.recent_miss_value! / top) * 100, 6);
  });
});

test("a method opens its plain description, miss in orders, lean and worst month", async () => {
  await open();
  const m = data.orders.methods[1];
  await userEvent.click(within(screen.getByRole("list", { name: "Average miss by method" })).getByRole("button", { name: new RegExp(`^${m.label}`) }));
  const d = within(screen.getByRole("dialog", { name: m.label }));
  for (const v of [m.plain, m.avg_miss_orders, m.lean, m.worst, m.recent_miss!]) expect(d.getByText(v)).toBeInTheDocument();
});

test("the chart is drawn, with no caption: the lines are named by its own legend", async () => {
  await open();
  const chart = screen.getByRole("group", { name: "Orders: what happened and what was forecast" });
  expect(within(chart).queryByText(/Dashed line/)).toBeNull();
});

test("with no forecast the page says why and shows no methods, numbers or caveats", async () => {
  const p = clone();
  p.orders.status = "insufficient_history";
  p.orders.headline = ["No forecast is given. Only 8 months of history."];
  p.orders.how = ""; p.orders.methods = []; p.orders.caveats = []; p.orders.recent_note = null;
  p.orders.rows = p.orders.rows.filter((r) => r.kind === "history").slice(0, 8).map((r) => ({ ...r }));
  await open(p);
  const section = within(screen.getByRole("region", { name: /Next month's orders/ }));
  expect(section.getByText("No forecast is given. Only 8 months of history.")).toBeInTheDocument();
  expect(section.queryByRole("list", { name: "Average miss by method" })).toBeNull();
  expect(section.queryByRole("button", { name: "How reliable is this?" })).toBeNull();
});

test("the recent-months switch is left out when the API gives no recent score", async () => {
  const p = clone();
  p.orders.methods = p.orders.methods.map((m) => ({ ...m, recent_miss: null, recent_miss_value: null }));
  await open(p);
  expect(screen.queryByRole("group", { name: "Tests shown" })).toBeNull();
  expect(screen.getByRole("list", { name: "Average miss by method" })).toBeInTheDocument();
});

test("preparing, failure with retry, and unreachable API are all handled", async () => {
  mockRoutes({ "GET /api/predictive": (() => { let n = 0; return () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(data)); })(), "GET /api/predictive/late": () => jsonResponse(late) });
  const { unmount } = renderApp(<App />, "/predictive");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your predictive insights"));
  await screen.findByRole("heading", { level: 1, name: "Predictive Insights" }, { timeout: 5000 });
  unmount();

  mockRoutes({ "GET /api/predictive": (() => { let n = 0; return () => (n++ === 0 ? jsonResponse(status("failed", "model failed"), 500) : jsonResponse(data)); })(), "GET /api/predictive/late": () => jsonResponse(late) });
  renderApp(<App />, "/predictive");
  expect(await screen.findByText("The predictive insights could not be prepared")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByRole("heading", { level: 1, name: "Predictive Insights" });
}, 12000);

test("an unreachable API shows how to start it", async () => {
  mockFetch(() => { throw new TypeError("Failed to fetch"); });
  renderApp(<App />, "/predictive");
  expect(await screen.findByText("Cannot reach the BizTwin API")).toBeInTheDocument();
});
