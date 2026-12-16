// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** "84d1 9908 8f75 0623" style grouping for ids. */
export function groupHex(hex: string, size = 4) {
  return hex.match(new RegExp(`.{1,${size}}`, "g"))?.join(" ") ?? hex;
}
