"use client";

import clsx from "clsx";
import { ArrowLeftRight, Gauge, History, Network, Truck, Workflow, Wrench } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/", label: "Readiness", icon: Gauge },
  { href: "/assets", label: "Assets", icon: Truck },
  { href: "/work-orders", label: "Work orders", icon: Wrench },
  { href: "/planner", label: "Transfers", icon: ArrowLeftRight },
  { href: "/activity", label: "Activity", icon: History },
  { href: "/ontology", label: "Ontology", icon: Network },
  { href: "/pipeline", label: "Pipeline", icon: Workflow },
];

export function NavRail() {
  const path = usePathname();
  return (
    <nav
      aria-label="Primary"
      className="flex w-[84px] shrink-0 flex-col items-stretch border-r border-rule bg-ink text-[#c9d1cc]"
    >
      <Link href="/" className="flex h-[76px] flex-col items-center justify-center border-b border-white/10 text-panel">
        <span className="h-display text-[22px] leading-none">FR</span>
        <span className="mt-1 text-[10px] text-[#9aa59f]">fleet readiness</span>
      </Link>
      <ul className="flex flex-col gap-0.5 py-2">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={clsx(
                  "mx-1.5 flex flex-col items-center gap-1 rounded-[3px] px-1 py-2 text-[11.5px] leading-tight",
                  active ? "bg-white/12 text-white" : "hover:bg-white/6 hover:text-white",
                )}
              >
                <Icon size={19} strokeWidth={1.75} aria-hidden />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
