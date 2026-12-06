import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, vi } from "vitest";
import { App } from "../App";
import type { TwinForward, TwinForwardRequest } from "../api/types";
import { jsonResponse, renderApp } from "./helpers";
import setupJson from "./dynamic.setup.fixture.json";
import twinJson from "./twin.fixture.json";
import fwdJson from "./forward.fixture.json";
import febJson from "./forward.feb2018.fixture.json";
import actionJson from "./action.fixture.json";
import { parsePlans } from "../components/storedPlans";

const latest = fwdJson as unknown as TwinForward;
const checks: Array<Record<string, unknown>> = [];
beforeEach(() => { window.localStorage.clear(); });
const feb = febJson as unknown as TwinForward;

function api(forward: (b: TwinForwardRequest) => Response = (b) => jsonResponse(b.faster_days || b.as_of ? feb : latest)) {
  const sent: TwinForwardRequest[] = [];
  checks.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/dynamic/setup") return jsonResponse(setupJson);
    if (url === "/api/twin") return jsonResponse(twinJson);
    if (url === "/api/twin/action-check") {
      checks.push(JSON.parse(String(init?.body)));
      return jsonResponse(actionJson);
    }
    if (url === "/api/twin/forward") {
      const b = JSON.parse(String(init?.body)) as TwinForwardRequest;
      sent.push(b);
      return forward(b);
    }
    throw new Error(`unexpected request ${url}`);
  }));
  return sent;
}

async function open() {
  renderApp(<App />, "/what-if/over-time");
  return within(await screen.findByRole("region", { name: "Next 6 months" }));
}

test("the section shows the six-month outlook from the twin's 'now', four totals and the delivery-to-orders chain", async () => {
  api();
  const sec = await open();
  expect(await sec.findByText(`From ${latest.clock.now_label}`)).toBeInTheDocument();
  const names = sec.getAllByText((_, el) => el?.classList.contains("fwd-name") ?? false).map((el) => el.textContent);
  expect(names).toEqual(latest.kpis.map((k) => k.name));
  expect(sec.getAllByText("6-month total")).toHaveLength(2);
  expect(sec.getAllByText("6-month average")).toHaveLength(2);
  const chain = within(sec.getByRole("list", { name: "How a delivery change flows through to orders" }));
  expect(chain.getAllByRole("listitem")).toHaveLength(5);
  expect(chain.getAllByText("No change")).toHaveLength(5);
  expect(sec.getByRole("group", { name: "Next 6 months chart" })).toBeInTheDocument();
});

test("the first request asks for the latest month with no changes", async () => {
  const sent = api();
  await open();
  await waitFor(() => expect(sent.length).toBeGreaterThan(0));
  expect(sent[0]).toEqual({ price_change_pct: 0, discount_pct: 0, freight_change_pct: 0, faster_days: 0, fix_sellers_pct: 0, repeat_link: "measured", as_of: null });
});

test("moving 'Deliver faster' and choosing the published repeat link sends them, and the chain shows the API's before and after", async () => {
  const sent = api();
  const sec = await open();
  fireEvent.change(await sec.findByRole("slider", { name: "Deliver faster" }), { target: { value: "5" } });
  await userEvent.selectOptions(sec.getByLabelText("If late deliveries cost repeat buyers"), "literature");
  await waitFor(() => expect(sent[sent.length - 1]).toMatchObject({ faster_days: 5, repeat_link: "literature" }));
  const chain = within(sec.getByRole("list", { name: "How a delivery change flows through to orders" }));
  expect(await chain.findByText("5 days faster")).toBeInTheDocument();
  expect(chain.getByText(`${(feb.chain.on_time[1] * 100).toFixed(1)}%`)).toBeInTheDocument();
  expect(chain.getByText(`from ${(feb.chain.on_time[0] * 100).toFixed(1)}%`)).toBeInTheDocument();
});

test("the header clock is on this page and moving it asks for that month", async () => {
  const sent = api();
  await open();
  const slider = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(slider, { target: { value: "8" } });                  // Feb 2018 in the clock's stops
  await waitFor(() => expect(sent[sent.length - 1]?.as_of).toBe("2018-02"));
});

test("a month too early to look ahead shows the API's reason", async () => {
  api(() => jsonResponse({ detail: "The twin needs 9 months of history before it can look ahead. The first clock month that can look ahead is Oct 2017." }, 422));
  const sec = await open();
  const alert = await sec.findByRole("alert");
  expect(alert).toHaveTextContent("Cannot look ahead from this month");
  expect(alert).toHaveTextContent("Oct 2017");
});

