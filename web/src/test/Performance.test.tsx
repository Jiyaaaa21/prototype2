import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Performance } from "../api/types";
import perfJson from "./performance.fixture.json";
import { jsonResponse, mockFetch, renderApp, status } from "./helpers";

const perf = perfJson as unknown as Performance;
const S = perf.sales_customers;
const O = perf.orders_operations;

import { fixture, mockApi } from "./helpers";
import { inYearOf, yearsOf } from "../components/Product";

const rowsOf = (list: HTMLElement) => within(list).getAllByRole("listitem");

async function open(route = "/performance") {
  mockApi({ "/api/performance": [() => jsonResponse(perf)], "/api/overview": [() => jsonResponse(fixture)] });
  renderApp(<App />, route);
  await screen.findByRole("heading", { level: 1, name: "Business Performance" });
}

test("the page names the reliable period and has the two agreed tabs, Sales & Customers first", async () => {
  await open();
  expect(screen.getByText(/Jan 2017 to Aug 2018 · the period with reliable data/)).toBeInTheDocument();
  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((t) => t.textContent)).toEqual(["Sales & Customers", "Orders & Operations"]);
  expect(tabs[0]).toHaveAttribute("aria-selected", "true");
});

test("every Sales & Customers key number shows the API's value, and opens its definition, limit and data", async () => {
  await open();
  const user = userEvent.setup();
  for (const k of S.kpis) {
    const card = screen.getByRole("article", { name: k.name });
    expect(within(card).getByText(k.value_text)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: `Open ${k.name}` }));
    const d = within(screen.getByRole("dialog", { name: k.name }));
    expect(d.getByText(k.definition)).toBeInTheDocument();
    expect(d.getByText(k.limitation)).toBeInTheDocument();
    expect(d.getByText(k.plain)).toBeInTheDocument();
    expect(d.getByText(k.availability)).toBeInTheDocument();
    expect(d.getByText(k.evidence)).toBeInTheDocument();
    expect(d.getByText(new RegExp(k.sample_size.toLocaleString("en-US") + " records"))).toBeInTheDocument();
    await user.keyboard("{Escape}");
  }
});

test("categories and sellers are ranked bars with the API's shares, and each opens its figures and limit", async () => {
  await open();
  const user = userEvent.setup();
  expect(screen.getByText(S.category.summary)).toBeInTheDocument();
  expect(screen.getByText(S.sellers.summary)).toBeInTheDocument();
  const cats = rowsOf(screen.getByRole("list", { name: "Largest categories by sales" }));
  expect(cats).toHaveLength(S.category.top.length);
  const c = S.category.top[0];
  expect(within(cats[0]).getByText(c.category.replace(/_/g, " "))).toBeInTheDocument();
  expect(within(cats[0]).getByText(`${(c.share * 100).toFixed(1)}%`)).toBeInTheDocument();
  const widths = cats.map((r) => parseFloat((r.querySelector(".bl-fill") as HTMLElement).style.width));
  expect(widths[0]).toBe(100);                                                                  // the largest fills the track; the others are in proportion
  expect(widths[1]).toBeCloseTo((S.category.top[1].share / c.share) * 100, 6);
  await user.click(within(cats[0]).getByRole("button"));
  const dc = within(screen.getByRole("dialog", { name: c.category.replace(/_/g, " ") }));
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
  await open();
  expect(screen.getByRole("group", { name: "Sales and average order value" })).toBeInTheDocument();
  expect(screen.getByRole("group", { name: "First-time and repeat customers' orders" })).toBeInTheDocument();
  const pick = within(screen.getByRole("group", { name: "Year shown" }));
  expect(pick.getAllByRole("button").map((b) => b.textContent)).toEqual(["All years", "2016", "2017", "2018"]);
  await userEvent.click(pick.getByRole("button", { name: "2018" }));
  expect(pick.getByRole("button", { name: "2018" })).toHaveAttribute("aria-pressed", "true");
  expect(pick.getByRole("button", { name: "All years" })).toHaveAttribute("aria-pressed", "false");
});

