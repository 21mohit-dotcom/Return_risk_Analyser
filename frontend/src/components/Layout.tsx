import { LogOut } from "lucide-react";
import { NavLink, Outlet } from "react-router";
import { useAuth } from "../auth/AuthContext";
import { cx } from "../lib/cx";

interface NavItem {
  to: string;
  label: string;
  end?: boolean;
}

const ANALYST_LINKS: NavItem[] = [
  { to: "/queue", label: "Review queue" },
  { to: "/customers", label: "Customers" },
  { to: "/analytics", label: "Analytics" },
  { to: "/model", label: "Model" },
  { to: "/retraining", label: "Retraining" },
  { to: "/health", label: "Health" },
  { to: "/rules", label: "Rules" },
  { to: "/score", label: "Sandbox" },
];

// Admins start on their console and manage rules; they can still work the queue.
const ADMIN_LINKS: NavItem[] = [
  { to: "/", label: "Console", end: true },
  { to: "/queue", label: "Review queue" },
  { to: "/customers", label: "Customers" },
  { to: "/analytics", label: "Analytics" },
  { to: "/model", label: "Model" },
  { to: "/retraining", label: "Retraining" },
  { to: "/health", label: "Health" },
  { to: "/rules", label: "Rules" },
  { to: "/score", label: "Sandbox" },
];

export function Layout() {
  const { user, logout } = useAuth();
  const isAdmin = user?.role === "admin";
  const links = isAdmin ? ADMIN_LINKS : ANALYST_LINKS;
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:m-2 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      {/* The admin header is dark, so nobody mistakes the admin view for the analyst one. */}
      <header className={isAdmin ? "border-b border-ink bg-ink text-white" : "border-b border-line bg-surface"}>
        <div className="mx-auto flex h-12 max-w-[1280px] items-center gap-8 px-6">
          <span className="flex items-center gap-2 font-semibold tracking-[-0.01em]">
            <img src="/favicon.svg" alt="" width={18} height={18} />
            ReturnGuard
            {isAdmin && (
              <span className="rounded-[3px] bg-white/12 px-1.5 py-px text-[11px] font-medium tracking-wide text-white/90 uppercase">
                Admin
              </span>
            )}
          </span>
          <nav aria-label="Main" className="flex h-full items-stretch gap-1">
            {links.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  cx(
                    "flex items-center border-b-2 px-2.5 text-[13px] transition-colors duration-150",
                    isAdmin
                      ? isActive
                        ? "border-[#5eead4] font-medium text-white"
                        : "border-transparent text-white/65 hover:text-white"
                      : isActive
                        ? "border-accent font-medium text-ink"
                        : "border-transparent text-muted hover:border-line-strong hover:text-ink",
                  )
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-[13px]">
            <span className={isAdmin ? "text-white/70" : "text-muted"}>
              {user?.email}
              {!isAdmin && (
                <span className="ml-2 rounded-[3px] border border-line px-1 py-px text-[11px] tracking-wide uppercase">
                  {user?.role}
                </span>
              )}
            </span>
            <button
              type="button"
              onClick={logout}
              className={cx(
                "flex items-center gap-1 rounded-ui px-2 py-1 transition-colors duration-150",
                isAdmin ? "text-white/70 hover:bg-white/10 hover:text-white" : "text-muted hover:bg-sunken hover:text-ink",
              )}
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
