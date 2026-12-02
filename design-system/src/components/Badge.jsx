import React from "react";

/** Badge. A count, such as items waiting on a nav entry. `outline` for a quieter count. */
export function Badge({ outline = false, children, className = "", ...rest }) {
  return <span className={["badge", outline && "out", className].filter(Boolean).join(" ")} {...rest}>{children}</span>;
}
export default Badge;
