import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { OutlookDetail, Predictive } from "../api/types";
import { value } from "../components/TwinAccuracy";
import predJson from "./predictive.fixture.json";
import type { Late } from "../api/types";
import lateJson from "./late.fixture.json";
import odJson from "./outlook.fixture.json";
import odFebJson from "./outlook.feb2018.fixture.json";
import twinJson from "./twin.fixture.json";
import { jsonResponse, mockFetch, mockRoutes, renderApp, status } from "./helpers";

const late = lateJson as unknown as Late;
const od = odJson as unknown as OutlookDetail;
const odFeb = odFebJson as unknown as OutlookDetail;
type H = () => Response;
const routes = (pred: unknown, latest: H = () => jsonResponse(od)) => ({
  "GET /api/predictive": () => jsonResponse(pred), "GET /api/predictive/late": () => jsonResponse(late),
  "GET /api/twin": () => jsonResponse(twinJson), "GET /api/predictive/outlook": latest,
  "GET /api/predictive/outlook?as_of=2018-02": () => jsonResponse(odFeb) });

const data = predJson as unknown as Predictive;

async function open(latest?: H) {
  const calls = mockRoutes(routes(data, latest));
  renderApp(<App />, "/predictive");
  await screen.findByRole("heading", { level: 1, name: "Predictive Insights" });
  return calls;
}
const outlook = async () => within(await screen.findByRole("region", { name: /Next 6 months/ }));
const by = (k: string) => od.measures.find((m) => m.key === k)!;

test("seven measures are shown: four main ones and three more, each with its six-month figure", async () => {
  await open();
  const s = await outlook();
  expect(s.getByText(data.orders.evidence)).toHaveAttribute("title", data.guide.explain[data.orders.evidence]);
  const main = within(await s.findByRole("group", { name: "Outlook" }));
  const more = within(s.getByRole("group", { name: "More measures" }));
  for (const m of od.measures) {
    const t = within((m.group === "core" ? main : more).getByRole("article", { name: m.name }));
    expect(t.getByText(value(m.unit, m.totals.expected))).toBeInTheDocument();
  }
  expect(more.getAllByRole("article")).toHaveLength(3);
});

test("the selected measure shows low, expected, high and the last six months", async () => {
  await open();
  const s = await outlook();
  const o = by("orders");
  const t = within(await s.findByRole("group", { name: "Orders, 6-month total" }));
  for (const v of [o.totals.low, o.totals.expected, o.totals.high, o.totals.recent]) expect(t.getByText(value(o.unit, v))).toBeInTheDocument();
  expect(t.queryByText(/season|trend|adjust/i)).toBeNull();
});

test("the month-by-month table compares with last year and flags Black Friday", async () => {
  await open();
  const s = await outlook();
  const table = await s.findByRole("table", { name: "Orders month by month" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(6);
  const nov = rows.find((r) => r.textContent!.includes("Nov 2018"))!;
  expect(nov).toHaveTextContent(value("count", by("orders").rows.find((r) => r.month === "2018-11")!.last_year!));
  const r = by("orders").rows.find((x) => x.month === "2018-11")!;
  expect(r.adjusted).toBe(true);
  expect(nov).toHaveTextContent("Black Friday");
  expect(nov).toHaveTextContent(value("count", r.expected));
  expect(nov.textContent).not.toMatch(/adjust|tested trend/i);
});

test("the track record shows the method, its miss and the forecast record", async () => {
  await open();
  const s = await outlook();
  const rec = within(await s.findByRole("group", { name: "Orders track record" }));
  const r = by("orders").record;
  expect(rec.getByText(r.method_label)).toBeInTheDocument();
  expect(rec.getByText(`${r.in_range} of ${r.scored}`)).toBeInTheDocument();
});

test("choosing a tile shows that measure in detail", async () => {
  await open();
  const s = await outlook();
  await s.findByRole("group", { name: "Orders: what happened and what is expected" });
  await userEvent.click(s.getByRole("button", { name: "Show Low reviews, on-time orders in detail" }));
  expect(s.getByRole("group", { name: "Low reviews, on-time orders: what happened and what is expected" })).toBeInTheDocument();
  expect(s.getByRole("table", { name: "Low reviews, on-time orders month by month" })).toBeInTheDocument();
  expect(s.queryByRole("group", { name: "Low reviews, on-time orders track record" })).toHaveTextContent(/Average miss/);
  expect(s.queryByText(/Actual inside the range/)).toBeNull();
});

test("what's behind the orders outlook and where the orders come from", async () => {
  await open();
  const s = await outlook();
  expect(await s.findByRole("group", { name: "First-time and repeat orders" })).toBeInTheDocument();
  const parts = within(s.getByRole("group", { name: "Net sales from its parts" }));
  expect(parts.getByText(value("BRL", od.behind.net_from_parts!.reduce((a, b) => a + b, 0)))).toBeInTheDocument();
  expect(s.getByText("Where the expected orders come from")).toBeInTheDocument();
  expect(s.getAllByText("Assumption").length).toBeGreaterThan(0);
  const cats = within(s.getByRole("group", { name: "By category" }));
  expect(cats.getByText(od.mix.categories[0].name)).toBeInTheDocument();
});

test("the header clock is on this page and moving it asks for that month's outlook", async () => {
  const calls = await open();
  await outlook();
  const slider = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(slider, { target: { value: "8" } });
  await waitFor(() => expect(calls.some((c) => c.path === "/api/predictive/outlook?as_of=2018-02")).toBe(true));
});

test("no method comparison or next-month-only forecast is shown", async () => {
  await open();
  await outlook();
  expect(screen.queryByRole("list", { name: "Average miss by method" })).toBeNull();
  expect(screen.queryByText(data.orders.headline[0])).toBeNull();
});

test("a clock month too early to look ahead shows the API's reason", async () => {
  await open(() => jsonResponse({ detail: "The twin needs 9 months of history before it can look ahead. The first clock month that can look ahead is Oct 2017." }, 422));
  const s = await outlook();
  expect(await s.findByRole("alert")).toHaveTextContent("Oct 2017");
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
  expect(await screen.findByText("Cannot reach the CostTwin API")).toBeInTheDocument();
});


test("month by month shows every measure for the chosen month, marked Black Friday", async () => {
  await open();
  const s = await outlook();
  const tabs = within(await s.findByRole("tablist", { name: "Month" }));
  expect(tabs.getAllByRole("tab")).toHaveLength(6);
  await userEvent.click(tabs.getByRole("tab", { name: /^Nov 2018/ }));
  const nov = od.months.find((x) => x.month === "2018-11")!;
  const panel = within(s.getByRole("tabpanel", { name: "Nov 2018" }));
  expect(panel.getByText(nov.summary, { exact: false })).toBeInTheDocument();
  const table = within(panel.getByRole("table", { name: "Nov 2018 by measure" }));
  expect(table.getAllByRole("row")).toHaveLength(od.measures.length + 1);
  expect(s.getByRole("tabpanel").textContent).not.toMatch(/adjust/i);
  expect(panel.getByText(Math.round(nov.first).toLocaleString("en-US"))).toBeInTheDocument();
});

test("no 'adjusted' wording anywhere in the outlook", async () => {
  await open();
  const s = await outlook();
  await s.findByRole("group", { name: "Orders, 6-month total" });
  expect(screen.getByRole("region", { name: /Next 6 months/ }).textContent).not.toMatch(/adjusted|tested trend/i);
});
