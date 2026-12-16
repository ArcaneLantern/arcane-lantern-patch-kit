// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Several steps in one session, on the simulated camera, the kits' one-session way: each library once and in its
//! turn, nothing after a step that is not done, and a fetch that sends no library and deletes only a final report.
//!
//! The three libraries stand for the start-up loader's own plans (put part 1, put part 2, then the starter or the
//! install library). They are made-up bytes: the simulated camera loads nothing, it leaves the result each test gives.

use alpk_engine::guard::{self, sha256_hex, Guard, Library};
use alpk_engine::plan::{
    check_plan, fetch_session, result_facts, result_has_line, result_has_line_starting,
    run_plan_session, PlanItem, PlanReport, ResultFacts, Verdict,
};
use alpk_engine::service::Service;
use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
use alpk_engine::step::{Known, StepOptions, StepReport};
use alpk_engine::{auth, Error};

fn lib(seed: u32) -> Library {
    let bytes: Vec<u8> = (0..300u32).map(|i| (i * 7 + seed) as u8).collect();
    let sha = sha256_hex(&bytes);
    Library::pinned("a made-up library", bytes, &sha).unwrap()
}

/// A result as the kits' libraries write one: the two header lines, the body, the "== done" line with its own offset.
fn result(body: &str) -> Vec<u8> {
    let mut text = format!("readcheck 1 level 1\neuid 0\n{body}");
    let lead = "== done, bytes written before this line: ";
    let n = text.len() + lead.len();
    text.push_str(&format!("{lead}{n}\n"));
    text.into_bytes()
}

const NAMES: [&str; 3] = ["put1", "put2", "start"];

fn plan() -> Vec<PlanItem> {
    NAMES
        .iter()
        .enumerate()
        .map(|(i, n)| PlanItem::new(n, lib(i as u32 + 1)))
        .collect()
}

/// The simulated camera, with each library's own result: both put parts done, the starter started its worker.
fn camera() -> SimCamera {
    let mut c = SimCamera::new(0x0336, HashKind::Sha256);
    let texts = [
        "put part 1 staged\n",
        "put part 2: the whole file checked\n",
        "start SPAWNED\n",
    ];
    for (item, text) in plan().iter().zip(texts) {
        c.results
            .insert(item.library.sha256().to_string(), result(text));
    }
    c
}

/// The loader's judge: a put part must be whole and report no problem, the starter must say it started its worker.
fn loader_judge(_n: usize, item: &PlanItem, r: &StepReport) -> Verdict {
    let data = r.result.as_deref().unwrap_or_default();
    let f = result_facts(data);
    let whole = f.complete && f.header_ok;
    if item.name == "start" {
        return if whole && result_has_line(data, b"start SPAWNED") {
            Verdict::Done("the starter started its worker".into())
        } else {
            Verdict::Stop("the starter did not start its worker".into())
        };
    }
    if whole && f.problems == 0 {
        Verdict::Done(format!("{}: done", item.name))
    } else {
        Verdict::Stop(format!("{} did not finish", item.name))
    }
}

fn run(c: &mut SimCamera, plan: &[PlanItem], opts: StepOptions) -> PlanReport {
    run_plan_session(c, &TestKeys::made_up(), plan, &opts, &mut loader_judge)
}

fn count(c: &SimCamera, name: &str) -> usize {
    c.received.iter().filter(|n| **n == name).count()
}

fn stopped(r: &PlanReport) -> String {
    r.stopped
        .as_ref()
        .map(|e| e.text().to_string())
        .unwrap_or_default()
}

