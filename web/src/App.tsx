import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AskPage } from "./pages/AskPage";
import { OptimizationPage } from "./pages/OptimizationPage";
import { PredictivePage } from "./pages/PredictivePage";
import { ComponentsPage } from "./pages/ComponentsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PerformancePage } from "./pages/PerformancePage";
import { DynamicPage } from "./pages/DynamicPage";
import { WhatIfPage } from "./pages/WhatIfPage";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="performance" element={<PerformancePage />} />
        <Route path="components" element={<ComponentsPage />} />
        <Route path="what-if" element={<WhatIfPage />} />
        <Route path="what-if/over-time" element={<DynamicPage />} />
        <Route path="predictive" element={<PredictivePage />} />
        <Route path="optimization" element={<OptimizationPage />} />
        <Route path="ask" element={<AskPage />} />
        <Route path="*" element={<OverviewPage />} />
      </Route>
    </Routes>
  );
}
