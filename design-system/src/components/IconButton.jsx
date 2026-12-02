import React from "react";

/**
 * IconButton. A round button holding one icon. `label` is required: it is the accessible name and the tooltip.
 * variant: "default" | "ink" | "flat" (no border, for card menus).
 */
export function IconButton({ label, variant = "default", children, className = "", ...rest }) {
  const cls = ["ib", variant === "ink" && "ink", variant === "flat" && "flat", className].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} aria-label={label} title={label} {...rest}>
      {children}
    </button>
  );
}
export default IconButton;
