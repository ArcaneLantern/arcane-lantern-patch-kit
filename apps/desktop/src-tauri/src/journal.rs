// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The run journal: each run's events, written to a file on this computer as they happen.
//!
//! A run that ends badly is the one worth hearing about, and it is the one most easily lost: the camera froze, the cable
//! came out, the app closed. So the interface hands every event of a run to this module while the run is going, and at the
//! next start the app finds any journal that never got its last line and offers to make a report of it.
//!
//! One file per run, `<session>.jsonl`, in the app's own data folder under `sessions`. The session is the run's eight
//! random hex digits (nothing of the camera or the computer is in it). The first line is the run's head, every later line
//! one event, each a JSON object on one line as the interface made it; this module reads only the last line's `k`. A journal
//! is finished when that is `done` (the run ended and the app saw it) or `dismissed` (the person was asked and said no).
//!
//! Nothing here is sent anywhere, and nothing is read from a camera. A journal holds the run's log as it was, before a
//! report's cleaning: it stays on this computer, and a report made from it is cleaned like any other.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

use serde::Serialize;

/// One line holds one event; a longer one is refused, not cut, so a journal is never half a line.
pub const MAX_LINE: usize = 16 * 1024;
/// A journal stops growing here: a run's log is a few hundred lines, so this is far above any real one.
pub const MAX_FILE: u64 = 4 * 1024 * 1024;
/// The newest journals kept; older ones go when a new run starts.
pub const KEEP: usize = 200;
/// At most this many of an unfinished journal's last lines are handed back.
pub const TAIL: usize = 400;

/// A run the app never saw the end of.
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Unfinished {
    pub session: String,
    /// The run's head, as the interface wrote it.
    pub head: String,
    /// Its last events, oldest first.
    pub lines: Vec<String>,
}

fn session_ok(session: &str) -> bool {
    session.len() == 8
        && session
            .bytes()
            .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn file_of(dir: &Path, session: &str) -> Result<PathBuf, String> {
    if !session_ok(session) {
        return Err("A run's session is eight hex digits.".into());
    }
    Ok(dir.join(format!("{session}.jsonl")))
}

fn one_line(line: &str) -> Result<(), String> {
    if line.is_empty() || line.len() > MAX_LINE || line.contains(['\n', '\r']) {
        return Err(format!(
            "A journal line is one line of 1 to {MAX_LINE} bytes."
        ));
    }
    Ok(())
}

/// The journals in the folder, oldest first by the time they were last written.
fn journals(dir: &Path) -> Vec<PathBuf> {
    let mut found: Vec<(std::time::SystemTime, PathBuf)> = fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .map(|e| e.path())
        .filter(|p| {
            p.extension().and_then(|e| e.to_str()) == Some("jsonl")
                && p.file_stem()
                    .and_then(|s| s.to_str())
                    .is_some_and(session_ok)
        })
        .map(|p| {
            let at = fs::metadata(&p)
                .and_then(|m| m.modified())
                .unwrap_or(std::time::SystemTime::UNIX_EPOCH);
            (at, p)
        })
        .collect();
    found.sort();
    found.into_iter().map(|(_, p)| p).collect()
}

/// Starts a run's journal with its head. Refused when that session already has one: a journal is never written over.
pub fn start(dir: &Path, session: &str, head: &str) -> Result<(), String> {
    one_line(head)?;
    let path = file_of(dir, session)?;
    fs::create_dir_all(dir).map_err(|e| format!("Could not make {}: {e}", dir.display()))?;
    // Room for the new one first: the oldest finished ones go, never one that is still waiting to be asked about.
    let old = journals(dir);
    let mut count = old.len();
    for p in &old {
        if count < KEEP {
            break;
        }
        if finished(p) && fs::remove_file(p).is_ok() {
            count -= 1;
        }
    }
    let mut f = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)
        .map_err(|e| format!("Could not start {}: {e}", path.display()))?;
    f.write_all(head.as_bytes())
        .and_then(|()| f.write_all(b"\n"))
        .and_then(|()| f.sync_data())
        .map_err(|e| format!("Could not write {}: {e}", path.display()))
}

/// Adds events to a run's journal, in order. The journal must have been started; past its size limit nothing is added.
pub fn append(dir: &Path, session: &str, lines: &[String]) -> Result<(), String> {
    let path = file_of(dir, session)?;
    for line in lines {
        one_line(line)?;
    }
    let mut f = OpenOptions::new()
        .append(true)
        .open(&path)
        .map_err(|e| format!("Could not open {}: {e}", path.display()))?;
    let size = f.metadata().map(|m| m.len()).unwrap_or(0);
    let adding: u64 = lines.iter().map(|l| l.len() as u64 + 1).sum();
    if size + adding > MAX_FILE {
        return Err("This run's journal is full.".into());
    }
    let mut text = String::with_capacity(adding as usize);
    for line in lines {
        text.push_str(line);
        text.push('\n');
    }
    f.write_all(text.as_bytes())
        .and_then(|()| f.sync_data())
        .map_err(|e| format!("Could not write {}: {e}", path.display()))
}

