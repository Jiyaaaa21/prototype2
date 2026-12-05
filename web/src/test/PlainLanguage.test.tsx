import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Components, Performance } from "../api/types";
import { ExplainProvider, PageHelp } from "../components/PageGuide";
import compJson from "./components.fixture.json";
import perfJson from "./performance.fixture.json";
import { fixture, jsonResponse, mockApi, renderApp } from "./helpers";

const perf = perfJson as unknown as Performance;
const comp = compJson as unknown as Components;

async function page(path: string, body: unknown, heading: string) {
  mockApi({ [path === "/" ? "/api/overview" : `/api${path}`]: [() => jsonResponse(body)] });
  renderApp(<App />, path);
  await screen.findByRole("heading", { level: 1, name: heading });
}

// ------------------------------------------------------------------ Overview
test("overview: there is no how-to-read card or long page intro; the API's words are in the help panel", async () => {
  await page("/", fixture, "Business Overview");
  expect(screen.queryByRole("region", { name: "How to read this page" })).toBeNull();
  expect(screen.queryByText(fixture.guide.intro)).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Help" }));
  const panel = within(screen.getByRole("dialog", { name: "Words used on this page" }));
  for (const g of fixture.guide.glossary) {
    expect(panel.getByText(g.term)).toBeVisible();
    expect(panel.getByText(g.meaning)).toBeVisible();
  }
});

test("overview: the health label's own explanation is in the help panel, from the API, and only for labels on the page", async () => {
  await page("/", fixture, "Business Overview");
  const h = fixture.assessment.health;
  expect(screen.queryByText(/What this means:/)).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Help" }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText(h.label)).toBeInTheDocument();
  expect(panel.getByText(fixture.guide.explain[h.label])).toBeInTheDocument();
  expect(panel.queryByText("At Risk")).toBeNull();                              // a label that is not on the page is not listed
  expect(panel.queryByText("Performing Well")).toBeNull();
  expect(panel.getByText("Not recommended")).toBeInTheDocument();               // an action on this page has this status
  expect(panel.queryByText("Recommended")).toBeNull();                          // no action has this one
});

test("overview: a ranked factor shows its measurement in plain words, and hovering its labels explains them", async () => {
  await page("/", fixture, "Business Overview");
  const r = fixture.top_kpis.lenses.overall[0];
  const card = screen.getByRole("article", { name: `${r.rank}. ${r.name}` });
  await userEvent.click(within(card).getByText("Why, evidence and suggested action"));
  expect(within(card).getByText(r.measure_plain!)).toBeVisible();
  expect(within(card).getByText(r.evidence)).toHaveAttribute("title", fixture.guide.explain[r.evidence]);
  expect(within(card).getByText(r.impact_level)).toHaveAttribute("title", fixture.guide.explain[r.impact_level]);
});

test("overview: insight and action labels carry a hover explanation", async () => {
  await page("/", fixture, "Business Overview");
  const ins = fixture.assessment.insights[0];
  const kind = { deteriorating: "Deteriorating", attention: "Needs attention", improving: "Improving", structural: "Structural" }[ins.kind]!;
  expect(within(screen.getByRole("button", { name: `Insight: ${ins.title}` })).getByText(kind)).toHaveAttribute("title", fixture.guide.explain[kind]);
  const a = fixture.assessment.actions[0];
  expect(within(screen.getByRole("button", { name: `Action ${a.priority}: ${a.title}` })).getByText(a.status)).toHaveAttribute("title", fixture.guide.explain[a.status]);
});

// ------------------------------------------------------------------ pieces on their own
test("without an explanation from the API nothing is invented: no empty label list", () => {
  render(<PageHelp guide={{ intro: "i", glossary: [{ term: "T", meaning: "M" }], explain: {} }} labels={["Nothing known"]} />);
  expect(screen.queryByText("What the labels on this page mean")).toBeNull();
  expect(screen.getByText("Words used on this page")).toBeInTheDocument();
});

test("each label is listed once, in the order it first appears, and unknown labels are skipped", async () => {
  render(
    <ExplainProvider value={{}}>
      <PageHelp guide={{ intro: "", glossary: [], explain: { A: "a-text", B: "b-text" } }} labels={["B", "A", "B", "Z", null, undefined]} />
    </ExplainProvider>,
  );
  await userEvent.click(screen.getByText("What the labels on this page mean"));
  const terms = screen.getAllByRole("term").map((t) => t.textContent);
  expect(terms).toEqual(["B", "A"]);
});

// ------------------------------------------------------------------ Performance
test("performance: no how-to-read card; every number opens its plain sentence and its label's hover meaning; the help panel lists the labels", async () => {
  await page("/performance", perf, "Business Performance");
  expect(screen.queryByText(perf.guide.intro)).toBeNull();
  const first = perf.sales_customers.kpis[0];
  await userEvent.click(within(screen.getByRole("article", { name: first.name })).getByRole("button", { name: `Open ${first.name}` }));
  const d = within(screen.getByRole("dialog", { name: first.name }));
  expect(d.getByText(first.plain)).toBeVisible();
  expect(d.getByText(first.availability)).toHaveAttribute("title", perf.guide.explain[first.availability]);
  await userEvent.keyboard("{Escape}");
  await userEvent.click(screen.getByRole("tab", { name: "Orders & Operations" }));
  for (const k of perf.orders_operations.kpis) {
    await userEvent.click(within(screen.getByRole("article", { name: k.name })).getByRole("button", { name: `Open ${k.name}` }));
    expect(within(screen.getByRole("dialog", { name: k.name })).getByText(k.plain)).toBeVisible();
    await userEvent.keyboard("{Escape}");
  }
  await userEvent.click(screen.getByRole("button", { name: "Help" }));
  const panel = within(screen.getByRole("dialog", { name: "Words used on this page" }));
  for (const g of perf.guide.glossary) expect(panel.getByText(g.term)).toBeVisible();
  expect(panel.getByText(first.availability)).toBeVisible();
});

// ------------------------------------------------------------------ Components
test("components: no how-to-read card, the plain sentence is in each component's details, and the help covers relationship labels", async () => {
  await page("/components", comp, "Business Components");
  expect(screen.queryByText(comp.guide.intro)).toBeNull();
  const c = comp.components.find((x) => x.kpis.length)!;
  await userEvent.click(screen.getByRole("button", { name: `Details of ${c.name}` }));
  expect(within(screen.getByRole("dialog", { name: c.name })).getByText(c.kpis[0].plain)).toBeVisible();
  await userEvent.keyboard("{Escape}");
  const kinds = [...new Set(comp.relationships.flatMap((r) => r.links.map((l) => l.kind_label)))];
  await userEvent.click(screen.getByRole("button", { name: "Help" }));
  const panel = within(screen.getByRole("dialog", { name: "Words used on this page" }));
  for (const k of kinds) expect(panel.getByText(k)).toBeVisible();
});
