import { BarChart3, Boxes, FlaskConical, LayoutDashboard, Menu, MessageSquare, Sparkles, Target } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { CommandBar } from "./CommandBar";

export const NAV: { path: string; label: string; icon: LucideIcon }[] = [
  { path: "/", label: "Overview", icon: LayoutDashboard },
  { path: "/performance", label: "Business Performance", icon: BarChart3 },
  { path: "/components", label: "Business Components", icon: Boxes },
  { path: "/what-if", label: "What-If Simulation", icon: FlaskConical },
  { path: "/predictive", label: "Predictive Insights", icon: Sparkles },
  { path: "/optimization", label: "Optimization", icon: Target },
  { path: "/ask", label: "Ask Your Business Twin", icon: MessageSquare },
];

export function Layout() {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);

  return (
    <div className="app">
      <a className="skip" href="#main">Skip to content</a>
      <button className="menu-btn" aria-label="Open navigation" aria-expanded={open} aria-controls="sidebar" onClick={() => setOpen((o) => !o)}>
        <Menu size={20} aria-hidden="true" />
      </button>
      <nav id="sidebar" aria-label="Main" className={`sidebar${open ? " open" : ""}`}>
        <div className="brand">
          <div className="brand-mark" aria-hidden="true" />
          <div className="brand-text">
            <div className="brand-name">BizTwin</div>
            <div className="brand-sub">Commercial &amp; Sales</div>
          </div>
        </div>
        <ul className="nav">
          {NAV.map(({ path, label, icon: Icon }) => (
            <li key={path}>
              <NavLink to={path} end={path === "/"} className="nav-link">
                <Icon size={18} aria-hidden="true" />
                <span>{label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <div className="shell">
        <header className="topbar"><CommandBar /></header>
        <main id="main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
