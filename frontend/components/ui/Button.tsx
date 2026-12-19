import clsx from "clsx";
import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  return (
    <button
      type="button"
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 rounded-[3px] font-medium whitespace-nowrap transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-7 px-2.5 text-[13px]" : "h-9 px-3.5 text-sm",
        variant === "primary" && "bg-ink text-panel hover:bg-ink-2",
        variant === "secondary" && "border border-rule bg-panel text-ink hover:border-ink-2",
        variant === "ghost" && "text-ink-2 hover:bg-rule-soft",
        variant === "danger" && "bg-nmcm text-white hover:brightness-110",
        className,
      )}
      {...props}
    />
  );
}
