import React, { useId } from "react";

const SearchIcon = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" />
  </svg>
);

/**
 * Input. A pill-shaped text field on a grey well. `search` adds the magnifier.
 * Give it a visible `label` (preferred) or an `aria-label`. `hint` sits under the field; `error` replaces it and marks the field invalid.
 */
export function Input({ label, hint, error, search = false, className = "", id, ...rest }) {
  const auto = useId();
  const fid = id || auto;
  const describedBy = hint || error ? `${fid}-h` : undefined;
  const field = (
    <span className="inp-wrap">
      {search && <SearchIcon />}
      <input id={fid} className={["inp", className].filter(Boolean).join(" ")} type={search ? "search" : "text"}
        aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...rest} />
    </span>
  );
  if (!label && !hint && !error) return field;
  return (
    <div className="field">
      {label && <label className="lbl" htmlFor={fid}>{label}</label>}
      {field}
      {(error || hint) && <span className="hint" id={`${fid}-h`}>{error || hint}</span>}
    </div>
  );
}
export default Input;
