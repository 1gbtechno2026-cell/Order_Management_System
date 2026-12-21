import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, LogOut, RefreshCw } from "lucide-react";
import { useAuth } from "../../hooks/useAuth";

/** Premium top bar for the analytics dashboard: refresh, notifications, and the current
 * user - kept honest rather than decorative. There's no notifications backend in this
 * app, so the bell shows a real empty state instead of fabricated activity; the refresh
 * button genuinely re-runs every query on the page. */
export function DashboardHeader({ onRefresh, refreshing }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [openMenu, setOpenMenu] = useState(null); // null | "bell" | "user"

  function toggle(menu) {
    setOpenMenu((v) => (v === menu ? null : menu));
  }

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <div className="dash-header">
      <button className="icon-btn dash-header-btn" title="Refresh data" onClick={onRefresh} disabled={refreshing}>
        <RefreshCw size={16} className={refreshing ? "spin-icon" : ""} />
      </button>

      <div className="dash-header-menu">
        <button className="icon-btn dash-header-btn" title="Notifications" onClick={() => toggle("bell")}>
          <Bell size={16} />
        </button>
        {openMenu === "bell" && (
          <div className="dash-header-dropdown">
            <p className="text-muted" style={{ fontSize: 12.5, margin: 0 }}>You're all caught up — no new notifications.</p>
          </div>
        )}
      </div>

      <div className="dash-header-menu">
        <button className="dash-header-avatar" onClick={() => toggle("user")}>
          <span className="dash-header-avatar-mark">{(user?.name || "?").charAt(0).toUpperCase()}</span>
          <span className="dash-header-avatar-name">{user?.name}</span>
        </button>
        {openMenu === "user" && (
          <div className="dash-header-dropdown">
            <div className="dash-header-role">{user?.role}</div>
            <button className="dash-header-logout" onClick={handleLogout}>
              <LogOut size={13} /> Log out
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
