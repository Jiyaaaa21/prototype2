import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Late, LateCheckResult, Predictive } from "../api/types";
import checkJson from "./late.check.fixture.json";
import lateJson from "./late.fixture.json";
import predJson from "./predictive.fixture.json";
import { jsonResponse, mockRoutes, renderApp, status } from "./helpers";

const data = lateJson as unknown as Late;
const pred = predJson as unknown as Predictive;
const check = checkJson as unknown as LateCheckResult;
const clone = (): Late => JSON.parse(JSON.stringify(data)) as Late;

function open(late: Late = data, extra: Record<string, (body?: unknown) => Response> = {}) {
  const calls = mockRoutes({ "GET /api/predictive": () => jsonResponse(pred), "GET /api/predictive/late": () => jsonResponse(late), ...extra });
  renderApp(<App />, "/predictive");
  return calls;
}
const section = async () => within(await screen.findByRole("region", { name: /Late-delivery risk/ }));

test("the lead sentence and evidence label are the API's own; the rest sits behind 'How reliable is this?'", async () => {
  open();
  const s = await section();
  expect(s.getByText(data.headline[0])).toBeInTheDocument();
  expect(s.queryByText(data.headline[1])).toBeNull();
  expect(s.queryByText(data.definition)).toBeNull();
  expect(s.getAllByText(data.evidence_model)[0]).toHaveAttribute("title", pred.guide.explain[data.evidence_model]);
});

test("every risk group is a bar with its rate, sized against the highest, and opens its orders, late count and likely range", async () => {
  open();
  const s = await section();
  const user = userEvent.setup();
  const list = s.getByRole("list", { name: "Risk groups by late rate" });
  const rows = within(list).getAllByRole("listitem");
  expect(rows).toHaveLength(data.bands.length);
  const top = Math.max(...data.bands.map((b) => b.rate));
  data.bands.forEach((b, i) => {
    expect(within(rows[i]).getByText(b.label)).toBeInTheDocument();
    expect(within(rows[i]).getByText(b.rate_text)).toBeInTheDocument();
    expect(parseFloat((rows[i].querySelector(".bl-fill") as HTMLElement).style.width)).toBeCloseTo((b.rate / top) * 100, 6);
  });
  expect(data.bands.map((b) => b.label)).toEqual(["Lowest", "Lower", "Higher", "Highest"]);
  const b = data.bands[3];
  await user.click(within(rows[3]).getByRole("button"));
  const d = within(screen.getByRole("dialog", { name: `${b.label} risk group` }));
  for (const v of [b.orders.toLocaleString("en-US"), b.late.toLocaleString("en-US"), b.rate_text, b.range_text]) expect(d.getByText(v)).toBeInTheDocument();
});

test("the definition, scores, probability note, how it was tested, periods and caveats open from 'How reliable is this?'", async () => {
  open();
  const s = await section();
  await userEvent.click(s.getByRole("button", { name: "How reliable is this?" }));
  const d = within(screen.getByRole("dialog", { name: "How reliable is this?" }));
  expect(d.getByText(data.headline[1])).toBeInTheDocument();
  expect(d.getByText(data.definition)).toBeInTheDocument();
  expect(d.getByText(new RegExp(`riskier ${data.scores!.model} of the time; the route table ${data.scores!.baseline}`))).toBeInTheDocument();
  expect(d.getByText(new RegExp(data.scores!.gain))).toBeInTheDocument();
  expect(d.getByText(data.probability_note!)).toBeInTheDocument();
  expect(d.getByText(data.how)).toBeInTheDocument();
  for (const p of data.periods) expect(d.getByText(p.name)).toBeInTheDocument();
  for (const c of data.caveats) expect(d.getByText(c)).toBeInTheDocument();
});

test("the three rankings are bars by late rate, one shown at a time, each saying it is not a prediction and opening its row", async () => {
  open();
  const s = await section();
  const user = userEvent.setup();
  expect(data.rankings.map((r) => r.id)).toEqual(["routes", "sellers", "categories"]);
  const pick = within(s.getByRole("group", { name: "Ranking shown" }));
  expect(pick.getAllByRole("button").map((b) => b.textContent)).toEqual(["Routes", "Sellers", "Categories"]);
  for (const [i, r] of data.rankings.entries()) {
    await user.click(pick.getByRole("button", { name: ["Routes", "Sellers", "Categories"][i] }));
    const g = within(s.getByRole("group", { name: r.title }));
    expect(g.getByText(/not predictions/)).toBeInTheDocument();
    const rows = g.getAllByRole("listitem");
    expect(rows).toHaveLength(r.rows.length);
    const top = Math.max(...r.rows.map((x) => x.rate));
    r.rows.forEach((x, k) => {
      expect(within(rows[k]).getByText(x.label)).toBeInTheDocument();
      expect(within(rows[k]).getByText(x.rate_text)).toBeInTheDocument();
      expect(parseFloat((rows[k].querySelector(".bl-fill") as HTMLElement).style.width)).toBeCloseTo((x.rate / top) * 100, 6);
    });
    const x = r.rows[0];
    await user.click(within(rows[0]).getByRole("button"));
    const d = within(screen.getByRole("dialog", { name: x.label }));
    for (const v of [x.orders.toLocaleString("en-US"), x.late.toLocaleString("en-US"), x.rate_text, x.range_text, x.recent_text]) expect(d.getAllByText(v).length).toBeGreaterThan(0);
    await user.keyboard("{Escape}");
  }
});

