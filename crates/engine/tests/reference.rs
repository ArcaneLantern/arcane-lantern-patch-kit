// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The engine against the A7 IV kit 2.4's own Python code, byte for byte: tests/vectors/kit_2_4.json was made by
//! running that code (the kit's ct1_common.py, ct6_level1_run.py, one_session.py and its vendored Sony-PMCA-RE) on the
//! inputs below.

use alpk_engine::answer::read_answer;
use alpk_engine::auth::{self, KeySource};
use alpk_engine::guard::{self, classify, Guard, Library};
use alpk_engine::service::Service;
use alpk_engine::sha1sony::sha1_sony;
use alpk_engine::wire::Header;
use alpk_engine::{Error, Transport};
use serde_json::Value;
use std::collections::VecDeque;

fn vectors() -> Value {
    let text = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/vectors/kit_2_4.json"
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

fn library(v: &Value) -> Library {
    let l = &v["sections"]["library"];
    Library::pinned(
        "the test library",
        unhex(l["hex"].as_str().unwrap()),
        l["sha256"].as_str().unwrap(),
    )
    .unwrap()
}

#[test]
fn header_bytes_match_the_kit() {
    let v = vectors();
    for h in v["sections"]["header"].as_array().unwrap() {
        let mut header = Header::request(
            h["size"].as_u64().unwrap() as u32,
            h["pfunc"].as_u64().unwrap() as u16,
            h["sequence"].as_u64().unwrap() as u16,
        );
        header.response = h["response"].as_u64().unwrap() as u8;
        assert_eq!(hex(&header.to_bytes()), h["hex"].as_str().unwrap());
        assert_eq!(Header::parse(&header.to_bytes()), Some(header));
    }
}

#[test]
fn constants_match_the_kit() {
    let v = vectors();
    let c = &v["sections"]["constants"];
    assert_eq!(
        c["known_path"].as_str().unwrap().as_bytes(),
        guard::KNOWN_PATH
    );
    assert_eq!(c["lib_path"].as_str().unwrap().as_bytes(), guard::LIB_PATH);
    assert_eq!(
        c["result_path"].as_str().unwrap().as_bytes(),
        guard::RESULT_PATH
    );
    assert_eq!(
        c["busy_path"].as_str().unwrap().as_bytes(),
        guard::BUSY_PATH
    );
    for (key, want) in [
        ("set_file_path", guard::SET_FILE_PATH),
        ("get_file2", guard::GET_FILE2),
        ("set_file2", guard::SET_FILE2),
        ("file_delete2", guard::FILE_DELETE2),
        ("jiritsu_mount", guard::JIRITSU_MOUNT),
        ("category", guard::CATEGORY),
    ] {
        assert_eq!(c[key].as_u64().unwrap() as u16, want, "{key}");
    }
}

#[test]
fn the_allow_list_allows_and_refuses_what_the_kit_does() {
    let v = vectors();
    let lib = library(&v);
    let cases = v["sections"]["classify"].as_array().unwrap();
    assert!(cases.len() >= 29);
    for case in cases {
        let what = case["what"].as_str().unwrap();
        let got = classify(
            case["pfunc"].as_u64().unwrap() as u16,
            &unhex(case["body"].as_str().unwrap()),
            &lib,
        );
        match case["allowed"].as_str() {
            Some(name) => assert_eq!(got.map(|c| c.name()), Ok(name), "{what}"),
            None => assert!(
                matches!(got, Err(Error::Refused(_))),
                "{what}: allowed as {:?}",
                got
            ),
        }
    }
}

/// Replays a camera's transfers and records what each read asked for.
struct Feed {
    transfers: VecDeque<Vec<u8>>,
    asked: Vec<usize>,
}

impl Transport for Feed {
    fn write(&mut self, _: &[u8]) -> Result<(), Error> {
        unreachable!()
    }
    fn read(&mut self, max: usize) -> Result<Vec<u8>, Error> {
        self.asked.push(max);
        let t = self.transfers.pop_front().unwrap_or_default();
        assert!(t.len() <= max, "a vector transfer longer than the read");
        Ok(t)
    }
    fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
        unreachable!()
    }
    fn product_id(&self) -> u16 {
        0x0336
    }
}

