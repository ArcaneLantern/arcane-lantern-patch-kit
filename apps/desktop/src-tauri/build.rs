// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

use std::path::{Path, PathBuf};

fn main() {
    embed_catalogue();
    tauri_build::build()
}

/// The catalogue file the app ships (`npm run catalogue` makes it with `catalogue.py compile`) and its signature, when a
/// release has one, are built into the core (src/catalogue.rs). Without them the core holds empty files and says that no
/// catalogue was built in. A file is rewritten only when its bytes change, so an unchanged catalogue rebuilds nothing.
fn embed_catalogue() {
    let generated = Path::new("../src/generated");
    println!("cargo:rerun-if-changed={}", generated.display());
    let out = PathBuf::from(std::env::var_os("OUT_DIR").expect("cargo sets OUT_DIR"));
    for name in ["catalogue.json", "catalogue.json.sig"] {
        let bytes = std::fs::read(generated.join(name)).unwrap_or_default();
        let to = out.join(name);
        if std::fs::read(&to).ok().as_deref() != Some(bytes.as_slice()) {
            std::fs::write(&to, bytes).expect("OUT_DIR is writable");
        }
    }
}
