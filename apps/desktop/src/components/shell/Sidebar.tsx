// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// Two tiers: the short list a first-time user needs, then "More tools", folded until asked for and remembered once
// opened. Nothing is hidden: every screen is here, and the command palette reaches all of them either way.

import { ChevronDown, Ellipsis, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { Tooltip } from "@/components/ui/overlays";
import { navigate, useRoute } from "@/lib/router";
import { cn } from "@/lib/utils";
import { useApp } from "@/store/app";
import { VERSION } from "@/build";
import { Wordmark } from "./Logo";
import { NAV_MORE, NAV_PRIMARY, SETTINGS_ITEM, inMoreTools, type NavItem } from "./nav";

function Item({ item, active, collapsed }: { item: NavItem; active: boolean; collapsed: boolean }) {
  const Icon = item.icon;
  const notYet = item.readiness === "not-yet";
  const btn = (
    <button type="button"
      onClick={() => navigate(item.page)}
      aria-current={active ? "page" : undefined}
      aria-label={collapsed ? (notYet ? `${item.label} (not yet)` : item.label) : undefined}
      className={cn(
        "group relative flex h-9 w-full items-center gap-3 rounded-lg px-2.5 text-[13.5px] font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring/50",
        active ? "bg-sidebar-active text-foreground" : "text-sidebar-foreground hover:bg-sidebar-active/60 hover:text-foreground",
        collapsed && "justify-center px-0",
      )}
    >
      {active && <span className="absolute top-2 bottom-2 left-0 w-[3px] rounded-full bg-primary shadow-[0_0_10px_var(--primary)]" />}
      <Icon className={cn("size-[17px] shrink-0 transition-colors", active ? "text-primary" : "text-muted-foreground group-hover:text-foreground")} />
      {!collapsed && <span className="min-w-0 flex-1 truncate text-left">{item.label}</span>}
      {!collapsed && notYet && (
        <span className="shrink-0 rounded border border-dashed border-foreground/25 px-1 py-px text-[9.5px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">Not yet</span>
      )}
    </button>
  );
  return collapsed ? (
    <Tooltip content={notYet ? `${item.label} · not yet` : item.label} side="right">
      {btn}
    </Tooltip>
  ) : (
    btn
  );
}

export function Sidebar() {
  const { page } = useRoute();
  const collapsed = useApp((s) => s.sidebarCollapsed);
  const toggle = useApp((s) => s.toggleSidebar);
  const dev = useApp((s) => s.developerMode);
  const moreSaved = useApp((s) => s.moreTools);
  const setMore = useApp((s) => s.setMoreTools);
  // Open while you are on one of its screens, so you can always see where you are.
  const here = inMoreTools(page);
  const more = moreSaved || here;

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col border-r bg-sidebar transition-[width] duration-200 ease-out",
        collapsed ? "w-[64px]" : "w-[236px]",
      )}
    >
      <div data-tauri-drag-region className={cn("mac-traffic-pad flex h-[60px] shrink-0 items-center", collapsed ? "justify-center" : "px-4")}>
        <Wordmark collapsed={collapsed} />
      </div>

      <nav aria-label="Screens" className="flex-1 overflow-y-auto overflow-x-hidden px-2.5 pt-1 pb-3">
        <div className="flex flex-col gap-0.5">
          {NAV_PRIMARY.map((it) => (
            <Item key={it.page} item={it} active={page === it.page} collapsed={collapsed} />
          ))}
        </div>

        <div className="mt-4">
          {collapsed ? (
            <Tooltip content={more ? "Fewer tools" : "More tools"} side="right">
              <button type="button"
                onClick={() => setMore(!moreSaved)}
                disabled={here}
                aria-expanded={more}
                aria-controls="more-tools"
                aria-label="More tools"
                className="flex h-9 w-full items-center justify-center rounded-lg text-muted-foreground outline-none hover:bg-sidebar-active/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 disabled:opacity-60"
              >
                <Ellipsis className="size-[17px]" />
              </button>
            </Tooltip>
          ) : (
            <button type="button"
              onClick={() => setMore(!moreSaved)}
              disabled={here}
              aria-expanded={more}
              aria-controls="more-tools"
              title={here ? "Open because you are on one of these screens" : undefined}
              className="flex h-8 w-full items-center justify-between rounded-lg px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/80 outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
            >
              More tools
              <ChevronDown className={cn("size-3.5 transition-transform", more && "rotate-180")} />
            </button>
          )}
          <div id="more-tools" hidden={!more}>
            {NAV_MORE.map((g) => (
              <div key={g.title} className="mt-2 first:mt-1">
                {collapsed ? (
                  <div className="mx-3 mb-2 h-px bg-border" />
                ) : (
                  <div className="mb-1 px-2.5 text-[10.5px] font-medium tracking-[0.04em] text-muted-foreground/60">{g.title}</div>
                )}
                <div className="flex flex-col gap-0.5">
                  {g.items.map((it) => (
                    <Item key={it.page} item={it} active={page === it.page} collapsed={collapsed} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </nav>

      <div className="shrink-0 border-t px-2.5 py-2.5">
        <Item item={SETTINGS_ITEM} active={page === "settings"} collapsed={collapsed} />
        <div className={cn("mt-1.5 flex items-center", collapsed ? "justify-center" : "justify-between pl-2.5")}>
          {!collapsed && (
            <span className="text-[11px] text-muted-foreground tabular">
              v{VERSION}
              {dev && <span className="ml-1.5 rounded bg-primary/15 px-1 py-px text-[10px] font-semibold text-primary">DEV</span>}
            </span>
          )}
          <Tooltip content={collapsed ? "Expand sidebar" : "Collapse sidebar"} side="right">
            <button type="button"
              onClick={toggle}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="flex size-8 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-sidebar-active hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50"
            >
              {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
            </button>
          </Tooltip>
        </div>
      </div>
    </aside>
  );
}
