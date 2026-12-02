import React from "react";

/**
 * Chip. A small filter or tag. Pass `pressed` (true/false) with onClick to make it a toggle button;
 * without onClick it renders as a plain tag. `dim` greys it out.
 */
export function Chip({ pressed, dim = false, onClick, children, className = "", ...rest }) {
  const cls = ["chip", dim && "dim", className].filter(Boolean).join(" ");
  if (onClick) {
    return (
      <button type="button" className={cls} aria-pressed={pressed === undefined ? undefined : !!pressed} onClick={onClick} {...rest}>
        {children}
      </button>
    );
  }
  return <span className={cls} {...rest}>{children}</span>;
}
export default Chip;
