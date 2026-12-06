import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Drivers, DriversSim, Performance } from "../api/types";
import { fmt } from "../components/drivers/DriversView";
import perfJson from "./performance.fixture.json";
import drvJson from "./drivers.fixture.json";
import drvJanJson from "./drivers.jan2018.fixture.json";
import simJson from "./drivers.sim.fixture.json";
import twinJson from "./twin.fixture.json";
import { jsonResponse, mockFetch, renderApp, status } from "./helpers";

const perf = perfJson as unknown as Performance;
const drv = drvJson as unknown as Drivers;
const drvJan = drvJanJson as unknown as Drivers;
const sim = simJson as unknown as DriversSim;
const S = perf.sales_customers;
const O = perf.orders_operations;

import { fixture, mockApi } from "./helpers";
import { inYearOf, yearsOf } from "../components/Product";

const rowsOf = (list: HTMLElement) => within(list).getAllByRole("listitem");
const ROUTES = {
  "/api/performance": [() => jsonResponse(perf)], "/api/overview": [() => jsonResponse(fixture)], "/api/twin": [() => jsonResponse(twinJson)],
  "/api/performance/drivers": [() => jsonResponse(drv)], "/api/performance/drivers?as_of=2018-01": [() => jsonResponse(drvJan)],
  "/api/performance/drivers-sim": [() => jsonResponse(sim)],
};

async function open(route = "/performance") {
  mockApi(ROUTES);
  renderApp(<App />, route);
  await screen.findByRole("heading", { level: 1, name: "Business Performance" });
}
async function details() {
  await open();
  await userEvent.click(screen.getByRole("tab", { name: "Details" }));
}

test("the page names the reliable period and has the two agreed tabs, What drives sales first", async () => {
  await open();
  expect(screen.getByText("Jan 2017 to Aug 2018")).toBeInTheDocument();
  expect(screen.queryByText(/Updated/)).toBeNull();
  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((t) => t.textContent)).toEqual(["What drives sales", "Details"]);
  expect(tabs[0]).toHaveAttribute("aria-selected", "true");
});

test("the driver tree shows every driver with the API's value and the period compared", async () => {
  await open();
  const tree = within(await screen.findByRole("region", { name: "Driver tree" }));
  expect(tree.getByText(`${drv.periods.cur} vs ${drv.periods.prev}`)).toBeInTheDocument();
  for (const n of drv.nodes) {
    const card = within(tree.getByRole("article", { name: n.name }));
    expect(card.getByText(fmt(n.unit, n.value))).toBeInTheDocument();
  }
  expect(within(tree.getByRole("group", { name: "Service and quality" })).getAllByRole("article")).toHaveLength(4);
});

test("current condition shows every card the API wrote, worst first, with evidence, action, source and link", async () => {
  await open();
  const sec = within(await screen.findByRole("region", { name: "Current condition" }));
  const cards = sec.getAllByRole("article");
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(drv.advice.map((a) => a.title));
  for (const a of drv.advice) {
    const c = within(sec.getByRole("article", { name: a.title }));
    expect(c.getByText(a.finding)).toBeInTheDocument();
    expect(c.getByText(a.action)).toBeInTheDocument();
    expect(c.getByText(a.evidence)).toBeInTheDocument();
    if (a.source) expect(c.getByText(a.source)).toBeInTheDocument();
    if (a.link) expect(c.getByRole("link", { name: a.link.label })).toHaveAttribute("href", a.link.path);
  }
});

test("what moved and what a typical change is worth come from the API", async () => {
  await open();
  expect(await screen.findByRole("group", { name: "What moved net sales" })).toBeInTheDocument();
  const worth = within(screen.getByRole("group", { name: "What a typical change is worth" }));
  const rows = worth.getAllByRole("listitem");
  expect(rows.map((r) => within(r).getByText(/./, { selector: ".drv-sens-label" }).textContent)).toEqual(drv.sensitivity.map((x) => x.label));
  const top = drv.sensitivity[0];
  expect(within(rows[0]).getByText(`${top.net_change >= 0 ? "+" : ""}${(top.net_change * 100).toFixed(1)}%`)).toBeInTheDocument();
});

test("moving the driver sliders asks the API and shows its result", async () => {
  await open();
  await screen.findByRole("region", { name: "Change a driver" });
  fireEvent.change(screen.getByRole("slider", { name: "Price per item" }), { target: { value: "-10" } });
  fireEvent.change(screen.getByRole("slider", { name: "Deliver faster" }), { target: { value: "3" } });
  const res = within(screen.getByRole("group", { name: "With your changes" }));
  expect(await res.findByText(fmt("BRL", sim.net_sales[1]))).toBeInTheDocument();
  expect(res.getByText(fmt("score", sim.stars[1]))).toBeInTheDocument();
});

