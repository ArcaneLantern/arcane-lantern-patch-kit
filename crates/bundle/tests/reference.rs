// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! This crate against the loader's own tool, byte for byte and answer for answer. tests/vectors/alb_1.json was made by
//! running `loader/tools/alb.py` (tests/vectors/make_vectors.py) on the sources and the damaged files of the loader's
//! own format test, which in turn sets that tool against the camera-side check. So what this crate builds is what the
//! loader's tool builds, and what it says of a file is what the camera will say.

use alpk_bundle::format::{self, REASONS};
use alpk_bundle::key::{self, KEY_FIELD_MARK};
use alpk_bundle::{build, check, inspect, Error, Policy};
use serde_json::Value;
use std::collections::BTreeMap;

fn vectors() -> Value {
    let text = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/vectors/alb_1.json"
    ))
    .unwrap();
    serde_json::from_str(&text).unwrap()
}

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
        .collect()
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn arr32(s: &str) -> [u8; 32] {
    unhex(s).try_into().unwrap()
}

fn seeds(v: &Value) -> BTreeMap<String, ([u8; 32], [u8; 32])> {
    v["keys"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(k, x)| {
            (
                k.clone(),
                (
                    arr32(x["seed"].as_str().unwrap()),
                    arr32(x["public"].as_str().unwrap()),
                ),
            )
        })
        .collect()
}

/// Every bundle of the vectors, built here from its source.
fn built(v: &Value) -> BTreeMap<String, Vec<u8>> {
    let keys = seeds(v);
    v["bundles"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(name, b)| {
            let seed = &keys[b["seed"].as_str().unwrap()].0;
            (name.clone(), build(&b["source"], seed).unwrap())
        })
        .collect()
}

