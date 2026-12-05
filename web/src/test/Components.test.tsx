import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ChangeGlance } from "../components/ChangeGlance";
import { Drawer } from "../components/Drawer";
import { HealthBanner } from "../components/HealthBanner";
import { Actions, NeedsAttention } from "../components/InsightsActions";
import { KpiCard, Sparkline } from "../components/KpiCards";
import { SectionNav } from "../components/SectionNav";
import { StrengthBars, TopKpis } from "../components/TopKpis";
import { clone, expectSentences, fixture } from "./helpers";

// ---------------------------------------------------------------- drawer
test("the panel names itself, takes focus, closes with Escape, the close button or a click outside, and gives focus back", async () => {
  const user = userEvent.setup();
  const onClose = vi.fn();
  const Host = ({ open }: { open: boolean }) => <><button type="button">open</button>{open && <Drawer title="Detail" onClose={onClose}><p>body</p></Drawer>}</>;
  const { rerender } = render(<Host open={false} />);
  const opener = screen.getByRole("button", { name: "open" });
  opener.focus();
  rerender(<Host open />);
  const dialog = screen.getByRole("dialog", { name: "Detail" });
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(within(dialog).getByRole("button", { name: "Close" })).toHaveFocus();
  await user.keyboard("{Escape}");
  await user.click(within(dialog).getByRole("button", { name: "Close" }));
  await user.click(screen.getByTestId("drawer-scrim"));
  expect(onClose).toHaveBeenCalledTimes(3);
  rerender(<Host open={false} />);                                   // closing hands focus back
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(opener).toHaveFocus();
});

// ---------------------------------------------------------------- status
test.each([["Performing Well", "pw"], ["Needs Attention", "na"], ["At Risk", "ar"], ["Not assessed", ""]])("%s uses the %s colour class", (label, cls) => {
  const health = { ...clone().assessment.health, label: label as never };
  const { container } = render(<HealthBanner health={health} />);
  const section = container.querySelector("section")!;
  expect(section).toHaveClass("health");
  cls ? expect(section).toHaveClass(cls) : expect(section.className.trim()).toBe("card health");
});

