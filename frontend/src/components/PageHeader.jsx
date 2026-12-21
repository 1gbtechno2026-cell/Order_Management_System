export function PageHeader({ title, description, icon: Icon, children }) {
  return (
    <div className="page-header">
      <div className="page-header-heading">
        {Icon && (
          <div className="chart-card-icon page-header-icon">
            <Icon size={19} />
          </div>
        )}
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
      </div>
      {children && <div className="toolbar">{children}</div>}
    </div>
  );
}
