import React from "react";

const WORDS = { ok: "OK", warn: "Check", bad: "Problem", run: "Running", info: "Info", off: "Off" };

/**
 * StatusDot. Shape carries the meaning: circle OK, triangle Check, square Problem, spinning ring Running,
 * hollow ring Info, dashed ring Off. Hues appear only when an ancestor has data-signal="hue".
 * A screen-reader word is always included; pass `label` to override it.
 */
export function StatusDot({ status = "ok", label, className = "", ...rest }) {
  return (
    <span className={["sm-dotwrap", className].filter(Boolean).join(" ")} {...rest}>
      <span className="dot" data-s={status} aria-hidden="true" />
      <span className="vh">{label || WORDS[status] || status}</span>
    </span>
  );
}
export default StatusDot;
