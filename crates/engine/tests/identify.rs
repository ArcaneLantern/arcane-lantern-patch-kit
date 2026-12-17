// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Asking the camera its model and firmware, on simulated cameras: Sony's model query in Mass Storage and PTP's
//! GetDeviceInfo in PC Remote. Each fake answers only the packets the query may send and fails the test on any
//! other, so these tests also show that nothing else leaves. The answers are built from the A7 IV's (CT1).

use alpk_engine::transport::LinkReset;
use alpk_engine::usb::modelinfo::{
    self, ask_model, command_block, query_model, request, ModelAnswer, BUFFER, SENSE_BUSY,
};
use alpk_engine::usb::ptp::{self, device_info, parse_device_info};
use alpk_engine::{Error, Transport};
use std::collections::VecDeque;
use std::time::Duration;

const SERIAL: [u8; 4] = [0xDE, 0xAD, 0xBE, 0xEF];

fn csw(status: u8) -> Vec<u8> {
    let mut c = b"USBS".to_vec();
    c.extend_from_slice(&[0; 8]);
    c.push(status);
    c
}

/// GetModelInfo's answer as PMCA-RE parses it, with a made-up serial after the model code.
fn model_answer(model: &str) -> Vec<u8> {
    let plist = b"<plist><dict><key>ModelName</key><string>x</string><key>SerialNumber</key><string>123</string></dict></plist>";
    let mut body = Vec::new();
    body.extend_from_slice(&(plist.len() as u32).to_le_bytes());
    body.extend_from_slice(plist);
    body.extend_from_slice(&[0; 4]);
    body.push(model.len() as u8);
    body.extend_from_slice(model.as_bytes());
    body.extend_from_slice(&[0x01, 0x02, 0x03, 0x04, 0x05]);
    body.extend_from_slice(&SERIAL);
    let mut a = Vec::new();
    a.extend_from_slice(&(body.len() as u32).to_le_bytes());
    a.extend_from_slice(&modelinfo::GET_MODEL_INFO.to_le_bytes());
    a.extend_from_slice(&[0; 10]);
    a.extend_from_slice(&body);
    a.resize(BUFFER, 0);
    a
}

/// A camera in Mass Storage that knows TEST UNIT READY, INQUIRY, REQUEST SENSE and command 0x7A, nothing else.
struct MscCam {
    reads: VecDeque<Vec<u8>>,
    expect_request: bool,
    busy: usize,
    refuse: bool,
    sense: (u8, u8, u8),
    sent: Vec<String>,
    vendor: &'static str,
}

impl MscCam {
    fn new() -> Self {
        MscCam {
            reads: VecDeque::new(),
            expect_request: false,
            busy: 0,
            refuse: false,
            sense: (0, 0, 0),
            sent: Vec::new(),
            vendor: "Sony",
        }
    }
}

