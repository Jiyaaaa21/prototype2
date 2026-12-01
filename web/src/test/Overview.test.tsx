import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { fixture, jsonResponse, mockFetch, renderApp, status } from "./helpers";

const ok = () => jsonResponse(fixture);
const kpi = (key: string) => fixture.kpis.find((k) => k.key === key)!;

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

test("sections appear in the agreed order", async () => {
  await overview();
  const ids = ["health-label", "top-title", "trends-title", "insights-title", "actions-title"];
  const els = ids.map((id) => document.getElementById(id)!);
  const kpis = screen.getByRole("region", { name: "Key performance indicators" });
  const chain = [els[0], kpis, ...els.slice(1)];
  chain.forEach((el, i) => {
    if (i > 0) expect(chain[i - 1].compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING, `section ${i}`).toBeTruthy();
  });
});

test("six KPI cards show exactly the API's values, comparisons and colours", async () => {
  await overview();
  const cards = screen.getAllByRole("article").filter((a) => fixture.kpis.some((k) => k.name === a.getAttribute("aria-label")));
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(fixture.kpis.map((k) => k.name));
  for (const k of fixture.kpis) {
    const card = screen.getByRole("article", { name: k.name });
    expect(within(card).getByText(k.value_text)).toBeInTheDocument();
    if (k.vs_previous.valid) {
      const chip = within(card).getByText(k.vs_previous.change_text!);
      expect(chip).toHaveClass("chip", k.vs_previous.direction);
    }
    if (k.vs_last_year.valid) expect(within(card).getByText(k.vs_last_year.change_text!)).toBeInTheDocument();
  }
  const gmv = screen.getByRole("article", { name: kpi("gmv").name });
  expect(within(gmv).getByText("-12.1%")).toHaveClass("bad");
  expect(within(gmv).getByText("+73.8%")).toHaveClass("good");
  expect(within(gmv).getByText(kpi("gmv").net_gmv_text!)).toBeInTheDocument();
  const aov = screen.getByRole("article", { name: kpi("aov").name });
  expect(within(aov).getByText("-2.9%")).toHaveClass("flat");                    // inside the threshold: not coloured as bad
  expect(within(screen.getByRole("article", { name: kpi("cancellation_rate").name })).getByText("+0.4 pp")).toHaveClass("bad");
});

test("the GMV caption says it is not accounting revenue", async () => {
  await overview();
  const caption = screen.getByRole("region", { name: "Key performance indicators" }).querySelector(".caption")!;
  expect(caption).toHaveTextContent(/not accounting revenue or profit/);
  expect(caption).toHaveTextContent(/Jan 2017 to Aug 2018/);
});

test("health banner, top five, charts, insights and actions all render from the payload", async () => {
  await overview();
  expect(screen.getByRole("heading", { name: "Needs Attention" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "What impacts your business the most?" })).toBeInTheDocument();
  expect(screen.getAllByRole("article", { name: /^\d\. / })).toHaveLength(5);
  for (const t of ["Monthly sales (GMV) and orders", "On-time delivery by month", "Customer satisfaction by month"]) {
    expect(screen.getByRole("group", { name: t })).toBeInTheDocument();
  }
  for (const i of fixture.assessment.insights) expect(screen.getByRole("article", { name: `Insight: ${i.title}` })).toBeInTheDocument();
  for (const a of fixture.assessment.actions) expect(screen.getByRole("article", { name: `Action ${a.priority}: ${a.title}` })).toBeInTheDocument();
  // every card on the page has its own accessible name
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
