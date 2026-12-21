import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Modal } from "./Modal";
import { SearchableSelect } from "./SearchableSelect";

/** `field.optionsFrom.params` is optional: `(values) => ({...extra list params})`, computed
 * from the rest of the form's current values - e.g. a Card field narrowed to the Bank another
 * field just picked. Its result feeds both the query key (so choosing a different Bank
 * actually re-fetches) and the list() call itself. Every other select field on every other
 * page simply doesn't set it, and behaves exactly as before. */
function SelectField({ field, value, values, onChange }) {
  const dependentParams = field.optionsFrom?.params ? field.optionsFrom.params(values) : undefined;
  const { data } = useQuery({
    queryKey: ["form-options", field.name, dependentParams],
    queryFn: () => field.optionsFrom.resource.list({ page_size: 500, active_only: true, ...dependentParams }),
    enabled: !!field.optionsFrom,
    staleTime: 30_000,
  });

  const options = field.options || (data ? data.items.map((item) => ({
    value: item[field.optionsFrom.valueKey],
    label: field.optionsFrom.labelFn ? field.optionsFrom.labelFn(item) : item[field.optionsFrom.labelKey],
  })) : []);

  // A dependent field (e.g. Bank) changed underneath a value this field already had selected,
  // and that old selection no longer appears in the narrowed list - clear it rather than
  // silently submit a value the visible options no longer include.
  useEffect(() => {
    if (dependentParams && data && value && !options.some((opt) => String(opt.value) === String(value))) {
      onChange(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  return (
    <select
      id={field.name}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      required={isRequired(field, values)}
    >
      <option value="">{field.placeholder || "Select..."}</option>
      {options.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}

/** Same `field.optionsFrom` shape as SelectField (resource/valueKey/labelKey-or-labelFn/
 * params), but backed by the server's search instead of one preloaded page - for a list
 * that can run into the hundreds or thousands (e.g. Payment Cards), where scrolling a
 * plain <select> to find one entry isn't realistic. See SearchableSelect.jsx. */
function SearchableSelectField({ field, value, values, onChange }) {
  const dependentParams = field.optionsFrom?.params ? field.optionsFrom.params(values) : undefined;
  return (
    <SearchableSelect
      value={value || null}
      onChange={onChange}
      resource={field.optionsFrom.resource}
      resourceKey={field.resourceKey || field.name}
      valueKey={field.optionsFrom.valueKey}
      labelFn={field.optionsFrom.labelFn || ((item) => item[field.optionsFrom.labelKey])}
      extraParams={dependentParams}
      placeholder={field.placeholder}
      required={isRequired(field, values)}
    />
  );
}

/** `field.required` is either a plain boolean or a `(values) => boolean` - the latter for a
 * field that's only required depending on another field's current value (e.g. a Card that's
 * mandatory only once a particular Bank is picked), same idea as `optionsFrom.params`. */
function isRequired(field, values) {
  return typeof field.required === "function" ? field.required(values) : !!field.required;
}

export function FormModal({ title, fields, initialValues, onSubmit, onClose, submitting, error }) {
  const [values, setValues] = useState(initialValues || {});

  useEffect(() => {
    setValues(initialValues || {});
  }, [initialValues]);

  function setField(name, value) {
    setValues((prev) => ({ ...prev, [name]: value }));
  }

  function handleSubmit(e) {
    e.preventDefault();
    onSubmit(values);
  }

  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button type="submit" form="entity-form" className="btn btn-primary" disabled={submitting}>
            {submitting ? <span className="spinner" /> : "Save"}
          </button>
        </>
      }
    >
      {error && <div className="alert alert-danger">{error}</div>}
      <form id="entity-form" onSubmit={handleSubmit} className="form-grid">
        {fields.map((field) => (
          <div
            className="field"
            key={field.name}
            style={field.fullWidth ? { gridColumn: "1 / -1" } : undefined}
          >
            <label htmlFor={field.name}>
              {field.label}
              {isRequired(field, values) && " *"}
            </label>
            {field.type === "select" ? (
              <SelectField field={field} value={values[field.name]} values={values} onChange={(v) => setField(field.name, v)} />
            ) : field.type === "searchable" ? (
              <SearchableSelectField field={field} value={values[field.name]} values={values} onChange={(v) => setField(field.name, v)} />
            ) : field.type === "checkbox" ? (
              <div className="checkbox-row">
                <input
                  id={field.name}
                  type="checkbox"
                  checked={!!values[field.name]}
                  onChange={(e) => setField(field.name, e.target.checked)}
                />
              </div>
            ) : field.type === "textarea" ? (
              <textarea
                id={field.name}
                rows={3}
                value={values[field.name] ?? ""}
                onChange={(e) => setField(field.name, e.target.value)}
                placeholder={field.placeholder}
              />
            ) : (
              <input
                id={field.name}
                type={field.type || "text"}
                step={field.step}
                value={values[field.name] ?? ""}
                onChange={(e) =>
                  setField(field.name, field.type === "number" ? e.target.valueAsNumber || "" : e.target.value)
                }
                placeholder={field.placeholder}
                required={isRequired(field, values)}
              />
            )}
            {field.hint && <span className="hint">{field.hint}</span>}
          </div>
        ))}
      </form>
    </Modal>
  );
}
