// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Several steps in one service session, and the fetch of a report a worker left behind.
//!
//! **A plan** is the kits' one-session run (`one_session.py`): each pinned library in turn, each through the whole of
//! one step's checks ([`crate::step`]), each result read and removed before the next, and nothing after the first
//! step that is not done. The session has one guard; before each step it is pointed at that step's library
//! ([`crate::guard::Guard::point_at`]), so at any moment exactly one library can be written, once.
//!
//! The start-up loader's steps are plans: its gate is too large for one library, so an install is put part 1, put
//! part 2, then the install library; a RAM-only try is put part 1, put part 2, then the starter.
//!
//! **A fetch** sends no library at all. A starter leaves a worker running on the camera (the loader's RAM-only gate),
//! which writes its own report to the result file when it is done. A later session reads that file. It is deleted
//! from the camera only when the caller's test says it is the worker's final report; anything else is saved here and
//! left where it is, to be fetched again.
//!
//! What a step's result means is the caller's to say (the judge): this module knows the flow, not the libraries.

use crate::guard::{self, sha256_hex, status_text, Guard, Library};
use crate::service::Service;
use crate::step::{self, result_complete, Known, StepOptions, StepReport};
use crate::{auth, Error, Transport};

// ---------------------------------------------------------------- what a result says about itself

/// Facts about a result file, as the kits read them, without its content.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ResultFacts {
    /// It begins with the kits' two header lines: "readcheck 1 level N", then "euid N".
    pub header_ok: bool,
    pub level: Option<u32>,
    pub euid: Option<u32>,
    /// It ends with a correct "== done" line ([`result_complete`]).
    pub complete: bool,
    /// How many of its lines begin with "!! ": the library's own word that something is wrong.
    pub problems: usize,
}

fn number_after(line: &[u8], lead: &[u8]) -> Option<u32> {
    let digits = line.strip_prefix(lead)?;
    if digits.is_empty() || !digits.iter().all(u8::is_ascii_digit) {
        return None;
    }
    std::str::from_utf8(digits).ok()?.parse().ok()
}

pub fn result_facts(data: &[u8]) -> ResultFacts {
    let mut lines = data.split(|b| *b == b'\n');
    let level = lines
        .next()
        .and_then(|l| number_after(l, b"readcheck 1 level "));
    let euid = lines.next().and_then(|l| number_after(l, b"euid "));
    // The header is two whole lines: the second one must end, too.
    let header_ok = level.is_some() && euid.is_some() && lines.next().is_some();
    ResultFacts {
        header_ok,
        level: if header_ok { level } else { None },
        euid: if header_ok { euid } else { None },
        complete: result_complete(data),
        problems: data
            .split(|b| *b == b'\n')
            .filter(|l| l.starts_with(b"!! "))
            .count(),
    }
}

/// True when one of the result's lines is exactly `line`.
pub fn result_has_line(data: &[u8], line: &[u8]) -> bool {
    data.split(|b| *b == b'\n').any(|l| l == line)
}

/// True when one of the result's lines begins with `lead`.
pub fn result_has_line_starting(data: &[u8], lead: &[u8]) -> bool {
    data.split(|b| *b == b'\n').any(|l| l.starts_with(lead))
}

// ---------------------------------------------------------------- a plan

/// One library of a plan, under the name the session's log gives it.
#[derive(Debug, Clone)]
pub struct PlanItem {
    pub name: String,
    pub library: Library,
}

impl PlanItem {
    pub fn new(name: &str, library: Library) -> Self {
        PlanItem {
            name: name.to_string(),
            library,
        }
    }
}

/// What the caller makes of one step's result.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Verdict {
    /// Done: the next step is sent.
    Done(String),
    /// Not done, but this step may refuse (the camera was not in the state it needs): the next step is sent.
    Soft(String),
    /// Not done: nothing after it is sent.
    Stop(String),
}

