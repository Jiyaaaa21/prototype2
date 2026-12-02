import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Performance } from "../api/types";
import perfJson from "./performance.fixture.json";
import { jsonResponse, mockFetch, renderApp, status } from "./helpers";

const perf = perfJson as unknown as Performance;
const S = perf.sales_customers;
const O = perf.orders_operations;

async function open() {
  mockFetch(() => jsonResponse(perf));
  renderApp(<App />, "/performance");
  await screen.findByRole("heading", { level: 1, name: "Business Performance" });
}

test("the page names the reliable period and has the two agreed tabs, Sales & Customers first", async () => {
  await open();
  expect(screen.getByText(/Jan 2017 to Aug 2018 · the period with reliable data/)).toBeInTheDocument();
  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((t) => t.textContent)).toEqual(["Sales & Customers", "Orders & Operations"]);
  expect(tabs[0]).toHaveAttribute("aria-selected", "true");
});

test("every Sales & Customers KPI card shows the API's value, availability and definition", async () => {
  await open();
  for (const k of S.kpis) {
    const card = screen.getByRole("article", { name: k.name });
    expect(within(card).getByText(k.value_text)).toBeInTheDocument();
    expect(within(card).getByText(k.availability)).toBeInTheDocument();
    expect(within(card).getByText(k.definition)).toBeInTheDocument();
    expect(within(card).getByText(k.limitation)).toBeInTheDocument();
  }
});

test("category and seller sections show the API's summaries, limitations and rows", async () => {
  await open();
  expect(screen.getByText(S.category.summary)).toBeInTheDocument();
  expect(screen.getByText(S.category.limitation)).toBeInTheDocument();
  expect(screen.getByText(S.sellers.summary)).toBeInTheDocument();
  const table = screen.getByRole("table", { name: "Largest sellers by sales" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(S.sellers.top.length);
  const first = S.sellers.top[0];
  expect(within(rows[0]).getByText(`${first.seller_id.slice(0, 8)}…`)).toBeInTheDocument();
  expect(within(rows[0]).getByText(`${(first.share * 100).toFixed(1)}%`)).toBeInTheDocument();
  expect(within(rows[0]).getByText(first.orders.toLocaleString("en-US"))).toBeInTheDocument();
});

test("the sales charts are present", async () => {
  await open();
  expect(screen.getByRole("group", { name: "Sales and average order value" })).toBeInTheDocument();
  expect(screen.getByRole("group", { name: "First-time and repeat customers' orders" })).toBeInTheDocument();
});

test("switching to Orders & Operations shows its KPIs, charts and payment table, and hides the sales view", async () => {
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
  const table = screen.getByRole("table", { name: "Payment methods by value" });
  expect(within(table).getAllByRole("row")).toHaveLength(O.payments.methods.length + 1);
  expect(within(table).getByText("credit card")).toBeInTheDocument();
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
  mockFetch(() => jsonResponse(status("preparing"), 503), () => jsonResponse(perf));
  renderApp(<App />, "/performance");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your business performance"));
  await screen.findByRole("heading", { level: 1, name: "Business Performance" }, { timeout: 5000 });
}, 10000);

test("a failed build shows the performance error and a retry that recovers", async () => {
  mockFetch(() => jsonResponse(status("failed", "boom"), 500), () => jsonResponse(perf));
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