#[test]
fn a_plan_sends_each_library_once_in_its_turn_in_one_session() {
    let mut c = camera();
    let p = plan();
    let r = run(&mut c, &p, StepOptions::default());
    assert!(r.finished(), "{:?}", r.log);
    assert_eq!((r.done, r.stopped_at, r.steps.len()), (3, None, 3));
    assert_eq!((c.loads, count(&c, "SET_FILE2")), (3, 3));
    // One session: one start, one stop, one mount, one unmount.
    assert_eq!(c.vendor, vec![auth::START, auth::STOP]);
    assert_eq!(count(&c, "JIRITSU_MOUNT"), 2);
    assert!(!c.mounted);
    // Each step wrote its own library: the simulated camera leaves the result of the library it was given.
    for (step, item) in r.steps.iter().zip(&p) {
        assert_eq!(step.name, item.name);
        assert_eq!(step.sha256, item.library.sha256());
        assert!(step.ok);
        assert_eq!(
            step.report.result.as_ref(),
            c.results.get(item.library.sha256())
        );
        assert_eq!(step.report.library_gone, Some(true));
        assert_eq!(step.report.result_cleared, Some(true));
    }
    assert!(!c.files.contains_key(guard::LIB_PATH) && !c.files.contains_key(guard::RESULT_PATH));
    assert!(r
        .log
        .contains(&"All 3 steps in one connection: put1 put2 start".to_string()));
}

#[test]
fn nothing_is_sent_after_a_step_that_is_not_done() {
    let mut c = camera();
    let p = plan();
    // Part 2 reports a problem line: its result is whole, but the judge stops there.
    c.results.insert(
        p[1].library.sha256().to_string(),
        result("!! the staged file's SHA-256 is not the expected one\n"),
    );
    let r = run(&mut c, &p, StepOptions::default());
    assert!(!r.finished());
    assert_eq!((r.done, r.stopped_at, r.steps.len()), (1, Some(2), 2));
    assert_eq!(
        stopped(&r),
        "step 2 (put2): put2 did not finish; the steps after it were not sent"
    );
    assert_eq!(c.loads, 2, "the starter was never written");
    assert!(r.steps[0].ok && !r.steps[1].ok);
    // The session still ended cleanly: the library deleted, the result read and removed, unmounted, stopped.
    assert!(!c.files.contains_key(guard::LIB_PATH) && !c.files.contains_key(guard::RESULT_PATH));
    assert!(!c.mounted);
    assert_eq!(c.vendor, vec![auth::START, auth::STOP]);
}

#[test]
fn a_step_that_may_refuse_does_not_stop_the_plan() {
    let mut c = camera();
    let p = plan();
    let mut judge = |n: usize, item: &PlanItem, r: &StepReport| {
        if n == 1 {
            Verdict::Soft("refused: the camera is in movie mode".into())
        } else {
            loader_judge(n, item, r)
        }
    };
    let r = run_plan_session(
        &mut c,
        &TestKeys::made_up(),
        &p,
        &StepOptions::default(),
        &mut judge,
    );
    assert!(r.finished(), "{:?}", r.log);
    assert_eq!((r.done, c.loads), (2, 3));
    assert_eq!(r.soft_refused, vec!["put1".to_string()]);
    assert!(!r.steps[0].ok && r.steps[1].ok && r.steps[2].ok);
}

#[test]
fn a_plan_that_cannot_be_one_is_refused_before_anything_is_sent() {
    let twice = vec![
        PlanItem::new("put1", lib(1)),
        PlanItem::new("put2", lib(2)),
        PlanItem::new("put1", lib(3)),
    ];
    for (bad, saying) in [
        (twice, "put1 is planned twice. Nothing was sent."),
        (Vec::new(), "the plan has no step. Nothing was sent."),
    ] {
        assert_eq!(check_plan(&bad), Err(Error::Refused(saying.into())));
        let mut c = camera();
        let r = run(&mut c, &bad, StepOptions::default());
        assert_eq!(r.stopped, Some(Error::Refused(saying.into())));
        assert!(
            c.vendor.is_empty() && c.received.is_empty() && !c.in_service(),
            "not even the login"
        );
    }
    assert_eq!(check_plan(&plan()), Ok(()));
}