test("narrowing to a year keeps that year's months only, and the years come from the data", () => {
  const m = S.monthly;
  expect(yearsOf(m)).toEqual([2016, 2017, 2018]);
  expect(m).toHaveLength(25);
  expect(inYearOf(m, null)).toHaveLength(m.length);
  expect(inYearOf(m, 2017).map((r) => r.month)).toEqual(m.filter((r) => r.month.startsWith("2017")).map((r) => r.month));
  expect(inYearOf(m, 2018)).toHaveLength(m.filter((r) => r.month.startsWith("2018")).length);
  expect(yearsOf([{ month: "2018-01" }, { month: "2018-02" }])).toEqual([2018]);               // one year: no switch is drawn
});

test("the insights shown are only the Overview's that concern the numbers on the tab", async () => {
  await open();
  const sales = fixture.assessment.insights.filter((i) => i.kpis.some((k) => ["gmv", "orders", "aov"].includes(k)));
  const ops = fixture.assessment.insights.filter((i) => i.kpis.some((k) => ["cancellation_rate", "on_time_rate", "satisfaction"].includes(k)));
  expect(sales.length).toBeGreaterThan(0);
  const list = within(await screen.findByRole("region", { name: "Needs attention" }));
  expect(list.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(sales.map((i) => `Insight: ${i.title}`));
  await userEvent.click(screen.getByRole("tab", { name: "Orders & Operations" }));
  const list2 = within(screen.getByRole("region", { name: "Needs attention" }));
  expect(list2.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(ops.map((i) => `Insight: ${i.title}`));
});

test("without the Overview ready the page still works and shows no insights", async () => {
  mockApi({ "/api/performance": [() => jsonResponse(perf)] });
  renderApp(<App />, "/performance");
  await screen.findByRole("heading", { level: 1, name: "Business Performance" });
  expect(screen.queryByRole("region", { name: "Needs attention" })).toBeNull();
  expect(screen.getAllByRole("article")).toHaveLength(S.kpis.length);
});

test("switching to Orders & Operations shows its numbers, charts and payments, and hides the sales view", async () => {
  await open();
  const user = userEvent.setup();
  await user.click(screen.getByRole("tab", { name: "Orders & Operations" }));
  expect(screen.getByRole("tab", { name: "Orders & Operations" })).toHaveAttribute("aria-selected", "true");
  for (const k of O.kpis) {
    const card = screen.getByRole("article", { name: k.name });
    expect(within(card).getByText(k.value_text)).toBeInTheDocument();
  }
  expect(screen.queryByRole("article", { name: S.kpis[0].name })).not.toBeInTheDocument();
  for (const t of ["Order outcomes by month", "Late deliveries by month", "Delivery against the estimated date", "Sellers by late-delivery rate"]) {
    expect(screen.getByRole("group", { name: t })).toBeInTheDocument();
  }
  expect(screen.getByText(O.sellers.summary)).toBeInTheDocument();
  expect(screen.getByText(O.payments.summary)).toBeInTheDocument();
  expect(screen.getByText(`${O.delivery.n.toLocaleString("en-US")} delivered orders`)).toBeInTheDocument();
  const legend = within(screen.getByRole("list", { name: "Payment methods by value" }));
  expect(legend.getAllByRole("listitem")).toHaveLength(O.payments.methods.length);
  const card = O.payments.methods[0];
  expect(legend.getByRole("button", { name: `credit card: ${(card.share! * 100).toFixed(1)}%` })).toBeInTheDocument();
  await user.click(legend.getByRole("button", { name: /^credit card/ }));
  const d = within(screen.getByRole("dialog", { name: "credit card" }));
  expect(d.getByText(card.payments.toLocaleString("en-US"))).toBeInTheDocument();
  expect(d.getByText(O.payments.limitation)).toBeInTheDocument();
});

test("tabs move with the arrow keys", async () => {
  await open();
  const user = userEvent.setup();
  screen.getByRole("tab", { name: "Sales & Customers" }).focus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Orders & Operations" })).toHaveAttribute("aria-selected", "true");
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Sales & Customers" })).toHaveAttribute("aria-selected", "true");
  await user.keyboard("{End}");
  expect(screen.getByRole("tab", { name: "Orders & Operations" })).toHaveFocus();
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
  expect(await screen.findByText("Cannot reach the BizTwin API")).toBeInTheDocument();
});
