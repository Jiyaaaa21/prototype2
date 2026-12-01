import { screen, within } from "@testing-library/react";
import { App } from "../App";
import { fixture, jsonResponse, mockFetch, renderApp } from "./helpers";

const PAGES: [string, string, string, RegExp][] = [
  ["/performance", "Business Performance", "Not available in this version yet", /being moved/],
  ["/components", "Business Components", "Not available in this version yet", /being moved/],
  ["/what-if", "What-If Simulation", "Not available in this version yet", /being moved/],
  ["/predictive", "Predictive Insights", "Planned", /validated/],
  ["/optimization", "Optimization", "Planned", /validated objective functions/],
  ["/ask", "Ask Your Business Twin", "Planned", /validated calculations/],
];

beforeEach(() => { mockFetch(() => jsonResponse(fixture)); });

test.each(PAGES)("%s explains honestly why it is empty", (route, title, badge, reason) => {
  renderApp(<App />, route);
  const main = screen.getByRole("main");
  expect(within(main).getByRole("heading", { level: 1, name: title })).toBeInTheDocument();
  expect(within(main).getByText(badge)).toBeInTheDocument();
  expect(within(main).getByText(reason)).toBeInTheDocument();
});

test.each(PAGES)("%s has no placeholder controls and no invented numbers", (route) => {
  renderApp(<App />, route);
  const main = screen.getByRole("main");
  expect(within(main).queryAllByRole("button")).toHaveLength(0);
  expect(within(main).queryAllByRole("link")).toHaveLength(0);
  expect(main.textContent).not.toMatch(/\d{2,}%|R\$ ?\d/);
});

test("pages that are not the overview do not call the API", () => {
  const fetchMock = mockFetch(() => jsonResponse(fixture));
  renderApp(<App />, "/predictive");
  expect(fetchMock).not.toHaveBeenCalled();
});