#[test]
fn a_later_library_that_does_not_load_stops_the_plan_and_says_the_likely_cause() {
    let mut c = camera();
    c.load_fails_from = Some(1);
    let r = run(&mut c, &plan(), StepOptions::default());
    assert_eq!((r.done, r.stopped_at, c.loads), (1, Some(2), 1));
    let why = stopped(&r);
    assert!(
        why.starts_with("step 2 (put2): no result file")
            && why.contains("(the camera may not have loaded a second library in this session)")
            && why.ends_with("; the steps after it were not sent"),
        "{why}"
    );
    assert_eq!(r.steps[1].report.write_status, Some(guard::ST_LOAD_FAILED));
    assert_eq!(
        r.steps[1].report.library_gone,
        Some(true),
        "deleted again all the same"
    );

    // The first library not loading is not that case: no such hint.
    let mut c = camera();
    c.load_fails = true;
    let r = run(&mut c, &plan(), StepOptions::default());
    assert_eq!(r.stopped_at, Some(1));
    assert!(!stopped(&r).contains("second library"), "{}", stopped(&r));
}

#[test]
fn a_cable_pulled_in_the_middle_stops_the_plan_there() {
    // Each count is a service command the camera still answers. The plan stops at whichever step that falls in, and
    // never sends a library after it.
    let mut seen = std::collections::BTreeSet::new();
    for die_after in [3usize, 14, 30, 50] {
        let mut c = camera();
        c.die_after = Some(die_after);
        let r = run(&mut c, &plan(), StepOptions::default());
        assert!(!r.finished(), "die_after {die_after}");
        let at = r.stopped_at.expect("a step");
        assert_eq!(r.steps.len(), at, "die_after {die_after}");
        assert!(
            c.loads as usize <= at,
            "die_after {die_after}: {} loads",
            c.loads
        );
        assert!(
            stopped(&r).ends_with("; the steps after it were not sent"),
            "{}",
            stopped(&r)
        );
        assert_eq!(
            c.vendor.last(),
            Some(&auth::STOP),
            "the stop request is always sent"
        );
        seen.insert(at);
    }
    assert_eq!(
        seen.into_iter().collect::<Vec<_>>(),
        vec![1, 2, 3],
        "the cuts fall in every step"
    );
}

#[test]
fn only_the_first_step_clears_what_an_earlier_session_left() {
    let old = b"an old result".to_vec();
    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), old.clone());
    let r = run(&mut c, &plan(), StepOptions::default());
    assert_eq!((r.stopped_at, c.loads), (Some(1), 0));
    assert!(stopped(&r).contains("a result file is already on the RAM disk"));

    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), old.clone());
    let r = run(
        &mut c,
        &plan(),
        StepOptions {
            clear_result: Some(sha256_hex(&old)),
            ..Default::default()
        },
    );
    assert!(r.finished(), "{:?}", r.log);
    assert!(r.steps[0].report.old_result_cleared);
    assert!(!r.steps[1].report.old_result_cleared && !r.steps[2].report.old_result_cleared);
}

#[test]
fn keep_result_keeps_the_last_steps_result_only() {
    let mut c = camera();
    let p = plan();
    let r = run(
        &mut c,
        &p,
        StepOptions {
            keep_result: true,
            ..Default::default()
        },
    );
    assert!(r.finished(), "{:?}", r.log);
    assert_eq!(r.steps[0].report.result_cleared, Some(true));
    assert_eq!(r.steps[1].report.result_cleared, Some(true));
    assert_eq!(r.steps[2].report.result_cleared, None);
    assert_eq!(
        c.files.get(guard::RESULT_PATH),
        c.results.get(p[2].library.sha256())
    );
}

#[test]
fn a_wrong_known_answer_stops_the_plan_before_any_write() {
    let mut c = camera();
    let r = run(
        &mut c,
        &plan(),
        StepOptions {
            expect_deviceinfo: Known::Bytes(b"<DeviceInfo>another</DeviceInfo>".to_vec()),
            ..Default::default()
        },
    );
    assert_eq!((r.stopped_at, c.loads), (Some(1), 0));
    assert!(stopped(&r).contains("not the expected one"));
}

