import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import type { Components } from "../api/types";
import compJson from "./components.fixture.json";
import { fixture, jsonResponse, mockApi, mockFetch, renderApp, status } from "./helpers";

const data = compJson as unknown as Components;
const byName = (n: string) => data.components.find((c) => c.name === n)!;

async function open() {
  mockApi({ "/api/components": [() => jsonResponse(data)], "/api/overview": [() => jsonResponse(fixture)] });
  renderApp(<App />, "/components");
  await screen.findByRole("heading", { level: 1, name: "Business Components" });
}
const drawer = async (name: string) => {
  await userEvent.click(screen.getByRole("button", { name: `Details of ${name}` }));
  return within(screen.getByRole("dialog", { name }));
};

test("six component cards appear in the agreed order", async () => {
  await open();
  const cards = within(screen.getByRole("region", { name: "Business components" })).getAllByRole("article");
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual([
    "Customer Management", "Product Management", "Seller Management", "Order & Sales Management",
    "Payment & Revenue Management", "Delivery & Customer Experience"]);
  expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual(data.components.map((c) => c.name));
});

test("each card shows exactly its API KPIs with their values and, where given, their comparison", async () => {
  await open();
  for (const c of data.components) {
    const card = screen.getByRole("article", { name: c.name });
    const kpis = within(card).queryAllByText(/./, { selector: ".comp-kpi-name" });
    expect(kpis.map((e) => e.textContent)).toEqual(c.kpis.map((k) => k.name));
    for (const k of c.kpis) {
      const name = within(card).getAllByText(k.name).find((e) => e.classList.contains("comp-kpi-name"))!;
      const line = name.closest(".comp-kpi-line") as HTMLElement;
      expect(within(line).getByText(k.value_text)).toBeInTheDocument();
      if (k.change_text) expect(within(line).getByText(k.change_text)).toHaveClass(k.direction!);
      else expect(line.querySelector(".chip")).toBeNull();
    }
  }
});

test("the card face is short: no definitions, limitations or issue narratives until the details are opened", async () => {
  await open();
  const comp = byName("Delivery & Customer Experience");
  const card = within(screen.getByRole("article", { name: comp.name }));
  expect(card.queryByText(comp.kpis[0].definition)).toBeNull();
  expect(card.queryByText(comp.kpis[0].limitation)).toBeNull();
  for (const i of comp.issues) expect(card.queryByText(i.happened)).toBeNull();
  expect(card.queryByText(comp.covers)).toBeNull();
});

test("a KPI's plain words, availability, definition and limitation are in the component's details", async () => {
  await open();
  const comp = byName("Delivery & Customer Experience");
  const k = comp.kpis[0];
  const d = await drawer(comp.name);
  expect(d.getByText(comp.covers)).toBeInTheDocument();
  expect(d.getByText(k.plain)).toBeInTheDocument();
  await userEvent.click(d.getAllByText("How it is measured")[0]);
  expect(d.getByText(k.definition)).toBeVisible();
  expect(d.getByText(k.limitation)).toBeVisible();
  expect(d.getAllByText(k.availability).length).toBeGreaterThan(0);
});

test("issues show on the card by title and kind; the details add what happened and what to check, from the API", async () => {
  await open();
  for (const c of data.components) {
    const card = screen.getByRole("article", { name: c.name });
    if (c.issues.length) {
      const list = within(within(card).getByRole("list", { name: `Issues in ${c.name}` }));
      for (const i of c.issues) expect(list.getByText(i.title)).toBeInTheDocument();
    } else expect(within(card).queryByRole("list", { name: `Issues in ${c.name}` })).toBeNull();
  }
  const withIssues = data.components.find((c) => c.issues.length)!;
  const d = await drawer(withIssues.name);
  for (const i of withIssues.issues) {
    expect(d.getByText(i.happened)).toBeInTheDocument();
    const ins = fixture.assessment.insights.find((x) => x.id === i.id)!;
    expect(await d.findByText(ins.investigate)).toBeInTheDocument();
  }
  await userEvent.keyboard("{Escape}");
  const none = data.components.find((c) => c.issues.length === 0)!;
  expect((await drawer(none.name)).getByText("No issue found for this component.")).toBeInTheDocument();
});

test("without the Overview ready the issues still show, with no 'what to check' line", async () => {
  mockApi({ "/api/components": [() => jsonResponse(data)] });
  renderApp(<App />, "/components");
  await screen.findByRole("heading", { level: 1, name: "Business Components" });
  const withIssues = data.components.find((c) => c.issues.length)!;
  const d = await drawer(withIssues.name);
  expect(d.getByText(withIssues.issues[0].happened)).toBeInTheDocument();
  expect(d.queryByText("What to check")).toBeNull();
});

test("'Works with' lists influences and influenced-by, or says there is no measured link", async () => {
  await open();
  expect(byName("Seller Management").influences).toEqual([]);
  const seller = await drawer("Seller Management");
  expect(seller.getByText("No measured link to another component")).toBeInTheDocument();
  expect(seller.getByText("No measured link from another component")).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  const delivery = byName("Delivery & Customer Experience");
  const d = await drawer(delivery.name);
  expect(d.getByText(delivery.influences.join(", "))).toBeInTheDocument();
  expect(d.getByText(delivery.influenced_by.join(", "))).toBeInTheDocument();
});