fn pattern(key: &str) -> Vec<u8> {
    match key {
        "a" => (0..0x8000 + 700usize).map(|i| (i * 13) as u8).collect(),
        "b" => (0..0x10_0000 + 1000usize)
            .map(|i| (i * 31 + 5) as u8)
            .collect(),
        _ => panic!("unknown pattern {key}"),
    }
}

#[test]
fn the_answer_reader_asks_and_returns_what_the_kit_does() {
    let v = vectors();
    let (a, b) = (pattern("a"), pattern("b"));
    for case in v["sections"]["answers"].as_array().unwrap() {
        let what = case["what"].as_str().unwrap();
        let transfers = case["transfers"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| match t {
                Value::String(s) => unhex(s),
                _ => {
                    let src = if t["pattern"] == "a" { &a } else { &b };
                    let start = t["start"].as_u64().unwrap() as usize;
                    src[start..start + t["len"].as_u64().unwrap() as usize].to_vec()
                }
            })
            .collect();
        let mut feed = Feed {
            transfers,
            asked: Vec::new(),
        };
        let got = read_answer(&mut feed, case["sequence"].as_u64().unwrap() as u16);
        let asked: Vec<usize> = case["asked"]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| x.as_u64().unwrap() as usize)
            .collect();
        assert_eq!(feed.asked, asked, "{what}: the reads asked for");
        match case["error"].as_str() {
            None => {
                let (resp, data) = got.unwrap_or_else(|e| panic!("{what}: {e}"));
                assert_eq!(resp as u64, case["response"].as_u64().unwrap(), "{what}");
                assert_eq!(
                    data.len() as u64,
                    case["data_len"].as_u64().unwrap(),
                    "{what}"
                );
                assert_eq!(
                    guard::sha256_hex(&data),
                    case["data_sha256"].as_str().unwrap(),
                    "{what}"
                );
            }
            Some(text) => assert_eq!(got, Err(Error::Stopped(text.into())), "{what}"),
        }
    }
}

/// Answers every service packet with status 0, as the kit's vector driver did, and keeps what was written.
struct Wire {
    written: Vec<Vec<u8>>,
    pending: VecDeque<Vec<u8>>,
}

impl Transport for Wire {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        self.written.push(data.to_vec());
        let seq = u16::from_le_bytes([data[6], data[7]]);
        self.pending
            .push_back(Header::request(4, 0x40, seq).to_bytes().to_vec());
        self.pending.push_back(0u32.to_le_bytes().to_vec());
        Ok(())
    }
    fn read(&mut self, _: usize) -> Result<Vec<u8>, Error> {
        Ok(self.pending.pop_front().unwrap_or_default())
    }
    fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
        unreachable!()
    }
    fn product_id(&self) -> u16 {
        0x0336
    }
}