impl Transport for MscCam {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        if self.expect_request {
            assert_eq!(
                data,
                request().as_slice(),
                "the request after the 0x7A command block"
            );
            self.expect_request = false;
            if self.refuse {
                self.sense = (0x5, 0x20, 0x00);
                self.reads.push_back(csw(1));
            } else if self.busy > 0 {
                self.busy -= 1;
                self.sense = SENSE_BUSY;
                self.reads.push_back(csw(1));
            } else {
                self.reads.push_back(csw(0));
            }
            return Ok(());
        }
        assert_eq!(data.len(), 31, "a command block wrapper");
        assert_eq!(&data[..4], b"USBC");
        let len = data[14] as usize;
        let cdb = &data[15..15 + len];
        let read = data[12] == 0x80;
        match cdb[0] {
            0x00 => {
                self.sent.push("TEST UNIT READY".into());
                self.reads.push_back(csw(0));
            }
            0x12 => {
                self.sent.push("INQUIRY".into());
                let mut inq = [0u8; 36];
                inq[4] = 31;
                inq[8..16].copy_from_slice(format!("{:<8}", self.vendor).as_bytes());
                inq[16..32].copy_from_slice(b"DSC             ");
                self.reads.push_back(inq[..cdb[4] as usize].to_vec());
                self.reads.push_back(csw(0));
            }
            0x03 => {
                self.sent.push("REQUEST SENSE".into());
                let mut s = vec![0u8; 18];
                s[2] = self.sense.0;
                s[12] = self.sense.1;
                s[13] = self.sense.2;
                self.reads.push_back(s);
                self.reads.push_back(csw(0));
            }
            0x7A => {
                assert_eq!(
                    cdb,
                    command_block().as_slice(),
                    "only GetModelInfo's command block"
                );
                assert_eq!(&data[8..12], &(BUFFER as u32).to_le_bytes());
                if read {
                    self.sent.push("0x7A read".into());
                    self.reads.push_back(model_answer("ILCE-7M4"));
                    self.reads.push_back(csw(0));
                } else {
                    self.sent.push("0x7A write".into());
                    self.expect_request = true;
                }
            }
            op => panic!("the query sent SCSI operation 0x{op:02x}"),
        }
        Ok(())
    }
    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
        let r = self
            .reads
            .pop_front()
            .expect("a read with nothing to answer");
        assert!(r.len() <= max_len);
        Ok(r)
    }
    fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
        panic!("a vendor request in a read-only query")
    }
    fn product_id(&self) -> u16 {
        0x0DA5
    }
}

#[test]
fn the_mass_storage_query_reads_the_model_and_not_the_serial() {
    let mut cam = MscCam::new();
    let (info, log) = query_model(&mut cam).unwrap();
    assert_eq!(info.model, "ILCE-7M4");
    assert_eq!(info.model_code, "0102030405");
    assert_eq!(info.plist_keys, vec!["ModelName", "SerialNumber"]);
    assert_eq!(
        cam.sent,
        [
            "TEST UNIT READY",
            "INQUIRY",
            "INQUIRY",
            "0x7A write",
            "0x7A read"
        ]
    );
    let all = format!("{info:?} {log:?}");
    assert!(
        !all.to_lowercase().contains("deadbeef"),
        "the serial must not be read: {all}"
    );
    assert!(
        !all.contains("123"),
        "property list values are not kept: {all}"
    );
}

#[test]
fn a_busy_camera_is_asked_again_then_answers() {
    let mut cam = MscCam::new();
    cam.busy = 2;
    let (info, log) = query_model(&mut cam).unwrap();
    assert_eq!(info.model, "ILCE-7M4");
    assert_eq!(cam.sent.iter().filter(|s| *s == "0x7A write").count(), 3);
    assert_eq!(log.iter().filter(|l| l.contains("busy")).count(), 2);
}

#[test]
fn a_camera_that_stays_busy_is_not_waited_on_past_the_time_given() {
    let mut cam = MscCam::new();
    cam.busy = usize::MAX;
    let start = std::time::Instant::now();
    let (answer, log) = ask_model(&mut cam, Duration::from_millis(300)).unwrap();
    assert_eq!(answer, ModelAnswer::Busy);
    assert!(start.elapsed() < Duration::from_secs(3));
    assert!(!cam.sent.iter().any(|s| s == "0x7A read"));
    assert!(log.iter().any(|l| l.contains("still busy")), "{log:?}");
    assert!(modelinfo::busy_text().contains("busy"));
}

#[test]
fn a_camera_that_refuses_the_query_stops_it() {
    let mut cam = MscCam::new();
    cam.refuse = true;
    let e = query_model(&mut cam).unwrap_err();
    assert!(matches!(e, Error::Camera(_)), "{e:?}");
    assert!(e.text().contains("sense 0x5 0x20 0x0"));
    assert!(!cam.sent.iter().any(|s| s == "0x7A read"));
}

