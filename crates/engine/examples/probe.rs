// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Read-only: lists the Sony devices the system can see and how the engine would reach each one. Sends nothing to any
//! device and changes nothing.
//!
//! `cargo run --example probe`
//! `cargo run --example probe -- --sign-test` (Windows): also makes a driver package and catalog in a temporary
//! folder and signs it with a throwaway key in the user's own key store, which is deleted at once. Nothing is trusted
//! or installed; the folder is removed.

fn main() {
    println!(
        "alpk-engine {} (build {}) probe: read-only",
        alpk_engine::VERSION,
        alpk_engine::BUILD_ID
    );
    #[cfg(windows)]
    {
        println!(
            "libusb-win32 (Zadig's libusb0.dll): {}",
            if alpk_engine::usb::libusb0::available() {
                "present"
            } else {
                "absent"
            }
        );
        println!("administrator: {}", alpk_engine::usb::winsetup::is_admin());
    }
    match alpk_engine::usb::find_cameras() {
        Ok(found) if found.is_empty() => {
            println!("no Sony camera in Mass Storage or service mode is connected")
        }
        Ok(found) => {
            for f in &found {
                println!("  {}", f.describe());
            }
        }
        Err(e) => println!("listing failed: {e}"),
    }
    for b in alpk_engine::usb::find_between().unwrap_or_default() {
        println!("  {}: {}", b.describe(), alpk_engine::usb::BETWEEN_ADVICE);
    }
    #[cfg(windows)]
    if std::env::args().any(|a| a == "--sign-test") {
        use alpk_engine::usb::winsetup::*;
        let dir = std::env::temp_dir().join(format!("alpk-sign-test-{}", std::process::id()));
        let ids = ids_for(Some(0x0DA5));
        let r = write_package(&dir, &ids).and_then(|_| create_catalog(&dir, &ids)).and_then(|cat| {
            let before = std::fs::read(&cat).map(|b| b.len()).unwrap_or(0);
            let der = sign_catalog(&cat, false)?;
            let after = std::fs::read(&cat).unwrap_or_default();
            let subject = b"Arcane Lantern Patch Kit camera driver";
            let has = |hay: &[u8]| hay.windows(subject.len()).any(|w| w == subject);
            Ok(format!(
                "catalog {before} bytes, signed {} bytes; certificate {} bytes; the signature carries the certificate: {}; the certificate names us: {}",
                after.len(),
                der.len(),
                has(&after),
                has(&der)
            ))
        });
        if std::env::args().any(|a| a == "--keep") {
            println!("kept: {}", dir.display());
        } else {
            let _ = std::fs::remove_dir_all(&dir);
        }
        match r {
            Ok(t) => println!("sign test: {t}"),
            Err(e) => println!("sign test failed: {e}"),
        }
    }
}
