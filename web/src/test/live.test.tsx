import { screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { App } from "../App";
import { renderApp } from "./helpers";

// Runs only when the real API is up:  LIVE_API=1 npm test   (default API address http://127.0.0.1:8000)
const env = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env;
const live = env?.LIVE_API === "1";

describe.skipIf(!live)("against the running API", () => {
  test("the real JSON renders in the real components", async () => {
    const realFetch = globalThis.fetch;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => realFetch(`http://127.0.0.1:8000${url}`, init));
    renderApp(<App />, "/");
    await screen.findByRole("heading", { level: 1, name: "Business Overview" }, { timeout: 90000 });
    expect(screen.getByRole("heading", { name: "Needs Attention" })).toBeInTheDocument();
    const gmv = screen.getByRole("article", { name: "Total sales (GMV)" });
    expect(within(gmv).getByText("R$ 13.54M")).toBeInTheDocument();
    expect(within(gmv).getByText("-12.1%")).toBeInTheDocument();
    expect(within(gmv).getByText("+73.8%")).toBeInTheDocument();
    expect(screen.getAllByRole("article", { name: /^\d\. / })).toHaveLength(5);
    const names = screen.getAllByRole("article").map((c) => c.getAttribute("aria-label"));
    expect(new Set(names).size).toBe(names.length);
  }, 100000);
});
