// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! alpk-dev: run your own helper library on a camera the way the Arcane Lantern kits run theirs, through the same guard.
//!
//! The library is pinned by the SHA-256 you give, and the guard lets nothing leave but the kits' five service commands:
//! the library is written once, onto its own path, then always deleted again. Try it offline first (`check`), on the
//! simulated camera, then on your camera (`run`). Several libraries in one session: `plan` (and `plan --sim`).

use alpk_engine::guard::{sha256_hex, status_text, Library};
use alpk_engine::plan::{
    fetch_session, result_facts, result_has_line, result_has_line_starting, run_plan_session,
    FetchReport, PlanItem, PlanReport, Verdict,
};
use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
use alpk_engine::step::{run_session, Known, StepOptions, StepReport};
use alpk_engine::usb::{self, Access, Mode};
use alpk_engine::{Error, BUILD_ID, VERSION};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Duration;

const HELP: &str = "\
alpk-dev: run your own helper library on a camera the way the Arcane Lantern kits run theirs.

  alpk-dev probe
      List the Sony cameras connected and how each would be reached. Sends nothing.

  alpk-dev identify
      Ask the one connected camera its model, read-only: in Mass Storage, Sony's model query (the model only); in
      PC Remote, PTP's GetDeviceInfo (model and firmware; on Windows through Windows' own camera driver). Changes
      nothing on the camera. The serial number is not read.

  alpk-dev check LIB --sha256 HEX [--result FILE]
      Offline: pin the library, then run the whole step on the simulated camera (made-up keys) and print every
      packet. FILE is what the simulated library leaves as its result. Sends nothing to any device.

  alpk-dev run LIB --sha256 HEX --pmca-constants FILE [options]
      Run the library once on the connected camera (Mass Storage or service mode):
      the camera is switched to service mode, logged in, checked, the library written and loaded, deleted again,
      and its result read and saved. You are asked to type RUN first.
        --pmca-constants FILE     Sony-PMCA-RE's pmca/usb/constants.py (every kit has it under
                                  windows/tools/third_party/sony-pmca-re/): the login keys are read from it
        --expect-deviceinfo FILE  stop unless the camera's DeviceInfo.xml is exactly this file: the known answer of the
                                  service mode (the same file on every body and firmware read so far, so it does not tell
                                  bodies apart)
        --remove-leftover HEX     delete a library an earlier session left behind, only if it has this SHA-256
        --clear-result HEX        delete an earlier result on the RAM disk, only if it has this SHA-256
        --keep-result             leave this run's result on the RAM disk
        --out DIR                 where to save the result and the report (default: alpk-dev-runs/<time>)
        --yes                     do not ask

  alpk-dev plan PLAN.json --pmca-constants FILE [options]
      Several libraries in ONE session, the kits' one-session way: each written, loaded, deleted and its result read
      and removed before the next; nothing is sent after a step that is not done. The plan file:
        {\"steps\": [{\"name\": \"status\", \"library\": \"libJit_alstat.so\", \"sha256\": \"<hex>\",
                    \"done\": {\"complete\": true, \"header\": true, \"no_problems\": true,
                             \"line\": \"an exact line\", \"line_starting\": \"the start of a line\"},
                    \"may_refuse\": false}]}
      Library paths are taken from the plan file's folder. \"done\" says what makes a step's result count as done (by
      default: complete). A step with \"may_refuse\" true that is not done does not stop the plan. Takes the same
      options as run (--expect-deviceinfo, --remove-leftover and --clear-result for the first step, --keep-result for
      the last, --out, --yes).
        --sim                     the whole plan on the simulated camera instead (made-up keys); sends nothing. A
                                  step may name \"sim_result\": a file whose bytes its library leaves as its result.

  alpk-dev fetch LIB --sha256 HEX --pmca-constants FILE --final-line-starting TEXT [options]
      Read the report a worker left on the camera (the start-up loader's RAM-only gate, say) in a session that writes
      no library. LIB is the starter the worker came from: never written; a copy of it left on the camera is deleted.
      The report is deleted from the camera only when it is final: complete, and one of its lines starts with TEXT.
      Options: --expect-deviceinfo, --out, --yes.

  alpk-dev driver status|install|replace|restore      (Windows)
      The camera's USB driver: what is bound now; install WinUSB for the connected camera (only when it has no
      usable driver: a camera Zadig set up is used as it is); replace Zadig's driver on the connected camera with
      WinUSB (kits that use Zadig's driver can't reach the camera until restore); restore the drivers it had before
      (Zadig's, if it is still on this PC, otherwise Windows' own).

The library: the camera loads /tmp/jiritsu/libJit.so with dlopen right after writing it, so its constructor runs once
inside the camera's service process. It should write its report to /tmp_wbshd/readcheck_result.txt, ending with the
line \"== done, bytes written before this line: N\". crates/engine/examples/helper/ has a template.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.";

struct Args {
    list: Vec<String>,
}

impl Args {
    fn flag(&self, name: &str) -> bool {
        self.list.iter().any(|a| a == name)
    }
    fn value(&self, name: &str) -> Option<String> {
        self.list
            .iter()
            .position(|a| a == name)
            .and_then(|i| self.list.get(i + 1))
            .cloned()
    }
    fn positional(&self, n: usize) -> Option<String> {
        let mut skip = false;
        let mut seen = 0;
        for a in &self.list {
            if skip {
                skip = false;
                continue;
            }
            if a.starts_with("--") {
                skip = !matches!(a.as_str(), "--keep-result" | "--yes" | "--sim");
                continue;
            }
            if seen == n {
                return Some(a.clone());
            }
            seen += 1;
        }
        None
    }
}

fn fail(e: impl std::fmt::Display) -> ExitCode {
    eprintln!("alpk-dev: {e}");
    ExitCode::FAILURE
}

fn read(path: &str) -> Result<Vec<u8>, Error> {
    std::fs::read(path).map_err(|e| Error::Refused(format!("{path}: {e}")))
}

fn library(a: &Args) -> Result<Library, Error> {
    let path = a
        .positional(1)
        .ok_or_else(|| Error::Refused("name the library file".into()))?;
    let sha = a.value("--sha256").ok_or_else(|| {
        Error::Refused("give the library's SHA-256 with --sha256 (it pins the exact build)".into())
    })?;
    let name = Path::new(&path)
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or(path.clone());
    Library::pinned(&name, read(&path)?, &sha)
}

fn print_report(r: &StepReport) {
    for line in &r.log {
        println!("  {line}");
    }
}

fn cmd_probe() -> ExitCode {
    match usb::find_cameras() {
        Ok(f) if f.is_empty() => {
            println!("no Sony camera in Mass Storage or service mode is connected")
        }
        Ok(f) => f.iter().for_each(|x| println!("  {}", x.describe())),
        Err(e) => return fail(e),
    }
    for b in usb::find_between().unwrap_or_default() {
        println!("  {}: {}", b.describe(), usb::BETWEEN_ADVICE);
    }
    ExitCode::SUCCESS
}

fn cmd_identify() -> ExitCode {
    match usb::identify() {
        Ok(id) => {
            for line in &id.log {
                println!("  {line}");
            }
            let route = match id.route {
                usb::Route::MassStorage => "Mass Storage model query",
                usb::Route::Ptp => "PTP GetDeviceInfo",
                usb::Route::Windows => "Windows' camera driver (PTP)",
            };
            println!("camera {:04x}:{:04x}, by {route}", id.usb_id.0, id.usb_id.1);
            println!("  model:    {}", id.model);
            println!(
                "  firmware: {}",
                id.firmware
                    .as_deref()
                    .unwrap_or("not in this answer (PC Remote mode gives it)")
            );
            ExitCode::SUCCESS
        }
        Err(e) => fail(e),
    }
}

fn cmd_check(a: &Args) -> ExitCode {
    let lib = match library(a) {
        Ok(l) => l,
        Err(e) => return fail(e),
    };
    println!(
        "library: {} bytes, SHA-256 {} (pinned)",
        lib.bytes().len(),
        lib.sha256()
    );
    let mut cam = SimCamera::new(0x0336, HashKind::Sha256);
    if let Some(f) = a.value("--result") {
        match read(&f) {
            Ok(b) => cam.result_text = b,
            Err(e) => return fail(e),
        }
    } else {
        cam.result_text =
            b"devhelper 1\nsimulated\n== done, bytes written before this line: 63\n".to_vec();
    }
    let r = run_session(&mut cam, &TestKeys::made_up(), lib, &StepOptions::default());
    println!("on the simulated camera:");
    print_report(&r);
    println!(
        "packets the camera received, in order: {}",
        cam.received.join(", ")
    );
    println!("Nothing was sent to any device.");
    if r.stopped.is_some() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}

fn confirm(what: &str) -> bool {
    print!("{what}\nType RUN to go on, anything else to stop: ");
    let _ = std::io::stdout().flush();
    let mut line = String::new();
    std::io::stdin().read_line(&mut line).is_ok() && line.trim() == "RUN"
}

fn needs_driver(f: &usb::Found) -> Option<String> {
    match &f.access {
        Access::NeedsDriver { driver } => Some(format!(
            "{:04x}:{:04x} has Windows' {driver} driver. Run `alpk-dev driver install` with the camera connected, then try again. Nothing was sent.",
            f.vid, f.pid
        )),
        _ => None,
    }
}

fn save(dir: &Path, r: &StepReport, lib: &str) -> std::io::Result<()> {
    std::fs::create_dir_all(dir)?;
    let mut rep = format!("alpk-dev {VERSION} (engine build {BUILD_ID})\nlibrary: {lib}\n");
    rep += &format!(
        "stopped: {}\nlibrary sent: {}\nwrite status: {}\nlibrary gone afterwards: {:?}\nresult: {}\nresult complete: {}\nresult cleared from the camera: {:?}\n\n",
        r.stopped.as_ref().map(|e| e.to_string()).unwrap_or_else(|| "no".into()),
        r.library_sent,
        status_text(r.write_status),
        r.library_gone,
        r.result.as_ref().map(|b| format!("{} bytes, SHA-256 {}", b.len(), sha256_hex(b))).unwrap_or_else(|| "none".into()),
        r.result_complete,
        r.result_cleared
    );
    for line in &r.log {
        rep += line;
        rep.push('\n');
    }
    std::fs::write(dir.join("report.txt"), rep)?;
    if let Some(b) = &r.result {
        std::fs::write(dir.join("readcheck_result.txt"), b)?;
    }
    if let Some(b) = &r.deviceinfo {
        std::fs::write(dir.join("DeviceInfo.xml"), b)?;
    }
    Ok(())
}

fn login_keys(a: &Args) -> Result<alpk_engine::keys::PmcaKeys, Error> {
    match a.value("--pmca-constants") {
        Some(p) => alpk_engine::keys::PmcaKeys::from_file(Path::new(&p)),
        None => Err(Error::Refused("give Sony-PMCA-RE's constants.py with --pmca-constants (the login keys are read from it)".into())),
    }
}

fn step_options(a: &Args) -> Result<StepOptions, Error> {
    let mut opts = StepOptions {
        remove_leftover: a.value("--remove-leftover"),
        clear_result: a.value("--clear-result"),
        keep_result: a.flag("--keep-result"),
        ..Default::default()
    };
    if let Some(f) = a.value("--expect-deviceinfo") {
        opts.expect_deviceinfo = Known::Bytes(read(&f)?);
    }
    Ok(opts)
}

/// The one connected camera, switched to service mode and opened, after the person typed RUN (unless --yes).
fn open_camera(
    a: &Args,
    lines: &[String],
    warning: &str,
) -> Result<Box<dyn alpk_engine::Transport>, Error> {
    let found = usb::the_camera()?;
    if let Some(m) = needs_driver(&found) {
        return Err(Error::Refused(m));
    }
    println!("camera: {}", found.describe());
    for l in lines {
        println!("{l}");
    }
    if !a.flag("--yes") && !confirm(warning) {
        return Err(Error::Refused("stopped; nothing was sent".into()));
    }
    let service = if found.mode == Mode::MassStorage {
        println!("Switching the camera to service mode");
        let who = usb::open(&found).and_then(|mut t| {
            usb::msc::identify_or_reset(t.as_mut(), &mut |line| println!("  {line}"))?;
            usb::switch_to_service(t.as_mut())
        })?;
        println!("  {} {} in Mass Storage mode", who.vendor, who.product);
        usb::wait_for_service(Duration::from_secs(10))?
    } else {
        found
    };
    if let Some(m) = needs_driver(&service) {
        return Err(Error::Refused(m));
    }
    usb::open(&service)
}

fn out_dir(a: &Args) -> PathBuf {
    a.value("--out").map(PathBuf::from).unwrap_or_else(|| {
        let secs = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        PathBuf::from("alpk-dev-runs").join(secs.to_string())
    })
}

fn cmd_run(a: &Args) -> ExitCode {
    let lib = match library(a) {
        Ok(l) => l,
        Err(e) => return fail(e),
    };
    let (keys, opts) = match (login_keys(a), step_options(a)) {
        (Ok(k), Ok(o)) => (k, o),
        (Err(e), _) | (_, Err(e)) => return fail(e),
    };
    let lib_line = format!("{} bytes, SHA-256 {}", lib.bytes().len(), lib.sha256());
    let mut t = match open_camera(
        a,
        &[format!("library: {lib_line}")],
        "This writes the library into the camera's service partition; the camera loads it and runs its constructor once.\nIt changes whatever your library changes. A cold boot (battery out for 10 seconds) undoes memory changes.",
    ) {
        Ok(t) => t,
        Err(e) => return fail(e),
    };
    let r = run_session(t.as_mut(), &keys, lib, &opts);
    print_report(&r);
    let dir = out_dir(a);
    match save(&dir, &r, &lib_line) {
        Ok(()) => println!("saved in {}", dir.display()),
        Err(e) => eprintln!("alpk-dev: saving the report in {}: {e}", dir.display()),
    }
    if r.stopped.is_some() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}

// ---------------------------------------------------------------- several libraries in one session

/// What makes one step of a plan done, from its result.
#[derive(Debug, Clone, Default)]
struct Done {
    complete: bool,
    header: bool,
    no_problems: bool,
    line: Option<String>,
    line_starting: Option<String>,
}

impl Done {
    fn judge(&self, result: &[u8]) -> Result<(), String> {
        let f = result_facts(result);
        let mut wrong = Vec::new();
        if self.complete && !f.complete {
            wrong.push("the result is not complete".to_string());
        }
        if self.header && !f.header_ok {
            wrong.push("the result's header is not the kits'".to_string());
        }
        if self.no_problems && f.problems > 0 {
            wrong.push(format!("the result has {} problem line(s)", f.problems));
        }
        if let Some(l) = &self.line {
            if !result_has_line(result, l.as_bytes()) {
                wrong.push(format!("no line {l:?}"));
            }
        }
        if let Some(l) = &self.line_starting {
            if !result_has_line_starting(result, l.as_bytes()) {
                wrong.push(format!("no line starting {l:?}"));
            }
        }
        if wrong.is_empty() {
            Ok(())
        } else {
            Err(wrong.join("; "))
        }
    }
}

struct PlanStep {
    item: PlanItem,
    done: Done,
    may_refuse: bool,
    sim_result: Option<Vec<u8>>,
}

fn plan_file(path: &str) -> Result<Vec<PlanStep>, Error> {
    let bad = |m: String| Error::Refused(format!("{path}: {m}"));
    let text = std::fs::read_to_string(path).map_err(|e| bad(e.to_string()))?;
    let v: serde_json::Value = serde_json::from_str(&text).map_err(|e| bad(e.to_string()))?;
    let base = Path::new(path).parent().unwrap_or(Path::new("."));
    let steps = v["steps"]
        .as_array()
        .ok_or_else(|| bad("\"steps\" must be a list".into()))?;
    let mut out = Vec::new();
    for (i, s) in steps.iter().enumerate() {
        let field = |k: &str| -> Result<String, Error> {
            s[k].as_str()
                .map(str::to_string)
                .ok_or_else(|| bad(format!("step {}: \"{k}\" must be text", i + 1)))
        };
        let name = field("name")?;
        let file = base.join(field("library")?);
        let bytes = std::fs::read(&file).map_err(|e| bad(format!("{}: {e}", file.display())))?;
        let library = Library::pinned(&name, bytes, &field("sha256")?)?;
        let d = &s["done"];
        let flag = |k: &str, default: bool| {
            d.get(k)
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(default)
        };
        let text_of = |k: &str| {
            d.get(k)
                .and_then(serde_json::Value::as_str)
                .map(str::to_string)
        };
        let done = Done {
            complete: flag("complete", true),
            header: flag("header", false),
            no_problems: flag("no_problems", false),
            line: text_of("line"),
            line_starting: text_of("line_starting"),
        };
        let sim_result = match s.get("sim_result").and_then(serde_json::Value::as_str) {
            Some(f) => Some(std::fs::read(base.join(f)).map_err(|e| bad(format!("{f}: {e}")))?),
            None => None,
        };
        out.push(PlanStep {
            item: PlanItem::new(&name, library),
            done,
            may_refuse: s
                .get("may_refuse")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false),
            sim_result,
        });
    }
    Ok(out)
}

