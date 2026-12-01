import { ApiError, fetchOverview } from "../api/client";
import { fixture, jsonResponse, mockFetch, status } from "./helpers";

async function kindOf(p: Promise<unknown>) {
  try { await p; } catch (e) { return e as ApiError; }
  throw new Error("expected the request to fail");
}

test("returns the payload on success", async () => {
  mockFetch(() => jsonResponse(fixture));
  expect((await fetchOverview()).meta.api_version).toBe(fixture.meta.api_version);
});

test("503 with a preparing body means still preparing", async () => {
  mockFetch(() => jsonResponse(status("preparing"), 503));
  expect((await kindOf(fetchOverview())).kind).toBe("preparing");
});

test("500 with a failed body carries the API's message", async () => {
  mockFetch(() => jsonResponse(status("failed", "ValueError: boom"), 500));
  const e = await kindOf(fetchOverview());
  expect(e.kind).toBe("failed");
  expect(e.message).toBe("ValueError: boom");
});

test("a 5xx without the API's body (for example the dev proxy) means the API is unreachable", async () => {
  mockFetch(() => new Response("", { status: 500 }));
  expect((await kindOf(fetchOverview())).kind).toBe("network");
  mockFetch(() => new Response("<html>bad gateway</html>", { status: 502 }));
  expect((await kindOf(fetchOverview())).kind).toBe("network");
});

test("a rejected fetch means unreachable", async () => {
  mockFetch(() => Promise.reject(new TypeError("failed to fetch")));
  expect((await kindOf(fetchOverview())).kind).toBe("network");
});

test("other statuses are reported with their code", async () => {
  mockFetch(() => new Response("nope", { status: 404 }));
  const e = await kindOf(fetchOverview());
  expect(e.kind).toBe("http");
  expect(e.message).toContain("404");
});
