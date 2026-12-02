import React, { useRef } from "react";

/**
 * SegmentedControl. Page tabs and small either/or choices. Arrow keys, Home and End move the selection.
 * items: [{ value, label }]. role "tablist" for page tabs, "radiogroup" for a setting.
 */
export function SegmentedControl({ items, value, onChange, label, role = "tablist", className = "" }) {
  const ref = useRef(null);
  const itemRole = role === "tablist" ? "tab" : "radio";
  const stateAttr = role === "tablist" ? "aria-selected" : "aria-checked";
  const move = (e) => {
    const i = items.findIndex((it) => it.value === value);
    let n = null;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") n = (i + 1) % items.length;
    if (e.key === "ArrowLeft" || e.key === "ArrowUp") n = (i - 1 + items.length) % items.length;
    if (e.key === "Home") n = 0;
    if (e.key === "End") n = items.length - 1;
    if (n === null) return;
    e.preventDefault();
    onChange && onChange(items[n].value);
    const btn = ref.current && ref.current.querySelectorAll("button")[n];
    btn && btn.focus();
  };
  return (
    <div className={["seg", className].filter(Boolean).join(" ")} role={role} aria-label={label} ref={ref} onKeyDown={move}>
      {items.map((it) => {
        const on = it.value === value;
        return (
          <button key={it.value} type="button" role={itemRole} {...{ [stateAttr]: on }} tabIndex={on ? 0 : -1}
            onClick={() => onChange && onChange(it.value)}>
            {it.label}
          </button>
        );
      })}
    </div>
  );
}
export default SegmentedControl;
