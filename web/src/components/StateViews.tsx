import type { ApiError } from "../api/client";

export function LoadingState({ preparing }: { preparing: boolean }) {
  return (
    <div role="status" aria-live="polite">
      <div className="state">
        <h2>{preparing ? "Preparing your business overview" : "Loading your business overview"}</h2>
        <p>
          {preparing
            ? "Analysing your data. This can take a minute the first time; the next start is much faster."
            : "One moment."}
        </p>
      </div>
      <div className="skeleton" aria-hidden="true">
        {Array.from({ length: 6 }, (_, i) => <div key={i} />)}
      </div>
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const unreachable = error.kind === "network";
  return (
    <div className="state" role="alert">
      <h2>{unreachable ? "Cannot reach the BizTwin API" : "The overview could not be prepared"}</h2>
      <p>
        {unreachable ? (
          <>Start it with <code>python scripts/run_api.py</code>, then try again.</>
        ) : (
          error.message
        )}
      </p>
      <button type="button" onClick={onRetry}>Try again</button>
    </div>
  );
}
