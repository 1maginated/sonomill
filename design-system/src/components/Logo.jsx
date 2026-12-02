import React from "react";

/**
 * Logo. The record mark (an ink disc with two grooves, a label-red centre and the spindle hole) and the
 * lowercase "sonomill" wordmark in Manrope 800. Colours follow the tokens, so it flips with dark mode.
 * variant: "color" (red label) or "mono" (no red: for app chrome, small sizes and one-colour print).
 * showWordmark false gives the mark alone. size is the wordmark's font size in px; the mark is 1.4x that.
 */
export function Mark({ variant = "color", size = 28, title }) {
  const label = variant === "mono" ? "var(--surface)" : "var(--brand)";
  const hole = variant === "mono" ? "var(--ink)" : "var(--surface)";
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      <circle cx="24" cy="24" r="23" fill="var(--ink)" />
      <circle cx="24" cy="24" r="18.4" fill="none" stroke="var(--surface)" strokeOpacity=".16" strokeWidth="1" />
      <circle cx="24" cy="24" r="14.3" fill="none" stroke="var(--surface)" strokeOpacity=".16" strokeWidth="1" />
      <circle cx="24" cy="24" r="9.2" fill={label} />
      <circle cx="24" cy="24" r="2.3" fill={hole} />
    </svg>
  );
}

export function Logo({ variant = "color", size = 20, showWordmark = true, href, className = "", ...rest }) {
  const inner = (
    <>
      <Mark variant={variant} size={Math.round(size * 1.4)} title={showWordmark ? undefined : "Sonomill"} />
      {showWordmark && <span>sonomill</span>}
    </>
  );
  const cls = ["logo", className].filter(Boolean).join(" ");
  const style = { fontSize: `${size}px` };
  return href
    ? <a className={cls} href={href} style={style} aria-label="Sonomill home" {...rest}>{inner}</a>
    : <span className={cls} style={style} {...rest}>{inner}</span>;
}
export default Logo;
