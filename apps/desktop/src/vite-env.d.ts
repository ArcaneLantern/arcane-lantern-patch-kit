// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "setup" in the Setup edition (.env.setup); unset in the full app. */
  readonly VITE_EDITION?: string;
}
