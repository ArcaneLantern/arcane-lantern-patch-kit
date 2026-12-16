// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Whole sessions on the simulated camera: login, the kit's step order, and the ways it must stop.

use alpk_engine::auth;
use alpk_engine::guard::{self, sha256_hex, Guard, Library};
use alpk_engine::service::Service;
use alpk_engine::sim::{HashKind, SimCamera, TestKeys};
use alpk_engine::{Error, Transport};

fn lib() -> Library {
    let bytes: Vec<u8> = (0..300u32).map(|i| (i * 7 + 3) as u8).collect();
    let sha = sha256_hex(&bytes);
    Library::pinned("test library", bytes, &sha).unwrap()
}

/// One step as the kit runs it: the first read mounts if needed, the library is written, its result read, both removed.
fn one_step(s: &mut Service) -> Result<Vec<u8>, Error> {
    s.read_file_mounting(guard::KNOWN_PATH)?
        .ok_or_else(|| Error::Stopped("no DeviceInfo.xml".into()))?;
    s.select(guard::LIB_PATH)?;
    let st = s.write_library()?;
    if st != Some(guard::ST_OK) {
        return Err(Error::Stopped(format!("write: {}", guard::status_text(st))));
    }
    let result = s
        .read_file(guard::RESULT_PATH)?
        .ok_or_else(|| Error::Stopped("no result".into()))?;
    s.guard_mut().allow_result_delete_once();
    s.select(guard::RESULT_PATH)?;
    s.delete_selected()?;
    s.select(guard::LIB_PATH)?;
    s.delete_selected()?;
    Ok(result)
}

#[test]
fn login_then_one_step_on_every_kind_of_camera() {
    for (pid, hash) in [
        (0x0336, HashKind::Sha1),
        (0x0336, HashKind::Sha256),
        (0x02A9, HashKind::Sha1),
        (0x02A9, HashKind::Sha256),
    ] {
        let mut cam = SimCamera::new(pid, hash);
        auth::start(&mut cam);
        auth::authenticate(&mut cam, &TestKeys::made_up()).unwrap();
        assert!(cam.in_service());
        let result = {
            let mut s = Service::new(&mut cam, Guard::new(lib()));
            let r = one_step(&mut s).unwrap();
            assert!(s.release().unwrap().is_ok());
            r
        };
        auth::stop(&mut cam);
        assert_eq!(result, b"done\n");
        assert_eq!(cam.vendor, vec![auth::START, auth::STOP]);
        assert_eq!(
            cam.received,
            vec![
                "SET_FILE_PATH",
                "GET_FILE2",
                "JIRITSU_MOUNT",
                "SET_FILE_PATH",
                "GET_FILE2",
                "SET_FILE_PATH",
                "SET_FILE2",
                "SET_FILE_PATH",
                "GET_FILE2",
                "SET_FILE_PATH",
                "FILE_DELETE2",
                "SET_FILE_PATH",
                "FILE_DELETE2",
                "JIRITSU_MOUNT"
            ]
        );
        assert!(
            !cam.files.contains_key(guard::LIB_PATH) && !cam.files.contains_key(guard::RESULT_PATH)
        );
        assert!(!cam.mounted);
    }
}

#[test]
fn wrong_keys_fail_the_login_and_nothing_else_is_sent() {
    let mut cam = SimCamera::new(0x0336, HashKind::Sha256);
    let mut keys = TestKeys::made_up();
    keys.sha256[1][0] ^= 1;
    auth::start(&mut cam);
    let got = auth::authenticate(&mut cam, &keys);
    assert_eq!(got, Err(Error::Camera("Invalid response: 0".into())));
    assert!(!cam.in_service());
    assert!(cam.received.is_empty());
}

#[test]
fn a_camera_that_goes_away_stops_the_session() {
    let mut cam = SimCamera::new(0x0336, HashKind::Sha1);
    auth::authenticate(&mut cam, &TestKeys::made_up()).unwrap();
    cam.die_after = Some(3);
    let mut s = Service::new(&mut cam, Guard::new(lib()));
    let got = one_step(&mut s);
    assert!(matches!(got, Err(Error::Transport(_))), "{got:?}");
}

#[test]
fn a_mounted_camera_gets_no_mount_and_no_unmount() {
    let mut cam = SimCamera::new(0x0336, HashKind::Sha1);
    auth::authenticate(&mut cam, &TestKeys::made_up()).unwrap();
    cam.mounted = true;
    {
        let mut s = Service::new(&mut cam, Guard::new(lib()));
        one_step(&mut s).unwrap();
        assert!(s.release().is_none());
    }
    assert!(!cam.received.contains(&"JIRITSU_MOUNT"));
}

#[test]
fn only_the_two_login_vendor_requests_reach_the_camera() {
    let mut cam = SimCamera::new(0x0336, HashKind::Sha1);
    assert!(matches!(
        cam.vendor_out(1, 0x1234, 0x5678),
        Err(Error::Refused(_))
    ));
    assert!(cam.vendor.is_empty());
}

#[test]
fn a_library_that_is_not_the_pinned_build_is_refused_before_anything() {
    let got = Library::pinned("x", vec![1, 2, 3], &"0".repeat(64));
    assert!(matches!(got, Err(Error::Refused(_))));
    let big = vec![0u8; guard::LIB_MAX + 1];
    let sha = sha256_hex(&big);
    assert!(matches!(
        Library::pinned("x", big, &sha),
        Err(Error::Refused(_))
    ));
}
