import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Twin } from "../api/types";
import { clone, fixture, jsonResponse, mockApi, renderApp, status } from "./helpers";
import twinJson from "./twin.fixture.json";
import decJson from "./twin.dec2017.fixture.json";
import askCatalog from "./ask.catalog.fixture.json";

const twin = twinJson as unknown as Twin;
const dec = decJson as unknown as Twin;

function overviewAt(month: string) {
  const o = clone();
  o.meta.as_of = month;
  o.meta.window.end = month;
  return o;
}

function routes(extra: Record<string, Array<() => Response>> = {}) {
  mockApi({
    "/api/overview": [() => jsonResponse(fixture)],
    "/api/twin": [() => jsonResponse(twin)],
    "/api/overview?as_of=2017-12": [() => jsonResponse(overviewAt("2017-12"))],
    "/api/twin?as_of=2017-12": [() => jsonResponse(dec)],
    "/api/overview?as_of=2017-06": [() => jsonResponse(overviewAt("2017-06"))],
    "/api/twin?as_of=2017-06": [() => jsonResponse(dec)],
    ...extra,
  });
}

async function overview() {
  renderApp(<App />, "/");
  await screen.findByRole("heading", { level: 1, name: "Business Overview" });
  return within(await screen.findByRole("region", { name: "Twin accuracy" }));
}

test("the Twin accuracy panel shows the API's record: forecasts in range, alerts, this month's sync and one chart per KPI", async () => {
  routes();
  const panel = await overview();
  expect(panel.getByText(`${twin.summary.in_range} / ${twin.summary.total}`)).toBeInTheDocument();
  expect(panel.getByText(`Last ${twin.summary.months} months`)).toBeInTheDocument();
  expect(panel.getByText("All on track")).toBeInTheDocument();
  expect(panel.queryByRole("list", { name: "Drift alerts" })).toBeNull();
  expect(panel.getByText(`${twin.inflow.orders.toLocaleString("en-US")} orders`)).toBeInTheDocument();
  for (const k of twin.kpis) {
    const card = within(panel.getByRole("group", { name: k.name }));
    expect(card.getByText(`In range ${k.in_range}/${k.recent}`)).toBeInTheDocument();
    expect(card.getByText(`Typical miss ${k.typical_miss_text}`)).toBeInTheDocument();
    expect(card.queryByText("Drift")).toBeNull();
  }
});

