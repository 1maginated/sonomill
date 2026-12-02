import React, { useEffect, useId, useRef } from "react";

/**
 * Modal. A dialog on a blurred scrim. On phones it becomes a bottom sheet (app CSS).
 * Escape and the scrim call onClose. `inline` renders only the panel, for previews and docs.
 */
export function Modal({ open = true, title, children, actions, onClose, inline = false, className = "" }) {
  const hid = useId();
  const ref = useRef(null);
  useEffect(() => {
    if (inline || !open) return undefined;
    const prev = document.activeElement;
    ref.current && ref.current.focus();
    const onKey = (e) => { if (e.key === "Escape" && onClose) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); prev && prev.focus && prev.focus(); };
  }, [open, inline, onClose]);
  if (!open) return null;
  const panel = (
    <div className={["modal", inline && "inline", className].filter(Boolean).join(" ")} role="dialog" aria-modal={!inline}
      aria-labelledby={hid} tabIndex={-1} ref={ref} onClick={(e) => e.stopPropagation()}>
      <h2 id={hid}>{title}</h2>
      <div className="mbody">{children}</div>
      {actions && <div className="macts">{actions}</div>}
    </div>
  );
  if (inline) return panel;
  return <div className="modal-wrap" onClick={onClose}>{panel}</div>;
}
export default Modal;
