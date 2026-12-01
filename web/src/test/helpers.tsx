import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { Overview } from "../api/types";
import fixtureJson from "./overview.fixture.json";

/** A real Overview payload built from the Olist data by scripts/export_overview_fixture.py. */
export const fixture = fixtureJson as unknown as Overview;
export const clone = (): Overview => JSON.parse(JSON.stringify(fixture)) as Overview;

export const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export const status = (state: "preparing" | "failed" | "ready", detail: string | null = null) =>
  ({ state, detail, api_version: "test", generated_at: null });

/** Replace fetch. Each call consumes the next responder; the last one repeats. */
export function mockFetch(...responders: Array<() => Promise<Response> | Response>) {
  let i = 0;
  const fn = vi.fn(async () => responders[Math.min(i++, responders.length - 1)]());
  vi.stubGlobal("fetch", fn);
  return fn;
}

export function renderApp(ui: ReactElement, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}