#[test]
fn the_guard_in_a_session_sends_and_refuses_what_the_kit_does() {
    let v = vectors();
    for script in v["sections"]["guard_scripts"].as_array().unwrap() {
        let what = script["what"].as_str().unwrap();
        let mut wire = Wire {
            written: Vec::new(),
            pending: VecDeque::new(),
        };
        let mut s = Service::new(&mut wire, Guard::new(library(&v)));
        let mut sent_so_far = 0usize;
        for step in script["steps"].as_array().unwrap() {
            let op = step["op"].as_str().unwrap();
            let arg = step["arg"].as_str().map(|a| a.as_bytes().to_vec());
            let got = match op {
                "select" => {
                    let mut p = vec![0u8];
                    p.extend_from_slice(&arg.unwrap());
                    s.command(guard::SET_FILE_PATH, &p).map(|_| ())
                }
                "read" => s.read_selected().map(|_| ()),
                "write" => s.write_library().map(|_| ()),
                "delete" => s.delete_selected().map(|_| ()),
                "mount" => s.mount().map(|_| ()),
                "unmount" => s.unmount().map(|_| ()),
                _ => panic!("unknown op {op}"),
            };
            match step["refused"].as_str() {
                Some(text) => assert_eq!(got, Err(Error::Refused(text.into())), "{what}: {op}"),
                None => {
                    assert_eq!(got, Ok(()), "{what}: {op}");
                    sent_so_far += 1;
                    assert_eq!(s.log().len(), sent_so_far, "{what}: {op}");
                }
            }
        }
        drop(s);
        let want: Vec<String> = script["steps"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|x| x["sent"].as_str().map(String::from))
            .collect();
        let have: Vec<String> = wire.written.iter().map(|w| hex(w)).collect();
        assert_eq!(have, want, "{what}: the bytes written");
    }
}

/// One session, several libraries: the kit's one_session.py points the session's one guard at each step's library in
/// turn. The engine's guard, pointed the same way, sends the same bytes and refuses the same packets in the same words.
#[test]
fn a_guard_pointed_at_each_library_in_turn_sends_and_refuses_what_the_kit_does() {
    let v = vectors();
    let libs: std::collections::BTreeMap<String, Library> = v["sections"]["plan_libraries"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(k, l)| {
            let lib = Library::pinned(
                k,
                unhex(l["hex"].as_str().unwrap()),
                l["sha256"].as_str().unwrap(),
            )
            .unwrap();
            (k.clone(), lib)
        })
        .collect();
    let scripts = v["sections"]["plan_scripts"].as_array().unwrap();
    assert!(scripts.len() >= 10);
    let mut refusals = 0;
    for script in scripts {
        let what = script["what"].as_str().unwrap();
        let mut wire = Wire {
            written: Vec::new(),
            pending: VecDeque::new(),
        };
        // A session starts pointed at its first library, as the kit's does.
        let mut s = Service::new(&mut wire, Guard::new(libs["a"].clone()));
        for step in script["steps"].as_array().unwrap() {
            let op = step["op"].as_str().unwrap();
            let arg = step["arg"].as_str();
            let got = match op {
                "point" => {
                    s.guard_mut().point_at(libs[arg.unwrap()].clone());
                    continue;
                }
                "select" => {
                    let mut p = vec![0u8];
                    p.extend_from_slice(arg.unwrap().as_bytes());
                    s.command(guard::SET_FILE_PATH, &p).map(|_| ())
                }
                "write" => {
                    let mut p = guard::FILE_FORM.to_vec();
                    p.extend_from_slice(libs[arg.unwrap()].bytes());
                    s.command(guard::SET_FILE2, &p).map(|_| ())
                }
                "delete" => s.delete_selected().map(|_| ()),
                "mount" => s.mount().map(|_| ()),
                "unmount" => s.unmount().map(|_| ()),
                _ => panic!("unknown op {op}"),
            };
            match step["refused"].as_str() {
                Some(text) => {
                    assert_eq!(got, Err(Error::Refused(text.into())), "{what}: {op}");
                    refusals += 1;
                }
                None => assert_eq!(got, Ok(()), "{what}: {op}"),
            }
        }
        drop(s);
        let want: Vec<String> = script["steps"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|x| x["sent"].as_str().map(String::from))
            .collect();
        let have: Vec<String> = wire.written.iter().map(|w| hex(w)).collect();
        assert_eq!(have, want, "{what}: the bytes written");
    }
    assert!(refusals >= 6, "the scripts hold the kit's refusals too");
}

