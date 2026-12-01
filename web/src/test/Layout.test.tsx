import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { fixture, jsonResponse, mockFetch, renderApp } from "./helpers";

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
  renderApp(<App />, "/performance");
  expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
  const btn = screen.getByRole("button", { name: "Open navigation" });
  expect(btn).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(btn);
  expect(btn).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("navigation", { name: "Main" })).toHaveClass("open");
  await userEvent.click(screen.getByRole("link", { name: "Optimization" }));      // choosing a section closes the drawer
  expect(screen.getByRole("button", { name: "Open navigation" })).toHaveAttribute("aria-expanded", "false");
});
