/**
 * Custom hover tooltip - replaces the native `title` attribute, which brings its own
 * unstyled browser tooltip and forces cursor:help everywhere it's used. Pure CSS
 * (.hover-tip:hover .hover-tip-bubble), no JS state needed for a simple show-on-hover.
 *
 * `label` is optional - a small muted caption above the bold value (e.g. "Exact Amount"),
 * for when the number alone needs a word of context inside the bubble itself.
 */
export function HoverTip({ children, tip, label, className = "" }) {
  if (!tip) return children;
  return (
    <div className={`hover-tip ${className}`.trim()}>
      {children}
      <span className="hover-tip-bubble">
        {label && <span className="hover-tip-label">{label}</span>}
        <span className="hover-tip-value">{tip}</span>
      </span>
    </div>
  );
}