test("the calculator has no preset choices, and the button waits for all four answers", async () => {
  open();
  const s = await section();
  const user = userEvent.setup();
  const btn = s.getByRole("button", { name: "Check this order" });
  expect(btn).toBeDisabled();
  const calc = data.calculator!;
  expect(s.getByLabelText("Days promised for delivery")).toHaveValue(calc.default_days);
  for (const l of ["Seller's state", "Customer's state", "Product category"]) expect(s.getByLabelText(l)).toHaveValue("");
  expect(s.getByLabelText("Seller's state").querySelectorAll("option")).toHaveLength(calc.seller_states.length + 1);
  expect(s.getByLabelText("Product category").querySelectorAll("option")).toHaveLength(calc.categories.length + 1);
  await user.selectOptions(s.getByLabelText("Seller's state"), "SP");
  await user.selectOptions(s.getByLabelText("Customer's state"), "BA");
  expect(btn).toBeDisabled();
  await user.selectOptions(s.getByLabelText("Product category"), "bed_bath_table");
  expect(btn).toBeEnabled();
  await user.clear(s.getByLabelText("Days promised for delivery"));
  expect(btn).toBeDisabled();
});

test("checking an order sends exactly what was chosen and shows the API's answer", async () => {
  const calls = open(data, { "POST /api/predictive/late-check": () => jsonResponse(check) });
  const s = await section();
  const user = userEvent.setup();
  await user.selectOptions(s.getByLabelText("Seller's state"), "SP");
  await user.selectOptions(s.getByLabelText("Customer's state"), "BA");
  await user.selectOptions(s.getByLabelText("Product category"), "bed_bath_table");
  await user.clear(s.getByLabelText("Days promised for delivery"));
  await user.type(s.getByLabelText("Days promised for delivery"), "12");
  await user.click(s.getByRole("button", { name: "Check this order" }));
  const result = within(await s.findByRole("region", { name: "Result for this order" }));
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({ seller_state: "SP", customer_state: "BA", category: "bed_bath_table", promised_days: 12 });
  expect(result.getByText(check.headline)).toBeInTheDocument();
  expect(result.getByText(new RegExp(check.observed.slice(0, 40)))).toBeInTheDocument();
  for (const r of check.reasons) expect(result.getByText(r.text)).toBeInTheDocument();
  const on = result.getAllByRole("listitem").filter((li) => li.getAttribute("aria-current") === "true");
  expect(on.map((li) => li.textContent)).toEqual([check.band]);
  expect(check.probability).toBeNull();
  expect(result.queryByText(/Estimated chance/)).toBeNull();
});

test("an estimated chance appears only when the API sends one", async () => {
  const withP = { ...check, probability: "Estimated chance of arriving late: about 3.1%." };
  open(data, { "POST /api/predictive/late-check": () => jsonResponse(withP) });
  const s = await section();
  const user = userEvent.setup();
  await user.selectOptions(s.getByLabelText("Seller's state"), "SP");
  await user.selectOptions(s.getByLabelText("Customer's state"), "BA");
  await user.selectOptions(s.getByLabelText("Product category"), "bed_bath_table");
  await user.click(s.getByRole("button", { name: "Check this order" }));
  expect(await s.findByText(withP.probability)).toBeInTheDocument();
});

test("a refused order shows the API's reason and no result", async () => {
  open(data, { "POST /api/predictive/late-check": () => jsonResponse({ detail: "Promised delivery time must be between 2 and 155 days, the range the model was built on." }, 422) });
  const s = await section();
  const user = userEvent.setup();
  await user.selectOptions(s.getByLabelText("Seller's state"), "SP");
  await user.selectOptions(s.getByLabelText("Customer's state"), "BA");
  await user.selectOptions(s.getByLabelText("Product category"), "bed_bath_table");
  await user.click(s.getByRole("button", { name: "Check this order" }));
  expect(await s.findByRole("alert")).toHaveTextContent("Promised delivery time must be between 2 and 155 days");
  expect(s.queryByRole("region", { name: "Result for this order" })).toBeNull();
});

test("without a validated model there are no groups, chart or calculator, only the reason and the observed rankings", async () => {
  const p = clone();
  p.status = "not_better_than_baseline";
  p.headline = ["No late-delivery risk is shown. The model did not rank orders clearly better than the route table.", "The rankings below are what actually happened and need no model."];
  p.bands = []; p.scores = null; p.calculator = null; p.probability_note = null; p.how = ""; p.caveats = [];
  open(p);
  const s = await section();
  expect(s.getByText(/No late-delivery risk is shown/)).toBeInTheDocument();
  expect(s.queryByRole("button", { name: "Check this order" })).toBeNull();
  expect(s.queryByText("Check an order")).toBeNull();
  expect(s.queryByRole("list", { name: "Risk groups by late rate" })).toBeNull();
  expect(s.queryByRole("group", { name: "Orders that were late, by risk group" })).toBeNull();
  expect(s.getByRole("group", { name: data.rankings[0].title })).toBeInTheDocument();             // the observed rankings stay
});

test("the late section can still be preparing while the rest of the page is shown", async () => {
  let n = 0;
  mockRoutes({ "GET /api/predictive": () => jsonResponse(pred), "GET /api/predictive/late": () => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(data)) });
  renderApp(<App />, "/predictive");
  await screen.findByRole("heading", { level: 1, name: "Predictive Insights" });
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your late-delivery risk"));
  await screen.findByRole("region", { name: /Late-delivery risk/ }, { timeout: 5000 });
}, 12000);

test("a failure of the late section offers a retry", async () => {
  let n = 0;
  mockRoutes({ "GET /api/predictive": () => jsonResponse(pred), "GET /api/predictive/late": () => (n++ === 0 ? jsonResponse(status("failed", "boom"), 500) : jsonResponse(data)) });
  renderApp(<App />, "/predictive");
  expect(await screen.findByText("The late-delivery risk could not be prepared")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByRole("region", { name: /Late-delivery risk/ });
}, 12000);
