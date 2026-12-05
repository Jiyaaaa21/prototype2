import { NavLink } from "react-router-dom";

/** The two views of the What-If section: the whole past period at once, or month by month. */
export function WhatIfTabs() {
  return (
    <nav aria-label="What-If views" className="subtabs">
      <NavLink to="/what-if" end>Whole period</NavLink>
      <NavLink to="/what-if/over-time">Month by month</NavLink>
    </nav>
  );
}