#[test]
fn login_packets_and_the_cameras_sha1_match_the_kit() {
    let v = vectors();
    for p in v["sections"]["auth_packets"].as_array().unwrap() {
        assert_eq!(
            hex(&auth::packet(
                p["cmd"].as_u64().unwrap() as u16,
                &unhex(p["data"].as_str().unwrap())
            )),
            p["hex"].as_str().unwrap()
        );
    }
    for d in v["sections"]["sha1_sony"].as_array().unwrap() {
        assert_eq!(
            hex(&sha1_sony(&unhex(d["message"].as_str().unwrap()))),
            d["digest"].as_str().unwrap()
        );
    }
}

struct Keys(Vec<Vec<u8>>, Vec<Vec<u8>>);

impl KeySource for Keys {
    fn sha1_key(&self, i: usize) -> Option<&[u8]> {
        self.0.get(i).map(|k| k.as_slice())
    }
    fn sha256_key(&self, i: usize) -> Option<&[u8]> {
        self.1.get(i).map(|k| k.as_slice())
    }
}

/// The kit's vector camera for the login: reply n's data is (n * 17 + i) & 0xff, salt 3; the last reply's data is 01.
struct AuthWire {
    pid: u16,
    kind: u16,
    written: Vec<Vec<u8>>,
    vendor: Vec<[u64; 3]>,
    n: usize,
}

impl Transport for AuthWire {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        self.written.push(data.to_vec());
        Ok(())
    }
    fn read(&mut self, _: usize) -> Result<Vec<u8>, Error> {
        let cmd = !u16::from_be_bytes([
            self.written.last().unwrap()[0],
            self.written.last().unwrap()[1],
        ]);
        let reply: u16 = match cmd {
            1 => self.kind,
            3 => 4,
            5 => 6,
            _ => panic!(),
        };
        let salt = 3u16;
        let data: Vec<u8> = if cmd == 5 {
            let mut d = vec![1u8];
            d.resize(0x200, 0);
            d
        } else {
            (0..0x200)
                .map(|i| ((self.n * 17 + i) & 0xFF) as u8)
                .collect()
        };
        self.n += 1;
        let mut r = (!(reply + salt)).to_be_bytes().to_vec();
        r.extend_from_slice(&salt.to_be_bytes());
        r.extend_from_slice(&data);
        Ok(r)
    }
    fn vendor_out(&mut self, r: u8, v: u16, i: u16) -> Result<(), Error> {
        self.vendor.push([r as u64, v as u64, i as u64]);
        Ok(())
    }
    fn product_id(&self) -> u16 {
        self.pid
    }
}

#[test]
fn the_whole_login_writes_what_the_kit_writes() {
    let v = vectors();
    let ex = &v["sections"]["auth_exchanges"];
    let list = |k: &str| {
        ex[k]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| unhex(x.as_str().unwrap()))
            .collect::<Vec<_>>()
    };
    let keys = Keys(list("fake_keys_sha1"), list("fake_keys_sha256"));
    for run in ex["runs"].as_array().unwrap() {
        let kind = if run["kind"] == "sha1" { 2 } else { 8 };
        let mut w = AuthWire {
            pid: run["pid"].as_u64().unwrap() as u16,
            kind,
            written: Vec::new(),
            vendor: Vec::new(),
            n: 0,
        };
        auth::start(&mut w);
        auth::authenticate(&mut w, &keys).unwrap();
        auth::stop(&mut w);
        let want_vendor: Vec<[u64; 3]> = run["vendor"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|x| x[0] != "reset") // PMCA-RE's driver reset: the USB layer's job (detach a kernel driver), not the protocol's
            .map(|x| {
                [
                    x[0].as_u64().unwrap(),
                    x[1].as_u64().unwrap(),
                    x[2].as_u64().unwrap(),
                ]
            })
            .collect();
        assert_eq!(w.vendor, want_vendor, "{run}");
        let want: Vec<String> = run["written"]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| x.as_str().unwrap().to_string())
            .collect();
        let have: Vec<String> = w.written.iter().map(|x| hex(x)).collect();
        assert_eq!(have, want, "pid {} {}", run["pid"], run["kind"]);
    }
}
