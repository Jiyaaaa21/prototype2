import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AskPage, ComponentsPage, OptimizationPage, PerformancePage, PredictivePage, WhatIfPage } from "./pages/EmptyPages";
import { OverviewPage } from "./pages/OverviewPage";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="performance" element={<PerformancePage />} />
        <Route path="components" element={<ComponentsPage />} />
        <Route path="what-if" element={<WhatIfPage />} />
        <Route path="predictive" element={<PredictivePage />} />
        <Route path="optimization" element={<OptimizationPage />} />
        <Route path="ask" element={<AskPage />} />
        <Route path="*" element={<OverviewPage />} />
      </Route>
    </Routes>
  );
}
