import { EmptyState } from "../components/EmptyState";

const CLASSIC = "Until it is moved, use the classic app: python -m streamlit run app.py.";

export const PerformancePage = () => (
  <EmptyState title="Business Performance" kind="moving"
    reason="Sales, customer and order performance pages are being moved to this interface." next={CLASSIC} />
);
export const ComponentsPage = () => (
  <EmptyState title="Business Components" kind="moving"
    reason="The six business components and how they depend on each other are being moved to this interface." next={CLASSIC} />
);
export const WhatIfPage = () => (
  <EmptyState title="What-If Simulation" kind="moving"
    reason="Scenario analysis and the dynamic twin are being moved to this interface." next={CLASSIC} />
);
export const PredictivePage = () => (
  <EmptyState title="Predictive Insights" kind="planned"
    reason="Predictions are shown only from models that have been validated. No predictive model has been built and validated yet."
    next="Planned: sales and demand forecasts, cancellation and delivery-delay risk, with their evaluation metrics." />
);
export const OptimizationPage = () => (
  <EmptyState title="Optimization" kind="planned"
    reason="Optimization needs validated objective functions, constraints and the simulator. These are not available yet."
    next="Planned: scenario comparison, sensitivity analysis and trade-offs between sales, cancellations and delivery." />
);
export const AskPage = () => (
  <EmptyState title="Ask Your Business Twin" kind="planned"
    reason="Questions will be answered from validated calculations only. The question-answering workflow has not been built yet."
    next="Planned: ask what-if questions in plain language and get the assumptions, results and limits." />
);
