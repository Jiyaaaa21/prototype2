import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { Overview } from "../api/types";
import fixtureJson from "./overview.fixture.json";
import twinJson from "./twin.fixture.json";

/** A real Overview payload built from the Olist data by scripts/export_overview_fixture.py. */
export const fixture = fixtureJson as unknown as Overview;
export const clone = (): Overview => JSON.parse(JSON.stringify(fixture)) as Overview;

export const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

export const status = (state: "preparing" | "failed" | "ready", detail: string | null = null) =>
  ({ state, detail, api_version: "test", generated_at: null });

/** Replace fetch. Each call consumes the next responder; the last one repeats.
 * The live-twin requests the Overview makes (/api/twin...) are answered with the real twin fixture and are not counted. */
export function mockFetch(...responders: Array<() => Promise<Response> | Response>) {
  let i = 0;
  const fn = vi.fn(async (..._args: unknown[]) => responders[Math.min(i++, responders.length - 1)]());
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) =>
    String(url).startsWith("/api/twin") ? jsonResponse(twinJson) : fn(url, init));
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

/** Replace fetch with handlers keyed "METHOD /path". Every call is recorded; an unexpected one fails loudly. */
export function mockRoutes(handlers: Record<string, (body?: unknown) => Response | Promise<Response>>) {
  const calls: Array<{ method: string; path: string; body?: unknown }> = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: url, body });
    const h = handlers[`${method} ${url}`];
    if (!h) throw new Error(`unexpected request ${method} ${url}`);
    return h(body);
  }));
  return calls;
}

/** The paragraph is shown one sentence per line, so check each sentence (the words themselves are unchanged). */
export const SENTENCE_SPLIT = /(?<=[.!?])\s+(?=[A-Z0-9])/;
export const sentencesOf = (text: string) => text.split(SENTENCE_SPLIT);
export function expectSentences(scope: { getByText: (t: string) => HTMLElement }, text: string, visible = false) {
  for (const s of sentencesOf(text)) {
    const el = scope.getByText(s);
    expect(el).toBeInTheDocument();
    if (visible) expect(el).toBeVisible();
  }
}

/** Replace fetch with GET responses by path. Each path's responders are consumed in turn and the last repeats; any other path fails (500). */
export function mockApi(routes: Record<string, Array<() => Promise<Response> | Response>>) {
  const seen: Record<string, number> = {};
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const list = routes[url];
    if (!list) return jsonResponse(status("failed", "not mocked"), 500);
    const i = (seen[url] = (seen[url] ?? -1) + 1);
    return list[Math.min(i, list.length - 1)]();
  }));
}
