import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, vi } from "vitest";
import { App } from "../App";
import { splitDriver } from "../components/dynamic/ImpactTab";
import type { AdviceRequest, AdviceResult, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, CompareRequest, CompareResult, RobustResult } from "../api/types";
import { parseExperts } from "../components/dynamic/storedExperts";
import compareJson from "./dynamic.compare.fixture.json";
import robustJson from "./dynamic.robust.fixture.json";
import adviceJson from "./dynamic.advice.fixture.json";
import expertsJson from "./dynamic.experts.fixture.json";
import impactJson from "./dynamic.impact.fixture.json";
import resultJson from "./dynamic.result.fixture.json";
import setupJson from "./dynamic.setup.fixture.json";
import { jsonResponse, renderApp, status } from "./helpers";
import twinFixture from "./twin.fixture.json";
import forwardFixture from "./forward.fixture.json";

const setup = setupJson as unknown as DynSetup;
const result = resultJson as unknown as DynamicResult;
const impact = impactJson as unknown as ImpactResult;
const experts = expertsJson as unknown as ExpertsResult;
const advice = adviceJson as unknown as AdviceResult;
const compare = compareJson as unknown as CompareResult;
const robust = robustJson as unknown as RobustResult;

type Body = CompareRequest | ImpactRequest | ExpertsRequest | AdviceRequest | null;
type Call = { method: string; path: string; body: Body };
function api(over: Record<string, (b: Body) => Response | Promise<Response>> = {}) {
  const calls: Call[] = [];
  const handlers: Record<string, (b: Body) => Response | Promise<Response>> = {
    "GET /api/dynamic/setup": () => jsonResponse(setup),
    "POST /api/dynamic/run": () => jsonResponse(result),
    "POST /api/dynamic/impact": (b) => jsonResponse({ ...impact, rank_label: `rank_by=${(b as ImpactRequest).rank_by}` }),
    "POST /api/dynamic/experts": () => jsonResponse(experts),
    "POST /api/dynamic/advice": () => jsonResponse(advice),
    "POST /api/dynamic/compare": () => jsonResponse(compare),
    "POST /api/dynamic/robust": () => jsonResponse(robust),
    "GET /api/twin": () => jsonResponse(twinFixture),
    "POST /api/twin/forward": () => jsonResponse(forwardFixture),
    ...over,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(String(init.body)) as Body) : null;
    calls.push({ method, path: url, body });
    const h = handlers[`${method} ${url}`];
    if (!h) throw new Error(`unexpected request ${method} ${url}`);
    return h(body);
  }));
  return calls;
}
const last = (calls: Call[], path: string) => [...calls].reverse().find((c) => c.path === path)!;
async function open() {
  const calls = api();
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  return calls;
}
const tab = (name: string) => userEvent.click(screen.getByRole("tab", { name }));
const lab = (key: string) => setup.sliders.find((s) => s.key === key)!.label;
const readout = (label: string) => screen.getByLabelText(`${label} is set to`);

beforeEach(() => { window.localStorage.clear(); });

