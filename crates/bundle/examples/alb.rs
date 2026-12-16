// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! A small command line over the crate, with the same verbs as `loader/tools/alb.py`:
//!
//! ```text
//! cargo run --example alb -- keygen  my_camera.key                    makes a key (keep the file) and prints the public half
//! cargo run --example alb -- pub     my_camera.key                    prints the public half (64 hex digits)
//! cargo run --example alb -- build   bundle.json -k my_camera.key -o ALANTERN.BIN
//! cargo run --example alb -- inspect ALANTERN.BIN                     what is in it, as JSON (checks nothing)
//! cargo run --example alb -- check   ALANTERN.BIN -p <public hex> --policy policy.json
//! cargo run --example alb -- setkey  <library> (-p <public hex> | -k my_camera.key) -o <out.so>
//! cargo run --example alb -- getkey  <library>
//! ```
//!
//! A key file holds the secret seed as 64 hex digits, as the loader's tool writes it. The seed is read from the file
//! and is never printed. Nothing here talks to a camera or to the network.

use alpk_bundle::format::REASONS;
use alpk_bundle::{build, check, inspect, key, Policy};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

fn unhex(s: &str) -> Option<Vec<u8>> {
    let s = s.trim();
    if s.len() % 2 != 0 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    Some(
        (0..s.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
            .collect(),
    )
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn value(args: &[String], flag: &str) -> Option<String> {
    args.iter()
        .position(|a| a == flag)
        .and_then(|i| args.get(i + 1))
        .cloned()
}

fn seed_from(path: &str) -> Result<[u8; 32], String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    unhex(&text)
        .and_then(|b| <[u8; 32]>::try_from(b).ok())
        .ok_or_else(|| format!("{path} is not a key file (64 hex digits)"))
}

fn public_from(args: &[String]) -> Result<[u8; 32], String> {
    if let Some(p) = value(args, "-p") {
        return unhex(&p)
            .and_then(|b| <[u8; 32]>::try_from(b).ok())
            .ok_or_else(|| "-p takes a public key: 64 hex digits".to_string());
    }
    match value(args, "-k") {
        Some(k) => Ok(key::public_key(&seed_from(&k)?)),
        None => Err("give the key: -p <public hex> or -k <key file>".into()),
    }
}

/// Whole or not at all: written beside the name, read back, then moved into place.
fn write_whole(out: &Path, data: &[u8]) -> Result<(), String> {
    let mut tmp = out.as_os_str().to_owned();
    tmp.push(".new");
    let tmp = PathBuf::from(tmp);
    std::fs::write(&tmp, data).map_err(|e| format!("{}: {e}", tmp.display()))?;
    if std::fs::read(&tmp).ok().as_deref() != Some(data) {
        return Err(format!("{} did not read back as written", tmp.display()));
    }
    std::fs::rename(&tmp, out).map_err(|e| format!("{}: {e}", out.display()))
}

fn run(args: &[String]) -> Result<ExitCode, String> {
    let verb = args.first().map(String::as_str).unwrap_or("");
    let file = args.get(1).cloned();
    match (verb, file) {
        ("keygen", Some(path)) => {
            if Path::new(&path).exists() {
                return Err(format!("{path} exists; a key is not overwritten"));
            }
            let seed = key::new_seed().map_err(|e| e.to_string())?;
            std::fs::write(&path, format!("{}\n", hex(&seed)))
                .map_err(|e| format!("{path}: {e}"))?;
            println!("public key: {}", hex(&key::public_key(&seed)));
        }
        ("pub", Some(path)) => println!("{}", hex(&key::public_key(&seed_from(&path)?))),
        ("build", Some(path)) => {
            let seed = seed_from(&value(args, "-k").ok_or("build needs -k <key file>")?)?;
            let out = value(args, "-o").ok_or("build needs -o <file>")?;
            let text = std::fs::read_to_string(&path).map_err(|e| format!("{path}: {e}"))?;
            let mut src: serde_json::Value =
                serde_json::from_str(&text).map_err(|e| format!("{path}: {e}"))?;
            if args.iter().any(|a| a == "--try") {
                src["try"] = true.into();
            }
            let data = build(&src, &seed).map_err(|e| e.to_string())?;
            write_whole(Path::new(&out), &data)?;
            println!(
                "{out}: {} bytes, bundle {}, signed by key {}, SHA-256 {}",
                data.len(),
                hex(&data[24..40]),
                hex(&data[112..120]),
                hex(&key::sha256(&data))
            );
        }
        ("inspect", Some(path)) => {
            let data = std::fs::read(&path).map_err(|e| format!("{path}: {e}"))?;
            let seen = inspect(&data).map_err(|e| e.to_string())?;
            println!("{}", serde_json::to_string_pretty(&seen).unwrap());
        }
        ("check", Some(path)) => {
            let data = std::fs::read(&path).map_err(|e| format!("{path}: {e}"))?;
            let public = public_from(args)?;
            let policy = value(args, "--policy").ok_or("check needs --policy <file>")?;
            let text = std::fs::read_to_string(&policy).map_err(|e| format!("{policy}: {e}"))?;
            let policy = Policy::from_json(
                &serde_json::from_str(&text).map_err(|e| format!("{policy}: {e}"))?,
            )
            .map_err(|e| e.to_string())?;
            let e = check(&data, &public, &policy);
            println!("{e} {}", REASONS[e as usize]);
            return Ok(if e == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            });
        }
        ("setkey", Some(path)) => {
            let public = public_from(args)?;
            let out = value(args, "-o").ok_or("setkey needs -o <file>")?;
            let lib = std::fs::read(&path).map_err(|e| format!("{path}: {e}"))?;
            let keyed = key::set_key(&lib, &public).map_err(|e| format!("{path}: {e}"))?;
            write_whole(Path::new(&out), &keyed)?;
            println!(
                "{out}: the library with card key {} in its key field",
                hex(&key::key_id(&public))
            );
        }
        ("getkey", Some(path)) => {
            let lib = std::fs::read(&path).map_err(|e| format!("{path}: {e}"))?;
            match key::get_key(&lib).map_err(|e| format!("{path}: {e}"))? {
                Some(public) => println!("card key {}", hex(&key::key_id(&public))),
                None => {
                    println!("no card key set (as a build leaves it)");
                    return Ok(ExitCode::from(1));
                }
            }
        }
        _ => {
            println!("alb (alpk-bundle {}, build {}): keygen | pub | build | inspect | check | setkey | getkey", alpk_bundle::VERSION, alpk_bundle::BUILD_ID);
            println!("See the head of crates/bundle/examples/alb.rs for each one's arguments.");
            return Ok(ExitCode::from(2));
        }
    }
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(code) => code,
        Err(e) => {
            eprintln!("STOP: {e}");
            ExitCode::from(1)
        }
    }
}