#[test]
fn a_device_that_is_not_a_sony_camera_gets_nothing_more() {
    let mut cam = MscCam::new();
    cam.vendor = "Generic";
    let e = query_model(&mut cam).unwrap_err();
    assert!(matches!(e, Error::Refused(_)));
    assert_eq!(cam.sent, ["TEST UNIT READY", "INQUIRY", "INQUIRY"]);
}

// ------------------------------------------------------------------------------- a first exchange with no answer

/// The camera of `loader/DESIGN.md` 32.3, as the first failed session saw it: after a cold start it takes every command
/// block and every write, and every read fails, until the link reset `heals` clears it. Resets go into `sent` beside the
/// lost writes and the commands, so each test sees the whole order.
struct StalledCam {
    cam: MscCam,
    stalled: bool,
    heals: Option<LinkReset>,
    can_reset: bool,
    /// Healthy at first; stalls at the model query's command block instead.
    stall_at_model_query: bool,
}

impl StalledCam {
    fn new(heals: Option<LinkReset>) -> Self {
        StalledCam {
            cam: MscCam::new(),
            stalled: true,
            heals,
            can_reset: true,
            stall_at_model_query: false,
        }
    }
}

impl Transport for StalledCam {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        if !self.stalled && self.stall_at_model_query && data.len() == 31 && data[15] == 0x7A {
            self.stalled = true;
        }
        if !self.stalled {
            return self.cam.write(data);
        }
        self.cam.sent.push("lost".into());
        Ok(())
    }
    fn read(&mut self, max_len: usize) -> Result<Vec<u8>, Error> {
        if self.stalled {
            return Err(Error::Transport(
                "bulk read: libusb0-dll:err [_usb_reap_async] reaping request failed, win error: A device attached to the system is not functioning.".into(),
            ));
        }
        self.cam.read(max_len)
    }
    fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
        panic!("a vendor request in a read-only query")
    }
    fn product_id(&self) -> u16 {
        0x0DA5
    }
    fn reset_link(&mut self, how: LinkReset) -> Result<(), Error> {
        if !self.can_reset {
            return Err(Error::Transport("this connection cannot reset".into()));
        }
        self.cam.sent.push(format!("reset: {how:?}"));
        if self.heals == Some(how) {
            self.stalled = false;
        }
        Ok(())
    }
}

const QUERY: [&str; 5] = [
    "TEST UNIT READY",
    "INQUIRY",
    "INQUIRY",
    "0x7A write",
    "0x7A read",
];
/// One ready check on a stalled camera: TEST UNIT READY, REQUEST SENSE (its status read failed, which a camera that is
/// not ready may give), INQUIRY, whose read stops it.
const LOST_CHECK: [&str; 3] = ["lost", "lost", "lost"];

#[test]
fn a_first_exchange_with_no_answer_is_asked_again_after_the_mass_storage_reset() {
    let mut cam = StalledCam::new(Some(LinkReset::MassStorage));
    let (info, log) = query_model(&mut cam).unwrap();
    assert_eq!(info.model, "ILCE-7M4");
    let mut want = LOST_CHECK.to_vec();
    want.push("reset: MassStorage");
    want.extend(QUERY);
    assert_eq!(cam.cam.sent, want);
    assert!(
        log.iter()
            .any(|l| l.contains("did not answer the first USB exchange")
                && l.contains("not functioning")),
        "{log:?}"
    );
    assert!(
        log.iter()
            .any(|l| l.contains("answered after the mass-storage reset")),
        "{log:?}"
    );
}

#[test]
fn the_port_reset_follows_when_the_mass_storage_reset_does_not_help() {
    let mut cam = StalledCam::new(Some(LinkReset::Port));
    let (info, log) = query_model(&mut cam).unwrap();
    assert_eq!(info.model, "ILCE-7M4");
    let mut want = LOST_CHECK.to_vec();
    want.push("reset: MassStorage");
    want.extend(LOST_CHECK);
    want.push("reset: Port");
    want.extend(QUERY);
    assert_eq!(cam.cam.sent, want);
    assert!(
        log.iter()
            .any(|l| l.contains("No answer after the mass-storage reset: bulk read")),
        "{log:?}"
    );
    assert!(
        log.iter()
            .any(|l| l.contains("answered after the USB port reset")),
        "{log:?}"
    );
}

