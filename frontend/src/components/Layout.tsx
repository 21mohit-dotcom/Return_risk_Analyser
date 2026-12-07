import { LogOut } from "lucide-react";
import { NavLink, Outlet } from "react-router";
import { useAuth } from "../auth/AuthContext";
import { cx } from "../lib/cx";
import {  } from "./ui";

const LINKS = [
  { to: "/", label: "Review queue", end: true },
  { to: "/customers", label: "Customers" },
  { to: "/analytics", label: "Analytics" },
  { to: "/rules", label: "Rules" },
  { to: "/score", label: "Try a score" },
];

export function Layout() {
  const { user, logout } = useAuth();
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:m-2 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-12 max-w-[1280px] items-center gap-8 px-6">
          <span className="flex items-center gap-2 font-semibold tracking-[-0.01em]">
            <img src="/favicon.svg" alt="" width={18} height={18} />
            ReturnGuard
          </span>
          <nav aria-label="Main" className="flex h-full items-stretch gap-1">
            {LINKS.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  cx(
                    "flex items-center border-b-2 px-2.5 text-[13px] transition-colors duration-150",
                    isActive ? "border-accent font-medium text-ink" : "border-transparent text-muted hover:text-ink",
                  )
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-[13px]">
            <span className="text-muted">
              {user?.email}
              <span className="ml-2 rounded-[3px] border border-line px-1 py-px text-[11px] uppercase tracking-wide">
                {user?.role}
              </span>
            </span>
            <button
              type="button"
              onClick={logout}
              className="flex items-center gap-1 rounded-ui px-2 py-1 text-muted transition-colors duration-150 hover:bg-sunken hover:text-ink"
            >
              <LogOut size={14} strokeWidth={1.75} aria-hidden="true" />
              Log out
            </button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[1280px] px-6 py-6">
        <Outlet />
      </main>
    </div>
  );
}
