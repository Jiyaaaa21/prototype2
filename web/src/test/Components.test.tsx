import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HealthBanner } from "../components/HealthBanner";
import { Actions, Insights } from "../components/InsightsActions";
import { KpiCard } from "../components/KpiCards";
import { LEGEND, TopKpis } from "../components/TopKpis";
import { clone, fixture } from "./helpers";

// ---------------------------------------------------------------- health
test("health banner shows label, trend, positive, concern, context and the rules", async () => {
  render(<HealthBanner health={fixture.assessment.health} />);
  const h = fixture.assessment.health;
  expect(screen.getByRole("heading", { name: "Needs Attention" })).toBeInTheDocument();
  expect(screen.getByText(`Sales trend: ${h.trend}`)).toBeInTheDocument();
  expect(screen.getByText(/Main positive:/).parentElement).toHaveTextContent(`${h.main_positive!.name} ${h.main_positive!.change_text}`);
  expect(screen.getByText(/Main concern:/).parentElement).toHaveTextContent(`${h.main_concern!.name} ${h.main_concern!.change_text}`);
  expect(screen.getByText(/Context:/).parentElement).toHaveTextContent("+73.8%");
  await userEvent.click(screen.getByText("Why this label?"));
  h.triggers.forEach((t) => expect(screen.getByText(t)).toBeVisible());
  expect(screen.getByText(h.rule_note)).toBeVisible();
});

test.each([["Performing Well", "pw"], ["Needs Attention", "na"], ["At Risk", "ar"], ["Not assessed", ""]])("%s uses the %s colour class", (label, cls) => {
  const health = { ...clone().assessment.health, label: label as never };
  const { container } = render(<HealthBanner health={health} />);
  const section = container.querySelector("section")!;
  expect(section).toHaveClass("health");
  cls ? expect(section).toHaveClass(cls) : expect(section.className.trim()).toBe("card health");
});

test("optional health lines are left out when the API has none", () => {
  const health = { ...clone().assessment.health, main_positive: null, main_concern: null, context: null };
  render(<HealthBanner health={health} />);
  expect(screen.queryByText(/Main positive:/)).toBeNull();
  expect(screen.queryByText(/Main concern:/)).toBeNull();
  expect(screen.queryByText(/Context:/)).toBeNull();
});

// -------------------------------------------------------------- KPI card
test("an unavailable comparison says so and explains why", () => {
  const k = clone().kpis[0];
  k.vs_previous = { ...k.vs_previous, valid: false, change_text: null, reason: "Months with fewer than 100 orders: 2018-09." };
  k.vs_last_year = { ...k.vs_last_year, valid: false, change_text: null };
  render(<KpiCard kpi={k} months={3} />);
  expect(screen.getByText("Comparison unavailable")).toHaveAttribute("title", "Months with fewer than 100 orders: 2018-09.");
  expect(screen.queryByText(/vs same months last year/)).toBeNull();
});

test("the KPI card explains the KPI to a non-technical reader", async () => {
  const k = fixture.kpis[0];
  render(<KpiCard kpi={k} months={3} />);
  await userEvent.click(screen.getByText("About this KPI"));
  expect(screen.getByText(k.definition)).toBeVisible();
  expect(screen.getByText(k.limitation)).toBeVisible();
});

// ---------------------------------------------------------------- top five
test("the two ranking views switch with a click and show five ranked cards each", async () => {
  render(<TopKpis data={fixture.top_kpis} />);
  const cards = () => screen.getAllByRole("article");
  expect(cards()).toHaveLength(5);
  expect(cards().map((c) => c.getAttribute("aria-label"))).toEqual(fixture.top_kpis.lenses.overall.map((r) => `${r.rank}. ${r.name}`));
  const [sales, sat] = screen.getAllByRole("tab");
  expect(sales).toHaveAttribute("aria-selected", "true");
  await userEvent.click(sat);
  expect(sat).toHaveAttribute("aria-selected", "true");
  expect(sales).toHaveAttribute("aria-selected", "false");
  expect(cards().map((c) => c.getAttribute("aria-label"))).toEqual(fixture.top_kpis.lenses.satisfaction.map((r) => `${r.rank}. ${r.name}`));
});

