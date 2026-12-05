import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import catalogJson from "./ask.catalog.fixture.json";
import { fixture, jsonResponse, mockFetch, mockRoutes, renderApp } from "./helpers";

const ORDER = ["Overview", "Business Performance", "Business Components", "What-If Simulation", "Predictive Insights", "Optimization", "Ask Your Business Twin"];
const HREF = ["/", "/performance", "/components", "/what-if", "/predictive", "/optimization", "/ask"];

beforeEach(() => { mockFetch(() => jsonResponse(fixture)); });

test("the sidebar has the seven sections in the agreed order", () => {
  renderApp(<App />, "/performance");
  const nav = screen.getByRole("navigation", { name: "Main" });
  const links = within(nav).getAllByRole("link");
  expect(links.map((l) => l.textContent)).toEqual(ORDER);
  expect(links.map((l) => l.getAttribute("href"))).toEqual(HREF);
});

test("only the current section is marked as the current page", () => {
  renderApp(<App />, "/what-if");
  const current = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page");
  expect(current.map((l) => l.textContent)).toEqual(["What-If Simulation"]);
});

test("branding only: no profile, account or login control", () => {
  renderApp(<App />, "/performance");
  expect(screen.getByText("BizTwin")).toBeInTheDocument();
  expect(screen.queryByText(/profile|account|log ?in|sign ?in|log ?out/i)).toBeNull();
  expect(screen.queryByRole("button", { name: /profile|account|user/i })).toBeNull();
});

test("keyboard users get a skip link and the menu button toggles the drawer", async () => {
  mockRoutes({ "GET /api/ask": () => jsonResponse(catalogJson) });
  renderApp(<App />, "/ask");
  expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
  const btn = screen.getByRole("button", { name: "Open navigation" });
  expect(btn).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(btn);
  expect(btn).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("navigation", { name: "Main" })).toHaveClass("open");
  await userEvent.click(screen.getByRole("link", { name: "Overview" }));      // choosing a section closes the drawer
  expect(screen.getByRole("button", { name: "Open navigation" })).toHaveAttribute("aria-expanded", "false");
});

test("the ask box is on every page, takes focus with the slash key, and ignores an empty question", async () => {
  mockFetch(() => new Promise<Response>(() => {}));
  renderApp(<App />, "/performance");
  const box = within(screen.getByRole("search", { name: "Ask your twin" })).getByRole("textbox", { name: "Ask your twin" });
  expect(box).toHaveAttribute("placeholder", "Ask your twin\u2026");
  await userEvent.keyboard("/");
  expect(box).toHaveFocus();
  expect(box).toHaveValue("");                                          // the slash itself is not typed
  await userEvent.keyboard("{Enter}");                                 // nothing typed: nothing happens
  expect(screen.queryByRole("heading", { level: 1, name: "Ask Your Business Twin" })).toBeNull();
  await userEvent.type(box, "   {Enter}");                              // spaces only: the same, and the box keeps what was typed
  expect(screen.queryByRole("heading", { level: 1, name: "Ask Your Business Twin" })).toBeNull();
  expect(box).toHaveValue("   ");
});

test("the slash key types normally inside another box", async () => {
  mockRoutes({ "GET /api/ask": () => jsonResponse(catalogJson) });
  renderApp(<App />, "/ask");
  const other = await screen.findByLabelText("Type a question");
  await userEvent.click(other);
  await userEvent.keyboard("a/b");
  expect(other).toHaveValue("a/b");
});
