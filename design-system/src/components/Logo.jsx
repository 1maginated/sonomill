import React, { useId } from "react";
import { MARK, MARK_SMALL, MARK_VIEWBOX, MARK_SMALL_VIEWBOX, WORDMARK, WORDMARK_VIEWBOX } from "./logoArt.js";

// The orbit-note mark. Colours follow tokens: --ink for the note and ring, --brand for the sparkle.
// Below 40 px the heavier small cut is used so the ring and gap stay visible.
export function Mark({ variant = "color", size = 28, title }) {
  const id = "mk" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const small = size < 40;
  let art = small ? MARK_SMALL : MARK;
  if (variant === "mono") art = art.replaceAll("var(--brand)", "var(--ink)");
  const viewBox = small ? MARK_SMALL_VIEWBOX : MARK_VIEWBOX;
  const [, , w, h] = viewBox.split(" ").map(Number);
  return (
    <svg viewBox={viewBox} height={size} width={Math.round((size * w) / h)}
      role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}
      dangerouslySetInnerHTML={{ __html: art.replaceAll("__ID__", id) }} />
  );
}

export function Wordmark({ size = 20, title }) {
  const [, , w, h] = WORDMARK_VIEWBOX.split(" ").map(Number);
  return (
    <svg viewBox={WORDMARK_VIEWBOX} height={size} width={Math.round((size * w) / h)} role={title ? "img" : undefined}
      aria-label={title} aria-hidden={title ? undefined : true}>
      <path fill="var(--ink)" d={WORDMARK} />
    </svg>
  );
}

export function Logo({ variant = "color", size = 20, showWordmark = true, href, className = "", ...rest }) {
  const inner = (
    <>
      <Mark variant={variant} size={Math.round(size * 1.6)} title={showWordmark ? undefined : "Sonomill"} />
      {showWordmark && <Wordmark size={Math.round(size * 0.9)} />}
      {showWordmark && <span className="vh">Sonomill</span>}
    </>
  );
  const cls = ["logo", className].filter(Boolean).join(" ");
  const style = { fontSize: size + "px" };
  return href
    ? <a className={cls} href={href} style={style} aria-label="Sonomill home" {...rest}>{inner}</a>
    : <span className={cls} style={style} {...rest}>{inner}</span>;
}
export default Logo;
