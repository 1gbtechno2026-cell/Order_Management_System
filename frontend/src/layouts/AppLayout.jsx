import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  ShoppingCart,
  UploadCloud,
  Store,
  KeyRound,
  Tags,
  Smartphone,
  Palette,
  Users2,
  Building2,
  Wallet,
  CreditCard,
  ListChecks,
  UserCog,
  Landmark,
  Banknote,
  FileSpreadsheet,
  Download,
  Sun,
  Moon,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { useTheme } from "../hooks/useTheme";
import { exportAllMasterData } from "../services/resources";
import { triggerDownload } from "../services/api";
import { CAN_EXPORT, CAN_IMPORT, CAN_MANAGE_USERS } from "../utils/roles";

const NAV = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/orders", label: "Orders", icon: ShoppingCart },
  { to: "/import", label: "Import Excel", icon: UploadCloud, roles: CAN_IMPORT },
  { to: "/funds", label: "Funds", icon: Landmark },
  { to: "/reports", label: "Monthly Summary", icon: FileSpreadsheet },
];

const MASTER_NAV = [
  { to: "/master/platforms", label: "Platforms", icon: Store },
  { to: "/master/platform-accounts", label: "Platform Accounts", icon: KeyRound },
  { to: "/master/brands", label: "Brands", icon: Tags },
  { to: "/master/models", label: "Models", icon: Smartphone },
  { to: "/master/variants", label: "Variants", icon: Palette },
  { to: "/master/customer-types", label: "Customer Types", icon: Users2 },
  { to: "/master/billing-parties", label: "Billing Parties", icon: Building2 },
  { to: "/master/payment-methods", label: "Payment Methods", icon: Wallet },
  { to: "/master/payment-cards", label: "Payment Cards", icon: CreditCard },
  { to: "/master/order-statuses", label: "Order Statuses", icon: ListChecks },
  { to: "/master/companies", label: "Companies", icon: Building2 },
  { to: "/master/banks", label: "Banks", icon: Banknote },
];

function NavItem({ to, label, icon: Icon }) {
  return (
    <NavLink to={to} className={({ isActive }) => `sidebar-link${isActive ? " active" : ""}`}>
      <Icon /> {label}
    </NavLink>
  );
}

export function AppLayout() {
  const { user, logout, hasRole } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const [downloading, setDownloading] = useState(false);

  function handleLogout() {
    logout();
    navigate("/login");
  }

  async function handleDownloadMasterData() {
    setDownloading(true);
    try {
      const { blob, filename } = await exportAllMasterData();
      triggerDownload(blob, filename);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="sidebar-brand-mark">O</div>
          <div>
            <div className="sidebar-brand-title">Ordering Data Management</div>
            <div className="sidebar-brand-sub">Ordering Department</div>
          </div>
        </div>
        <nav className="sidebar-nav">
          {NAV.filter((item) => !item.roles || hasRole(...item.roles)).map((item) => (
            <NavItem key={item.to} {...item} />
          ))}

          <div className="sidebar-section-label">Master Data</div>
          {hasRole(...CAN_EXPORT) && (
            <button
              type="button"
              className="sidebar-link sidebar-download-link"
              onClick={handleDownloadMasterData}
              disabled={downloading}
              title="One Excel file, every Master Data table as its own sheet"
            >
              {downloading ? <span className="spinner" /> : <Download />} Download All
            </button>
          )}
          {MASTER_NAV.map((item) => (
            <NavItem key={item.to} {...item} />
          ))}

          {hasRole(...CAN_MANAGE_USERS) && (
            <>
              <div className="sidebar-section-label">Admin</div>
              <NavItem to="/users" label="Users" icon={UserCog} />
            </>
          )}
        </nav>
        <div className="sidebar-footer">
          <div className="sidebar-user">{user?.name}</div>
          <div className="sidebar-role">{user?.role}</div>
          <button
            type="button"
            className="sidebar-logout theme-toggle"
            onClick={toggleTheme}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          >
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </button>
          <button className="sidebar-logout" onClick={handleLogout}>
            Log out
          </button>
        </div>
      </aside>
      <div className="main-area">
        <Outlet />
      </div>
    </div>
  );
}
