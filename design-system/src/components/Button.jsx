import React from "react";

/**
 * Button. Pill-shaped, 40 px tall (44 px on phones and touch screens).
 * variant: "default" (outlined), "primary" (ink, one per view), "brand" (label red: website and onboarding calls to action only).
 * size: "md" | "sm". Pass href to render a link styled as a button.
 */
export function Button({ variant = "default", size = "md", href, disabled = false, icon, children, className = "", ...rest }) {
  const cls = ["btn", variant === "primary" && "pri", variant === "brand" && "brand", size === "sm" && "sm", className]
    .filter(Boolean).join(" ");
  if (href) {
    return (
      <a className={cls} href={disabled ? undefined : href} aria-disabled={disabled || undefined} {...rest}>
        {icon}{children}
      </a>
    );
  }
  return (
    <button type="button" className={cls} disabled={disabled} {...rest}>
      {icon}{children}
    </button>
  );
}
export default Button;
