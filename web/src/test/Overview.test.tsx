import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { expectSentences, fixture, jsonResponse, mockFetch, renderApp, status } from "./helpers";

const ok = () => jsonResponse(fixture);
const kpi = (key: string) => fixture.kpis.find((k) => k.key === key)!;
const tile = (key: string) => screen.getByRole("article", { name: kpi(key).name });

async function overview() {
  mockFetch(ok);
  renderApp(<App />, "/");
  await screen.findByRole("heading", { level: 1, name: "Business Overview" });
}

test("the header shows the reliable period, the comparison and when the data was updated", async () => {
  await overview();
  expect(screen.getByText(/Jan 2017 to Aug 2018 · latest 3 months \(Jun to Aug 2018\) compared with the 3 before/)).toBeInTheDocument();
  expect(screen.getByText(/^Updated /)).toBeInTheDocument();
});

test("sections appear in the agreed order, and the jump bar reaches each of them", async () => {
  await overview();
  const ids = ["health-label", "kpis", "trends-title", "insights-title", "years-title", "top-title", "actions-title"];
  const els = ids.map((id) => document.getElementById(id)!);
  els.forEach((el, i) => {
    expect(el, ids[i]).not.toBeNull();
    if (i > 0) expect(els[i - 1].compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING, `section ${ids[i]}`).toBeTruthy();
  });
  const nav = within(screen.getByRole("navigation", { name: "On this page" }));
  for (const [label, id] of [["Status", "health-label"], ["Key numbers", "kpis"], ["Trends", "trends-title"], ["Insights", "insights-title"], ["Year on year", "years-title"], ["What drives it", "top-title"], ["Actions", "actions-title"]]) {
    expect(nav.getByRole("link", { name: label })).toHaveAttribute("href", `#${id}`);
  }
});

test("six key numbers show exactly the API's values, changes and colours", async () => {
  await overview();
  const names = screen.getAllByRole("article").map((a) => a.getAttribute("aria-label")).filter((n) => fixture.kpis.some((k) => k.name === n));
  expect(names).toEqual(fixture.kpis.map((k) => k.name));
  for (const k of fixture.kpis) {
    expect(within(tile(k.key)).getByText(k.value_text)).toBeInTheDocument();
    expect(within(tile(k.key)).getByText(k.vs_previous.change_text!)).toHaveClass("chip", k.vs_previous.direction);
  }
  expect(within(tile("gmv")).getByText("-12.1%")).toHaveClass("bad");
  expect(within(tile("aov")).getByText("-2.9%")).toHaveClass("flat");                 // inside the threshold: not coloured as bad
  expect(within(tile("cancellation_rate")).getByText("+0.4 points")).toHaveClass("bad");
  expect(within(tile("on_time_rate")).getByText("+6.3 points")).toHaveClass("good");
});

test("the wording 'pp' never appears, and nothing on the page calls itself a demo or a preview", async () => {
  await overview();
  expect(document.body.textContent).not.toMatch(/\bpp\b/);
  expect(document.body.textContent).not.toMatch(/demo|preview|placeholder/i);
});

