import React from "react";

/**
 * Card. The container for every section on a page: an optional round icon, a title, a one-line summary,
 * a meta slot on the right (usually freshness, "updated 2 min ago"), a body and a footer.
 * variant: "default" (white surface), "dark" (ink, for the one hero card on a page), "hero" (white with larger padding).
 */
export function Card({ variant = "default", icon, title, summary, meta, actions, footer, children, className = "", as: Tag = "section", ...rest }) {
  const cls = ["card", variant === "dark" && "dark", (variant === "hero" || variant === "dark") && "hero", className].filter(Boolean).join(" ");
  const hasHead = icon || title || summary || meta || actions;
  return (
    <Tag className={cls} {...rest}>
      {hasHead && (
        <div className="chead">
          {icon && <span className="ico" aria-hidden="true">{icon}</span>}
          <div className="ct">
            {title && <h3>{title}</h3>}
            {summary && <p className="sum">{summary}</p>}
          </div>
          {meta && <span className="meta">{meta}</span>}
          {actions}
        </div>
      )}
      {children !== undefined && <div className="cbody">{children}</div>}
      {footer && <div className="cfoot">{footer}</div>}
    </Tag>
  );
}
export default Card;
