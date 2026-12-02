import React from "react";

/** SectionHeading. The heading above a group of cards, with an optional short note beside it. */
export function SectionHeading({ title, note, className = "", ...rest }) {
  return (
    <div className={["sechead", className].filter(Boolean).join(" ")} {...rest}>
      <h2>{title}</h2>
      {note && <span>{note}</span>}
    </div>
  );
}
export default SectionHeading;