#[test]
fn the_formats_numbers_are_the_loaders() {
    let v = vectors();
    let n = &v["numbers"];
    let num = |k: &str| n[k].as_u64().unwrap_or_else(|| panic!("no number {k}"));
    for (name, have) in [
        ("BLOCK", format::BLOCK as u64),
        ("MAJOR", u64::from(format::MAJOR)),
        ("MINOR", u64::from(format::MINOR)),
        ("MAX_FILE", format::MAX_FILE as u64),
        ("MAX_INDEX", u64::from(format::MAX_INDEX)),
        ("MAX_TARGETS", u64::from(format::MAX_TARGETS)),
        ("MAX_MODULES", u64::from(format::MAX_MODULES)),
        ("MAX_WS", u64::from(format::MAX_WS)),
        ("MAX_NAMES", u64::from(format::MAX_NAMES)),
        ("MAX_OPS", u64::from(format::MAX_OPS)),
        ("MAX_SITE", u64::from(format::MAX_SITE)),
        ("MAX_WAIT_MS", u64::from(format::MAX_WAIT_MS)),
        ("MAX_STEPS", u64::from(format::MAX_STEPS)),
        ("REGS", u64::from(format::REGS)),
        ("MAX_WHEN", u64::from(format::MAX_WHEN)),
        ("MAX_CHOICE", u64::from(format::MAX_CHOICE)),
        ("MAX_CHECK", u64::from(format::MAX_CHECK)),
        ("H_USED", format::H_USED as u64),
        ("I_HEAD", format::I_HEAD as u64),
        ("T_SIZE", format::T_SIZE as u64),
        ("T_USED", format::T_USED as u64),
        ("M_SIZE", format::M_SIZE as u64),
        ("M_USED", format::M_USED as u64),
        ("W_SIZE", format::W_SIZE as u64),
        ("N_SIZE", format::N_SIZE as u64),
        ("S_HEAD", format::S_HEAD as u64),
        ("S_USED", format::S_USED as u64),
        ("O_HEAD", format::O_HEAD as u64),
        ("NONE", u64::from(format::NONE)),
        ("FLAG_DISABLED", u64::from(format::FLAG_DISABLED)),
        ("FLAG_TRY", u64::from(format::FLAG_TRY)),
        ("OPF_REL", u64::from(format::OPF_REL)),
        ("OPF_CHECK", u64::from(format::OPF_CHECK)),
        ("TREE_ROOT", format::TREE_ROOT),
    ] {
        assert_eq!(have, num(name), "{name}");
    }
    assert_eq!(hex(&format::MAGIC), n["MAGIC"].as_str().unwrap());
    assert_eq!(hex(&format::FORMAT_TAG), n["FORMAT_TAG"].as_str().unwrap());
    assert_eq!(hex(&KEY_FIELD_MARK), n["KEY_FIELD_MARK"].as_str().unwrap());
    let names: Vec<&str> = n["REASONS"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r.as_str().unwrap())
        .collect();
    assert_eq!(names, REASONS);
    // Each table of names: the same names with the same numbers, nothing more on either side.
    let table = |key: &str| -> BTreeMap<String, u64> {
        n[key]
            .as_object()
            .unwrap()
            .iter()
            .map(|(k, x)| (k.clone(), x.as_u64().unwrap()))
            .collect()
    };
    let have = |t: &[(&str, u64)]| -> BTreeMap<String, u64> {
        t.iter().map(|(k, x)| (k.to_string(), *x)).collect()
    };
    let wide = |t: &[(&'static str, u32)]| -> Vec<(&'static str, u64)> {
        t.iter().map(|(k, x)| (*k, u64::from(*x))).collect()
    };
    assert_eq!(
        have(&format::CLASSES.map(|(k, x)| (k, u64::from(x)))),
        table("CLASSES")
    );
    assert_eq!(
        have(&format::KINDS.map(|(k, x)| (k, u64::from(x)))),
        table("KINDS")
    );
    assert_eq!(
        have(&format::WHEN.map(|(k, x)| (k, u64::from(x)))),
        table("WHEN")
    );
    assert_eq!(have(&wide(&format::SPACES)), table("SPACES"));
    assert_eq!(
        have(&format::OPS.map(|(k, x)| (k, u64::from(x)))),
        table("OPS")
    );
    assert_eq!(have(&wide(&format::CHECKS)), table("CHECKS"));
    for b in 0..=255u8 {
        assert_eq!(
            format::text_ok(b),
            n["TEXT_OK"].as_str().unwrap().as_bytes().contains(&b),
            "character {b}"
        );
    }
}

#[test]
fn keys_and_signatures_are_rfc_8032s_and_the_loaders() {
    let v = vectors();
    for (name, k) in v["keys"].as_object().unwrap() {
        let seed = arr32(k["seed"].as_str().unwrap());
        let public = key::public_key(&seed);
        assert_eq!(hex(&public), k["public"].as_str().unwrap(), "key {name}");
        assert_eq!(
            hex(&key::key_id(&public)),
            k["key_id"].as_str().unwrap(),
            "key {name}"
        );
    }
    let e = &v["ed25519"];
    let mut made = 0;
    for list in ["rfc8032", "signed"] {
        for x in e[list].as_array().unwrap() {
            let seed = arr32(x["seed"].as_str().unwrap());
            let msg = unhex(x["msg"].as_str().unwrap());
            let public = key::public_key(&seed);
            assert_eq!(hex(&public), x["public"].as_str().unwrap());
            let sig = key::sign(&seed, &msg);
            assert_eq!(hex(&sig), x["sig"].as_str().unwrap(), "{list}");
            assert!(key::verify(&public, &msg, &sig));
            made += 1;
        }
    }
    assert!(made >= 27);
    let (mut good, mut refused) = (0, 0);
    for x in e["verify"].as_array().unwrap() {
        let want = x["ok"].as_bool().unwrap();
        let got = key::verify(
            &unhex(x["public"].as_str().unwrap()),
            &unhex(x["msg"].as_str().unwrap()),
            &unhex(x["sig"].as_str().unwrap()),
        );
        assert_eq!(got, want, "{}", x["what"].as_str().unwrap());
        if want {
            good += 1;
        } else {
            refused += 1;
        }
    }
    assert!(
        good >= 2 && refused >= 200,
        "{good} taken, {refused} refused"
    );
}

#[test]
fn every_source_builds_to_the_loaders_bytes() {
    let v = vectors();
    let bytes = built(&v);
    assert!(bytes.len() >= 20);
    for (name, b) in v["bundles"].as_object().unwrap() {
        let data = &bytes[name];
        assert_eq!(data.len() as u64, b["bytes"].as_u64().unwrap(), "{name}");
        assert_eq!(
            hex(&key::sha256(data)),
            b["sha256"].as_str().unwrap(),
            "{name}: the bytes"
        );
        // The same source and seed give the same bytes again.
        let keys = seeds(&v);
        assert_eq!(
            &build(&b["source"], &keys[b["seed"].as_str().unwrap()].0).unwrap(),
            data
        );
    }
}

#[test]
fn a_bundle_reads_back_as_the_loaders_tool_reads_it() {
    let v = vectors();
    let bytes = built(&v);
    for (name, b) in v["bundles"].as_object().unwrap() {
        assert_eq!(inspect(&bytes[name]).unwrap(), b["inspect"], "{name}");
    }
    // A file too short to hold its tables is an error, not a guess; nothing panics on any cut.
    let data = &bytes["b2"];
    for cut in [0, 1, 100, 4095, 4096, 4100, 4127, 4128, 5000, 8192, 12288] {
        let _ = inspect(&data[..cut.min(data.len())]);
    }
    assert!(matches!(inspect(&data[..4096]), Err(Error::Read(_))));
}

#[test]
fn every_file_gets_the_answer_the_loaders_check_gives() {
    let v = vectors();
    let bytes = built(&v);
    let keys = seeds(&v);
    let policies: BTreeMap<String, Policy> = v["policies"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(k, p)| (k.clone(), Policy::from_json(p).unwrap()))
        .collect();
    let cases = v["cases"].as_array().unwrap();
    assert!(cases.len() >= 1200);
    let mut by_reason = vec![0usize; REASONS.len()];
    let mut wrong = Vec::new();
    for c in cases {
        let what = c["what"].as_str().unwrap();
        // The file: the bundle as built here, with the runs of bytes the case names changed, at the length it names.
        let mut data = bytes[c["base"].as_str().unwrap()].clone();
        let len = c["len"].as_u64().unwrap() as usize;
        data.resize(len.max(data.len()), 0);
        for run in c["diff"].as_array().unwrap() {
            let at = run[0].as_u64().unwrap() as usize;
            let new = unhex(run[1].as_str().unwrap());
            if at + new.len() > data.len() {
                data.resize(at + new.len(), 0);
            }
            data[at..at + new.len()].copy_from_slice(&new);
        }
        data.truncate(len);
        assert_eq!(
            hex(&key::sha256(&data)),
            c["sha256"].as_str().unwrap(),
            "{what}: the file"
        );
        let want = c["reason"].as_u64().unwrap() as u32;
        let got = check(
            &data,
            &keys[c["pub"].as_str().unwrap()].1,
            &policies[c["policy"].as_str().unwrap()],
        );
        by_reason[want as usize] += 1;
        if got != want {
            wrong.push(format!(
                "{what}: {} here, {} by the loader's tool",
                REASONS[got as usize], REASONS[want as usize]
            ));
        }
    }
    assert!(
        wrong.is_empty(),
        "{} of {} differ:\n{}",
        wrong.len(),
        cases.len(),
        wrong[..wrong.len().min(20)].join("\n")
    );
    for (i, n) in by_reason.iter().enumerate() {
        assert!(*n >= 1, "no case gives {}", REASONS[i]);
    }
}

#[test]
fn nothing_but_a_sound_bundle_is_taken_and_no_cut_panics() {
    let v = vectors();
    let bytes = built(&v);
    let keys = seeds(&v);
    let policy = Policy::from_json(&v["policies"]["api4"]).unwrap();
    let data = &bytes["api4"];
    assert_eq!(check(data, &keys["1"].1, &policy), 0);
    // Every length from nothing up to the whole file, in steps: only the whole file is sound.
    for cut in (0..data.len()).step_by(97).chain([data.len() - 1]) {
        assert_ne!(
            check(&data[..cut], &keys["1"].1, &policy),
            0,
            "cut at {cut}"
        );
    }
    // Every single byte changed, one at a time (no hash or signature made good): never sound.
    let mut d = data.clone();
    for at in (0..d.len()).step_by(13) {
        d[at] ^= 0x40;
        let r = check(&d, &keys["1"].1, &policy);
        // A byte of padding after the last section's end would be PADDING; anything else its own reason; never OK.
        assert_ne!(r, 0, "byte {at}");
        d[at] ^= 0x40;
    }
}

#[test]
fn a_librarys_key_field_takes_a_key_and_nothing_else_changes() {
    let v = vectors();
    let k = &v["key_field"];
    let lib = unhex(k["library"].as_str().unwrap());
    let at = k["offset"].as_u64().unwrap() as usize;
    assert_eq!(key::key_field(&lib), Ok(at));
    assert_eq!(key::get_key(&lib), Ok(None));
    let public = seeds(&v)["1"].1;
    let keyed = key::set_key(&lib, &public).unwrap();
    assert_eq!(
        hex(&key::sha256(&keyed)),
        k["keyed_sha256"].as_str().unwrap()
    );
    assert_eq!(key::get_key(&keyed), Ok(Some(public)));
    assert_eq!(keyed.len(), lib.len());
    assert_eq!(
        (&keyed[..at], &keyed[at + 32..]),
        (&lib[..at], &lib[at + 32..]),
        "only the 32 bytes of the field change"
    );
    assert!(matches!(key::set_key(&lib, &[0u8; 32]), Err(Error::Key(_))));
    for r in k["refused"].as_array().unwrap() {
        let bad = unhex(r["library"].as_str().unwrap());
        let what = r["what"].as_str().unwrap();
        assert!(matches!(key::key_field(&bad), Err(Error::Key(_))), "{what}");
        assert!(
            key::set_key(&bad, &public).is_err() && key::get_key(&bad).is_err(),
            "{what}"
        );
    }
}

#[test]
fn the_install_librarys_process_id_field_takes_an_id_and_nothing_else_changes() {
    let mut lib = vec![0x5au8; 300];
    lib[100..116].copy_from_slice(&key::PID_FIELD_MARK);
    lib[116..132].fill(0);
    assert_eq!(key::pid_field(&lib), Ok(116));
    assert_eq!(key::get_pid(&lib), Ok(None));
    let set = key::set_pid(&lib, 514).unwrap();
    assert_eq!(key::get_pid(&set), Ok(Some(514)));
    assert_eq!(
        &set[116..132],
        &[2, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    );
    assert_eq!(
        (&set[..116], &set[120..]),
        (&lib[..116], &lib[120..]),
        "only the id's 4 bytes change"
    );
    for bad in [0u32, 1, 32768, 70000] {
        assert!(
            matches!(key::set_pid(&lib, bad), Err(Error::Key(_))),
            "{bad}"
        );
    }
    let mut two = lib.clone();
    two[200..216].copy_from_slice(&key::PID_FIELD_MARK);
    let short = lib[..120].to_vec();
    for (what, b) in [
        ("no mark", vec![0u8; 64]),
        ("two marks", two),
        ("cut short", short),
    ] {
        assert!(
            key::pid_field(&b).is_err()
                && key::set_pid(&b, 514).is_err()
                && key::get_pid(&b).is_err(),
            "{what}"
        );
    }
    let mut dirty = set.clone();
    dirty[125] = 1;
    assert_eq!(
        key::get_pid(&dirty),
        Ok(None),
        "anything but zeros after the id is no id"
    );
    assert_ne!(key::PID_FIELD_MARK, key::KEY_FIELD_MARK);
}

#[test]
fn a_new_seed_is_32_random_bytes_and_makes_a_working_key() {
    let (a, b) = (key::new_seed().unwrap(), key::new_seed().unwrap());
    assert_ne!(a, b);
    assert_ne!(a, [0u8; 32]);
    let public = key::public_key(&a);
    let sig = key::sign_header(&a, b"a header");
    assert!(key::verify_header(&public, b"a header", &sig));
    assert!(!key::verify_header(&public, b"another header", &sig));
    assert!(
        !key::verify(&public, b"a header", &sig),
        "the format tag is part of what is signed"
    );
}

#[test]
fn a_source_that_is_no_bundle_is_refused_with_the_reason() {
    let v = vectors();
    let seed = seeds(&v)["1"].0;
    let good = &v["bundles"]["b1"]["source"];
    let mut cases: Vec<(&str, Value)> = Vec::new();
    let mut edit = |what: &'static str, f: &dyn Fn(&mut Value)| {
        let mut s = good.clone();
        f(&mut s);
        cases.push((what, s));
    };
    edit("no targets", &|s| {
        s.as_object_mut().unwrap().remove("targets");
    });
    edit("a model with a space in it", &|s| {
        s["targets"][0]["model"] = "ILCE 7M4".into()
    });
    edit("a model of 16 characters", &|s| {
        s["targets"][0]["model"] = "ABCDEFGHIJKLMNOP".into()
    });
    edit("an unknown record kind", &|s| {
        s["targets"][0]["modules"][0]["ops"][0]["op"] = "poke".into()
    });
    edit("an unknown space", &|s| {
        s["targets"][0]["modules"][0]["ops"][0]["space"] = "moon".into()
    });
    edit("bytes that are not hex", &|s| {
        s["targets"][0]["modules"][0]["ops"][0]["bytes"] = "0g".into()
    });
    edit("a write whose old and new differ in length", &|s| {
        s["targets"][0]["modules"][0]["ops"][1]["new"] = "00".into()
    });
    edit("an address that is not a number", &|s| {
        s["targets"][0]["modules"][0]["ops"][0]["addr"] = "here".into()
    });
    edit("a negative address", &|s| {
        s["targets"][0]["modules"][0]["ops"][0]["addr"] = (-1).into()
    });
    edit("an application write that names no file", &|s| {
        s["targets"][0]["modules"][0]["ops"][1] =
            serde_json::json!({"op": "write", "space": "app", "addr": 1, "old": "00", "new": "01"});
    });
    edit("a bundle id of 15 bytes", &|s| {
        s["bundle_id"] = "00112233445566778899aabbccddee".into()
    });
    for (what, s) in cases {
        assert!(matches!(build(&s, &seed), Err(Error::Source(_))), "{what}");
    }
}