test("the tabs work from the keyboard", async () => {
  render(<TopKpis data={fixture.top_kpis} />);
  const [sales, sat] = screen.getAllByRole("tab");
  sales.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(sat).toHaveAttribute("aria-selected", "true");
  expect(sat).toHaveFocus();
  await userEvent.keyboard("{ArrowRight}");                       // wraps around
  expect(sales).toHaveAttribute("aria-selected", "true");
  await userEvent.keyboard("{End}");
  expect(sat).toHaveAttribute("aria-selected", "true");
  await userEvent.keyboard("{Home}");
  expect(sales).toHaveAttribute("aria-selected", "true");
  expect(sat).toHaveAttribute("tabindex", "-1");                  // only the selected tab is in the tab order
});

test("each ranked card shows impact, value, explanation, related KPIs, components and its evidence", async () => {
  render(<TopKpis data={fixture.top_kpis} />);
  const first = fixture.top_kpis.lenses.overall[0];
  const card = screen.getByRole("article", { name: `1. ${first.name}` });
  expect(within(card).getByText(first.impact_level)).toHaveClass("badge", "hi");
  expect(within(card).getByText(first.current_value)).toBeInTheDocument();
  expect(within(card).getByText(first.explanation)).toBeInTheDocument();
  await userEvent.click(within(card).getByText("Evidence and suggested action"));
  expect(within(card).getByText(first.evidence)).toBeVisible();
  expect(within(card).getByText(first.recommended_action)).toBeVisible();
  const none = fixture.top_kpis.lenses.overall.find((r) => r.impact_level === "No measurable effect")!;
  expect(within(screen.getByRole("article", { name: `${none.rank}. ${none.name}` })).getByText("No measurable effect")).toHaveClass("badge", "no");
  expect(screen.getByText(LEGEND)).toBeInTheDocument();
});

test("the headline sentences come straight from the API", () => {
  render(<TopKpis data={fixture.top_kpis} />);
  fixture.top_kpis.headline.forEach((h) => expect(screen.getByText(h)).toBeInTheDocument());
});

// ---------------------------------------------------------- insights, actions
test("insights keep the API's order and show the four parts", () => {
  render(<Insights items={fixture.assessment.insights} />);
  expect(screen.getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual(fixture.assessment.insights.map((i) => `Insight: ${i.title}`));
  const first = fixture.assessment.insights[0];
  const card = screen.getByRole("article", { name: `Insight: ${first.title}` });
  [first.happened, first.matters, first.component, first.investigate].forEach((t) => expect(within(card).getByText(t)).toBeInTheDocument());
  expect(card).toHaveClass(first.kind);
});

test("actions keep priority order, show their status, and show conditions or next steps only when present", () => {
  render(<Actions items={fixture.assessment.actions} />);
  const arts = screen.getAllByRole("article");
  expect(arts.map((a) => a.getAttribute("aria-label"))).toEqual(fixture.assessment.actions.map((a) => `Action ${a.priority}: ${a.title}`));
  for (const a of fixture.assessment.actions) {
    const card = screen.getByRole("article", { name: `Action ${a.priority}: ${a.title}` });
    expect(within(card).getByText(a.status)).toBeInTheDocument();
    expect(within(card).getByText(String(a.priority))).toBeInTheDocument();
    expect(within(card).queryByText("Condition")).toBe(a.conditions ? within(card).getByText("Condition") : null);
    expect(within(card).queryByText("Next step") !== null).toBe(Boolean(a.next_step));
  }
  const notRec = fixture.assessment.actions.find((a) => a.status === "Not recommended")!;
  expect(within(screen.getByRole("article", { name: `Action ${notRec.priority}: ${notRec.title}` })).getByText("Not recommended")).toHaveClass("not");
});