fn save_plan(dir: &Path, r: &PlanReport) -> std::io::Result<()> {
    std::fs::create_dir_all(dir)?;
    let mut rep = format!(
        "alpk-dev {VERSION} (engine build {BUILD_ID}): a plan of {} step(s)\nfinished: {}\nstopped: {}\ndone: {}\n\n",
        r.steps.len(),
        r.finished(),
        r.stopped.as_ref().map(|e| e.to_string()).unwrap_or_else(|| "no".into()),
        r.done
    );
    for line in &r.log {
        rep += line;
        rep.push('\n');
    }
    std::fs::write(dir.join("report.txt"), rep)?;
    for s in &r.steps {
        if let Some(b) = &s.report.result {
            std::fs::write(dir.join(format!("{}_readcheck_result.txt", s.name)), b)?;
        }
        if let Some(b) = &s.report.deviceinfo {
            std::fs::write(dir.join("DeviceInfo.xml"), b)?;
        }
    }
    Ok(())
}

fn cmd_plan(a: &Args) -> ExitCode {
    let Some(path) = a.positional(1) else {
        return fail("name the plan file");
    };
    let steps = match plan_file(&path) {
        Ok(s) => s,
        Err(e) => return fail(e),
    };
    let opts = match step_options(a) {
        Ok(o) => o,
        Err(e) => return fail(e),
    };
    let items: Vec<PlanItem> = steps.iter().map(|s| s.item.clone()).collect();
    let mut judge = |_n: usize, item: &PlanItem, r: &StepReport| -> Verdict {
        let step = steps
            .iter()
            .find(|s| s.item.name == item.name)
            .expect("a step of the plan");
        match step.done.judge(r.result.as_deref().unwrap_or_default()) {
            Ok(()) => Verdict::Done(format!("{}: done", item.name)),
            Err(why) if step.may_refuse => {
                Verdict::Soft(format!("{}: not done ({why})", item.name))
            }
            Err(why) => Verdict::Stop(format!("{}: not done ({why})", item.name)),
        }
    };
    let lines: Vec<String> = steps
        .iter()
        .enumerate()
        .map(|(i, s)| {
            format!(
                "step {}: {} ({} bytes, SHA-256 {})",
                i + 1,
                s.item.name,
                s.item.library.bytes().len(),
                s.item.library.sha256()
            )
        })
        .collect();
    let r = if a.flag("--sim") {
        let mut cam = SimCamera::new(0x0336, HashKind::Sha256);
        for s in &steps {
            if let Some(b) = &s.sim_result {
                cam.results
                    .insert(s.item.library.sha256().to_string(), b.clone());
            }
        }
        cam.result_text = b"simulated\n== done, bytes written before this line: 51\n".to_vec();
        for l in &lines {
            println!("{l}");
        }
        let r = run_plan_session(&mut cam, &TestKeys::made_up(), &items, &opts, &mut judge);
        for line in &r.log {
            println!("  {line}");
        }
        println!(
            "packets the camera received, in order: {}",
            cam.received.join(", ")
        );
        println!("On the simulated camera: nothing was sent to any device.");
        r
    } else {
        let keys = match login_keys(a) {
            Ok(k) => k,
            Err(e) => return fail(e),
        };
        let mut t = match open_camera(
            a,
            &lines,
            "This writes each library in turn into the camera's service partition; the camera loads each and runs its constructor once.\nThey change whatever they change. A cold boot (battery out for 10 seconds) undoes memory changes.",
        ) {
            Ok(t) => t,
            Err(e) => return fail(e),
        };
        let r = run_plan_session(t.as_mut(), &keys, &items, &opts, &mut judge);
        for line in &r.log {
            println!("  {line}");
        }
        let dir = out_dir(a);
        match save_plan(&dir, &r) {
            Ok(()) => println!("saved in {}", dir.display()),
            Err(e) => eprintln!("alpk-dev: saving the report in {}: {e}", dir.display()),
        }
        r
    };
    if r.finished() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

fn save_fetch(dir: &Path, r: &FetchReport) -> std::io::Result<()> {
    std::fs::create_dir_all(dir)?;
    let mut rep = format!(
        "alpk-dev {VERSION} (engine build {BUILD_ID}): a fetch\nstopped: {}\nresult: {}\nfinal: {}\nresult cleared from the camera: {:?}\n\n",
        r.stopped.as_ref().map(|e| e.to_string()).unwrap_or_else(|| "no".into()),
        r.result.as_ref().map(|b| format!("{} bytes, SHA-256 {}", b.len(), sha256_hex(b))).unwrap_or_else(|| "none".into()),
        r.is_final,
        r.result_cleared
    );
    for line in &r.log {
        rep += line;
        rep.push('\n');
    }
    std::fs::write(dir.join("report.txt"), rep)?;
    if let Some(b) = &r.result {
        std::fs::write(dir.join("readcheck_result.txt"), b)?;
    }
    if let Some(b) = &r.deviceinfo {
        std::fs::write(dir.join("DeviceInfo.xml"), b)?;
    }
    Ok(())
}

fn cmd_fetch(a: &Args) -> ExitCode {
    let lib = match library(a) {
        Ok(l) => l,
        Err(e) => return fail(e),
    };
    let Some(lead) = a.value("--final-line-starting") else {
        return fail(
            "give --final-line-starting: the start of a line only the worker's final report has",
        );
    };
    let (keys, opts) = match (login_keys(a), step_options(a)) {
        (Ok(k), Ok(o)) => (k, o),
        (Err(e), _) | (_, Err(e)) => return fail(e),
    };
    let mut t = match open_camera(
        a,
        &[format!("starter (never written): {} bytes, SHA-256 {}", lib.bytes().len(), lib.sha256())],
        "This writes no library: it reads the report a worker left on the camera, and deletes it only if it is final.",
    ) {
        Ok(t) => t,
        Err(e) => return fail(e),
    };
    let is_final =
        |d: &[u8]| result_facts(d).complete && result_has_line_starting(d, lead.as_bytes());
    let r = fetch_session(t.as_mut(), &keys, lib, &opts.expect_deviceinfo, &is_final);
    for line in &r.log {
        println!("  {line}");
    }
    let dir = out_dir(a);
    match save_fetch(&dir, &r) {
        Ok(()) => println!("saved in {}", dir.display()),
        Err(e) => eprintln!("alpk-dev: saving the report in {}: {e}", dir.display()),
    }
    if r.stopped.is_some() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}

#[cfg(windows)]
fn cmd_driver(a: &Args) -> ExitCode {
    use alpk_engine::usb::winsetup::*;
    // The elevated copy: make the change and leave the report for the copy that asked.
    if let Some(parsed) = a
        .value("--elevated-report")
        .and_then(|_| DriverStep::parse(&a.list, "driver"))
    {
        let (step, report) = match parsed {
            Ok(x) => x,
            Err(e) => return fail(e),
        };
        let (ok, text) = run_step(step);
        return match write_report(&report, &text) {
            Ok(()) if ok => ExitCode::SUCCESS,
            Ok(()) => ExitCode::FAILURE,
            Err(e) => fail(e),
        };
    }
    let what = a.positional(1).unwrap_or_else(|| "status".into());
    let step = match what.as_str() {
        "status" => {
            match usb::find_cameras() {
                Ok(c) => c.iter().for_each(|c| println!("  {}", c.describe())),
                Err(e) => return fail(e),
            }
            return match installed_packages() {
                Ok(p) => {
                    println!("our driver packages: {p:?}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            };
        }
        "install" => match a.value("--pid").map(|p| p.parse::<u16>()) {
            Some(Ok(pid)) => DriverStep::Install { pid },
            Some(Err(_)) => return fail("--pid takes the camera's Mass Storage product id"),
            None => {
                // Find the camera here, so the change is made for exactly its ids.
                let cams = match usb::find_cameras() {
                    Ok(c) => c,
                    Err(e) => return fail(e),
                };
                let Some(msc) = cams.iter().find(|c| c.mode == Mode::MassStorage) else {
                    return fail("connect the camera in Mass Storage mode (MENU > Network > USB Connection Mode) and try again");
                };
                if needs_driver(msc).is_none() {
                    return fail(format!(
                        "{} is already usable; nothing to install",
                        msc.describe()
                    ));
                }
                DriverStep::Install { pid: msc.pid }
            }
        },
        "replace" => match a.value("--pid").map(|p| p.parse::<u16>()) {
            Some(Ok(pid)) => DriverStep::Replace { pid },
            Some(Err(_)) => return fail("--pid takes the camera's Mass Storage product id"),
            None => {
                let cams = match usb::find_cameras() {
                    Ok(c) => c,
                    Err(e) => return fail(e),
                };
                let msc: Vec<_> = cams
                    .iter()
                    .filter(|c| c.mode == Mode::MassStorage)
                    .collect();
                match msc.as_slice() {
                    [one] if one.access == Access::Libusb0 => DriverStep::Replace { pid: one.pid },
                    [one] => {
                        return fail(format!(
                            "{} doesn't have Zadig's driver; nothing to replace",
                            one.describe()
                        ))
                    }
                    [] => return fail("connect the camera in Mass Storage mode (MENU > Network > USB Connection Mode) and try again"),
                    _ => return fail("more than one Sony camera is connected; leave only one plugged in"),
                }
            }
        },
        "restore" => DriverStep::Restore,
        other => return fail(format!("unknown driver command {other}")),
    };
    let (ok, text) = if is_admin() {
        run_step(step)
    } else {
        println!("asking Windows for administrator rights ...");
        let exe = match std::env::current_exe() {
            Ok(e) => e,
            Err(e) => return fail(format!("finding this program: {e}")),
        };
        match ask_elevated(&exe, "driver", step) {
            Ok(r) => r,
            Err(e) => return fail(e),
        }
    };
    print!("{text}");
    if ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

#[cfg(not(windows))]
fn cmd_driver(_: &Args) -> ExitCode {
    println!("No driver is needed on this system.");
    ExitCode::SUCCESS
}

fn main() -> ExitCode {
    let a = Args {
        list: std::env::args().skip(1).collect(),
    };
    if a.value("--elevated-report").is_none() {
        println!("alpk-dev {VERSION} (engine build {BUILD_ID}) - Copyright (C) 2026 Arcane Lantern, https://github.com/ArcaneLantern");
    }
    match a.positional(0).as_deref() {
        Some("probe") => cmd_probe(),
        Some("identify") => cmd_identify(),
        Some("check") => cmd_check(&a),
        Some("run") => cmd_run(&a),
        Some("plan") => cmd_plan(&a),
        Some("fetch") => cmd_fetch(&a),
        Some("driver") => cmd_driver(&a),
        _ => {
            println!("\n{HELP}");
            ExitCode::SUCCESS
        }
    }
}