/// The `k` of a journal's last line, when that line is a JSON object with one.
fn last_kind(path: &Path) -> Option<String> {
    let text = fs::read_to_string(path).ok()?;
    let last = text.lines().rev().find(|l| !l.trim().is_empty())?;
    let v: serde_json::Value = serde_json::from_str(last).ok()?;
    Some(v.get("k")?.as_str()?.to_string())
}

fn finished(path: &Path) -> bool {
    matches!(last_kind(path).as_deref(), Some("done" | "dismissed"))
}

/// The runs whose journal has no last line: the app closed, or the computer stopped, before they ended. Newest first.
pub fn unfinished(dir: &Path) -> Vec<Unfinished> {
    let mut out = Vec::new();
    for path in journals(dir).into_iter().rev() {
        if finished(&path) {
            continue;
        }
        let Ok(text) = fs::read_to_string(&path) else {
            continue;
        };
        let mut lines = text.lines().filter(|l| !l.trim().is_empty());
        let Some(head) = lines.next() else { continue };
        let rest: Vec<&str> = lines.collect();
        let from = rest.len().saturating_sub(TAIL);
        out.push(Unfinished {
            session: path
                .file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or_default()
                .to_string(),
            head: head.to_string(),
            lines: rest[from..].iter().map(|l| l.to_string()).collect(),
        });
    }
    out
}