#[test]
fn a_camera_that_never_answers_stops_with_the_replug_advice_and_no_sony_command() {
    let mut cam = StalledCam::new(None);
    let e = query_model(&mut cam).unwrap_err();
    assert!(matches!(e, Error::Stopped(_)), "{e:?}");
    let t = e.text();
    assert!(t.contains("nothing on the camera was changed"), "{t}");
    assert!(t.contains("Unplug the USB cable, plug it in again"), "{t}");
    assert!(
        t.contains("at first: bulk read") && t.contains("after the USB port reset: bulk read"),
        "{t}"
    );
    let mut want = LOST_CHECK.to_vec();
    want.push("reset: MassStorage");
    want.extend(LOST_CHECK);
    want.push("reset: Port");
    want.extend(LOST_CHECK);
    assert_eq!(cam.cam.sent, want);
}

#[test]
fn a_connection_that_cannot_reset_stops_at_once_with_the_replug_advice() {
    let mut cam = StalledCam::new(None);
    cam.can_reset = false;
    let start = std::time::Instant::now();
    let e = query_model(&mut cam).unwrap_err();
    assert!(
        start.elapsed() < Duration::from_millis(900),
        "no pause without a reset"
    );
    assert!(matches!(e, Error::Stopped(_)), "{e:?}");
    assert!(
        e.text()
            .contains("the mass-storage reset: this connection cannot reset"),
        "{}",
        e.text()
    );
    assert!(e.text().contains("Unplug the USB cable"), "{}", e.text());
    assert_eq!(cam.cam.sent, LOST_CHECK);
}

#[test]
fn a_usb_failure_after_the_first_exchange_is_never_tried_again() {
    let mut cam = StalledCam::new(Some(LinkReset::MassStorage));
    cam.stalled = false;
    cam.stall_at_model_query = true;
    let e = query_model(&mut cam).unwrap_err();
    assert!(matches!(e, Error::Transport(_)), "{e:?}");
    assert_eq!(
        cam.cam.sent,
        ["TEST UNIT READY", "INQUIRY", "INQUIRY", "lost", "lost"]
    );
}

#[test]
fn a_healthy_camera_gets_no_reset() {
    let mut cam = MscCam::new();
    let (_, log) = query_model(&mut cam).unwrap();
    assert_eq!(cam.sent, QUERY);
    assert!(!log.iter().any(|l| l.contains("reset")), "{log:?}");
}

// ---------------------------------------------------------------------------------------------------- PTP

fn ptp_string(s: &str) -> Vec<u8> {
    if s.is_empty() {
        return vec![0];
    }
    let units: Vec<u16> = s.encode_utf16().chain([0]).collect();
    let mut b = vec![units.len() as u8];
    for u in units {
        b.extend_from_slice(&u.to_le_bytes());
    }
    b
}

/// The A7 IV's device info as CT1 saw it (model, version, vendor extension), with short arrays and a made-up serial.
fn a7iv_info() -> Vec<u8> {
    let mut d = Vec::new();
    d.extend_from_slice(&100u16.to_le_bytes());
    d.extend_from_slice(&0x11u32.to_le_bytes());
    d.extend_from_slice(&100u16.to_le_bytes());
    d.extend(ptp_string("Sony PTP Extensions"));
    d.extend_from_slice(&0u16.to_le_bytes());
    for n in [300u32, 20, 404, 2, 3] {
        d.extend_from_slice(&n.to_le_bytes());
        for i in 0..n {
            d.extend_from_slice(&(0x9000u16 + i as u16).to_le_bytes());
        }
    }
    d.extend(ptp_string("Sony Corporation"));
    d.extend(ptp_string("ILCE-7M4"));
    d.extend(ptp_string("6.02"));
    d.extend(ptp_string("DEADBEEF00000000"));
    d
}

