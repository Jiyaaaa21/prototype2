import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { YearsView, rowForMonth } from "../components/YearsView";
import { inYear } from "../components/TrendCharts";
import { clone, fixture, jsonResponse, mockFetch, renderApp } from "./helpers";

const years = fixture.years!;
const kpi = (key: string) => fixture.kpis.find((k) => k.key === key)!;
const tile = (key: string) => screen.getByRole("article", { name: kpi(key).name });

async function overview(body = fixture) {
  mockFetch(() => jsonResponse(body));
  renderApp(<App />, "/");
  await screen.findByRole("heading", { level: 1, name: "Business Overview" });
  return userEvent.setup();
}
const section = () => within(document.getElementById("years-title")!.closest("section")!);
const row = (scope: ReturnType<typeof section>, label: string) => within(scope.getAllByRole("row").find((r) => r.querySelector("th")?.textContent === label)!);

test("the year section names the two years and the months compared, with the API's evidence label and summary lines", async () => {
  await overview();
  const s = section();
  expect(s.getByRole("heading", { level: 2, name: "Year on year" })).toBeInTheDocument();
  expect(s.getByText(`${years.late} against ${years.early}, ${years.basis}`)).toBeInTheDocument();
  expect(s.getByText(years.evidence)).toBeInTheDocument();
  const lines = s.getAllByRole("listitem").map((li) => li.textContent);
  expect(lines).toEqual(years.verdict.map((v) => v.text));
  years.verdict.forEach((v) => expect(s.getByText(v.text)).toHaveClass(v.tone));
});

test("every month shows the API's two values and change for the chosen measure, and the matched months in total", async () => {
  await overview();
  const s = section();
  const table = within(s.getByRole("table", { name: "Sales by month" }));
  expect(table.getAllByRole("row")).toHaveLength(years.months.length + 2);                       // header, each month, total
  for (const r of years.months) {
    const c = r.cells.gmv;
    const tr = row(table, r.label);
    expect(tr.getByText(c.previous_text!)).toBeInTheDocument();
    expect(tr.getByText(c.current_text!)).toBeInTheDocument();
    expect(tr.getByText(c.change_text!)).toHaveClass(c.direction);
  }
  const total = row(table, years.basis);
  expect(total.getByText(years.kpis.gmv.current_text!)).toBeInTheDocument();
  expect(total.getByText(years.kpis.gmv.change_text!)).toBeInTheDocument();
});

test("the table of every key number carries the API's matched-month comparison", async () => {
  await overview();
  const table = within(section().getByRole("table", { name: `Every key number, ${years.basis}` }));
  for (const [label, key] of [["Sales", "gmv"], ["Orders", "orders"], ["Order value", "aov"], ["Cancellations", "cancellation_rate"], ["On-time", "on_time_rate"], ["Satisfaction", "satisfaction"]]) {
    const tr = row(table, label);
    const c = years.kpis[key];
    expect(tr.getByText(c.change_text!)).toHaveClass(c.direction);
    expect(tr.getByText(c.current_text!)).toBeInTheDocument();
  }
});

test("choosing a measure in the year section, or a key number tile, changes the comparison shown", async () => {
  const user = await overview();
  await user.click(within(section().getByRole("group", { name: "Measure compared" })).getByRole("button", { name: "On-time" }));
  const table = within(section().getByRole("table", { name: "On-time by month" }));
  const first = years.months[0].cells.on_time_rate;
  expect(row(table, years.months[0].label).getByText(first.current_text!)).toBeInTheDocument();
  await user.click(within(tile("orders")).getByRole("button", { name: /Show Orders on the chart/ }));
  expect(section().getByRole("table", { name: "Orders by month" })).toBeInTheDocument();
  expect(within(section().getByRole("group", { name: "Measure compared" })).getByRole("button", { name: "Orders" })).toHaveAttribute("aria-pressed", "true");
});

test("quarters can be shown in place of months, and only the quarters whose months were all compared are there", async () => {
  const user = await overview();
  await user.click(within(section().getByRole("group", { name: "Period" })).getByRole("button", { name: "Quarters" }));
  const table = within(section().getByRole("table", { name: "Sales by quarter" }));
  expect(table.getAllByRole("row")).toHaveLength(years.quarters.length + 2);
  for (const q of years.quarters) expect(row(table, q.label).getByText(q.cells.gmv.change_text!)).toBeInTheDocument();
  expect(years.quarters.map((q) => q.label)).toEqual(["Q1", "Q2"]);                                // Jul and Aug alone are not a quarter
});

