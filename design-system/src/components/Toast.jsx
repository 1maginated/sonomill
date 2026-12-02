import React from "react";

/** Toast. A short confirmation ("Saved", "Added to the queue"). `fixed` pins it to the bottom centre. Announced politely. */
export function Toast({ fixed = false, children, className = "", ...rest }) {
  return (
    <div className={["toast", fixed && "fixed", className].filter(Boolean).join(" ")} role="status" aria-live="polite" {...rest}>
      {children}
    </div>
  );
}
export default Toast;