/// One step of a plan, as it went.
#[derive(Debug, Clone)]
pub struct PlanStepReport {
    pub name: String,
    pub sha256: String,
    pub report: StepReport,
    pub ok: bool,
    /// The judge's words, or why the step stopped before it could be judged.
    pub text: String,
}

/// How far a plan got.
#[derive(Debug, Clone, Default)]
pub struct PlanReport {
    pub log: Vec<String>,
    pub steps: Vec<PlanStepReport>,
    /// Steps judged done.
    pub done: usize,
    /// Steps that refused and were allowed to.
    pub soft_refused: Vec<String>,
    /// The step, counted from 1, the plan stopped at. None when every step was sent and none stopped it.
    pub stopped_at: Option<usize>,
    pub stopped: Option<Error>,
}

impl PlanReport {
    /// Every step was sent, and each is done or was allowed to refuse.
    pub fn finished(&self) -> bool {
        self.stopped.is_none() && self.stopped_at.is_none()
    }

    fn say(&mut self, line: impl Into<String>) {
        self.log.push(line.into());
    }
}

/// A plan must have a step, and no name twice: a library planned twice is a mistake, and nothing is sent.
pub fn check_plan(plan: &[PlanItem]) -> Result<(), Error> {
    if plan.is_empty() {
        return Err(Error::Refused(
            "the plan has no step. Nothing was sent.".into(),
        ));
    }
    for (i, item) in plan.iter().enumerate() {
        if plan[..i].iter().any(|p| p.name == item.name) {
            return Err(Error::Refused(format!(
                "{} is planned twice. Nothing was sent.",
                item.name
            )));
        }
    }
    Ok(())
}

/// The whole plan in an open service session. `judge(n, item, report)` says what step n's result means; it is asked
/// only about a step whose result was read. Unmounts what the session mounted afterwards.
///
/// Of the options, a leftover library or an earlier result is removed (by its SHA-256) before the first step only;
/// every step's own result is deleted from the camera once it is read, except the last one's when `keep_result` is set.
pub fn run_plan(
    s: &mut Service,
    plan: &[PlanItem],
    opts: &StepOptions,
    judge: &mut dyn FnMut(usize, &PlanItem, &StepReport) -> Verdict,
) -> PlanReport {
    let mut out = PlanReport::default();
    if let Err(e) = check_plan(plan) {
        out.say(format!("Stopped: {e}"));
        out.stopped = Some(e);
        return out;
    }
    let count = plan.len();
    for (i, item) in plan.iter().enumerate() {
        let n = i + 1;
        s.guard_mut().point_at(item.library.clone());
        out.say(format!("Step {n} of {count}: {}", item.name));
        let step_opts = StepOptions {
            expect_deviceinfo: opts.expect_deviceinfo.clone(),
            remove_leftover: if i == 0 {
                opts.remove_leftover.clone()
            } else {
                None
            },
            clear_result: if i == 0 {
                opts.clear_result.clone()
            } else {
                None
            },
            keep_result: opts.keep_result && n == count,
        };
        let mut r = StepReport::default();
        let went = step::step(s, &step_opts, &mut r);
        out.log.extend(r.log.iter().map(|l| format!("  {l}")));
        let mut entry = PlanStepReport {
            name: item.name.clone(),
            sha256: item.library.sha256().to_string(),
            report: r,
            ok: false,
            text: String::new(),
        };
        if let Err(e) = went {
            // A later library that leaves no result: say what the kits say, since it is the likeliest cause.
            let hint = if n > 1 && entry.report.library_sent && entry.report.result.is_none() {
                " (the camera may not have loaded a second library in this session)"
            } else {
                ""
            };
            let why = Error::Stopped(format!(
                "step {n} ({}): {}{hint}; the steps after it were not sent",
                item.name,
                e.text()
            ));
            entry.report.stopped = Some(e);
            entry.text = "stopped in its session: see the lines above".into();
            out.steps.push(entry);
            out.say(format!("Stopped: {why}"));
            out.stopped_at = Some(n);
            out.stopped = Some(why);
            break;
        }
        let verdict = judge(n, item, &entry.report);
        let (ok, soft, text) = match verdict {
            Verdict::Done(t) => (true, false, t),
            Verdict::Soft(t) => (false, true, t),
            Verdict::Stop(t) => (false, false, t),
        };
        out.say(format!("Step {n} of {count}: {text}"));
        entry.ok = ok;
        entry.text = text.clone();
        out.steps.push(entry);
        if ok {
            out.done += 1;
        } else if soft {
            out.soft_refused.push(item.name.clone());
            out.say(format!("({} may refuse: the session goes on)", item.name));
        } else {
            let why = Error::Stopped(format!(
                "step {n} ({}): {text}; the steps after it were not sent",
                item.name
            ));
            out.say(format!("Stopped: {why}"));
            out.stopped_at = Some(n);
            out.stopped = Some(why);
            break;
        }
    }
    if out.finished() {
        let names: Vec<&str> = plan.iter().map(|p| p.name.as_str()).collect();
        out.say(format!(
            "All {count} steps in one connection: {}",
            names.join(" ")
        ));
    }
    release(s, &mut out.log);
    out
}