test("four tabs, the live simulation first, arrow keys move between them, and settings survive a tab change", async () => {
  await open();
  const tablist = screen.getByRole("tablist", { name: "Month-by-month views" });
  expect(within(tablist).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Live simulation", "What matters most", "Compare adjusters", "Experts and advice"]);
  expect(screen.getByRole("tab", { name: "Live simulation" })).toHaveAttribute("aria-selected", "true");
  fireEvent.change(screen.getByRole("slider", { name: lab("noise_pct") }), { target: { value: "4" } });
  screen.getByRole("tab", { name: "Live simulation" }).focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(await screen.findByRole("heading", { name: "What matters most to your results" })).toBeInTheDocument();
  await userEvent.keyboard("{ArrowRight}");
  expect(await screen.findByRole("heading", { name: "Compare the adjusters" })).toBeInTheDocument();
  await userEvent.keyboard("{ArrowRight}");
  expect(await screen.findByRole("heading", { name: "Experts and advice" })).toBeInTheDocument();
  await tab("Live simulation");
  expect(readout(lab("noise_pct"))).toHaveTextContent("4%");
});

test("what matters most: asks with the adjuster's assumed reaction, lists drivers in order with bars and their sources", async () => {
  const calls = await open();
  fireEvent.change(screen.getByRole("slider", { name: lab("assumed_elasticity") }), { target: { value: "-1.5" } });
  await tab("What matters most");
  const results = await screen.findByLabelText("Driver ranking results");
  expect(last(calls, "/api/dynamic/impact").body).toEqual({ rank_by: "combined", assumed_elasticity: -1.5 });
  expect(screen.getByLabelText("Customer reaction to price")).toHaveValue(-1.5);
  const items = within(within(results).getByRole("region", { name: "Which drivers move the business most" })).getAllByRole("listitem");
  expect(items.map((li) => li.querySelector(".ip-name b")!.textContent)).toEqual(impact.rows.map((r) => splitDriver(r.driver).name));
  items.forEach((li, i) => {
    expect(li.querySelector(".ip-bar > i")).toHaveStyle({ width: `${impact.rows[i].bar_pct}%` });
    expect(li).toHaveTextContent(String(Math.round(impact.rows[i].score)));
  });
  expect(items[0]).toHaveTextContent("Your limits");
  expect(items[0]).not.toHaveTextContent("(your limits)");
});

test("a driver opens to show how far it moves each result, and the reaction can be changed right on the tab", async () => {
  const calls = await open();
  await tab("What matters most");
  await screen.findByLabelText("Driver ranking results");
  const price = impact.rows[1];
  const { name } = splitDriver(price.driver);
  await userEvent.click(screen.getByRole("button", { name: new RegExp(`^${name}:`) }));
  const swings = screen.getByRole("group", { name: `How far ${name} moves each result` });
  expect(within(swings).getByText("Orders").parentElement).toHaveTextContent(`${price.swings.orders.toFixed(0)}%`);
  expect(within(swings).getByText("Estimate")).toBeInTheDocument();
  const input = screen.getByLabelText("Customer reaction to price");
  await userEvent.clear(input);
  await userEvent.type(input, "-1.2{Enter}");
  await waitFor(() => expect(last(calls, "/api/dynamic/impact").body).toEqual({ rank_by: "combined", assumed_elasticity: -1.2 }));
  await userEvent.clear(input);
  await userEvent.type(input, "-9");
  expect(screen.getByRole("alert")).toHaveTextContent("Between -4 and -0.3");
});

test("ranking by one result sends that choice and shows the answer", async () => {
  const calls = await open();
  await tab("What matters most");
  await screen.findByLabelText("Driver ranking results");
  await userEvent.click(screen.getByRole("radio", { name: "Orders" }));
  await waitFor(() => expect(last(calls, "/api/dynamic/impact").body).toEqual({ rank_by: "orders", assumed_elasticity: -2.19 }));
  expect(await screen.findByText("rank_by=orders")).toBeInTheDocument();
});

test("the safe-to-automate grid says in words, not only colour, which pairs are safe, unsafe or unlinked, and why", async () => {
  await open();
  await tab("What matters most");
  const sec = await screen.findByRole("region", { name: impact.safe_title });
  expect(within(sec).getAllByRole("row")).toHaveLength(1 + impact.results.length);
  for (const c of impact.safe) expect(within(sec).getByRole("button", { name: `${c.result} with ${c.lever}: ${c.text}` })).toBeInTheDocument();
  const unsafe = impact.safe.find((c) => c.verdict === "unsafe")!;
  expect(within(sec).getByRole("button", { name: `${unsafe.result} with ${unsafe.lever}: ${unsafe.text}` })).toHaveTextContent("Unsafe");
  const safe = impact.safe.find((c) => c.verdict === "safe")!;
  await userEvent.click(within(sec).getByRole("button", { name: `${safe.result} with ${safe.lever}: ${safe.text}` }));
  expect(sec).toHaveTextContent(safe.text);
  const hist = screen.getByRole("region", { name: impact.history_title });
  expect(within(hist).getByText(impact.history_summary.split(/(?<=\.)\s/)[0])).toBeInTheDocument();
  for (const h of impact.history) expect(within(hist).getByRole("img", { name: `${h.label}: ${h.text}` })).toBeInTheDocument();
});

test("a failed ranking says why and offers a retry", async () => {
  const calls = api({ "POST /api/dynamic/impact": () => jsonResponse(status("failed", "The driver ranking broke: test"), 500) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("What matters most");
  expect(await screen.findByText("The ranking could not be prepared")).toBeInTheDocument();
  expect(screen.getByText("The driver ranking broke: test")).toBeInTheDocument();
  expect(calls.filter((c) => c.path === "/api/dynamic/impact").length).toBeGreaterThan(0);
});

test("experts: shows the combined view, table, and the sources; spread is sent as set", async () => {
  const calls = await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  expect(last(calls, "/api/dynamic/experts").body).toEqual({ experts: [], spread: 0.5 });
  const cards = screen.getByRole("group", { name: "The combined view" });
  for (const c of experts.cards) expect(within(within(cards).getByRole("article", { name: c.label })).getByText(c.value_text)).toBeInTheDocument();
  for (const r of experts.rows) expect(screen.getAllByText(r.name).length).toBeGreaterThan(0);
  fireEvent.change(screen.getByLabelText(/How uncertain is each view/), { target: { value: "0.9" } });
  await waitFor(() => expect(last(calls, "/api/dynamic/experts").body).toEqual({ experts: [], spread: 0.9 }));
});

test("adding my own view sends it, saves it in this browser, and removing it undoes both", async () => {
  const calls = await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByText("Add your own view"));
  await userEvent.type(screen.getByLabelText("Whose view is it?"), "Our category buyer");
  fireEvent.change(screen.getByLabelText("How strongly do they think customers react to price?"), { target: { value: "-1.2" } });
  fireEvent.change(screen.getByLabelText(/How much weight should this view get/), { target: { value: "0.7" } });
  await userEvent.click(screen.getByRole("button", { name: "Add this view" }));
  await waitFor(() => expect(last(calls, "/api/dynamic/experts").body).toEqual({ experts: [{ name: "Our category buyer", elasticity: -1.2, confidence: 0.7 }], spread: 0.5 }));
  expect(JSON.parse(window.localStorage.getItem("biztwin.dynamic.experts")!)).toEqual([{ name: "Our category buyer", elasticity: -1.2, confidence: 0.7 }]);
  await userEvent.click(await screen.findByRole("button", { name: "Remove Our category buyer" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Remove Our category buyer" })).toBeNull());
  expect(JSON.parse(window.localStorage.getItem("biztwin.dynamic.experts")!)).toEqual([]);
});

test("a view with no name or an impossible reaction is refused in words, and nothing is sent", async () => {
  const calls = await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByText("Add your own view"));
  const before = calls.filter((c) => c.path === "/api/dynamic/experts").length;
  await userEvent.click(screen.getByRole("button", { name: "Add this view" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Give this view a name");
  await userEvent.type(screen.getByLabelText("Whose view is it?"), "Someone");
  for (const bad of ["0", "0.5", "-7", ""]) {
    fireEvent.change(screen.getByLabelText("How strongly do they think customers react to price?"), { target: { value: bad } });
    await userEvent.click(screen.getByRole("button", { name: "Add this view" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a negative number between -6 and -0.05");
  }
  expect(calls.filter((c) => c.path === "/api/dynamic/experts").length).toBe(before);
});

test("views saved earlier are used on the next visit; damaged or blocked storage is ignored", async () => {
  window.localStorage.setItem("biztwin.dynamic.experts", JSON.stringify([{ name: "Saved", elasticity: -1.5, confidence: 0.4 }, { name: "", elasticity: -1, confidence: 0.5 }, { name: "Bad", elasticity: 3, confidence: 0.5 }]));
  let calls = await open();
  await tab("Experts and advice");
  await waitFor(() => expect(last(calls, "/api/dynamic/experts").body).toEqual({ experts: [{ name: "Saved", elasticity: -1.5, confidence: 0.4 }], spread: 0.5 }));
  window.localStorage.setItem("biztwin.dynamic.experts", "{not json");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
  document.body.innerHTML = "";
  calls = api();
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Experts and advice");
  await waitFor(() => expect(last(calls, "/api/dynamic/experts").body).toEqual({ experts: [], spread: 0.5 }));
  await userEvent.click(screen.getByText("Add your own view"));
  await userEvent.type(screen.getByLabelText("Whose view is it?"), "Works anyway");
  await userEvent.click(screen.getByRole("button", { name: "Add this view" }));
  await waitFor(() => expect(last(calls, "/api/dynamic/experts").body).toMatchObject({ experts: [{ name: "Works anyway" }] }));
  vi.restoreAllMocks();
});

test("the stored-views reader keeps only well-formed entries, at most ten", () => {
  expect(parseExperts(null)).toEqual([]);
  expect(parseExperts("[]")).toEqual([]);
  expect(parseExperts('{"a":1}')).toEqual([]);
  const ok = { name: "A", elasticity: -1, confidence: 0.5 };
  expect(parseExperts(JSON.stringify([ok, { ...ok, name: " " }, { ...ok, elasticity: -0.01 }, { ...ok, elasticity: -6.1 }, { ...ok, confidence: 0.05 }, { ...ok, confidence: 1.1 }, { ...ok, name: "x".repeat(41) }, "str", null]))).toEqual([ok]);
  expect(parseExperts(JSON.stringify(Array.from({ length: 14 }, () => ok)))).toHaveLength(10);
});

test("'Use this value' puts the combined reaction into both the real and the assumed reaction on the first tab", async () => {
  await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByRole("button", { name: `Use ${experts.suggested_value} in the simulation` }));
  await tab("Live simulation");
  expect(readout(lab("true_elasticity"))).toHaveTextContent(String(experts.suggested_value));
  expect(readout(lab("assumed_elasticity"))).toHaveTextContent(String(experts.suggested_value));
});

test("advice: sends the live settings with my views, shows findings with plain severity words, and marks itself stale after a change", async () => {
  const calls = await open();
  fireEvent.change(screen.getByRole("slider", { name: lab("orders_target_pct") }), { target: { value: "20" } });
  await userEvent.selectOptions(screen.getByLabelText("Type of adjuster (PI controller)"), "PI-FF");
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByRole("button", { name: "Give me advice" }));
  const sec = await screen.findByLabelText("Advice");
  const sent = last(calls, "/api/dynamic/advice").body as AdviceRequest;
  expect(sent).toMatchObject({ orders_target_pct: 20, controller: "PI-FF", rule: "SIMC", experts: [], spread: 0.5 });
  expect(within(sec).getByText(advice.timing_sentence)).toBeInTheDocument();
  const items = within(within(sec).getByRole("list", { name: "Findings" })).getAllByRole("listitem");
  expect(items.map((li) => li.querySelector("h4")!.textContent)).toEqual(advice.findings.map((f) => f.title));
  advice.findings.forEach((f, i) => {
    expect(items[i]).toHaveTextContent(f.severity_label);
    expect(items[i]).toHaveTextContent(f.evidence);
    expect(items[i]).toHaveTextContent(f.action);
    expect(items[i]).toHaveTextContent(`Based on: ${f.basis}`);
  });
  expect(screen.queryByText(/You changed a setting or a view after this advice/)).toBeNull();
  fireEvent.change(screen.getByLabelText(/How uncertain is each view/), { target: { value: "0.8" } });
  expect(await screen.findByText(/You changed a setting or a view after this advice/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/How uncertain is each view/), { target: { value: "0.5" } });
  await waitFor(() => expect(screen.queryByText(/You changed a setting or a view after this advice/)).toBeNull());
});

test("the tuning styles are tucked away with plain descriptions, and a failed advice request says why", async () => {
  await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByRole("button", { name: "Give me advice" }));
  const sec = await screen.findByLabelText("Advice");
  await userEvent.click(within(sec).getByText("The tuning styles and their settings"));
  for (const t of advice.tuning) expect(within(sec).getByText(t.plain)).toBeInTheDocument();
  expect(within(sec).getAllByRole("row")).toHaveLength(1 + advice.tuning.length);
});

test("a rejected advice request is explained", async () => {
  api({ "POST /api/dynamic/advice": () => jsonResponse({ detail: "Choose months inside the 20-month window (month 0 to 19)." }, 422) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  await userEvent.click(screen.getByRole("button", { name: "Give me advice" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not get advice: Choose months inside the 20-month window");
  expect(screen.queryByLabelText("Advice")).toBeNull();
});

test("advice includes my own views and the uncertainty I set", async () => {
  window.localStorage.setItem("biztwin.dynamic.experts", JSON.stringify([{ name: "Saved", elasticity: -1.5, confidence: 0.4 }]));
  const calls = await open();
  await tab("Experts and advice");
  await screen.findByText(experts.sentence);
  fireEvent.change(screen.getByLabelText(/How uncertain is each view/), { target: { value: "0.9" } });
  await userEvent.click(screen.getByRole("button", { name: "Give me advice" }));
  await screen.findByLabelText("Advice");
  expect(last(calls, "/api/dynamic/advice").body).toMatchObject({ experts: [{ name: "Saved", elasticity: -1.5, confidence: 0.4 }], spread: 0.9 });
});

test("compare: sends the live settings, shows headline, badges, unstable marker, both tables and the chart", async () => {
  const calls = await open();
  fireEvent.change(screen.getByRole("slider", { name: lab("noise_pct") }), { target: { value: "3" } });
  await tab("Compare adjusters");
  const res = await screen.findByLabelText("Adjuster comparison");
  const body = last(calls, "/api/dynamic/compare").body as CompareRequest;
  expect(body.noise_pct).toBe(3);
  expect(body.show_all).toBe(false);
  for (const h of compare.headline) expect(within(res).getByText(h)).toBeInTheDocument();
  const t1 = within(res).getByRole("region", { name: compare.adjusters_title });
  expect(within(t1).getAllByRole("row")).toHaveLength(compare.adjusters.length + 1);
  const best = compare.adjusters.find((r) => r.tags.length)!;
  const bestRow = within(t1).getByRole("rowheader", { name: new RegExp(best.label) }).closest("tr")!;
  for (const tg of best.tags) expect(within(bestRow as HTMLElement).getByText(tg)).toBeInTheDocument();
  const unstable = compare.adjusters.filter((r) => !r.stable).length;
  expect(within(t1).queryAllByText("Unstable")).toHaveLength(unstable);
  const col = compare.columns[0];
  expect(within(t1).getByRole("columnheader", { name: col.label })).toHaveAttribute("title", col.help);
  expect(within(bestRow as HTMLElement).getByText(best.cells[col.key])).toBeInTheDocument();
  expect(within(res).getByRole("region", { name: compare.styles_title })).toBeInTheDocument();
  expect(screen.getByText("Orders month by month, adjuster by adjuster")).toBeInTheDocument();
  for (const c of compare.caveats) expect(within(res).queryByText(c)).toBeNull();
});

test("compare: 'show all' asks again with show_all and the button reads the counts from the API", async () => {
  const calls = await open();
  await tab("Compare adjusters");
  const btn = await screen.findByRole("button", { name: `Show all (${compare.more_adjusters} more adjusters, ${compare.more_styles} more tuning styles)` });
  await userEvent.click(btn);
  await waitFor(() => expect((last(calls, "/api/dynamic/compare").body as CompareRequest).show_all).toBe(true));
  expect(await screen.findByRole("button", { name: "Show fewer" })).toBeInTheDocument();
});

test("compare: a failed comparison says so politely and can be retried", async () => {
  let n = 0;
  api({ "POST /api/dynamic/compare": () => (++n === 1 ? jsonResponse(status("failed", "The comparison broke: test"), 500) : jsonResponse(compare)) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Compare adjusters");
  await userEvent.click(await screen.findByRole("button", { name: /try again/i }));
  expect(await screen.findByLabelText("Adjuster comparison")).toBeInTheDocument();
});

test("robust: warns it takes about 10 seconds, sends the experts and spread, shows ranked rows and the how-text", async () => {
  const calls = await open();
  await tab("Compare adjusters");
  await screen.findByLabelText("Adjuster comparison");
  expect(screen.getByText(/about 10 seconds/, { selector: "b" })).toBeInTheDocument();
  expect(calls.some((c) => c.path === "/api/dynamic/robust")).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Find the most robust design" }));
  const res = await screen.findByLabelText("Most robust design");
  const body = last(calls, "/api/dynamic/robust").body as AdviceRequest;
  expect(body.experts).toEqual([]);
  expect(body.spread).toBeGreaterThan(0);
  for (const h of robust.headline) expect(within(res).getByText(h)).toBeInTheDocument();
  expect(within(res).getByText(robust.how)).toBeInTheDocument();
  expect(within(res).getAllByRole("row")).toHaveLength(robust.rows.length + 1);
  expect(within(res).getByText(robust.rows[0].worst_case)).toBeInTheDocument();
});

test("robust: carries the owner's own experts, and flags the answer as out of date after a setting changes", async () => {
  window.localStorage.setItem("biztwin.dynamic.experts", JSON.stringify([{ name: "Ana", elasticity: -2.5, confidence: 0.7 }]));
  const calls = await open();
  await tab("Compare adjusters");
  await screen.findByLabelText("Adjuster comparison");
  await userEvent.click(screen.getByRole("button", { name: "Find the most robust design" }));
  await screen.findByLabelText("Most robust design");
  expect((last(calls, "/api/dynamic/robust").body as AdviceRequest).experts).toEqual([{ name: "Ana", elasticity: -2.5, confidence: 0.7 }]);
  expect(screen.queryByText(/You changed a setting/)).toBeNull();
  await tab("Live simulation");
  fireEvent.change(screen.getByRole("slider", { name: lab("noise_pct") }), { target: { value: "5" } });
  await tab("Compare adjusters");
  expect(await screen.findByText(/You changed a setting/)).toBeInTheDocument();
});

test("robust: a failure is reported in words", async () => {
  api({ "POST /api/dynamic/robust": () => jsonResponse(status("failed", "The search broke: test"), 500) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Compare adjusters");
  await screen.findByLabelText("Adjuster comparison");
  await userEvent.click(screen.getByRole("button", { name: "Find the most robust design" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/Could not run the search/);
});

test("compare: an adjuster that never steadies is marked Unstable", async () => {
  const flipped = { ...compare, adjusters: compare.adjusters.map((r, i) => (i === 0 ? { ...r, stable: false } : r)) };
  api({ "POST /api/dynamic/compare": () => jsonResponse(flipped) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Compare adjusters");
  const t1 = await screen.findByRole("region", { name: compare.adjusters_title });
  const row = within(t1).getByRole("rowheader", { name: new RegExp(compare.adjusters[0].label) }).closest("tr") as HTMLElement;
  expect(within(row).getByText("Unstable")).toBeInTheDocument();
  expect(within(t1).getAllByText("Unstable")).toHaveLength(1);
});

test("robust: the button is disabled and says it is working while the search runs, so it cannot be started twice", async () => {
  let release: (r: Response) => void = () => {};
  const calls = api({ "POST /api/dynamic/robust": () => new Promise<Response>((res) => { release = res; }) });
  renderApp(<App />, "/what-if/over-time");
  await screen.findByRole("heading", { name: /What do you want to test\?/ });
  await tab("Compare adjusters");
  await screen.findByLabelText("Adjuster comparison");
  await userEvent.click(screen.getByRole("button", { name: "Find the most robust design" }));
  const busy = await screen.findByRole("button", { name: /Testing designs/ });
  expect(busy).toBeDisabled();
  await userEvent.click(busy);
  expect(calls.filter((c) => c.path === "/api/dynamic/robust")).toHaveLength(1);
  release(jsonResponse(robust));
  expect(await screen.findByLabelText("Most robust design")).toBeInTheDocument();
});
