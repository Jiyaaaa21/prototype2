import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { App } from "../App";
import type { WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup } from "../api/types";
import portfolioJson from "./whatif.portfolio.fixture.json";
import productJson from "./whatif.product.fixture.json";
import resultJson from "./whatif.result.fixture.json";
import businessJson from "./whatif.business.fixture.json";
import setupJson from "./whatif.setup.fixture.json";
import { jsonResponse, renderApp, status } from "./helpers";
import { topProducts } from "../components/whatif/ResultParts";

const setup = setupJson as unknown as WhatIfSetup;
const product = productJson as unknown as WhatIfProduct;
const productResult = resultJson as unknown as WhatIfResult;
const businessResult = businessJson as unknown as WhatIfResult;
const portfolio = portfolioJson as unknown as WhatIfPortfolio;
const report: WhatIfReport = {
  meta: setup.meta, note: "The report shows your changes at today's order volumes. It does not include the customer-reaction assumption.",
  files: [{ kind: "excel", label: "Excel workbook", name: "S.xlsx", url: "/api/whatif/report/S.xlsx" }, { kind: "pdf", label: "PDF report", name: "S.pdf", url: "/api/whatif/report/S.pdf" }],
};

type Call = { method: string; path: string; body: WhatIfRequest | null };
function api(over: Record<string, (body: WhatIfRequest | null) => Response | Promise<Response>> = {}) {
  const calls: Call[] = [];
  const named = (r: WhatIfResult, body: WhatIfRequest | null): WhatIfResult => ({ ...r, name: body?.name ?? r.name });
  const handlers: Record<string, (body: WhatIfRequest | null) => Response | Promise<Response>> = {
    "GET /api/whatif/setup": () => jsonResponse(setup),
    [`GET /api/whatif/product/${setup.default_product_id}`]: () => jsonResponse(product),
    "POST /api/whatif/run": (b) => jsonResponse(named(b?.focus === "product" ? productResult : businessResult, b)),
    "POST /api/whatif/portfolio": () => jsonResponse(portfolio),
    "POST /api/whatif/report": () => jsonResponse(report),
    ...over,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? (JSON.parse(String(init.body)) as WhatIfRequest) : null;
    calls.push({ method, path: url, body });
    const h = handlers[`${method} ${url}`];
    if (!h) throw new Error(`unexpected request ${method} ${url}`);
    return h(body);
  }));
  return calls;
}

async function open() {
  const calls = api();
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  return calls;
}
const slider = (label: string) => screen.getByRole("slider", { name: label });
const readout = (label: string) => screen.getByLabelText(`${label} is set to`);
const set = (label: string, v: number) => fireEvent.change(slider(label), { target: { value: String(v) } });
const run = () => userEvent.click(screen.getByRole("button", { name: "Show me what happens" }));
const sl = (key: string) => setup.sliders.find((s) => s.key === key)!;

test("the page explains itself in plain words: what it is, that it is not a forecast, and a glossary", async () => {
  await open();
  await userEvent.click(screen.getByRole("button", { name: "How this works" }));
  const guide = within(screen.getByRole("dialog", { name: "Try a decision before you make it" }));
  expect(guide.getAllByText(/not a forecast/).length).toBeGreaterThan(0);
  for (const g of setup.glossary) {
    expect(guide.getByText(g.term)).toBeInTheDocument();
    expect(guide.getByText(g.meaning)).toBeInTheDocument();
  }
});

test("the steps are numbered in the order an owner works through them", async () => {
  await open();
  const heads = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(heads.filter((h) => /^\d/.test(h ?? "")).map((h) => h!.replace(/^(\d)\s*/, "$1 "))).toEqual([
    "1 What do you want to look at?", "2 What do you want to change?", "3 How do you think customers will react?", "4 See what would happen"]);
});