/// The person was asked about an unfinished run and said no: it is not offered again.
pub fn dismiss(dir: &Path, session: &str) -> Result<(), String> {
    append(dir, session, &[r#"{"k":"dismissed"}"#.to_string()])
}

// ---------------------------------------------------------------- the commands

fn folder(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    use tauri::Manager;
    app.path()
        .app_local_data_dir()
        .map(|d| d.join("sessions"))
        .map_err(|e| format!("The app has no data folder here: {e}"))
}

#[tauri::command]
pub fn journal_start(app: tauri::AppHandle, session: String, head: String) -> Result<(), String> {
    start(&folder(&app)?, &session, &head)
}

#[tauri::command]
pub fn journal_append(
    app: tauri::AppHandle,
    session: String,
    lines: Vec<String>,
) -> Result<(), String> {
    append(&folder(&app)?, &session, &lines)
}

#[tauri::command]
pub fn journal_unfinished(app: tauri::AppHandle) -> Result<Vec<Unfinished>, String> {
    Ok(unfinished(&folder(&app)?))
}

#[tauri::command]
pub fn journal_dismiss(app: tauri::AppHandle, session: String) -> Result<(), String> {
    dismiss(&folder(&app)?, &session)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A folder of its own under the system's temporary folder, removed when the test ends.
    struct Temp(PathBuf);

    impl Temp {
        fn new(name: &str) -> Temp {
            let dir = std::env::temp_dir()
                .join(format!("alpk-journal-test-{}-{name}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            Temp(dir)
        }
    }

    impl Drop for Temp {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    const HEAD: &str = r#"{"v":1,"title":"A run"}"#;

    fn lines(text: &[&str]) -> Vec<String> {
        text.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn a_run_without_its_last_line_is_unfinished_and_one_with_it_is_not() {
        let t = Temp::new("unfinished");
        start(&t.0, "0000aaaa", HEAD).unwrap();
        append(
            &t.0,
            "0000aaaa",
            &lines(&[
                r#"{"k":"log","l":"one"}"#,
                r#"{"k":"step","i":0,"s":"running"}"#,
            ]),
        )
        .unwrap();
        start(&t.0, "0000bbbb", HEAD).unwrap();
        append(
            &t.0,
            "0000bbbb",
            &lines(&[r#"{"k":"log","l":"two"}"#, r#"{"k":"done","ok":true}"#]),
        )
        .unwrap();

        let found = unfinished(&t.0);
        assert_eq!(found.len(), 1);
        assert_eq!(found[0].session, "0000aaaa");
        assert_eq!(found[0].head, HEAD);
        assert_eq!(
            found[0].lines,
            lines(&[
                r#"{"k":"log","l":"one"}"#,
                r#"{"k":"step","i":0,"s":"running"}"#
            ])
        );
    }

    #[test]
    fn a_dismissed_run_is_not_offered_again() {
        let t = Temp::new("dismiss");
        start(&t.0, "0000cccc", HEAD).unwrap();
        assert_eq!(unfinished(&t.0).len(), 1);
        dismiss(&t.0, "0000cccc").unwrap();
        assert!(unfinished(&t.0).is_empty());
    }

    #[test]
    fn a_head_alone_is_an_unfinished_run() {
        let t = Temp::new("head");
        start(&t.0, "0000dddd", HEAD).unwrap();
        let found = unfinished(&t.0);
        assert_eq!((found[0].head.as_str(), found[0].lines.len()), (HEAD, 0));
    }

    #[test]
    fn only_the_last_lines_come_back() {
        let t = Temp::new("tail");
        start(&t.0, "0000eeee", HEAD).unwrap();
        let many: Vec<String> = (0..TAIL + 50)
            .map(|n| format!(r#"{{"k":"log","l":"{n}"}}"#))
            .collect();
        append(&t.0, "0000eeee", &many).unwrap();
        let found = unfinished(&t.0);
        assert_eq!(found[0].lines.len(), TAIL);
        assert_eq!(found[0].lines[0], many[50]);
        assert_eq!(found[0].lines[TAIL - 1], many[TAIL + 49]);
    }

    #[test]
    fn a_journal_is_never_written_over_and_needs_its_start() {
        let t = Temp::new("twice");
        start(&t.0, "0000ffff", HEAD).unwrap();
        assert!(start(&t.0, "0000ffff", HEAD).is_err());
        assert!(append(&t.0, "00001111", &lines(&[r#"{"k":"log","l":"x"}"#])).is_err());
    }

    #[test]
    fn names_and_lines_that_are_not_the_journals_are_refused() {
        let t = Temp::new("refuse");
        for bad in [
            "",
            "0000aaa",
            "0000aaaaa",
            "0000AAAA",
            "../../etc",
            "0000aaa/",
            "0000aa.a",
        ] {
            assert!(start(&t.0, bad, HEAD).is_err(), "{bad}");
            assert!(append(&t.0, bad, &lines(&["{}"])).is_err(), "{bad}");
        }
        start(&t.0, "0000aaaa", HEAD).unwrap();
        for bad in ["", "two\nlines", "a\rb"] {
            assert!(append(&t.0, "0000aaaa", &lines(&[bad])).is_err());
        }
        assert!(append(&t.0, "0000aaaa", &["x".repeat(MAX_LINE + 1)]).is_err());
        assert!(start(&t.0, "0000bbbb", "two\nlines").is_err());
        // Nothing of the refused lines was written.
        assert_eq!(
            fs::read_to_string(t.0.join("0000aaaa.jsonl")).unwrap(),
            format!("{HEAD}\n")
        );
    }

    #[test]
    fn a_full_journal_takes_no_more() {
        let t = Temp::new("full");
        start(&t.0, "0000aaaa", HEAD).unwrap();
        let big = "x".repeat(MAX_LINE);
        let batch: Vec<String> = (0..16).map(|_| big.clone()).collect();
        let mut wrote = 0u64;
        while append(&t.0, "0000aaaa", &batch).is_ok() {
            wrote += 16;
            assert!(wrote * (MAX_LINE as u64) <= MAX_FILE);
        }
        assert!(fs::metadata(t.0.join("0000aaaa.jsonl")).unwrap().len() <= MAX_FILE);
    }

    #[test]
    fn old_finished_journals_make_room_and_unfinished_ones_stay() {
        let t = Temp::new("keep");
        start(&t.0, "00000000", HEAD).unwrap(); // unfinished, and the oldest
        for n in 1..=KEEP {
            let s = format!("{n:08x}");
            start(&t.0, &s, HEAD).unwrap();
            append(&t.0, &s, &lines(&[r#"{"k":"done","ok":true}"#])).unwrap();
        }
        let left = journals(&t.0);
        assert!(left.len() <= KEEP, "{} journals", left.len());
        assert!(t.0.join("00000000.jsonl").is_file());
        assert!(t.0.join(format!("{KEEP:08x}.jsonl")).is_file());
        assert_eq!(unfinished(&t.0).len(), 1);
    }

    #[test]
    fn other_files_in_the_folder_are_left_alone() {
        let t = Temp::new("others");
        start(&t.0, "0000aaaa", HEAD).unwrap();
        fs::write(t.0.join("notes.txt"), "mine").unwrap();
        fs::write(t.0.join("notes.jsonl"), "{}\n").unwrap();
        assert_eq!(unfinished(&t.0).len(), 1);
        assert_eq!(fs::read_to_string(t.0.join("notes.txt")).unwrap(), "mine");
    }
}