test("the header clock is on this page and moving it shows that month's drivers and advice", async () => {
  await open();
  const slider = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(slider, { target: { value: "7" } });                               // Jan 2018
  const sec = within(await screen.findByRole("region", { name: "Current condition" }));
  expect(await sec.findByRole("article", { name: drvJan.advice[0].title })).toBeInTheDocument();
  expect(drvJan.advice[0].title).toBe("Late deliveries rising");
});

test("Details has no key-number tiles or insight list: those live on the Overview", async () => {
  await details();
  for (const k of [...S.kpis, ...O.kpis]) expect(screen.queryByRole("article", { name: k.name })).toBeNull();
  expect(screen.queryByRole("region", { name: "Needs attention" })).toBeNull();
});

test("categories and sellers are ranked bars with the API's shares, and each opens its figures and limit", async () => {
  await details();
  const user = userEvent.setup();
  expect(screen.getByText(S.category.summary)).toBeInTheDocument();
  expect(screen.getByText(S.sellers.summary)).toBeInTheDocument();
  const cats = rowsOf(screen.getByRole("list", { name: "Largest categories by sales" }));
  expect(cats).toHaveLength(S.category.top.length);
  const c = S.category.top[0];
  const nice = (t: string) => { const x = t.replace(/_/g, " "); return x.charAt(0).toUpperCase() + x.slice(1); };
  expect(within(cats[0]).getByText(nice(c.category))).toBeInTheDocument();
  expect(within(cats[0]).getByText(`${(c.share * 100).toFixed(1)}%`)).toBeInTheDocument();
  const widths = cats.map((r) => parseFloat((r.querySelector(".bl-fill") as HTMLElement).style.width));
  expect(widths[0]).toBe(100);                                                                  // the largest fills the track; the others are in proportion
  expect(widths[1]).toBeCloseTo((S.category.top[1].share / c.share) * 100, 6);
  await user.click(within(cats[0]).getByRole("button"));
  const dc = within(screen.getByRole("dialog", { name: nice(c.category) }));
  expect(dc.getByText(`R$ ${Math.round(c.gmv).toLocaleString("en-US")}`)).toBeInTheDocument();
  expect(dc.getByText(c.orders.toLocaleString("en-US"))).toBeInTheDocument();
  expect(dc.getByText(S.category.limitation)).toBeInTheDocument();
  await user.keyboard("{Escape}");
  const sellers = rowsOf(screen.getByRole("list", { name: "Largest sellers by sales" }));
  expect(sellers).toHaveLength(S.sellers.top.length);
  const first = S.sellers.top[0];
  expect(within(sellers[0]).getByText(`${first.seller_id.slice(0, 8)}…`)).toBeInTheDocument();
  await user.click(within(sellers[0]).getByRole("button"));
  const ds = within(screen.getByRole("dialog", { name: `Seller ${first.seller_id.slice(0, 8)}…` }));
  expect(ds.getByText(first.orders.toLocaleString("en-US"))).toBeInTheDocument();
  expect(ds.getByText(S.sellers.limitation)).toBeInTheDocument();
});

test("the sales charts are present, with a year switch because the period spans two years", async () => {
  await details();
  expect(screen.getByRole("group", { name: "Sales and average order value" })).toBeInTheDocument();
  expect(screen.getByRole("group", { name: "First-time and repeat customers' orders" })).toBeInTheDocument();
  const pick = within(screen.getAllByRole("group", { name: "Year shown" })[0]);
  expect(pick.getAllByRole("button").map((b) => b.textContent)).toEqual(["All years", "2017", "2018"]);
  await userEvent.click(pick.getByRole("button", { name: "2018" }));
  expect(pick.getByRole("button", { name: "2018" })).toHaveAttribute("aria-pressed", "true");
  expect(pick.getByRole("button", { name: "All years" })).toHaveAttribute("aria-pressed", "false");
});

test("narrowing to a year keeps that year's months only, and the years come from the data", () => {
  const m = S.monthly;
  expect(yearsOf(m)).toEqual([2017, 2018]);                                                       // start-up months of 2016 left out
  expect(m).toHaveLength(25);
  expect(inYearOf(m, null)).toHaveLength(20);
  expect(inYearOf(m, 2017).map((r) => r.month)).toEqual(m.filter((r) => r.month.startsWith("2017")).map((r) => r.month));
  expect(inYearOf(m, 2018)).toHaveLength(8);
  expect(yearsOf([{ month: "2018-01" }, { month: "2018-02" }])).toEqual([2018]);               // one year: no switch is drawn
});