#[test]
fn the_guard_is_pointed_at_one_library_at_a_time() {
    let (a, b) = (lib(1), lib(2));
    let mut c = camera();
    auth::start(&mut c);
    auth::authenticate(&mut c, &TestKeys::made_up()).unwrap();
    let mut s = Service::new(&mut c, Guard::new(a.clone()));
    let write = |s: &mut Service, lib: &Library| {
        let mut p = guard::FILE_FORM.to_vec();
        p.extend_from_slice(lib.bytes());
        s.command(guard::SET_FILE2, &p).map(|_| ())
    };

    // Pointed at a: a goes once, b never.
    s.select(guard::LIB_PATH).unwrap();
    assert!(matches!(write(&mut s, &b), Err(Error::Refused(_))));
    s.select(guard::LIB_PATH).unwrap();
    assert_eq!(write(&mut s, &a), Ok(()));
    s.select(guard::LIB_PATH).unwrap();
    assert_eq!(
        write(&mut s, &a),
        Err(Error::Refused("a second file write in one session".into()))
    );

    // Pointed at b: b goes once, a no longer.
    s.guard_mut().point_at(b.clone());
    s.select(guard::LIB_PATH).unwrap();
    assert!(matches!(write(&mut s, &a), Err(Error::Refused(_))));
    s.select(guard::LIB_PATH).unwrap();
    assert_eq!(write(&mut s, &b), Ok(()));
    s.select(guard::LIB_PATH).unwrap();
    assert!(matches!(write(&mut s, &b), Err(Error::Refused(_))));

    // A result delete that was allowed and not used does not carry over to the next library.
    s.guard_mut().allow_result_delete_once();
    s.guard_mut().point_at(a);
    s.select(guard::RESULT_PATH).unwrap();
    assert!(matches!(s.delete_selected(), Err(Error::Refused(_))));
    drop(s);
    assert_eq!(c.loads, 2);
    assert_eq!(
        c.files.get(guard::LIB_PATH).map(Vec::as_slice),
        Some(b.bytes())
    );
}

// ---------------------------------------------------------------- the fetch

const GATE: &[u8] = b"algate 1.8 build 00000000000000000000000000000000";

/// The loader's test for its worker's final report: whole, and from the gate of this build.
fn is_final(data: &[u8]) -> bool {
    result_facts(data).complete && result_has_line_starting(data, GATE)
}

fn fetch(c: &mut SimCamera) -> alpk_engine::plan::FetchReport {
    fetch_session(c, &TestKeys::made_up(), lib(3), &Known::Any, &is_final)
}

#[test]
fn a_fetch_takes_the_workers_final_report_and_sends_no_library() {
    let report = result("algate 1.8 build 00000000000000000000000000000000: started\nEND: every module of the bundle is applied\n");
    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), report.clone());
    c.files
        .insert(guard::LIB_PATH.to_vec(), lib(3).bytes().to_vec());
    let r = fetch(&mut c);
    assert!(r.stopped.is_none(), "{:?}", r.log);
    assert_eq!(r.result, Some(report));
    assert!(r.is_final && r.result_complete && r.leftover_removed);
    assert_eq!(r.result_cleared, Some(true));
    assert_eq!((c.loads, count(&c, "SET_FILE2")), (0, 0));
    assert!(!c.files.contains_key(guard::RESULT_PATH) && !c.files.contains_key(guard::LIB_PATH));
    assert_eq!(c.vendor, vec![auth::START, auth::STOP]);
}

#[test]
fn a_report_that_is_not_the_workers_final_one_is_read_and_left_in_place() {
    let cases = [
        // The starter's own result: the worker has not reported yet.
        result("al_start 1.8 build 00000000000000000000000000000000\nstart SPAWNED\n"),
        // A gate of another build.
        result("algate 1.8 build 11111111111111111111111111111111: started\nEND: every module of the bundle is applied\n"),
        // This build's gate, cut off before its last line.
        b"readcheck 1 level 1\neuid 0\nalgate 1.8 build 00000000000000000000000000000000: started\n".to_vec(),
    ];
    for report in cases {
        let mut c = camera();
        c.files.insert(guard::RESULT_PATH.to_vec(), report.clone());
        let r = fetch(&mut c);
        assert!(r.stopped.is_none(), "{:?}", r.log);
        assert_eq!(r.result.as_ref(), Some(&report));
        assert!(!r.is_final);
        assert_eq!(r.result_cleared, None);
        assert_eq!((c.loads, count(&c, "FILE_DELETE2")), (0, 0));
        assert_eq!(
            c.files.get(guard::RESULT_PATH),
            Some(&report),
            "left on the camera"
        );
        assert!(r.log.iter().any(|l| l.contains("fetch again later")));
    }
}