fn release(s: &mut Service, log: &mut Vec<String>) {
    if let Some(res) = s.release() {
        log.push(match res {
            Ok(st) => format!("Service partition unmounted: status {}", status_text(st)),
            Err(e) => format!("Unmount got no answer ({e}); the service partition may stay mounted until the camera is switched off"),
        });
    }
}

/// The whole session on a camera already in service mode: start, login, the plan, stop (always sent once the session
/// has started). A plan that cannot be one is refused before anything is sent.
pub fn run_plan_session(
    t: &mut dyn Transport,
    keys: &dyn auth::KeySource,
    plan: &[PlanItem],
    opts: &StepOptions,
    judge: &mut dyn FnMut(usize, &PlanItem, &StepReport) -> Verdict,
) -> PlanReport {
    if let Err(e) = check_plan(plan) {
        return PlanReport {
            log: vec![format!("Stopped: {e}")],
            stopped: Some(e),
            ..Default::default()
        };
    }
    auth::start(t);
    let report = match auth::authenticate(t, keys) {
        Ok(()) => {
            let mut s = Service::new(t, Guard::new(plan[0].library.clone()));
            let mut r = run_plan(&mut s, plan, opts, judge);
            r.log.insert(0, "Logged in to service mode".into());
            r
        }
        Err(e) => PlanReport {
            log: vec![format!("Login failed: {e}")],
            stopped: Some(e),
            ..Default::default()
        },
    };
    auth::stop(t);
    report
}

// ---------------------------------------------------------------- a fetch

/// What a fetch found.
#[derive(Debug, Clone, Default)]
pub struct FetchReport {
    pub log: Vec<String>,
    pub deviceinfo: Option<Vec<u8>>,
    /// A copy of the session's own library was still on the service partition, and was deleted.
    pub leftover_removed: bool,
    /// The result file, when there was one. It is always handed back, final or not.
    pub result: Option<Vec<u8>>,
    pub result_complete: bool,
    /// The caller's test took it as the worker's final report.
    pub is_final: bool,
    /// Whether the final report was deleted from the camera. None when nothing was deleted.
    pub result_cleared: Option<bool>,
    pub stopped: Option<Error>,
}

impl FetchReport {
    fn say(&mut self, line: impl Into<String>) {
        self.log.push(line.into());
    }
}

