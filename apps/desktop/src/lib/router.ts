// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// A tiny hash router: the app has a few fixed pages, so no router library is needed. "#/pico?tab=power" style addresses.

import { useSyncExternalStore } from "react";

export type PageId =
  | "start"
  | "camera"
  | "patches"
  | "bundle"
  | "extensions"
  | "keys"
  | "loader"
  | "setup"
  | "pico"
  | "support"
  | "updates"
  | "sessions"
  | "settings";

export interface Route {
  page: PageId;
  params: URLSearchParams;
}

export const PAGES: PageId[] = ["start", "camera", "patches", "bundle", "extensions", "keys", "loader", "setup", "pico", "support", "updates", "sessions", "settings"];

/** Reads an address. An empty or unknown one gives the home page. */
export function parseRoute(hash: string, home: PageId = "start"): Route {
  const raw = hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const page = (PAGES as string[]).includes(path) ? (path as PageId) : home;
  return { page, params: new URLSearchParams(query) };
}

const hasWindow = typeof window !== "undefined";
let home: PageId = "start";
let current = parseRoute(hasWindow ? window.location.hash : "", home);
const listeners = new Set<() => void>();

const refresh = () => {
  current = parseRoute(window.location.hash, home);
  for (const l of listeners) l();
};

if (hasWindow) window.addEventListener("hashchange", refresh);

/** Sets the page an empty address opens on (the user's "Open on" setting). */
export function setHome(page: PageId) {
  home = page;
  if (hasWindow) refresh();
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function useRoute(): Route {
  return useSyncExternalStore(subscribe, () => current);
}

export function navigate(page: PageId, params?: Record<string, string>) {
  const q = params ? `?${new URLSearchParams(params).toString()}` : "";
  window.location.hash = `/${page}${q}`;
}