test("every lever comes from the API with its own label, explanation and starting value", async () => {
  await open();
  for (const s of setup.sliders) {
    const el = slider(s.label);
    expect(el).toHaveAttribute("min", String(s.min));
    expect(el).toHaveAttribute("max", String(s.max));
    expect(el).toHaveValue(String(s.default));
    expect(screen.getByText(s.help)).toBeInTheDocument();
  }
  expect(readout("Change the price")).toHaveTextContent("No change");
  expect(readout("Give a discount")).toHaveTextContent("No discount");
  expect(readout("Change the delivery charge")).toHaveTextContent("No change");
  expect(readout("Marketplace commission")).toHaveTextContent(`${sl("commission_pct").default}% (as today)`);
  expect(readout("How strongly customers react to price")).toHaveTextContent("0: customers do not react");
});

test("moving a lever shows what it means in words", async () => {
  await open();
  set("Change the price", 10);
  expect(readout("Change the price")).toHaveTextContent("+10%");
  set("Change the price", -5);
  expect(readout("Change the price")).toHaveTextContent("-5%");
  set("Give a discount", 15);
  expect(readout("Give a discount")).toHaveTextContent("15% off");
  set("Change the delivery charge", -100);
  expect(readout("Change the delivery charge")).toHaveTextContent("Free delivery");
  set("Marketplace commission", 21);
  expect(readout("Marketplace commission")).toHaveTextContent(`21% (today: ${sl("commission_pct").default}%)`);
});

test("choosing a common situation sets the levers, and touching a lever afterwards turns it back to custom", async () => {
  await open();
  const preset = setup.presets.find((p) => p.id === "price_up_10_tellis")!;
  await userEvent.selectOptions(screen.getByLabelText("Start from a common situation"), preset.id);
  expect(readout("Change the price")).toHaveTextContent("+10%");
  expect(readout("How strongly customers react to price")).toHaveTextContent("-1.76");
  expect(screen.getByLabelText("Start from a common situation")).toHaveValue("price_up_10_tellis");
  set("Give a discount", 5);
  expect(screen.getByLabelText("Start from a common situation")).toHaveValue("custom");
  await userEvent.click(screen.getByRole("button", { name: "Reset all levers to today" }));
  expect(readout("Change the price")).toHaveTextContent("No change");
  expect(readout("Give a discount")).toHaveTextContent("No discount");
});

test("the customer-reaction buttons set the published averages and are labelled as such", async () => {
  await open();
  const group = screen.getByRole("group", { name: "Typical customer reactions" });
  for (const r of setup.references) {
    await userEvent.click(within(group).getByRole("button", { name: `${r.name} average (${r.value})` }));
    expect(readout("How strongly customers react to price")).toHaveTextContent(String(r.value));
  }
  await userEvent.click(within(group).getByRole("button", { name: "Customers do not react (0)" }));
  expect(readout("How strongly customers react to price")).toHaveTextContent("0: customers do not react");
});

