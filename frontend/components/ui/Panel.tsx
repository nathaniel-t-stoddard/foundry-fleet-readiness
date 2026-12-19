import clsx from "clsx";
import type { ReactNode } from "react";

export function Panel({
  title,
  aside,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={clsx("panel flex min-w-0 flex-col", className)}>
      {title ? (
        <header className="flex items-baseline justify-between gap-3 border-b border-rule px-4 py-2.5">
          <h2 className="h-display text-[19px]">{title}</h2>
          {aside ? <div className="text-[13px] text-muted">{aside}</div> : null}
        </header>
      ) : null}
      <div className={clsx("min-h-0 flex-1", bodyClassName ?? "p-4")}>{children}</div>
    </section>
  );
}