fn container(kind: u16, code: u16, data: &[u8]) -> Vec<u8> {
    let mut c = Vec::new();
    c.extend_from_slice(&((12 + data.len()) as u32).to_le_bytes());
    c.extend_from_slice(&kind.to_le_bytes());
    c.extend_from_slice(&code.to_le_bytes());
    c.extend_from_slice(&0u32.to_le_bytes());
    c.extend_from_slice(data);
    c
}

struct PtpCam {
    reads: VecDeque<Vec<u8>>,
    writes: Vec<Vec<u8>>,
    answer: Vec<Vec<u8>>,
}

impl Transport for PtpCam {
    fn write(&mut self, data: &[u8]) -> Result<(), Error> {
        assert_eq!(data, ptp::command().as_slice(), "only GetDeviceInfo");
        self.writes.push(data.to_vec());
        self.reads.extend(self.answer.drain(..));
        Ok(())
    }
    fn read(&mut self, _: usize) -> Result<Vec<u8>, Error> {
        self.reads
            .pop_front()
            .ok_or_else(|| Error::Transport("bulk read timed out".into()))
    }
    fn vendor_out(&mut self, _: u8, _: u16, _: u16) -> Result<(), Error> {
        panic!("a vendor request in a read-only query")
    }
    fn product_id(&self) -> u16 {
        0x0DA7
    }
}

fn ptp_cam(answer: Vec<Vec<u8>>) -> PtpCam {
    PtpCam {
        reads: VecDeque::new(),
        writes: Vec::new(),
        answer,
    }
}

#[test]
fn get_device_info_reads_model_and_firmware_across_packets_and_not_the_serial() {
    let data = container(2, 0x1001, &a7iv_info());
    assert!(data.len() > 1024);
    let (a, b) = data.split_at(512);
    let mut cam = ptp_cam(vec![a.to_vec(), b.to_vec(), container(3, 0x2001, &[])]);
    let (info, log) = device_info(&mut cam).unwrap();
    assert_eq!(
        (
            info.manufacturer.as_str(),
            info.model.as_str(),
            info.version.as_str()
        ),
        ("Sony Corporation", "ILCE-7M4", "6.02")
    );
    assert_eq!(
        (info.vendor_extension_id, info.vendor_extension.as_str()),
        (0x11, "Sony PTP Extensions")
    );
    assert_eq!(cam.writes.len(), 1);
    assert!(!format!("{info:?} {log:?}").contains("DEADBEEF"));
}

#[test]
fn a_zero_length_packet_before_the_response_is_skipped() {
    let mut cam = ptp_cam(vec![
        container(2, 0x1001, &a7iv_info()),
        Vec::new(),
        container(3, 0x2001, &[]),
    ]);
    assert_eq!(device_info(&mut cam).unwrap().0.version, "6.02");
}

#[test]
fn a_refusal_or_a_short_answer_stops_with_why() {
    let mut cam = ptp_cam(vec![container(3, 0x2005, &[])]);
    assert!(device_info(&mut cam).unwrap_err().text().contains("0x2005"));

    let full = container(2, 0x1001, &a7iv_info());
    let mut cam = ptp_cam(vec![full[..600].to_vec(), Vec::new()]);
    assert!(device_info(&mut cam)
        .unwrap_err()
        .text()
        .contains("stopped at 600"));

    let mut cam = ptp_cam(vec![full.clone(), container(3, 0x2002, &[])]);
    assert!(device_info(&mut cam).unwrap_err().text().contains("0x2002"));

    assert!(parse_device_info(&a7iv_info()[..40]).is_err());
}