test("choosing a key number, or the switch above the chart, changes the chart", async () => {
  await overview();
  const user = userEvent.setup();
  expect(screen.getByRole("group", { name: "Sales (GMV), monthly" })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Show On-time delivery on the chart" }));
  expect(screen.getByRole("group", { name: "On-time delivery, monthly" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Show On-time delivery on the chart" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: `Show ${kpi("gmv").name} on the chart` })).toHaveAttribute("aria-pressed", "false");
  const seg = within(screen.getByRole("group", { name: "Measure shown on the chart" }));
  await user.click(seg.getByRole("button", { name: "Orders" }));
  expect(screen.getByRole("group", { name: "Orders, monthly" })).toBeInTheDocument();
  expect(seg.getByRole("button", { name: "Orders" })).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: "Show Cancellation rate on the chart" }));     // a measure the switch does not list
  expect(screen.getByRole("group", { name: "Cancellation rate, monthly" })).toBeInTheDocument();
  expect(seg.getAllByRole("button").every((b) => b.getAttribute("aria-pressed") === "false")).toBe(true);
});

test("the status line names the label, the main concern and the main positive, and the reasons open in a panel", async () => {
  await overview();
  const user = userEvent.setup();
  const h = fixture.assessment.health;
  const strip = within(screen.getByRole("region", { name: h.label }));
  expect(strip.getByText(h.main_concern!.name)).toBeInTheDocument();
  expect(strip.getByText(h.main_concern!.change_text)).toBeInTheDocument();
  expect(strip.getByText(h.main_positive!.name)).toBeInTheDocument();
  expect(strip.getAllByText(`against ${h.main_concern!.against}`).length).toBeGreaterThan(0);
  expect(screen.queryByRole("dialog")).toBeNull();
  const why = screen.getByRole("button", { name: "Why this status" });
  await user.click(why);
  const panel = within(screen.getByRole("dialog", { name: "Why this status" }));
  h.triggers.forEach((t) => expect(panel.getByText(t)).toBeInTheDocument());
  expectSentences(panel, h.context!);
  expect(panel.queryByText(h.rule_note)).toBeNull();                                  // how the rule works is not an owner's concern here
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(why).toHaveFocus();
});

test("every insight is one line, and its panel shows the API's numbers, why it matters and what to check", async () => {
  await overview();
  const user = userEvent.setup();
  const list = within(screen.getByRole("region", { name: "Needs attention" }));
  expect(list.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(fixture.assessment.insights.map((i) => `Insight: ${i.title}`));
  const first = fixture.assessment.insights[0];                                       // Sales and orders: two key numbers
  await user.click(list.getByRole("button", { name: `Insight: ${first.title}` }));
  const panel = within(screen.getByRole("dialog", { name: first.title }));
  for (const key of first.kpis) {
    const k = kpi(key);
    expect(panel.getByText(k.name)).toBeInTheDocument();
    expect(panel.getByText(k.vs_previous.current_text!)).toBeInTheDocument();
    expect(panel.getByText(k.vs_previous.change_text!)).toHaveClass("chip");
    expect(panel.getAllByText(new RegExp(`was ${k.vs_previous.previous_text!.replace(/[$.]/g, "\\$&")}`)).length).toBeGreaterThan(0);
  }
  expectSentences(panel, first.matters);
  expectSentences(panel, first.investigate);
  expect(panel.getByText(first.evidence)).toBeInTheDocument();
  expect(panel.queryByText(first.happened.split(". ")[0])).toBeNull();                // the long restatement of the numbers is gone
  await user.click(panel.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("actions are listed in priority order; a panel shows why, any condition, benefit, risk and the evidence label", async () => {
  await overview();
  const user = userEvent.setup();
  const list = within(screen.getByRole("region", { name: "Recommended actions" }));
  expect(list.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(fixture.assessment.actions.map((a) => `Action ${a.priority}: ${a.title}`));
  for (const a of fixture.assessment.actions) {
    await user.click(list.getByRole("button", { name: `Action ${a.priority}: ${a.title}` }));
    const panel = within(screen.getByRole("dialog", { name: a.title }));
    expectSentences(panel, a.reason);
    expectSentences(panel, a.benefit);
    expectSentences(panel, a.trade_off);
    expect(panel.getByText(a.evidence)).toBeInTheDocument();
    expect(panel.queryByText("Condition") !== null).toBe(Boolean(a.conditions));
    if (a.conditions) expectSentences(panel, a.conditions);                           // a condition changes how to read the action
    expect(panel.queryByText("Next step") !== null).toBe(Boolean(a.next_step));
    await user.keyboard("{Escape}");
  }
});

test("change at a glance shows every change the API sent, against the previous months and last year", async () => {
  await overview();
  const glance = within(screen.getByRole("region", { name: "Change at a glance" }));
  for (const k of fixture.kpis) {
    const row = within(glance.getAllByRole("row").find((r) => r.textContent!.startsWith(k.name))!);
    expect(row.getByText(k.vs_previous.change_text!)).toBeInTheDocument();
    expect(row.getByText(k.vs_last_year.change_text!)).toBeInTheDocument();
  }
  expect(glance.getAllByRole("table")).toHaveLength(3);                               // percent change, points, score: each on its own scale
});

test("the removed-sales chart is there, and its note is the API's sentence", async () => {
  await overview();
  const removed = within(screen.getByRole("group", { name: "Sales removed by canceled and unavailable orders" }));
  expect(removed.getByText(kpi("gmv").net_gmv_text!)).toBeInTheDocument();
});

test("what drives the business: the API's headlines, five ranked cards, and the month-by-month picture for each view", async () => {
  await overview();
  const user = userEvent.setup();
  fixture.top_kpis.headline.forEach((h) => expect(screen.getByText(h)).toBeInTheDocument());
  expect(screen.getAllByRole("article", { name: /^\d\. / })).toHaveLength(5);
  expect(screen.getByRole("group", { name: "Sales rise and fall with the number of orders" })).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "How strongly each factor moves it" })).toBeNull();      // one real bar alone adds nothing
  await user.click(screen.getByRole("tab", { name: "What moves customer satisfaction" }));
  expect(screen.getByRole("group", { name: "Months with more on-time deliveries score higher" })).toBeInTheDocument();
  const bars = within(screen.getByRole("region", { name: "How strongly each factor moves it" }));
  expect(bars.getByText("-0.29")).toBeInTheDocument();                                // delivery time, from the API's estimate
  expect(bars.getByText("Lowers satisfaction", { exact: false })).toBeInTheDocument();
});

test("the help button opens the words used on the page and only the labels that appear on it", async () => {
  await overview();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Help" }));
  const panel = within(screen.getByRole("dialog", { name: "Words used on this page" }));
  for (const g of fixture.guide.glossary) expect(panel.getByText(g.term)).toBeInTheDocument();
  expect(panel.getByText("Needs Attention")).toBeInTheDocument();
  expect(panel.queryByText("At Risk")).toBeNull();
});

test("every card on the page has its own accessible name", async () => {
  await overview();
  const names = screen.getAllByRole("article").map((c) => c.getAttribute("aria-label"));
  expect(new Set(names).size).toBe(names.length);
});

test("loading state while the first response is pending", () => {
  mockFetch(() => new Promise<Response>(() => {}));
  renderApp(<App />, "/");
  expect(screen.getByRole("status")).toHaveTextContent("Loading your business overview");
});

test("preparing state, then the overview appears when the API is ready", async () => {
  mockFetch(() => jsonResponse(status("preparing"), 503), ok);
  renderApp(<App />, "/");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your business overview"));
  expect(await screen.findByRole("heading", { level: 1, name: "Business Overview" }, { timeout: 5000 })).toBeInTheDocument();
}, 10000);

test("a failed build shows the reason and can be retried", async () => {
  const fetchMock = mockFetch(() => jsonResponse(status("failed", "FileNotFoundError: Olist file not found: x.csv"), 500), ok);
  renderApp(<App />, "/");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The overview could not be prepared");
  expect(alert).toHaveTextContent("Olist file not found: x.csv");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Business Overview" })).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("an unreachable API tells the owner how to start it", async () => {
  mockFetch(() => Promise.reject(new TypeError("failed to fetch")));
  renderApp(<App />, "/");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Cannot reach the BizTwin API");
  expect(within(alert).getByText("python scripts/run_api.py")).toBeInTheDocument();
});

test("each insight row carries its one-line summary from the API, not text the page wrote", async () => {
  await overview();
  const list = within(await screen.findByRole("region", { name: "Needs attention" }));
  for (const i of fixture.assessment.insights) {
    const row = list.getByRole("button", { name: `Insight: ${i.title}` });
    expect(within(row).getByText(i.summary)).toBeInTheDocument();
  }
});
