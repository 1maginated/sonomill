import React from "react";

/**
 * Pill. A short status label. tone: "default" (grey), "warn" (outlined ink), "bad" (solid ink).
 * Meaning is carried by fill and words, never by colour alone.
 */
export function Pill({ tone = "default", icon, children, className = "", ...rest }) {
  const cls = ["pill", tone === "warn" && "warn", tone === "bad" && "bad", className].filter(Boolean).join(" ");
  return <span className={cls} {...rest}>{icon}{children}</span>;
}
export default Pill;
