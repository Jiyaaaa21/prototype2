import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { ActionsSetup, PricingIdea, PricingSetup } from "../api/types";
import actionsJson from "./actions.fixture.json";
import checkJson from "./pricing.check.fixture.json";
import pricingJson from "./pricing.fixture.json";
import { jsonResponse, mockRoutes, renderApp, status } from "./helpers";

const actions = actionsJson as unknown as ActionsSetup;
const data = pricingJson as unknown as PricingSetup;
const check = checkJson as unknown as PricingIdea;

async function open(pricing: () => Response = () => jsonResponse(data), extra: Record<string, (body?: unknown) => Response> = {}) {
  const calls = mockRoutes({ "GET /api/optimization/late": () => jsonResponse(actions), "GET /api/optimization/pricing": pricing, ...extra });
  renderApp(<App />, "/optimization");
  await screen.findByRole("heading", { level: 1, name: "Optimization" });
  return calls;
}
const section = () => within(screen.getByRole("region", { name: "Which pricing idea is worth testing first" }));

test("the lead sentence is the API's, the label is explained, no idea is picked as the winner, and the rest sits behind 'What to keep in mind'", async () => {
  await open();
  const s = section();
  expect(await s.findByText(data.headline[0])).toBeInTheDocument();
  expect(s.getByText(data.evidence)).toHaveAttribute("title", actions.guide.explain[data.evidence]);
  expect(s.queryByText(/best idea|top pick|recommended|ranked/i)).toBeNull();
  expect(s.queryByText(data.headline[1])).toBeNull();
  await userEvent.click(s.getByRole("button", { name: "What to keep in mind" }));
  const d = within(screen.getByRole("dialog", { name: "What to keep in mind" }));
  for (const t of data.headline.slice(1)) expect(d.getByText(t)).toBeInTheDocument();
  for (const c of data.caveats) expect(d.getByText(c)).toBeInTheDocument();
  expect(d.getByText(/does not pick a winner/)).toBeInTheDocument();
});

test("every idea shows its verdict, sentence and per-reaction numbers, and opens its break-even and notes", async () => {
  await open();
  const s = section();
  await s.findByText(data.headline[0]);
  expect(s.getAllByRole("article")).toHaveLength(data.ideas.length);
  const user = userEvent.setup();
  for (const idea of data.ideas) {
    const card = within(s.getByRole("article", { name: idea.label }));
    expect(card.getByText(idea.verdict_text)).toBeInTheDocument();
    expect(card.getByText({ pays_off: "Pays off at both reactions", depends: "Depends on the reaction", loses: "Loses at both reactions" }[idea.verdict])).toBeInTheDocument();
    const rows = card.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(idea.references.length);
    idea.references.forEach((r, i) => {
      const row = within(rows[i]);
      for (const v of [r.reference, r.commission, r.orders, r.sellers]) expect(row.getAllByText(v).length).toBeGreaterThan(0);
    });
    expect(card.queryByText(idea.break_even_sentence, { exact: false })).toBeNull();
    await user.click(card.getByRole("button", { name: "Break-even and notes" }));
    const d = within(screen.getByRole("dialog", { name: idea.label }));
    expect(d.getByText(`If you ${idea.changes}`)).toBeInTheDocument();
    expect(d.getByText(`Break-even reaction: ${idea.break_even_text}. ${idea.break_even_sentence}`)).toBeInTheDocument();
    for (const n of idea.notes) expect(d.getByText(n)).toBeInTheDocument();
    await user.keyboard("{Escape}");
  }
});

test("the own-change form starts empty, waits for a real change and sends empty boxes as zero", async () => {
  const calls = await open(() => jsonResponse(data), { "POST /api/optimization/pricing-check": () => jsonResponse(check) });
  const s = section();
  const form = within(await s.findByRole("region", { name: "Try your own change" }));
  const boxes = form.getAllByRole("spinbutton") as HTMLInputElement[];
  expect(boxes.map((b) => b.value)).toEqual(["", "", ""]);
  expect(boxes.map((b) => b.placeholder)).toEqual(["price_change_pct", "discount_pct", "freight_change_pct"].map((k) => `${data.bounds[k].min} to ${data.bounds[k].max}`));
  const button = form.getByRole("button", { name: "Test this change" });
  expect(button).toBeDisabled();
  const user = userEvent.setup();
  await user.type(boxes[0], "0");
  expect(button).toBeDisabled();                                         // zero is not a change
  await user.clear(boxes[0]); await user.type(boxes[0], "-5");
  expect(button).toBeEnabled();
  await user.click(button);
  const res = within(await form.findByRole("region", { name: "Your change, tested" }));
  expect(calls.find((c) => c.method === "POST")!.body).toEqual({ price_change_pct: -5, discount_pct: 0, freight_change_pct: 0 });
  expect(res.getByText(check.verdict_text)).toBeInTheDocument();
  expect(res.getByRole("article", { name: check.label })).toBeInTheDocument();
});

test("a refusal from the API is shown in its own words", async () => {
  await open(() => jsonResponse(data), { "POST /api/optimization/pricing-check": () => jsonResponse({ detail: "Change at least one of price, discount or delivery charge." }, 422) });
  const form = within(await section().findByRole("region", { name: "Try your own change" }));
  await userEvent.setup().type(form.getAllByRole("spinbutton")[1], "5");
  await userEvent.setup().click(form.getByRole("button", { name: "Test this change" }));
  expect(await form.findByRole("alert")).toHaveTextContent("Change at least one of price, discount or delivery charge.");
  expect(form.queryByRole("region", { name: "Your change, tested" })).toBeNull();
});

test("while the pricing comparison is preparing the rest of the page still shows, then it appears", async () => {
  let n = 0;
  await open(() => (n++ === 0 ? jsonResponse(status("preparing"), 503) : jsonResponse(data)));
  expect(await section().findByText(/Preparing the pricing comparison/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Where to act on late deliveries" })).toBeInTheDocument();
  await waitFor(() => expect(section().getByText(data.headline[0])).toBeInTheDocument(), { timeout: 5000 });
}, 15000);

test("a failed pricing comparison says so without breaking the page", async () => {
  await open(() => jsonResponse(status("failed", "boom"), 500));
  expect(await section().findByText(/could not be prepared/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Where to act on late deliveries" })).toBeInTheDocument();
});
