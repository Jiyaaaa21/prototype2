import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Drivers, DriversSim, ExFilters, ExMonth, ExPeriod, Performance } from "../api/types";
import { MonthPanel, PeriodStrip } from "../components/Explore";
import { TwinClockProvider } from "../components/TwinClock";
import { fmt } from "../components/drivers/DriversView";
import { value } from "../components/valueFormat";
import perfJson from "./performance.fixture.json";
import perfSliceJson from "./performance.slice.fixture.json";
import drvJson from "./drivers.fixture.json";
import drvSliceJson from "./drivers.slice.fixture.json";
import simJson from "./drivers.sim.fixture.json";
import monthJson from "./explore.month.fixture.json";
import periodJson from "./explore.period.fixture.json";
import filtersJson from "./explore.filters.fixture.json";
import twinJson from "./twin.fixture.json";
import { jsonResponse, mockRoutes, renderApp } from "./helpers";

const perf = perfJson as unknown as Performance;
const perfSlice = perfSliceJson as unknown as Performance;
const drv = drvJson as unknown as Drivers;
const drvSlice = drvSliceJson as unknown as Drivers;
const sim = simJson as unknown as DriversSim;
const month = monthJson as unknown as ExMonth;
const period = periodJson as unknown as ExPeriod;
const filters = filtersJson as unknown as ExFilters;

const withClock = (ui: JSX.Element) => <TwinClockProvider>{ui}</TwinClockProvider>;

test("a month opened shows its key numbers against the month before and the year before, and where sales came from", async () => {
  mockRoutes({ "GET /api/twin": () => jsonResponse(twinJson), "GET /api/explore/month?month=2018-06": () => jsonResponse(month) });
  renderApp(withClock(<MonthPanel month="2018-06" onClose={() => {}} />));
  const panel = await screen.findByRole("dialog", { name: month.label });
  const table = await within(panel).findByRole("table", { name: `${month.label} key numbers` });
  const gmv = month.kpis.find((k) => k.key === "gmv")!;
  expect(within(table).getByText(value("BRL", gmv.value!))).toBeInTheDocument();
  expect(within(panel).getByText(month.categories[0].name)).toBeInTheDocument();
  expect(within(panel).getByText(month.states[0].name)).toBeInTheDocument();
  expect(within(panel).getByText(month.sellers[0].name)).toBeInTheDocument();
});

test("a month the twin does not know yet says why", async () => {
  mockRoutes({ "GET /api/twin": () => jsonResponse(twinJson),
    "GET /api/explore/month?month=2018-09": () => jsonResponse({ detail: "Choose a month between Jan 2017 and Aug 2018." }, 422) });
  renderApp(withClock(<MonthPanel month="2018-09" onClose={() => {}} />));
  expect(await screen.findByRole("alert")).toHaveTextContent("between Jan 2017 and Aug 2018");
});

test("a chosen period shows every key number against the period before, and can be cleared", async () => {
  mockRoutes({ "GET /api/twin": () => jsonResponse(twinJson), "GET /api/explore/period?start=2018-03&end=2018-05": () => jsonResponse(period) });
  let cleared = false;
  renderApp(withClock(<PeriodStrip range={["2018-03", "2018-05"]} onClear={() => { cleared = true; }} />));
  expect(await screen.findByText(period.label)).toBeInTheDocument();
  expect(screen.getByText(`against ${period.previous_label}`, { exact: false })).toBeInTheDocument();
  const grid = screen.getByRole("group", { name: "Key numbers for the chosen period" });
  expect(within(grid).getAllByRole("article")).toHaveLength(6);
  const orders = period.kpis.find((k) => k.key === "orders")!;
  expect(within(grid).getByRole("article", { name: "Orders" })).toHaveTextContent(value("count", orders.current!));
  await userEvent.click(screen.getByRole("button", { name: "Clear the period" }));
  expect(cleared).toBe(true);
});

function perfRoutes() {
  return mockRoutes({
    "GET /api/twin": () => jsonResponse(twinJson),
    "GET /api/performance": () => jsonResponse(perf),
    "GET /api/performance?category=health_beauty": () => jsonResponse(perfSlice),
    "GET /api/explore/filters": () => jsonResponse(filters),
    "GET /api/performance/drivers": () => jsonResponse(drv),
    "GET /api/performance/drivers?category=health_beauty": () => jsonResponse(drvSlice),
    "POST /api/performance/drivers-sim": () => jsonResponse(sim),
  });
}

test("filters recalculate both tabs for the slice and can be cleared", async () => {
  const calls = perfRoutes();
  renderApp(<App />, "/performance");
  const bar = within(await screen.findByRole("group", { name: "Filter the page" }));
  await waitFor(() => expect(bar.getByRole("combobox", { name: "Category" })).not.toBeDisabled());
  expect(bar.getAllByRole("combobox")).toHaveLength(3);
  await userEvent.selectOptions(bar.getByRole("combobox", { name: "Category" }), "health_beauty");
  await waitFor(() => expect(calls.some((c) => c.path === "/api/performance/drivers?category=health_beauty")).toBe(true));
  expect(await screen.findByText(new RegExp(`, ${perfSlice.slice!.label}$`))).toBeInTheDocument();
  await userEvent.click(bar.getByRole("button", { name: "Clear filters" }));
  expect(bar.getByRole("combobox", { name: "Category" })).toHaveValue("");
});

test("the driver tree: a box opens its months, and changing a box sends the change and shows the new value along the tree", async () => {
  const calls = perfRoutes();
  renderApp(<App />, "/performance");
  await screen.findByRole("heading", { name: "Driver tree" });
  await userEvent.click(screen.getByRole("button", { name: "Open Orders" }));
  const panel = await screen.findByRole("dialog", { name: "Orders" });
  expect(within(panel).getByText("What it is made of")).toBeInTheDocument();
  expect(within(panel).getByText("First-time orders")).toBeInTheDocument();
  await userEvent.click(within(panel).getByRole("button", { name: "Close" }));

  await userEvent.click(screen.getByRole("button", { name: "More Repeat orders" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && (c.body as { repeat_pct?: number })?.repeat_pct === 5)).toBe(true));
  const net = screen.getByRole("article", { name: "Net sales" });
  await waitFor(() => expect(net).toHaveTextContent(`→ ${fmt("BRL", sim.net_sales[1])}`));
  expect(screen.getByRole("slider", { name: /^Repeat/ })).toHaveValue("5");               // the simulator below follows the tree
  await userEvent.click(screen.getByRole("button", { name: "Reset changes" }));
  expect(screen.getByRole("article", { name: "Net sales" })).not.toHaveTextContent("→");
});
