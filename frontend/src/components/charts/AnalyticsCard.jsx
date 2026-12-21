/** Shared shell for every chart on the dashboard - title, optional description, an
 * optional right-side control (a metric toggle, a legend), and the chart itself. Keeps
 * every card's head/padding/border identical so the dashboard reads as one system. */
export function AnalyticsCard({ title, description, icon: Icon, controls, children, fullWidth, span }) {
  return (
    <div className={`chart-card${fullWidth ? " chart-card-full" : ""}`} style={span ? { gridColumn: `span ${span}` } : undefined}>
      <div className="chart-card-head">
        <div className="chart-card-heading">
          {Icon && (
            <div className="chart-card-icon">
              <Icon size={16} />
            </div>
          )}
          <div>
            <h4>{title}</h4>
            {description && <p className="chart-card-desc">{description}</p>}
          </div>
        </div>
        {controls && <div className="chart-card-controls">{controls}</div>}
      </div>
      <div className="chart-card-body">{children}</div>
    </div>
  );
}

/** A row of pill toggle buttons - used for single-select metric switches (Revenue Trend)
 * and multi-select series toggles (Order Performance) alike. */
export function ToggleGroup({ options, active, onChange, multi = false }) {
  const isActive = (value) => (multi ? active.includes(value) : active === value);
  function handleClick(value) {
    if (!multi) return onChange(value);
    onChange(active.includes(value) ? active.filter((v) => v !== value) : [...active, value]);
  }
  return (
    <div className="chart-toggle-group">
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          className={`chart-toggle${isActive(opt.value) ? " active" : ""}`}
          style={isActive(opt.value) && opt.color ? { background: opt.color, borderColor: opt.color, color: "#fff" } : undefined}
          onClick={() => handleClick(opt.value)}
        >
          {opt.dot && !isActive(opt.value) && <span className="chart-toggle-dot" style={{ background: opt.color }} />}
          {opt.label}
        </button>
      ))}
    </div>
  );
}