test("selecting a month opens every key number for it against the same month a year earlier, and Escape closes it", async () => {
  const user = await overview();
  const r = years.months[2];
  await user.click(within(section().getByRole("table", { name: "Sales by month" })).getByRole("button", { name: `Open ${r.label}` }));
  const d = within(screen.getByRole("dialog", { name: `${r.cells.gmv.period} against ${r.cells.gmv.previous_period}` }));
  for (const k of fixture.kpis) {
    const c = r.cells[k.key];
    const tr = within(d.getAllByRole("row").find((x) => x.querySelector("th")?.textContent === k.name)!);
    expect(tr.getByText(c.previous_text!)).toBeInTheDocument();
    expect(tr.getByText(c.current_text!)).toBeInTheDocument();
    expect(tr.getByText(c.change_text!)).toBeInTheDocument();
  }
  expect(d.getByText(years.evidence)).toBeInTheDocument();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("choosing one year shows that year's figures on the key numbers, and both years restores the whole period", async () => {
  const user = await overview();
  const pick = within(screen.getByRole("group", { name: "Year shown" }));
  expect(pick.getAllByRole("button").map((b) => b.textContent)).toEqual(["All years", ...years.totals.map((t) => String(t.year))]);
  const t = years.totals[0];
  await user.click(pick.getByRole("button", { name: String(t.year) }));
  for (const k of fixture.kpis) {
    expect(within(tile(k.key)).getByText(t.values[k.key].text)).toBeInTheDocument();
    expect(within(tile(k.key)).getByText(t.label)).toBeInTheDocument();
  }
  await user.click(pick.getByRole("button", { name: years.totals[1].year.toString() }));
  expect(within(tile("gmv")).getByText(years.totals[1].values.gmv.text)).toBeInTheDocument();
  expect(within(tile("gmv")).getByText(years.totals[1].label)).toBeInTheDocument();
  await user.click(pick.getByRole("button", { name: "All years" }));
  expect(within(tile("gmv")).getByText(kpi("gmv").value_text)).toBeInTheDocument();
  expect(within(tile("gmv")).getByText(kpi("gmv").vs_previous.change_text!)).toBeInTheDocument();
});

test("a key number opens in full: what it is, how it compares, and how it ran by quarter and month", async () => {
  const user = await overview();
  await user.click(within(tile("on_time_rate")).getByRole("button", { name: `Open ${kpi("on_time_rate").name} in full` }));
  const d = within(screen.getByRole("dialog", { name: kpi("on_time_rate").name }));
  expect(d.getByText(kpi("on_time_rate").definition)).toBeInTheDocument();
  expect(d.getByText(kpi("on_time_rate").limitation)).toBeInTheDocument();
  expect(d.getByText(kpi("on_time_rate").value_text)).toBeInTheDocument();
  const against = within(d.getByRole("table", { name: "Against earlier periods" }));
  expect(against.getByText(kpi("on_time_rate").vs_last_year.change_text!)).toBeInTheDocument();
  expect(against.getByText(years.kpis.on_time_rate.change_text!)).toBeInTheDocument();
  const by = within(d.getByRole("table", { name: "Quarter by quarter and month by month" }));
  expect(by.getAllByRole("row")).toHaveLength(years.quarters.length + years.months.length + 1);
  for (const r of [...years.quarters, ...years.months]) expect(row(by, r.label).getByText(r.cells.on_time_rate.change_text!)).toBeInTheDocument();
});

test("without a second year of data there is no year section and no year switch", async () => {
  const none = clone();
  none.years = null;
  await overview(none);
  expect(document.getElementById("years-title")).toBeNull();
  expect(screen.queryByRole("group", { name: "Year shown" })).toBeNull();
  await userEvent.click(within(tile("gmv")).getByRole("button", { name: `Open ${kpi("gmv").name} in full` }));
  const d = within(screen.getByRole("dialog", { name: kpi("gmv").name }));
  expect(d.getAllByRole("table")).toHaveLength(1);                                                // earlier periods only, no month table
});

test("a calendar month finds its comparison row from either year, and none when it has no partner", () => {
  expect(rowForMonth(years, "2018-03")).toBe("Mar");
  expect(rowForMonth(years, "2017-03")).toBe("Mar");
  expect(rowForMonth(years, "2018-08")).toBe("Aug");
  expect(rowForMonth(years, "2017-10")).toBeUndefined();                                          // no October 2018 in the reliable period
  expect(rowForMonth(years, "2016-12")).toBeUndefined();
});

test("an unknown measure falls back to sales rather than showing nothing", () => {
  render(<YearsView years={years} metric="bogus" onMetric={() => {}} onOpen={() => {}} />);
  expect(screen.getByRole("table", { name: "Sales by month" })).toBeInTheDocument();
});

test("narrowing to a year keeps that year's months, and every month in the data is there", () => {
  const monthly = clone().monthly;
  expect(inYear(monthly, null)).toHaveLength(25);                                                 // Sep 2016 to Oct 2018; November 2016 has no orders
  expect(inYear(monthly, undefined)).toHaveLength(25);
  expect(inYear(monthly, 2016).map((m) => m.month)).toEqual(["2016-09", "2016-10", "2016-12"]);
  expect(inYear(monthly, 2017)).toHaveLength(12);
  expect(inYear(monthly, 2018).map((m) => m.month)).toEqual(["2018-01", "2018-02", "2018-03", "2018-04", "2018-05", "2018-06", "2018-07", "2018-08", "2018-09", "2018-10"]);
});

test("each tile's small chart follows the year chosen, and leaves thin months off a rate", async () => {
  const user = await overview();
  const points = (key: string) => tile(key).querySelector(".spark-line")!.getAttribute("points")!.split(" ").length;
  expect(points("gmv")).toBe(25);                                                                 // totals draw every month
  expect(points("satisfaction")).toBe(21);                                                        // 25 months less 4 with very few orders (Sep 16, Dec 16, Sep 18, Oct 18)
  const pick = () => within(screen.getByRole("group", { name: "Year shown" }));
  await user.click(pick().getByRole("button", { name: "2018" }));
  expect(points("gmv")).toBe(10);
  expect(points("satisfaction")).toBe(8);                                                         // Jan to Aug 2018
  await user.click(pick().getByRole("button", { name: "2017" }));
  expect(points("gmv")).toBe(12);
  await user.click(pick().getByRole("button", { name: "2016" }));
  expect(points("gmv")).toBe(3);
  expect(tile("satisfaction").querySelector(".spark-line")).toBeNull();                          // only Oct 2016 is left, and one point is no line
});