test("Details also shows the order and delivery charts and payments", async () => {
  await details();
  const user = userEvent.setup();
  for (const t of ["Order outcomes by month", "Late deliveries by month", "Delivery against the estimated date", "Sellers by late-delivery rate"]) {
    expect(screen.getByRole("group", { name: t })).toBeInTheDocument();
  }
  expect(screen.getByText(O.sellers.summary)).toBeInTheDocument();
  expect(screen.getByText(O.payments.summary)).toBeInTheDocument();
  expect(screen.getByText(`${O.delivery.n.toLocaleString("en-US")} delivered orders`)).toBeInTheDocument();
  const legend = within(screen.getByRole("list", { name: "Payment methods by value" }));
  expect(legend.getAllByRole("listitem")).toHaveLength(O.payments.methods.filter((m) => (m.share ?? 0) >= 0.001).length);
  const card = O.payments.methods[0];
  expect(legend.getByRole("button", { name: `Credit card: ${(card.share! * 100).toFixed(1)}%` })).toBeInTheDocument();
  await user.click(legend.getByRole("button", { name: /^Credit card/ }));
  const d = within(screen.getByRole("dialog", { name: "Credit card" }));
  expect(d.getByText(card.payments.toLocaleString("en-US"))).toBeInTheDocument();
  expect(d.getByText(O.payments.limitation)).toBeInTheDocument();
});

test("tabs move with the arrow keys", async () => {
  await open();
  const user = userEvent.setup();
  screen.getByRole("tab", { name: "What drives sales" }).focus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "true");
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "What drives sales" })).toHaveAttribute("aria-selected", "true");
});

test("while the API prepares the data the page says so, then shows it", async () => {
  mockApi({ "/api/performance": [() => jsonResponse(status("preparing"), 503), () => jsonResponse(perf)] });
  renderApp(<App />, "/performance");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your business performance"));
  await screen.findByRole("heading", { level: 1, name: "Business Performance" }, { timeout: 5000 });
}, 10000);

test("a failed build shows the performance error and a retry that recovers", async () => {
  mockApi({ "/api/performance": [() => jsonResponse(status("failed", "boom"), 500), () => jsonResponse(perf)] });
  renderApp(<App />, "/performance");
  expect(await screen.findByText("The performance view could not be prepared")).toBeInTheDocument();
  expect(screen.getByText("boom")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Business Performance" })).toBeInTheDocument());
});

test("an unreachable API shows how to start it", async () => {
  mockFetch(() => { throw new TypeError("Failed to fetch"); });
  renderApp(<App />, "/performance");
  expect(await screen.findByText("Cannot reach the CostTwin API")).toBeInTheDocument();
});

test("quality shows where low reviews come from, why, and the sellers and categories that stand out", async () => {
  await open();
  const q = drv.quality;
  const sec = within((await screen.findByRole("heading", { name: "Product and seller quality" })).closest("section")!);
  const split = sec.getByRole("group", { name: "Where 1-2 star reviews come from" });
  expect(split).toHaveTextContent(`On-time orders ${(q.split.share_on_time * 100).toFixed(1)}%`);
  expect(sec.getByRole("group", { name: "Complaint reasons" })).toHaveTextContent(`${q.reasons.low_on_time.toLocaleString("en-US")} reviews`);
  const sellers = sec.getByRole("table", { name: "Sellers with more low reviews" });
  expect(within(sellers).getAllByRole("row")).toHaveLength(q.sellers.rows.length + 1);
  expect(sellers).toHaveTextContent(q.sellers.rows[0].name);
  expect(screen.getByRole("article", { name: "Low reviews, on-time orders" })).toBeInTheDocument();
  expect(screen.getByText("Most low reviews are not about delivery")).toBeInTheDocument();
});

test("the fix-problem-sellers lever is marked as an assumption and is sent to the simulator", async () => {
  const calls: string[] = [];
  const orig = globalThis.fetch;
  await open();
  const lever = await screen.findByRole("slider", { name: /^Fix problem sellers/ });
  expect(lever.closest(".lever")!).toHaveTextContent("Assumption");
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => { if (init?.body) calls.push(String(init.body)); return orig(url, init); });
  fireEvent.change(lever, { target: { value: "50" } });
  await waitFor(() => expect(calls.some((b) => JSON.parse(b).fix_sellers_pct === 50)).toBe(true));
});
