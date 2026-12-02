import React from "react";

/** Stat. One number with its name and an optional plain-words change ("12 more than last week"). Numbers use tabular figures. */
export function Stat({ label, value, detail, className = "", ...rest }) {
  return (
    <div className={["stat", className].filter(Boolean).join(" ")} {...rest}>
      <span className="k">{label}</span>
      <span className="v">{value}</span>
      {detail && <span className="d">{detail}</span>}
    </div>
  );
}
export default Stat;
