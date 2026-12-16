// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Windows: the driver install and its undo, for testing on a PC. Changes the PC (administrator rights; Windows asks).
//!
//! `cargo run --example driver -- install-test`  installs for a test id no device has (054C:FFF0), so no camera's
//!                                                driver changes; proves the signing, trust and install steps.
//! `cargo run --example driver -- restore`       removes every package and certificate of ours.
//! `cargo run --example driver -- status`        read-only: our packages and certificates now.
//!
//! When not elevated it runs itself elevated, writes its report to a file and prints it here.

#[cfg(windows)]
fn main() {
    use alpk_engine::usb::winsetup::*;
    let args: Vec<String> = std::env::args().skip(1).collect();
    let cmd = args.first().map(String::as_str).unwrap_or("status");
    let report_to = args
        .iter()
        .position(|a| a == "--report")
        .and_then(|i| args.get(i + 1))
        .cloned();

    if cmd != "status" && !is_admin() {
        let report = std::env::temp_dir().join(format!("alpk-driver-{}.txt", std::process::id()));
        let exe = std::env::current_exe().unwrap();
        println!("asking Windows for administrator rights to run \"{cmd}\" ...");
        match run_elevated(&exe, &format!("{cmd} --report \"{}\"", report.display())) {
            Ok(code) => {
                println!("elevated run ended with {code}");
                println!(
                    "{}",
                    std::fs::read_to_string(&report).unwrap_or_else(|_| "(no report)".into())
                );
                let _ = std::fs::remove_file(&report);
            }
            Err(e) => println!("{e}"),
        }
        return;
    }

    let mut out = String::new();
    let result: Result<(), alpk_engine::Error> = (|| {
        match cmd {
            "install-test" => {
                let ids = vec![DriverId {
                    vid: 0x054C,
                    pid: 0xFFF0,
                    name: "Patch Kit driver test (no such device)".into(),
                }];
                let dir = std::env::temp_dir().join("alpk-driver-install-test");
                let text = install(&dir, &ids)?;
                out.push_str(&format!("install: done\n{}\n", text.trim()));
                let _ = std::fs::remove_dir_all(&dir);
            }
            "restore" => out.push_str(&format!("restore:\n{}", restore()?)),
            "status" => {}
            other => out.push_str(&format!("unknown command {other}\n")),
        }
        out.push_str(&format!(
            "our packages in the driver store: {:?}\n",
            installed_packages()?
        ));
        Ok(())
    })();
    if let Err(e) = result {
        out.push_str(&format!("FAILED: {e}\n"));
    }
    match report_to {
        Some(p) => std::fs::write(p, out).unwrap(),
        None => print!("{out}"),
    }
}

#[cfg(not(windows))]
fn main() {
    println!("the driver install is for Windows");
}