test("what the dataset cannot measure is listed with the catalogue's limitation", async () => {
  await open();
  const cust = byName("Customer Management");
  const d = await drawer("Customer Management");
  expect(d.getByText(`Not measured in this dataset (${cust.not_measured.length})`)).toBeInTheDocument();
  for (const n of cust.not_measured) {
    expect(d.getByText(n.name)).toBeInTheDocument();
    expect(d.getByText(n.limitation)).toBeInTheDocument();
  }
  await userEvent.keyboard("{Escape}");
  expect((await drawer("Delivery & Customer Experience")).queryByText(/Not measured in this dataset/)).toBeNull();
});

test("a part of the map opens the same details as its card", async () => {
  await open();
  await userEvent.click(screen.getByRole("button", { name: "Open Order & Sales Management" }));
  const d = within(screen.getByRole("dialog", { name: "Order & Sales Management" }));
  for (const i of byName("Order & Sales Management").issues) expect(d.getByText(i.happened)).toBeInTheDocument();
});

test("no health score or status is invented for a component", async () => {
  await open();
  expect(screen.queryByText(/^(Healthy|At Risk|Watch)$/)).toBeNull();
  expect(document.querySelector(".health")).toBeNull();
  expect(data.components.every((c) => !("health" in c) && !("status" in c))).toBe(true);
});

test("the relationship table has one row per component pair with the API's link count; each opens its links", async () => {
  await open();
  const table = screen.getByRole("table", { name: "Links between business components" });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(data.relationships.length);
  for (const [i, r] of data.relationships.entries()) {
    expect(within(rows[i]).getByRole("rowheader")).toHaveTextContent(r.from_component);
    expect(within(rows[i]).getByText(r.to_component)).toBeInTheDocument();
    for (const l of r.links.filter((x) => x.kind !== "association_ns")) expect(within(rows[i]).getAllByText(l.kind_label).length).toBeGreaterThan(0);
    for (const l of r.links.filter((x) => x.kind === "association_ns")) expect(within(rows[i]).queryByText(l.kind_label)).toBeNull();      // "no measurable effect" is not announced in the table; the link's details still say it
    await userEvent.click(within(rows[i]).getByRole("button", { name: `Open links from ${r.from_component} to ${r.to_component}` }));
    expect(within(rows[i]).getByText(`${r.links.length} ${r.links.length === 1 ? "link" : "links"}`)).toBeInTheDocument();
    const d = within(screen.getByRole("dialog", { name: `${r.from_component} → ${r.to_component}` }));
    for (const l of r.links) {
      expect(d.getByText(`${l.cause} → ${l.effect}`)).toBeInTheDocument();
      expect(d.getAllByText(l.kind_label).length).toBeGreaterThan(0);                                // the details always carry the label
      expect(d.getByText(l.summary)).toBeInTheDocument();
    }
    await userEvent.keyboard("{Escape}");
  }
});

test("untestable price and discount links keep their 'Not testable' label, and the note says associations are not causes", async () => {
  await open();
  const table = screen.getByRole("table", { name: "Links between business components" });
  const product = within(table).getAllByRole("row").filter((r) => within(r).queryByRole("rowheader")?.textContent === "Product Management");
  const untestable = data.relationships.filter((r) => r.from_component === "Product Management").filter((r) => r.links.some((l) => l.kind === "untestable")).length;
  expect(untestable).toBeGreaterThan(0);
  expect(product.flatMap((r) => within(r).queryAllByText("Not testable with this data"))).toHaveLength(untestable);
  expect(screen.getByText(data.note)).toBeInTheDocument();
  expect(data.note).toMatch(/not proven causes/);
});

test("the header names the reliable period", async () => {
  await open();
  expect(screen.getByText(/Jan 2017 to Aug 2018/)).toBeInTheDocument();
});

test("preparing, failure with retry, and unreachable API are all handled", async () => {
  mockApi({ "/api/components": [() => jsonResponse(status("preparing"), 503), () => jsonResponse(data)] });
  const { unmount } = renderApp(<App />, "/components");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Preparing your business components"));
  await screen.findByRole("heading", { level: 1, name: "Business Components" }, { timeout: 5000 });
  unmount();

  mockApi({ "/api/components": [() => jsonResponse(status("failed", "graph failed"), 500), () => jsonResponse(data)] });
  renderApp(<App />, "/components");
  expect(await screen.findByText("The components view could not be prepared")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByRole("heading", { level: 1, name: "Business Components" });
}, 12000);

test("an unreachable API shows how to start it", async () => {
  mockFetch(() => { throw new TypeError("Failed to fetch"); });
  renderApp(<App />, "/components");
  expect(await screen.findByText("Cannot reach the BizTwin API")).toBeInTheDocument();
});
