import React from "react";

/**
 * Honest states. Every section shows one of these instead of a blank or a zero.
 * Calm: the one-line "all fine" state. tone "default" | "big" | "bad" (ink, for something that needs attention).
 * Empty: nothing here yet, with what to do next. Unavailable: the data could not be read, with the reason.
 * Waiting: a spinner and a label while data loads.
 */
export function Calm({ tone = "default", icon, children, className = "", ...rest }) {
  const cls = ["calm", tone === "big" && "big", tone === "bad" && "bad", className].filter(Boolean).join(" ");
  return <p className={cls} {...rest}>{icon}{children}</p>;
}

export function Empty({ title, children, action, className = "", ...rest }) {
  return (
    <div className={["empty", className].filter(Boolean).join(" ")} {...rest}>
      <div>{title && <b>{title}. </b>}{children}</div>
      {action}
    </div>
  );
}

export function Unavailable({ what, reason, action, className = "", ...rest }) {
  return (
    <div className={["errstate", className].filter(Boolean).join(" ")} role="status" {...rest}>
      <div><b>{what} unavailable.</b> {reason}</div>
      {action}
    </div>
  );
}

export function Waiting({ label = "Loading", seconds, className = "", ...rest }) {
  return (
    <p className={["waiting", className].filter(Boolean).join(" ")} role="status" {...rest}>
      <span className="dot" data-s="run" aria-hidden="true" />
      {label}{typeof seconds === "number" ? ` · ${seconds}s` : ""}
      {typeof seconds === "number" && seconds >= 20 ? " · the server is slow" : ""}
    </p>
  );
}
