import React from "react";

const SIGNAL = "M6 31 H12 L17 22 L22 40 L28 15 L34 36 L39 29 C43 22 53 25 55 31 C56 37 50 39 43 41 C35 43 36 51 44 51 H58";
const OUTPUT = "M44 51 H58";

export function Mark({ variant = "color", size = 28, title }) {
  const accent = variant === "mono" ? "var(--ink)" : "var(--brand)";
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      <path d={SIGNAL} fill="none" stroke="var(--ink)" strokeWidth="5.5" strokeLinecap="round" strokeLinejoin="round" />
      <path d={OUTPUT} fill="none" stroke={accent} strokeWidth="5.5" strokeLinecap="round" />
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
  const style = { fontSize: size + "px" };
  return href
    ? <a className={cls} href={href} style={style} aria-label="Sonomill home" {...rest}>{inner}</a>
    : <span className={cls} style={style} {...rest}>{inner}</span>;
}
export default Logo;