test("the jump bar reaches the panel, right after Trends", async () => {
  routes();
  await overview();
  const nav = within(screen.getByRole("navigation", { name: "On this page" }));
  expect(nav.getByRole("link", { name: "Twin accuracy" })).toHaveAttribute("href", "#twin-title");
  const trends = document.getElementById("trends-title")!, twinEl = document.getElementById("twin-title")!;
  expect(trends.compareDocumentPosition(twinEl) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("the header clock lists the API's stops and starts at Latest", async () => {
  routes();
  await overview();
  const clock = within(await screen.findByRole("group", { name: "Twin clock" }));
  const slider = clock.getByRole("slider", { name: "Twin as of" });
  expect(slider).toHaveAttribute("max", String(twin.clock.stops.length - 1));
  expect(slider).toHaveValue(String(twin.clock.stops.length - 1));
  expect(clock.getByText("Latest")).toBeInTheDocument();
});

test("moving the clock shows the Overview and the twin record as they were at that month", async () => {
  routes();
  const panel = await overview();
  const slider = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(slider, { target: { value: String(twin.clock.stops.findIndex((s) => s.key === "2017-12")) } });
  expect(await screen.findByText("Twin as of Dec 2017")).toBeInTheDocument();
  const alerts = within(await panel.findByRole("list", { name: "Drift alerts" }));
  for (const a of dec.alerts) expect(alerts.getByText(a.text)).toBeInTheDocument();
  for (const k of dec.kpis.filter((x) => x.alert)) {
    expect(within(panel.getByRole("group", { name: k.name })).getByText("Drift")).toBeInTheDocument();
  }
  expect(screen.queryByText(/^Updated /)).toBeNull();
});

test("play from Latest starts again at the first month; pressing again pauses", async () => {
  routes();
  await overview();
  const clock = within(await screen.findByRole("group", { name: "Twin clock" }));
  await userEvent.click(clock.getByRole("button", { name: "Play the months" }));
  expect(clock.getByRole("slider")).toHaveValue("0");
  expect(await screen.findByText(`Twin as of ${twin.clock.stops[0].label}`)).toBeInTheDocument();
  await userEvent.click(clock.getByRole("button", { name: "Pause" }));
  expect(clock.getByRole("button", { name: "Play the months" })).toHaveAttribute("aria-pressed", "false");
});

test("while the twin is still syncing the panel says so and the clock waits", async () => {
  routes({ "/api/twin": [() => jsonResponse(status("preparing"), 503)] });
  const panel = await overview();
  expect(panel.getByRole("status")).toHaveTextContent("Syncing the twin");
  expect(screen.getByText("Twin syncing…")).toBeInTheDocument();
  expect(screen.queryByRole("slider")).toBeNull();
});

test("an API started before the twin existed is named, with how to fix it, and can be retried", async () => {
  let restarted = false;
  routes({ "/api/twin": [() => (restarted ? jsonResponse(twin) : jsonResponse({ detail: "Not Found" }, 404))] });
  const panel = await overview();
  const alert = await panel.findByRole("alert");
  expect(alert).toHaveTextContent("The twin could not be prepared");
  expect(alert).toHaveTextContent("started before the live twin was added");
  expect(screen.getByText("Twin unavailable")).toBeInTheDocument();
  restarted = true;
  await userEvent.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await panel.findByText(`${twin.summary.in_range} / ${twin.summary.total}`)).toBeInTheDocument();
});

test("a failed twin build shows the API's reason", async () => {
  routes({ "/api/twin": [() => jsonResponse(status("failed", "KeyError: review_creation_date"), 500)] });
  const panel = await overview();
  expect(await panel.findByRole("alert")).toHaveTextContent("KeyError: review_creation_date");
});

test("the clock is only in the header on the Overview", async () => {
  routes({ "/api/ask": [() => jsonResponse(askCatalog)] });
  renderApp(<App />, "/ask");
  await screen.findByRole("heading", { level: 1 });
  expect(screen.queryByRole("group", { name: "Twin clock" })).toBeNull();
  expect(screen.queryByText("Twin syncing…")).toBeNull();
});

test("the calibration tiles show every learned value with its trend, and the two fixed settings", async () => {
  routes();
  const panel = await overview();
  const cal = within(panel.getByRole("group", { name: "Calibration" }));
  const c = twin.calibration!;
  for (const l of c.learned) {
    const tile = within(cal.getByRole("article", { name: l.name }));
    const shown = l.value === null ? "–" : l.unit === "ratio" ? `${(l.value * 100).toFixed(1)}%` : l.value.toFixed(2);
    expect(tile.getByText(shown)).toBeInTheDocument();
    expect(tile.getByText(l.shifted_month ? /^Shifted in / : "Learned")).toBeInTheDocument();
  }
  for (const f of c.fixed) {
    const tile = within(cal.getByRole("article", { name: f.name }));
    expect(tile.getByText(f.value_text)).toBeInTheDocument();
    expect(tile.getByText("Set")).toBeInTheDocument();
  }
});

test("at Dec 2017 the late-delivery share is flagged as shifted that month", async () => {
  routes();
  const panel = await overview();
  const slider = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(slider, { target: { value: String(twin.clock.stops.findIndex((s) => s.key === "2017-12")) } });
  await screen.findByText("Twin as of Dec 2017");
  const late = dec.calibration!.learned.find((l) => l.key === "late_share")!;
  expect(late.shifted_month).toBe("2017-12");
  const tile = within(await panel.findByRole("article", { name: late.name }));
  expect(await tile.findByText("Shifted in Dec 17")).toBeInTheDocument();
});
