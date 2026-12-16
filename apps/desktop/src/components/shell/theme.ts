// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

// The light or dark the window shows: the person's choice, or the system's.

import { useEffect, useState } from "react";
import { setNativeTheme } from "@/lib/api";
import { useApp } from "@/store/app";

export function useResolvedTheme() {
  const theme = useApp((s) => s.theme);
  const [systemDark, setSystemDark] = useState(() => window.matchMedia("(prefers-color-scheme: dark)").matches);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const on = () => setSystemDark(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  const dark = theme === "dark" || (theme === "system" && systemDark);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    setNativeTheme(theme === "system" ? null : theme).catch(() => {});
  }, [dark, theme]);
  return dark;
}