fn fetch_body(
    s: &mut Service,
    known: &Known,
    is_final: &dyn Fn(&[u8]) -> bool,
    r: &mut FetchReport,
) -> Result<(), Error> {
    // The same known-answer read as a step: a wrong answer stops before anything else is read.
    let info = s.read_file_mounting(guard::KNOWN_PATH)?.ok_or_else(|| {
        Error::Stopped("the camera returned no DeviceInfo.xml; nothing else is sent".into())
    })?;
    r.say(format!(
        "DeviceInfo.xml: {} bytes, SHA-256 {}",
        info.len(),
        sha256_hex(&info)
    ));
    let checked = step::known_answer(known, &info, "Nothing else is read.", &mut r.log);
    r.deviceinfo = Some(info);
    checked?;

    // A copy of this session's library left by a session that was cut off: delete it. Any other file is left alone.
    if let Some(left) = s.read_file(guard::LIB_PATH)? {
        let sha = sha256_hex(&left);
        if sha != s.guard().library().sha256() {
            return Err(Error::Stopped(format!(
                "the libJit.so on the camera ({} bytes, SHA-256 {sha}) is not this session's library. It is left alone, and nothing else is read.",
                left.len()
            )));
        }
        r.say(format!(
            "Deleting the library an earlier session left behind (SHA-256 {sha})"
        ));
        let mut step_log = StepReport::default();
        let gone = step::remove_library(s, &mut step_log)?;
        r.log.append(&mut step_log.log);
        if !gone {
            return Err(Error::Stopped(
                "the leftover library could not be deleted. Nothing else is read.".into(),
            ));
        }
        r.leftover_removed = true;
    }

    let Some(result) = s.read_file(guard::RESULT_PATH)? else {
        r.say("No result file on the RAM disk: the camera has restarted or been cold booted since the run, or the result was already fetched and deleted.");
        return Ok(());
    };
    r.result_complete = result_complete(&result);
    r.is_final = is_final(&result);
    let last = result
        .strip_suffix(b"\n")
        .unwrap_or(&result)
        .rsplit(|b| *b == b'\n')
        .next()
        .unwrap_or_default();
    let last: String = String::from_utf8_lossy(last).chars().take(100).collect();
    let bytes = result.len();
    let sha = sha256_hex(&result);
    r.result = Some(result);
    if !r.is_final {
        r.say(format!(
            "Result read ({bytes} bytes, SHA-256 {sha}) but it is not the worker's final result (last line: {last}). The worker is still running, or it was stopped. It is left on the camera: fetch again later."
        ));
        return Ok(());
    }
    r.say(format!(
        "Result: {bytes} bytes, SHA-256 {sha}, the worker's final result"
    ));
    let gone = step::clear_result(s)?;
    r.result_cleared = Some(gone);
    r.say(if gone {
        "Result deleted from the RAM disk (it is saved here)"
    } else {
        "!! The result could not be deleted from the RAM disk"
    });
    Ok(())
}

/// A fetch in an open service session: no library is written. `is_final(result)` says whether the result on the RAM
/// disk is the worker's final report; only then is it deleted from the camera. Unmounts what the session mounted.
pub fn fetch(s: &mut Service, known: &Known, is_final: &dyn Fn(&[u8]) -> bool) -> FetchReport {
    let mut r = FetchReport::default();
    if let Err(e) = fetch_body(s, known, is_final, &mut r) {
        r.say(format!("Stopped: {e}"));
        r.stopped = Some(e);
    }
    release(s, &mut r.log);
    r
}

/// The whole fetch session on a camera already in service mode: start, login, the fetch, stop. `library` is the
/// starter the worker was started with: it is never written, and a copy of it left on the camera is deleted.
pub fn fetch_session(
    t: &mut dyn Transport,
    keys: &dyn auth::KeySource,
    library: Library,
    known: &Known,
    is_final: &dyn Fn(&[u8]) -> bool,
) -> FetchReport {
    auth::start(t);
    let report = match auth::authenticate(t, keys) {
        Ok(()) => {
            let mut s = Service::new(t, Guard::new(library));
            let mut r = fetch(&mut s, known, is_final);
            r.log.insert(0, "Logged in to service mode".into());
            r
        }
        Err(e) => FetchReport {
            log: vec![format!("Login failed: {e}")],
            stopped: Some(e),
            ..Default::default()
        },
    };
    auth::stop(t);
    report
}
