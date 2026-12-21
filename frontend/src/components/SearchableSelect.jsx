import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, X } from "lucide-react";
import { useDebounce } from "../hooks/useDebounce";

/**
 * A dropdown backed by the server's search+pagination instead of "fetch everything once
 * and render it all as <option>". Needed anywhere the underlying list can grow large
 * (Platform Accounts, Models, Variants, Billing Parties) - see the note in
 * OrderFormPage.jsx for why a plain <select> breaks down at that scale.
 */
export function SearchableSelect({
  value,
  onChange,
  resource,
  resourceKey,
  valueKey,
  labelFn,
  extraParams,
  placeholder = "Search...",
  disabled,
  required,
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const debouncedQuery = useDebounce(query, 250);
  const containerRef = useRef(null);

  const { data } = useQuery({
    queryKey: [resourceKey, "searchable-select", debouncedQuery, extraParams],
    queryFn: () => resource.list({ search: debouncedQuery || undefined, page_size: 20, active_only: true, ...extraParams }),
    enabled: open,
  });

  // The selected value might not be in the current search results (e.g. editing an
  // existing record) - fetch it directly by id so its label still displays correctly.
  const { data: selectedItem } = useQuery({
    queryKey: [resourceKey, "item", value],
    queryFn: () => resource.get(value),
    enabled: !!value,
  });

  useEffect(() => {
    function handleClickOutside(e) {
      if (containerRef.current && !containerRef.current.contains(e.target)) setOpen(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const options = data?.items || [];
  const selectedLabel = selectedItem ? labelFn(selectedItem) : "";

  return (
    <div className="searchable-select" ref={containerRef}>
      {value && !open ? (
        <div className="searchable-select-chosen" onClick={() => !disabled && setOpen(true)}>
          <span>{selectedLabel || "…"}</span>
          <div style={{ display: "flex", gap: 2 }}>
            {!required && (
              <button
                type="button"
                className="icon-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  onChange(null);
                }}
                aria-label="Clear"
              >
                <X size={14} />
              </button>
            )}
            <ChevronDown size={14} style={{ alignSelf: "center", color: "var(--text-faint)" }} />
          </div>
        </div>
      ) : (
        <input
          type="text"
          value={query}
          placeholder={placeholder}
          disabled={disabled}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
        />
      )}

      {open && (
        <div className="searchable-select-menu">
          {options.length === 0 ? (
            <div className="searchable-select-empty">No matches{debouncedQuery ? ` for "${debouncedQuery}"` : ""}</div>
          ) : (
            options.map((item) => (
              <button
                type="button"
                key={item[valueKey]}
                className="searchable-select-option"
                onClick={() => {
                  onChange(item[valueKey]);
                  setQuery("");
                  setOpen(false);
                }}
              >
                {labelFn(item)}
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}