#[test]
fn a_fetch_with_no_result_deletes_nothing_and_sends_nothing() {
    let mut c = camera();
    let r = fetch(&mut c);
    assert!(r.stopped.is_none(), "{:?}", r.log);
    assert_eq!(
        (r.result, r.is_final, r.result_cleared),
        (None, false, None)
    );
    assert_eq!((c.loads, count(&c, "FILE_DELETE2")), (0, 0));
    assert!(r
        .log
        .iter()
        .any(|l| l.starts_with("No result file on the RAM disk")));
}

#[test]
fn a_fetch_leaves_a_library_that_is_not_its_own_alone_and_reads_nothing_more() {
    let report = result("algate 1.8 build 00000000000000000000000000000000: started\n");
    let mut c = camera();
    c.files.insert(guard::RESULT_PATH.to_vec(), report.clone());
    c.files
        .insert(guard::LIB_PATH.to_vec(), b"someone else's library".to_vec());
    let r = fetch(&mut c);
    let why = r
        .stopped
        .as_ref()
        .map(|e| e.text().to_string())
        .unwrap_or_default();
    assert!(
        why.contains("is not this session's library. It is left alone"),
        "{why}"
    );
    assert_eq!(r.result, None);
    assert_eq!(count(&c, "FILE_DELETE2"), 0);
    assert!(c.files.contains_key(guard::LIB_PATH) && c.files.contains_key(guard::RESULT_PATH));
    assert_eq!(c.vendor.last(), Some(&auth::STOP));
}

#[test]
fn a_fetch_with_a_wrong_known_answer_reads_no_result() {
    let mut c = camera();
    c.files
        .insert(guard::RESULT_PATH.to_vec(), result("anything\n"));
    let r = fetch_session(
        &mut c,
        &TestKeys::made_up(),
        lib(3),
        &Known::Bytes(b"<DeviceInfo>another</DeviceInfo>".to_vec()),
        &is_final,
    );
    assert!(r.stopped.is_some() && r.result.is_none());
    assert!(c.files.contains_key(guard::RESULT_PATH));
}

// ---------------------------------------------------------------- what a result says about itself

#[test]
fn a_results_facts_are_read_as_the_kits_read_them() {
    let good = result("one line\n");
    assert_eq!(
        result_facts(&good),
        ResultFacts {
            header_ok: true,
            level: Some(1),
            euid: Some(0),
            complete: true,
            problems: 0
        }
    );
    let f = result_facts(&result(
        "!! first\nfine\n!! second\n  !! not at the start of a line\n",
    ));
    assert_eq!((f.problems, f.complete, f.header_ok), (2, true, true));

    // No header: a developer's own library, or a file cut short.
    for bad in [
        &b"devhelper 1\n== done, bytes written before this line: 53\n"[..],
        b"readcheck 1 level x\neuid 0\n",
        b"readcheck 1 level 1\neuid\n",
        b"readcheck 1 level 1\neuid 0",
        b"readcheck 2 level 1\neuid 0\n",
        b"",
    ] {
        let f = result_facts(bad);
        assert_eq!(
            (f.header_ok, f.level, f.euid),
            (false, None, None),
            "{bad:?}"
        );
    }
    let level9 = result_facts(b"readcheck 1 level 19\neuid 1000\nrest\n");
    assert_eq!(
        (level9.header_ok, level9.level, level9.euid, level9.complete),
        (true, Some(19), Some(1000), false)
    );

    assert!(result_has_line(&good, b"one line"));
    assert!(!result_has_line(&good, b"one"));
    assert!(result_has_line_starting(&good, b"one"));
    assert!(!result_has_line_starting(&good, b"line"));
}
