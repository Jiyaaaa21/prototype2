import { render, screen, within } from "@testing-library/react";
import { App } from "../App";
import type { ComponentMapData, Components } from "../api/types";
import { ComponentMap } from "../components/ComponentMap";
import compJson from "./components.fixture.json";
import { jsonResponse, mockApi, renderApp } from "./helpers";

const comp = compJson as unknown as Components;
const map = comp.map;

const node = (key: string, name: string, note = "No issue found", attention = false) => ({ key, name, note, attention });
const edge = (source: string, target: string, kind: ComponentMapData["edges"][number]["kind"] = "association", count = 1) =>
  ({ source, target, kind, kind_label: `label-${kind}`, count });
const small = (over: Partial<ComponentMapData> = {}): ComponentMapData => ({
  nodes: [node("order_sales", "Order & Sales Management", "2 issues found", true), node("customer", "Customer Management")],
  edges: [edge("customer", "order_sales", "identity", 2)], legend: [{ kind: "identity", label: "label-identity", meaning: "meaning-identity" }],
  caption: "Caption from the API.", ...over,
});
const lines = (c: HTMLElement) => Array.from(c.querySelectorAll("line.cmap-edge")).filter((l) => l.closest("svg.cmap"));

test("the map names its six parts with each part's issue note, as the API gave them", () => {
  render(<ComponentMap map={map} />);
  const svg = screen.getByRole("img", { name: /Map of the six parts/ });
  for (const n of map.nodes) {
    expect(within(svg as unknown as HTMLElement).getByText(n.name)).toBeInTheDocument();
  }
  for (const note of new Set(map.nodes.map((n) => n.note))) expect(screen.getAllByText(note).length).toBeGreaterThan(0);
});

test("the picture's description counts the connections and the parts needing attention, from the API", () => {
  render(<ComponentMap map={map} />);
  const attention = map.nodes.filter((n) => n.attention).length;
  expect(screen.getByRole("img", { name: `Map of the six parts of the business: ${map.edges.length} measured connections between parts, and ${attention} parts have an issue that needs attention` })).toBeInTheDocument();
  render(<ComponentMap map={small()} />);
  const imgs = screen.getAllByRole("img"); expect(imgs[imgs.length - 1]).toHaveAccessibleName("Map of the six parts of the business: 1 measured connections between parts, and 1 part has an issue that needs attention");
});

test("one arrow per connection, in the style of its strongest link, each with a plain description", () => {
  const { container } = render(<ComponentMap map={map} />);
  const ls = lines(container);
  expect(ls).toHaveLength(map.edges.length);
  const style = { identity: "identity", association: "association", untestable: "weak", assumption: "weak", association_ns: "weak" } as const;
  map.edges.forEach((e, i) => {
    const l = ls[i];
    expect(l).toHaveAttribute("data-kind", e.kind);
    expect(l).toHaveClass(style[e.kind]);
    expect(l).toHaveAttribute("marker-end", `url(#cmap-arrow-${style[e.kind]})`);
    const name = (k: string) => map.nodes.find((n) => n.key === k)!.name;
    expect(l.querySelector("title")!.textContent).toBe(`${name(e.source)} influences ${name(e.target)}: ${e.kind_label}${e.count > 1 ? ` (${e.count} links)` : ""}`);
  });
});

test("arrows run from the influencing part to the influenced part and stop at the boxes", () => {
  const { container } = render(<ComponentMap map={small()} />);
  const l = lines(container)[0];
  const [x1, y1, x2, y2] = ["x1", "y1", "x2", "y2"].map((a) => Number(l.getAttribute(a)));
  // customer sits lower-left of the centre box, so the arrow heads up and to the right
  expect(x2).toBeGreaterThan(x1);
  expect(y2).toBeLessThan(y1);
  // it starts on the edge of Customer's box and ends on the edge of the middle box, not at their centres
  const onBox = (x: number, y: number, cx: number, cy: number) => Math.abs(Math.abs(x - cx) - 95) < 0.5 || Math.abs(Math.abs(y - cy) - 32) < 0.5;
  expect(onBox(x1, y1, 256, 424)).toBe(true);
  expect(onBox(x2, y2, 450, 270)).toBe(true);
  // and it lies on the straight line between the two box centres (Customer at 256,424; the middle box at 450,270)
  const cross = (px: number, py: number) => (px - 256) * (270 - 424) - (py - 424) * (450 - 256);
  expect(Math.abs(cross(x1, y1))).toBeLessThan(1);
  expect(Math.abs(cross(x2, y2))).toBeLessThan(1);
});

test("a two-way pair is drawn as two separate arrows", () => {
  const m = small({ edges: [edge("customer", "order_sales"), edge("order_sales", "customer")] });
  const { container } = render(<ComponentMap map={m} />);
  const [a, b] = lines(container);
  const c = (l: Element) => ["x1", "y1", "x2", "y2"].map((k) => Number(l.getAttribute(k)));
  expect(c(a)).not.toEqual(c(b));
  expect(Math.hypot(c(a)[0] - c(b)[2], c(a)[1] - c(b)[3])).toBeGreaterThan(10);
});

test("parts with an issue that needs attention get the amber outline and the others do not", () => {
  const { container } = render(<ComponentMap map={small()} />);
  const boxes = Array.from(container.querySelectorAll(".cmap-node"));
  const by = (name: string) => boxes.find((b) => b.textContent!.startsWith(name))!;
  expect(by("Order & Sales Management")).toHaveClass("attention");
  expect(by("Customer Management")).not.toHaveClass("attention");
});

test("a screen reader gets the connections as a list", () => {
  render(<ComponentMap map={small()} />);
  const list = screen.getByRole("list", { name: "Connections between the parts" });
  expect(within(list).getByText("Customer Management influences Order & Sales Management: label-identity, 2 links")).toBeInTheDocument();
  render(<ComponentMap map={small({ edges: [edge("customer", "order_sales")] })} />);
  expect(screen.getAllByText(/label-association, 1 link$/)).toHaveLength(1);
});

test("the legend shows only what the API says is drawn, plus the amber key, and the caption is the API's", () => {
  render(<ComponentMap map={small()} />);
  const legend = screen.getByRole("list", { name: "What the lines mean" });
  expect(within(legend).getAllByRole("listitem")).toHaveLength(2);
  expect(within(legend).getByText("label-identity.")).toBeInTheDocument();
  expect(within(legend).getByText(/meaning-identity/)).toBeInTheDocument();
  expect(within(legend).getByText("Amber outline.")).toBeInTheDocument();
  expect(screen.getByText("Caption from the API.")).toBeInTheDocument();
});

test("with no connections nothing is drawn and nothing breaks; an unknown part key is skipped", () => {
  const { container } = render(<ComponentMap map={small({ edges: [], legend: [], nodes: [node("order_sales", "Order & Sales Management"), node("mystery", "Mystery")] })} />);
  expect(lines(container)).toHaveLength(0);
  expect(screen.queryByText("Mystery")).toBeNull();
  expect(screen.getByText("Order & Sales Management")).toBeInTheDocument();
});

test("the Components page shows the map above the six cards, using the page's own data", async () => {
  mockApi({ "/api/components": [() => jsonResponse(comp)] });
  renderApp(<App />, "/components");
  await screen.findByRole("heading", { level: 1, name: "Business Components" });
  const mapHeading = screen.getByRole("heading", { name: "How the six parts connect" });
  const grid = screen.getByRole("region", { name: "Business components" });
  expect(mapHeading.compareDocumentPosition(grid) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(comp.map.caption)).toBeInTheDocument();
});