test("reset puts every setting back", async () => {
  const sent = api();
  const sec = await open();
  fireEvent.change(await sec.findByRole("slider", { name: "Discount" }), { target: { value: "10" } });
  await waitFor(() => expect(sent[sent.length - 1]?.discount_pct).toBe(10));
  await userEvent.click(sec.getByRole("button", { name: "Reset" }));
  expect(sec.getByRole("slider", { name: "Discount" })).toHaveValue("0");     // the first answer is reused from the cache
});

test("a plan needs a change and a name before it can be logged", async () => {
  api();
  const sec = await open();
  await userEvent.click(await sec.findByRole("button", { name: "Log this plan" }));
  expect(sec.getByRole("alert")).toHaveTextContent("Change at least one lever first.");
  fireEvent.change(sec.getByRole("slider", { name: "Discount" }), { target: { value: "10" } });
  await userEvent.click(sec.getByRole("button", { name: "Log this plan" }));
  expect(sec.getByRole("alert")).toHaveTextContent("Name the plan first.");
  expect(sec.queryByRole("group", { name: "Action log" })).toBeNull();
});

test("logging a plan at a clock month stores it, asks the API to judge it at the current month and shows the verdict", async () => {
  api();
  const sec = await open();
  const clock = within(await screen.findByRole("group", { name: "Twin clock" })).getByRole("slider");
  fireEvent.change(clock, { target: { value: "4" } });                                   // Oct 2017
  fireEvent.change(await sec.findByRole("slider", { name: "Discount" }), { target: { value: "10" } });
  await userEvent.type(sec.getByLabelText("Log this plan"), "Autumn discount");
  await userEvent.click(sec.getByRole("button", { name: "Log this plan" }));
  const log = within(await sec.findByRole("group", { name: "Action log" }));
  const card = within(log.getByRole("article", { name: "Autumn discount" }));
  expect(card.getByText("Logged Oct 2017")).toBeInTheDocument();
  expect(card.getByText("10% off")).toBeInTheDocument();
  expect(await card.findByText("No clear effect")).toBeInTheDocument();
  expect(checks[checks.length - 1]).toMatchObject({ made_at: "2017-10", as_of: "2017-10", goal: "orders", discount_pct: 10 });
  const stored = parsePlans(window.localStorage.getItem("biztwin.twin.plans"));
  expect(stored).toHaveLength(1);
  expect(stored[0]).toMatchObject({ name: "Autumn discount", made_at: "2017-10", goal: "orders" });
});

test("plans saved in the browser come back, and can be removed or cleared", async () => {
  const plan = { id: "a1", name: "Faster delivery", made_at: "2018-02", goal: "satisfaction",
    settings: { price_change_pct: 0, discount_pct: 0, freight_change_pct: 0, faster_days: 5, repeat_link: "measured" } };
  window.localStorage.setItem("biztwin.twin.plans", JSON.stringify([plan, { ...plan, id: "a2", name: "Second" }]));
  api();
  const sec = await open();
  const log = within(await sec.findByRole("group", { name: "Action log" }));
  expect(within(log.getByRole("article", { name: "Faster delivery" })).getByText("5 days faster", { selector: ".chip" })).toBeInTheDocument();
  await userEvent.click(log.getByRole("button", { name: "Remove Second" }));
  expect(log.queryByRole("article", { name: "Second" })).toBeNull();
  expect(parsePlans(window.localStorage.getItem("biztwin.twin.plans"))).toHaveLength(1);
  await userEvent.click(log.getByRole("button", { name: "Clear all" }));
  expect(sec.queryByRole("group", { name: "Action log" })).toBeNull();
});

test("malformed plans in the browser's storage are dropped", () => {
  const ok = { id: "x", name: "Ok", made_at: "2018-02", goal: "orders", settings: { price_change_pct: 0, discount_pct: 5, freight_change_pct: 0, faster_days: 0, repeat_link: "measured" } };
  expect(parsePlans(JSON.stringify([ok, { ...ok, goal: "profit" }, { ...ok, settings: { ...ok.settings, discount_pct: 90 } }, { ...ok, name: "" }, 3]))).toEqual([{ ...ok, settings: { ...ok.settings, fix_sellers_pct: 0 } }]);
  expect(parsePlans("not json")).toEqual([]);
});