test("the status line leaves out a positive or a concern the API did not send, and the context only appears in the panel", async () => {
  const health = { ...clone().assessment.health, main_positive: null, main_concern: null, context: null };
  render(<HealthBanner health={health} />);
  expect(document.querySelector(".health-facts")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Why this status" }));
  expect(screen.queryByText("Context")).toBeNull();
  expect(screen.getByText(health.triggers[0])).toBeInTheDocument();
});

// -------------------------------------------------------------- key number tile
test("an unavailable comparison says so and explains why", () => {
  const k = clone().kpis[0];
  k.vs_previous = { ...k.vs_previous, valid: false, change_text: null, reason: "Months with fewer than 100 orders: 2018-09." };
  render(<KpiCard kpi={k} months={3} />);
  expect(screen.getByText("Comparison unavailable")).toHaveAttribute("title", "Months with fewer than 100 orders: 2018-09.");
});

test("a tile is only a button when it can be chosen, and the sparkline needs at least two months", () => {
  const { container, rerender } = render(<KpiCard kpi={fixture.kpis[0]} months={3} series={[1, 3, 2]} />);
  expect(screen.queryByRole("button")).toBeNull();
  expect(container.querySelectorAll(".spark-line")).toHaveLength(1);
  rerender(<KpiCard kpi={fixture.kpis[0]} months={3} series={[1]} />);
  expect(container.querySelector(".spark")).toBeNull();
});

test("a sparkline rises and falls with the values: the highest month is drawn at the top, the lowest at the bottom", () => {
  const { container } = render(<Sparkline values={[10, 30, 20]} />);
  const pts = container.querySelector(".spark-line")!.getAttribute("points")!.split(" ").map((p) => p.split(",").map(Number));
  expect(pts.map((p) => p[0])).toEqual([0, 60, 120]);                // spread evenly across the width
  expect(pts[1][1]).toBeLessThan(pts[2][1]);                         // 30 is higher on the screen (smaller y) than 20
  expect(pts[2][1]).toBeLessThan(pts[0][1]);                         // 20 is higher than 10
  expect(pts[1][1]).toBe(5);                                         // the highest value: 34 - 3 - 26
  expect(pts[2][1]).toBe(18);                                        // halfway between them: 31 - 13
  expect(pts[0][1]).toBe(31);                                        // the lowest value: 34 - 3
});

// ---------------------------------------------------------------- change at a glance
test("change bars grow with the size of the change and have their own scale for each kind of measure", () => {
  const kpis = clone().kpis;
  const set = (key: string, prev: number, year: number | null) => {
    const k = kpis.find((x) => x.key === key)!;
    k.vs_previous = { ...k.vs_previous, valid: true, change: prev, change_text: `p${prev}`, direction: "good" };
    k.vs_last_year = year === null
      ? { ...k.vs_last_year, valid: false, change: null, change_text: null }
      : { ...k.vs_last_year, valid: true, change: year, change_text: `y${year}`, direction: "bad" };
  };
  set("gmv", 0.1, -0.2); set("orders", 0.05, null); set("aov", -0.1, 0.1);
  set("cancellation_rate", 0.01, 0.02); set("on_time_rate", 0.04, -0.01); set("satisfaction", 0.5, 0.25);
  render(<ChangeGlance kpis={kpis} months={3} />);
  const width = (text: string) => screen.getByText(text).parentElement!.style.getPropertyValue("--w");
  // percent group: the largest change (0.2) fills half of the cell, so 0.1 fills a quarter and 0.05 an eighth
  expect(width("y-0.2")).toBe("50%");
  expect(width("p0.1")).toBe("25%");
  expect(width("p0.05")).toBe("12.5%");
  // the points group has its own scale: 0.04 is the largest there
  expect(width("p0.04")).toBe("50%");
  expect(width("p0.01")).toBe("12.5%");
  // the score group is on its own again, so 0.5 fills half although it is far larger than any rate change
  expect(width("p0.5")).toBe("50%");
  expect(width("y0.25")).toBe("25%");
  expect(screen.getByText("p-0.1")).toHaveClass("gtext");
  expect(screen.getAllByText("n/a")).toHaveLength(1);                // the one comparison the API said was unavailable
  expect(screen.getByText("y-0.2").parentElement).toHaveClass("bad", "neg");
  expect(screen.getByText("p0.1").parentElement).toHaveClass("good", "pos");
});

// ---------------------------------------------------------------- what drives it
test("the two ranking views switch with a click and show five ranked cards each", async () => {
  render(<TopKpis data={fixture.top_kpis} monthly={fixture.monthly} latest={3} />);
  const cards = () => screen.getAllByRole("article");
  expect(cards()).toHaveLength(5);
  expect(cards().map((c) => c.getAttribute("aria-label"))).toEqual(fixture.top_kpis.lenses.overall.map((r) => `${r.rank}. ${r.name}`));
  const [sales, sat] = screen.getAllByRole("tab");
  expect(sales).toHaveAttribute("aria-selected", "true");
  await userEvent.click(sat);
  expect(sat).toHaveAttribute("aria-selected", "true");
  expect(cards().map((c) => c.getAttribute("aria-label"))).toEqual(fixture.top_kpis.lenses.satisfaction.map((r) => `${r.rank}. ${r.name}`));
});

test("the tabs work from the keyboard", async () => {
  render(<TopKpis data={fixture.top_kpis} monthly={fixture.monthly} latest={3} />);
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

test("each ranked card shows impact, value and direction; the reasoning, evidence and action open inside it", async () => {
  render(<TopKpis data={fixture.top_kpis} monthly={fixture.monthly} latest={3} />);
  const first = fixture.top_kpis.lenses.overall[0];
  const card = screen.getByRole("article", { name: `1. ${first.name}` });
  expect(within(card).getByText(first.impact_level)).toHaveClass("badge", "hi");
  expect(within(card).getByText(first.current_value)).toBeInTheDocument();
  expect(within(card).getByText(first.direction)).toBeInTheDocument();
  await userEvent.click(within(card).getByText("Why, evidence and suggested action"));
  expect(within(card).getByText(first.measure_plain!)).toBeVisible();
  expectSentences(within(card), first.explanation);
  expectSentences(within(card), first.recommended_action);
  expect(within(card).getByText(first.evidence)).toBeVisible();
  expect(within(card).queryByText(/95% interval/)).toBeNull();     // the statistical line is not for an owner
  const none = fixture.top_kpis.lenses.overall.find((r) => r.impact_level === "No measurable effect")!;
  const quiet = within(screen.getByRole("article", { name: `${none.rank}. ${none.name}` }));
  expect(quiet.queryByText("No measurable effect")).toBeNull();                      // no label and no "no direction" line on the card face
  expect(quiet.queryByText("No measurable direction")).toBeNull();
  expect(quiet.getByText(none.current_value)).toBeInTheDocument();
  await userEvent.click(quiet.getByText("Why, evidence and suggested action"));
  expectSentences(quiet, none.explanation);                                          // the finding itself is still there when opened
});

test("the headline sentences come straight from the API", () => {
  render(<TopKpis data={fixture.top_kpis} monthly={fixture.monthly} latest={3} />);
  fixture.top_kpis.headline.forEach((h) => expect(screen.getByText(h)).toBeInTheDocument());
});

test("strength bars: a bar points the way of the estimate, is sized against the strongest in its group, and a range that includes zero gets no bar", () => {
  const rows = clone().top_kpis.lenses.satisfaction.slice(0, 4);
  const q = "standardised effect on review score";
  const m = (estimate: number, ci: [number, number]) => ({ quantity: q, estimate, ci, n: 10 });
  rows[0].measure = m(-0.4, [-0.5, -0.3]);       // strongest: fills half the track, to the left
  rows[1].measure = m(0.2, [0.1, 0.3]);          // half as strong: a quarter, to the right
  rows[2].measure = m(0.01, [-0.05, 0.07]);      // range includes zero: no bar
  rows[3].measure = m(-0.1, [-0.2, -0.05]);
  render(<StrengthBars rows={rows} />);
  const row = (name: string) => screen.getByText(name).closest(".srow") as HTMLElement;
  expect((row(rows[0].name).querySelector("i") as HTMLElement).style.width).toBe("50%");
  expect(row(rows[0].name).querySelector("i")).toHaveClass("neg");
  expect((row(rows[1].name).querySelector("i") as HTMLElement).style.width).toBe("25%");
  expect(row(rows[1].name).querySelector("i")).toHaveClass("pos");
  expect((row(rows[3].name).querySelector("i") as HTMLElement).style.width).toBe("12.5%");
  expect(screen.queryByText(rows[2].name)).toBeNull();
  expect(row(rows[1].name)).toHaveAttribute("title", "Likely range +0.10 to +0.30");
  expect(screen.getByText("-0.40")).toHaveClass("neg");
});

test("strength bars are left out when fewer than two factors have a measurable effect", () => {
  const rows = clone().top_kpis.lenses.satisfaction;
  rows.forEach((r, i) => { r.measure.ci = i === 0 ? [0.1, 0.2] : [-0.1, 0.1]; });
  const { container } = render(<StrengthBars rows={rows} />);
  expect(container).toBeEmptyDOMElement();
});

test("quantities measured differently are never drawn on one scale", () => {
  const rows = clone().top_kpis.lenses.satisfaction.slice(0, 4);
  rows.forEach((r, i) => { r.measure = { quantity: i < 2 ? "standardised effect on review score" : "difference in 180-day repeat rate", estimate: 0.5, ci: [0.4, 0.6], n: 5 }; });
  render(<StrengthBars rows={rows} />);
  const groups = screen.getAllByRole("group");
  expect(groups.map((g) => g.getAttribute("aria-label"))).toEqual(["How each factor changes customer satisfaction", "Effect on customers buying again within 6 months"]);
  expect(within(groups[0]).getAllByText(/^\+0\.50$/)).toHaveLength(2);        // two decimals for review score
  expect(within(groups[1]).getAllByText(/^\+0\.500$/)).toHaveLength(2);       // three for the repeat rate: each has its own scale and wording
  groups.forEach((g) => g.querySelectorAll("i").forEach((bar) => expect((bar as HTMLElement).style.width).toBe("50%")));   // each group is sized against its own strongest
});

// ---------------------------------------------------------- insights, actions
test("insights keep the API's order and name their severity", () => {
  render(<NeedsAttention items={fixture.assessment.insights} kpis={fixture.kpis} months={3} />);
  expect(screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(fixture.assessment.insights.map((i) => `Insight: ${i.title}`));
  expect(screen.getByText(`${fixture.assessment.insights.length} insights`)).toBeInTheDocument();
  const first = fixture.assessment.insights[0];
  expect(within(screen.getByRole("button", { name: `Insight: ${first.title}` })).getByText("Deteriorating")).toHaveClass("badge", "deteriorating");
});

test("an insight panel shows only the key numbers it names, and skips one the API did not send", async () => {
  const items = clone().assessment.insights;
  items[0].kpis = ["satisfaction", "not_a_kpi"];
  render(<NeedsAttention items={items} kpis={fixture.kpis} months={3} />);
  await userEvent.click(screen.getByRole("button", { name: `Insight: ${items[0].title}` }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText("Customer satisfaction")).toBeInTheDocument();
  expect(panel.getByText("Latest 3 months")).toBeInTheDocument();
  expect(panel.queryByText("not_a_kpi")).toBeNull();
});

test("actions keep priority order, show a short status, and show conditions or next steps only when present", async () => {
  const user = userEvent.setup();
  render(<Actions items={fixture.assessment.actions} />);
  const rows = screen.getAllByRole("button");
  expect(rows.map((a) => a.getAttribute("aria-label"))).toEqual(fixture.assessment.actions.map((a) => `Action ${a.priority}: ${a.title}`));
  const inconclusive = fixture.assessment.actions.find((a) => a.status.startsWith("Inconclusive"))!;
  expect(within(screen.getByRole("button", { name: `Action ${inconclusive.priority}: ${inconclusive.title}` })).getByText("Inconclusive")).toBeInTheDocument();
  const notRec = fixture.assessment.actions.find((a) => a.status === "Not recommended")!;
  expect(within(screen.getByRole("button", { name: `Action ${notRec.priority}: ${notRec.title}` })).getByText("Not recommended")).toHaveClass("not");
  await user.click(screen.getByRole("button", { name: `Action ${inconclusive.priority}: ${inconclusive.title}` }));
  expect(within(screen.getByRole("dialog")).getByText(inconclusive.status)).toBeInTheDocument();     // the panel spells the status out in full
});

// ---------------------------------------------------------------- strength bars: a range that only touches zero is not a measurable effect
test("a likely range that touches zero on either side gets no bar", () => {
  const rows = clone().top_kpis.lenses.satisfaction.slice(0, 4);
  const q = "standardised effect on review score";
  rows[0].measure = { quantity: q, estimate: 0.3, ci: [0.2, 0.4], n: 9 };
  rows[1].measure = { quantity: q, estimate: -0.3, ci: [-0.4, -0.2], n: 9 };
  rows[2].measure = { quantity: q, estimate: 0.1, ci: [0, 0.2], n: 9 };           // starts exactly at zero
  rows[3].measure = { quantity: q, estimate: -0.1, ci: [-0.2, 0], n: 9 };         // ends exactly at zero
  render(<StrengthBars rows={rows} />);
  expect(screen.getByText(rows[0].name)).toBeInTheDocument();
  expect(screen.getByText(rows[1].name)).toBeInTheDocument();
  expect(screen.queryByText(rows[2].name)).toBeNull();
  expect(screen.queryByText(rows[3].name)).toBeNull();
});

// ---------------------------------------------------------------- jump bar
test("the jump bar marks the section being read: the last one whose top has reached the upper part of the screen", () => {
  const items = [["a", "Alpha"], ["b", "Beta"], ["c", "Gamma"]] as const;
  const tops: Record<string, number> = { a: -500, b: 100, c: 900 };
  render(<><SectionNav items={items} />{items.map(([id]) => <div key={id} id={id} />)}</>);
  for (const id of Object.keys(tops)) {
    vi.spyOn(document.getElementById(id)!, "getBoundingClientRect").mockImplementation(() => ({ top: tops[id] }) as DOMRect);
  }
  act(() => { window.dispatchEvent(new Event("scroll")); });
  const current = (label: string) => screen.getByRole("link", { name: label }).getAttribute("aria-current");
  expect(current("Beta")).toBe("location");
  expect(current("Alpha")).toBeNull();
  expect(current("Gamma")).toBeNull();
  tops.c = 120;                                                                     // Gamma has now reached the upper part of the screen
  act(() => { window.dispatchEvent(new Event("scroll")); });
  expect(current("Gamma")).toBe("location");
  expect(current("Beta")).toBeNull();
});
