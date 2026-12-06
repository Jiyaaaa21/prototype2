import { BarChart3, FlaskConical, Gauge, LayoutDashboard, Menu, MessageSquare, Sparkles } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { CommandBar } from "./CommandBar";
import { ExploreProvider } from "./Explore";
import { TwinClockBar, TwinClockProvider } from "./TwinClock";

export const NAV: { path: string; label: string; icon: LucideIcon }[] = [
  { path: "/", label: "Overview", icon: LayoutDashboard },
  { path: "/performance", label: "Business Performance", icon: BarChart3 },
  { path: "/what-if", label: "What-If Simulation", icon: FlaskConical },
  { path: "/predictive", label: "Predictive Insights", icon: Sparkles },
  { path: "/control", label: "PI Control", icon: Gauge },
  { path: "/ask", label: "Ask Your Business Twin", icon: MessageSquare },
];

/** Sidebar groups over NAV, in its order: monitor the business, plan changes, ask. */
const GROUPS = [{ label: "Monitor", from: 0, to: 2 }, { label: "Plan", from: 2, to: 5 }, { label: "Assist", from: 5, to: 6 }];

export function Layout() {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);

  return (
    <TwinClockProvider>
    <div className="app">
      <a className="skip" href="#main">Skip to content</a>
      <button className="menu-btn" aria-label="Open navigation" aria-expanded={open} aria-controls="sidebar" onClick={() => setOpen((o) => !o)}>
        <Menu size={20} aria-hidden="true" />
      </button>
      <nav id="sidebar" aria-label="Main" className={`sidebar${open ? " open" : ""}`}>
        <div className="brand">
          <div className="brand-mark" aria-hidden="true" />
          <div className="brand-text">
            <div className="brand-name">CostTwin</div>
            <div className="brand-sub">Commercial &amp; Sales</div>
          </div>
        </div>
        <ul className="nav">
          {GROUPS.map((g) => (
            <li key={g.label} className="nav-group">
              <span className="nav-group-label" aria-hidden="true">{g.label}</span>
              <ul className="nav">
                {NAV.slice(g.from, g.to).map(({ path, label, icon: Icon }) => (
                  <li key={path}>
                    <NavLink to={path} end={path === "/"} className="nav-link">
                      <Icon size={17} aria-hidden="true" />
                      <span>{label}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </nav>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <div className="shell">
        <header className="topbar">{(pathname === "/" || pathname === "/what-if/over-time" || pathname === "/performance" || pathname === "/predictive" || pathname === "/control") && <TwinClockBar />}<CommandBar /></header>
        <main id="main" tabIndex={-1}>
          <ExploreProvider><Outlet /></ExploreProvider>
        </main>
      </div>
    </div>
    </TwinClockProvider>
  );
}
