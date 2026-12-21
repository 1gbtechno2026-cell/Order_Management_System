import { HoverTip } from "./HoverTip";

export function StatCard({ label, value, title, icon: Icon, tone = "primary" }) {
  return (
    <div className={`stat-card stat-card-${tone}`}>
      {Icon && (
        <div className="stat-icon">
          <Icon size={17} />
        </div>
      )}
      <div className="stat-label">{label}</div>
      <HoverTip tip={title} label="Exact Amount">
        <div className="stat-value">{value}</div>
      </HoverTip>
    </div>
  );
}