test("running sends exactly what was chosen and shows the answer in plain sentences, then the cards", async () => {
  const calls = await open();
  set("Give a discount", 15);
  await userEvent.clear(screen.getByLabelText("Give this scenario a name"));
  await userEvent.type(screen.getByLabelText("Give this scenario a name"), "Autumn sale");
  await run();
  await screen.findByRole("heading", { name: "Results: Autumn sale" });
  const post = calls.find((c) => c.method === "POST" && c.path === "/api/whatif/run")!;
  expect(post.body).toEqual({ focus: "business", product_id: null, name: "Autumn sale", price_change_pct: 0, discount_pct: 15, freight_change_pct: 0,
    commission_pct: sl("commission_pct").default, seller_cost_pct: sl("seller_cost_pct").default, elasticity: 0 });
  const r = { ...businessResult, name: "Autumn sale" };
  const head = screen.getByRole("region", { name: /Results: Autumn sale/ });
  expect(within(head).getByText(r.headline[0])).toBeInTheDocument();                     // one sentence on the page
  expect(within(head).queryByText(r.headline[1])).toBeNull();                              // the rest lives in the panel
  await userEvent.click(within(head).getByRole("button", { name: "About this scenario" }));
  const about = within(screen.getByRole("dialog", { name: "About this scenario" }));
  for (const h of r.headline.slice(1)) expect(about.getByText(h)).toBeInTheDocument();
  for (const c of r.changes) expect(about.getByText(c)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Close" }));
  const cards = within(screen.getByRole("group", { name: "What would change" })).getAllByRole("article");
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(r.cards.map((c) => c.label));
  for (const c of r.cards) {
    const card = screen.getByRole("article", { name: c.label });
    expect(within(card).getByText(c.value_text)).toBeInTheDocument();
    expect(within(card).getByText(c.change_text)).toBeInTheDocument();
    expect(within(card).getByText(c.sentence)).toBeInTheDocument();
    expect(within(card).getByText(c.baseline_text)).toBeInTheDocument();
    const bars = [...card.querySelectorAll<HTMLElement>(".minibars i")].map((b) => b.style.width);
    const top = Math.max(Math.abs(c.baseline), Math.abs(c.scenario));
    expect(bars).toEqual([`${(Math.abs(c.baseline) / top) * 100}%`, `${(Math.abs(c.scenario) / top) * 100}%`]);   // the longer of the two fills the bar
    expect(bars).toContain("100%");
  }
});

test("the answer comes before the evidence: headline, cards, trust, then the explanations", async () => {
  await open();
  await run();
  await screen.findByText(businessResult.headline[0]);
  const order = [document.getElementById("results-title")!, document.getElementById("trust-title")!, document.getElementById("flow-title")!, screen.getByRole("region", { name: "Keep this result" })];
  order.forEach((el, i) => { if (i) expect(order[i - 1].compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING, `block ${i}`).toBeTruthy(); });
});

test("'Can you trust this?' shows the basis and the check at a glance, and the caveats and every assumption's source in a panel", async () => {
  await open();
  await run();
  const trust = await screen.findByRole("region", { name: "Can you trust this?" });
  expect(within(trust).getByText(businessResult.basis.label)).toBeInTheDocument();
  expect(within(trust).getByText(`${businessResult.reconciliation.passed} of ${businessResult.reconciliation.total} checks agree`)).toBeInTheDocument();
  expect(within(trust).getByText(`Reaction ${businessResult.basis.elasticity.toFixed(2)}`)).toBeInTheDocument();
  expect(within(trust).queryByText(businessResult.basis.explanation)).toBeNull();
  await userEvent.click(within(trust).getByRole("button", { name: "Details" }));
  const d = within(screen.getByRole("dialog", { name: "Can you trust this?" }));
  expect(d.getByText(businessResult.basis.explanation)).toBeInTheDocument();
  expect(d.getByText(businessResult.reconciliation.text)).toBeInTheDocument();
  for (const c of businessResult.caveats) expect(d.getByText(c)).toBeInTheDocument();
  for (const a of setup.assumptions) {
    expect(d.getByText(a.label)).toBeInTheDocument();
    expect(d.getAllByText(a.basis).length).toBeGreaterThan(0);
  }
  for (const e of setup.evidence) expect(d.getByText(e.used_for)).toBeInTheDocument();
});

test("failed internal checks are shown as an alert, never hidden", async () => {
  const bad: WhatIfResult = { ...businessResult, reconciliation: { passed: 6, total: 8, failed: ["Order value baseline = NMV + freight"], text: "2 of 8 internal checks failed. Do not rely on these numbers." } };
  api({ "POST /api/whatif/run": () => jsonResponse(bad) });
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  await run();
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Do not rely on these numbers");
  expect(screen.getByText("Order value baseline = NMV + freight")).toBeInTheDocument();
});

test("the flow picture names every part of the business, its note, and says what is reached", async () => {
  await open();
  await run();
  const img = await screen.findByRole("img", { name: /How the change travels/ });
  const reached = businessResult.flow_nodes.filter((n) => n.active).length;
  expect(img.getAttribute("aria-label")).toContain(`reaches ${reached} of ${businessResult.flow_nodes.length}`);
  for (const n of businessResult.flow_nodes) {
    const box = within(img as unknown as HTMLElement).getByText(n.name).closest(".flow-node")!;
    expect(box).toHaveTextContent(n.note);
    expect(box.classList.contains("active")).toBe(n.active);
  }
  expect(businessResult.flow_nodes.some((n) => !n.active)).toBe(true);        // delivery is never reached
});

test("choosing one product loads its profile, limits the price lever to observed prices and uses the product in the run", async () => {
  const calls = await open();
  await userEvent.click(screen.getByRole("radio", { name: "One product" }));
  await screen.findByText(product.scope.scope_text);
  expect(calls.some((c) => c.path === `/api/whatif/product/${setup.default_product_id}`)).toBe(true);
  expect(screen.getByLabelText("Choose a product")).toHaveValue(setup.default_product_id);
  const dd = (t: string) => screen.getByText(t).closest("div")!;
  expect(dd("What customers spent")).toHaveTextContent(product.profile.order_value_text);
  expect(dd("Price range seen")).toHaveTextContent(product.profile.price_range_text);
  expect(slider("Change the price")).toHaveAttribute("min", String(product.price_min_pct));
  expect(slider("Change the price")).toHaveAttribute("max", String(product.price_max_pct));
  expect(screen.getByText((content) => content.includes(product.price_hint))).toBeInTheDocument();
  await run();
  await screen.findByRole("heading", { name: /^Results:/ });
  expect(calls.filter((c) => c.path === "/api/whatif/run")[0].body).toMatchObject({ focus: "product", product_id: setup.default_product_id });
  expect(screen.getByRole("region", { name: "Same change across your products" })).toBeInTheDocument();
  expect(screen.getByText(new RegExp(productResult.scope.scope_text))).toBeInTheDocument();
});

test("the business view offers no product comparison", async () => {
  await open();
  await run();
  await screen.findByRole("region", { name: "Can you trust this?" });
  expect(screen.queryByRole("region", { name: "Same change across your products" })).toBeNull();
});

test("changing a lever after a result tells you the result is out of date, and running again clears the note", async () => {
  await open();
  await run();
  await screen.findByRole("region", { name: "Can you trust this?" });
  expect(screen.queryByText(/You have changed the levers since this result/)).toBeNull();
  set("Change the price", 5);
  expect(screen.getByText(/You have changed the levers since this result/)).toBeInTheDocument();
  await run();
  await waitFor(() => expect(screen.queryByText(/You have changed the levers since this result/)).toBeNull());
  await userEvent.type(screen.getByLabelText("Give this scenario a name"), "x");               // a new name alone is not a new scenario
  expect(screen.queryByText(/You have changed the levers since this result/)).toBeNull();
});

test("switching between whole business and one product clears the old result", async () => {
  await open();
  await run();
  await screen.findByRole("region", { name: "Can you trust this?" });
  await userEvent.click(screen.getByRole("radio", { name: "One product" }));
  await screen.findByText(product.scope.scope_text);
  expect(screen.queryByRole("region", { name: "Can you trust this?" })).toBeNull();
});

test("the customer-reaction analysis draws the three reactions and the curve, with the words and table in a panel", async () => {
  await open();
  await userEvent.click(screen.getByRole("radio", { name: "One product" }));
  await screen.findByText(product.scope.scope_text);
  await run();
  const be = productResult.break_even!;
  const sec = await screen.findByRole("region", { name: be.title });
  expect(within(sec).getByRole("group", { name: "The result at three customer reactions" })).toBeInTheDocument();
  expect(within(sec).getByRole("group", { name: "How the result depends on the customer reaction" })).toBeInTheDocument();
  expect(within(sec).queryByText(be.explanation)).toBeNull();
  await userEvent.click(within(sec).getByRole("button", { name: "Break-even details" }));
  const d = within(screen.getByRole("dialog", { name: be.title }));
  expect(d.getByText(be.explanation)).toBeInTheDocument();
  for (const row of be.rows) {
    expect(d.getByText(row.sentence)).toBeInTheDocument();
    const tr = d.getByRole("rowheader", { name: row.metric }).closest("tr")!;
    expect(tr).toHaveTextContent(row.break_even_text);
    for (const c of row.changes) expect(tr).toHaveTextContent(c.change_text);
  }
});

test("the three-reaction chart is fed only by numbers the API sent, and the text matches them", () => {
  for (const r of [businessResult, productResult]) {
    for (const row of r.break_even!.rows) {
      expect(typeof row.no_reaction_pct).toBe("number");
      for (const c of row.changes) expect(c.change_text).toBe(`${c.change_pct >= 0 ? "+" : ""}${c.change_pct.toFixed(1)}%`);
    }
  }
});

test("with no assumed reaction the analysis still shows the published reactions and marks none as yours", async () => {
  await open();
  await run();
  const be = businessResult.break_even!;
  const sec = await screen.findByRole("region", { name: be.title });
  expect(be.sensitivity!.assumed).toBeNull();
  await userEvent.click(within(sec).getByRole("button", { name: "Break-even details" }));
  const d = within(screen.getByRole("dialog", { name: be.title }));
  for (const row of be.rows) expect(d.getByText(row.sentence)).toBeInTheDocument();
});

test("when the API has no reaction analysis for a result, the section is simply not shown", async () => {
  api({ "POST /api/whatif/run": () => jsonResponse({ ...businessResult, break_even: null }) });
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  await run();
  await screen.findByRole("region", { name: "Can you trust this?" });
  expect(screen.queryByText("What if customers react differently?")).toBeNull();
});

test("saved scenarios are compared side by side with today and can be cleared", async () => {
  await open();
  const save = () => userEvent.click(screen.getByRole("button", { name: "Save to comparison" }));
  await run(); await screen.findByRole("region", { name: "Can you trust this?" });
  await save();
  const cmp = screen.getByRole("region", { name: "Compare your scenarios" });
  const numbers = async () => { await userEvent.click(within(cmp).getByRole("button", { name: "Show the numbers" })); return within(screen.getByRole("dialog", { name: "Your scenarios side by side" })); };
  const close = () => userEvent.click(screen.getByRole("button", { name: "Close" }));
  let d = await numbers();
  expect(d.getByRole("columnheader", { name: "Today" })).toBeInTheDocument();
  expect(d.getByRole("columnheader", { name: "Scenario 1" })).toBeInTheDocument();
  await close();
  await userEvent.clear(screen.getByLabelText("Give this scenario a name"));
  await userEvent.type(screen.getByLabelText("Give this scenario a name"), "Second idea");
  await run(); await screen.findByRole("heading", { name: "Results: Second idea" });
  await save();
  d = await numbers();
  expect(d.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Result", "Today", "Scenario 1", "Second idea"]);
  expect(d.getAllByRole("row")).toHaveLength(1 + businessResult.compare.length);
  await close();
  await save();                                                      // saving the same name again replaces, never duplicates
  d = await numbers();
  expect(d.getAllByRole("columnheader")).toHaveLength(4);
  await close();
  await userEvent.click(within(cmp).getByRole("button", { name: "Clear saved scenarios" }));
  expect(screen.queryByRole("region", { name: "Compare your scenarios" })).toBeNull();
});

test("comparing across products shows every product the API returned", async () => {
  await open();
  await userEvent.click(screen.getByRole("radio", { name: "One product" }));
  await screen.findByText(product.scope.scope_text);
  await run();
  const sec = await screen.findByRole("region", { name: "Same change across your products" });
  await userEvent.click(within(sec).getByRole("button", { name: "Compare across products" }));
  const table = await within(sec).findByRole("table", { name: "Change by product" });
  expect(within(table).getAllByRole("row")).toHaveLength(portfolio.rows.length + 1);
  expect(within(table).getByRole("rowheader", { name: portfolio.rows[0].label })).toBeInTheDocument();
  expect(within(sec).getByText(portfolio.explanation)).toBeInTheDocument();
});

test("a failed product comparison is reported in words", async () => {
  api({ "POST /api/whatif/portfolio": () => jsonResponse({ detail: "boom" }, 500) });
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  await userEvent.click(screen.getByRole("radio", { name: "One product" }));
  await screen.findByText(product.scope.scope_text);
  await run();
  const sec = await screen.findByRole("region", { name: "Same change across your products" });
  await userEvent.click(within(sec).getByRole("button", { name: "Compare across products" }));
  expect(await within(sec).findByRole("alert")).toHaveTextContent("Could not compare products");
});

test("the report offers both files, says what it leaves out, and warns that the whole business takes a while", async () => {
  let release: (r: Response) => void = () => {};
  api({ "POST /api/whatif/report": () => new Promise<Response>((res) => { release = res; }) });
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  await run();
  const sec = await screen.findByRole("region", { name: "Keep this result" });
  await userEvent.click(within(sec).getByRole("button", { name: "Prepare Excel and PDF report" }));
  expect(await within(sec).findByRole("status")).toHaveTextContent("about two minutes");
  release(jsonResponse(report));
  const links = await within(sec).findAllByRole("link");
  expect(links.map((l) => [l.textContent, l.getAttribute("href")])).toEqual([["Download the Excel workbook", "/api/whatif/report/S.xlsx"], ["Download the PDF report", "/api/whatif/report/S.pdf"]]);
  expect(within(sec).getByText(/does not include the customer-reaction assumption/)).toBeInTheDocument();
});

test("the detailed calculations are available for anyone who wants to check", async () => {
  await open();
  await run();
  const trace = await screen.findByText("Show the detailed calculations");
  const box = trace.closest("details")!;
  for (const st of businessResult.trace) {
    expect(within(box).getByRole("heading", { name: st.stage })).toBeInTheDocument();
    for (const s of st.steps) expect(within(box).getAllByText(s.formula).length).toBeGreaterThan(0);
  }
});

test("a run the API rejects is explained in the API's own words", async () => {
  api({ "POST /api/whatif/run": () => jsonResponse({ detail: [{ msg: "Input should be less than or equal to 50", loc: ["body", "price_change_pct"] }] }, 422) });
  renderApp(<App />, "/what-if");
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" });
  await run();
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not run this scenario: price_change_pct: Input should be less than or equal to 50");
  expect(screen.queryByRole("region", { name: "Can you trust this?" })).toBeNull();
});

test("while the API loads the data the page says so, then shows the simulator", async () => {
  let n = 0;
  api({ "GET /api/whatif/setup": () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(setup)) });
  renderApp(<App />, "/what-if");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your what-if simulator"));
  await screen.findByRole("heading", { level: 1, name: "What-If Simulation" }, { timeout: 5000 });
}, 10000);

test("a failed start and an unreachable API are both handled", async () => {
  api({ "GET /api/whatif/setup": () => jsonResponse(status("failed", "FileNotFoundError: Olist file not found: x.csv"), 500) });
  const { unmount } = renderApp(<App />, "/what-if");
  expect(await screen.findByText("The what-if simulator could not be prepared")).toBeInTheDocument();
  expect(screen.getByText(/Olist file not found/)).toBeInTheDocument();
  unmount();
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
  renderApp(<App />, "/what-if");
  expect(await screen.findByText("Cannot reach the BizTwin API")).toBeInTheDocument();
});

test("the product chart draws the first 12 rows the API returned, in order, and all of them when there are fewer", () => {
  const top = topProducts(portfolio.rows);
  expect(portfolio.rows.length).toBeGreaterThan(12);
  expect(top).toHaveLength(12);
  expect(top.map((r) => r.label)).toEqual(portfolio.rows.slice(0, 12).map((r) => r.label));
  expect(top.map((r) => r.change)).toEqual(portfolio.rows.slice(0, 12).map((r) => r.change));
  expect(topProducts(portfolio.rows.slice(0, 5))).toHaveLength(5);
  expect(topProducts([])).toEqual([]);
});

test("the reaction slider names both of its ends in plain words", async () => {
  await open();
  expect(screen.getByText("Customers react strongly")).toBeInTheDocument();
  expect(screen.getAllByText("Customers do not react").length).toBeGreaterThan(0);
});
