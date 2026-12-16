// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The device checks and the switch to service mode follow Sony-PMCA-RE (ma1co, MIT) as the kits use it.
// Sony-PMCA-RE: https://github.com/ma1co/Sony-PMCA-RE, MIT licence, Copyright (c) 2015 ma1co (the licence's text is in
// apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt).

//! Real USB: finding the camera, opening it, and the switch from Mass Storage to service mode.
//!
//! Two ways in, chosen per device:
//! - **native** (`nusb`): WinUSB on Windows (the driver this app installs), IOKit on macOS, usbfs on Linux;
//! - **libusb-win32** (Windows only): a camera that Zadig gave the libusb-win32 driver keeps it, and the engine talks
//!   to it through Zadig's own `libusb0.dll`, as the kits' Python does. Nothing has to be changed on such a PC.
//!
//! A device with Windows' own driver (Mass Storage, or no driver in service mode) is reported as needing the driver
//! install ([`winsetup`]); nothing is sent to it.
//!
//! [`identify`] asks the camera its model (and, in PC Remote mode, its firmware), read-only: in Mass Storage with
//! Sony's model query ([`modelinfo`]), in PC Remote with PTP's GetDeviceInfo ([`ptp`]; on Windows through Windows'
//! own camera driver, [`wpd`]).

#[cfg(windows)]
pub mod libusb0;
pub mod modelinfo;
pub mod msc;
pub mod native;
pub mod ptp;
#[cfg(windows)]
pub mod winsetup;
#[cfg(windows)]
pub mod wpd;

use crate::{Error, Transport};
use std::time::{Duration, Instant};

pub const SONY_VID: u16 = 0x054C;
/// The service-mode product ids.
pub const SERVICE_PIDS: [u16; 2] = [0x0336, 0x02A9];
/// The product ids a camera shows for a while after a service session, between its USB modes. The A7 IV comes back as
/// 054c:096f (a HID-class device; "USB Bus-powered Device" on Windows), then as Mass Storage again by itself within about
/// 3 minutes; with the loader's gate running it stayed there until the cable was unplugged and plugged in again
/// (2026-12-14). Nothing is ever sent to a device on one of these ids.
pub const BETWEEN_PIDS: [u16; 1] = [0x096F];
/// What to do about a camera between modes (the command-line tools' words; the app has its own).
pub const BETWEEN_ADVICE: &str = "a camera shows this for a while after a service session: wait, it usually comes back \
to Mass Storage by itself within 3 minutes; if it has not, unplug the USB cable and plug it in again";
/// Every USB wait, as in the kits.
pub const TIMEOUT: Duration = Duration::from_millis(5000);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    /// The camera's USB Connection Mode is Mass Storage: the switch to service mode starts here.
    MassStorage,
    /// Service mode (0x0336 or 0x02A9).
    Service,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Access {
    /// WinUSB (Windows), IOKit (macOS) or usbfs (Linux).
    Native,
    /// The libusb-win32 driver that Zadig installs (Windows).
    Libusb0,
    /// Windows' own driver, or none: the app's driver install is needed first. `driver` is Windows' service name.
    NeedsDriver { driver: String },
}

/// A Sony device that could be a camera.
#[derive(Debug, Clone)]
pub struct Found {
    pub vid: u16,
    pub pid: u16,
    pub mode: Mode,
    pub access: Access,
    pub product: Option<String>,
    info: nusb::DeviceInfo,
}

impl Found {
    pub fn describe(&self) -> String {
        let mode = match self.mode {
            Mode::MassStorage => "Mass Storage",
            Mode::Service => "service mode",
        };
        let access = match &self.access {
            Access::Native => "ready".to_string(),
            Access::Libusb0 => "ready (libusb-win32 driver from Zadig)".to_string(),
            Access::NeedsDriver { driver } => format!("needs the driver install (now: {driver})"),
        };
        format!(
            "{:04x}:{:04x} {} · {mode} · {access}",
            self.vid,
            self.pid,
            self.product.as_deref().unwrap_or("Sony device")
        )
    }
}

/// A camera between its USB modes ([`BETWEEN_PIDS`]): it can be named, never used.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Between {
    pub vid: u16,
    pub pid: u16,
    pub product: Option<String>,
}

impl Between {
    pub fn describe(&self) -> String {
        format!(
            "{:04x}:{:04x} {} · between USB modes",
            self.vid,
            self.pid,
            self.product.as_deref().unwrap_or("Sony device")
        )
    }
}

/// A Sony product id that a camera shows between its USB modes.
pub fn is_between(vid: u16, pid: u16) -> bool {
    vid == SONY_VID && BETWEEN_PIDS.contains(&pid)
}

/// Why no camera can be used, when none was found in a mode that `usable` names: a camera between its USB modes is
/// named, with what to do.
pub fn none_found(between: &[Between], usable: &str) -> Error {
    match between.first() {
        Some(b) => Error::Stopped(format!(
            "the camera is between USB modes ({}): {BETWEEN_ADVICE}. Nothing was sent.",
            b.describe()
        )),
        None => Error::Stopped(format!("no Sony camera in {usable} is connected")),
    }
}

fn mode_of(info: &nusb::DeviceInfo) -> Option<Mode> {
    if SERVICE_PIDS.contains(&info.product_id()) {
        return Some(Mode::Service);
    }
    // Mass Storage: an interface of class 8 (PMCA-RE lists cameras by their first interface's class).
    if info.interfaces().next().map(|i| i.class()) == Some(8) {
        return Some(Mode::MassStorage);
    }
    None
}

#[cfg(windows)]
fn access_of(info: &nusb::DeviceInfo) -> Access {
    let driver = info.driver().unwrap_or("").to_string();
    if driver.eq_ignore_ascii_case("winusb") {
        Access::Native
    } else if driver.eq_ignore_ascii_case("libusb0") && libusb0::available() {
        Access::Libusb0
    } else {
        Access::NeedsDriver {
            driver: if driver.is_empty() {
                "none".into()
            } else {
                driver
            },
        }
    }
}

#[cfg(not(windows))]
fn access_of(_info: &nusb::DeviceInfo) -> Access {
    Access::Native
}

/// Every Sony device in Mass Storage or service mode. Reads the system's device list only: nothing is sent.
pub fn find_cameras() -> Result<Vec<Found>, Error> {
    use nusb::MaybeFuture;
    let list = nusb::list_devices()
        .wait()
        .map_err(|e| Error::Transport(format!("listing USB devices: {e}")))?;
    Ok(list
        .filter(|d| d.vendor_id() == SONY_VID)
        .filter_map(|info| {
            let mode = mode_of(&info)?;
            Some(Found {
                vid: info.vendor_id(),
                pid: info.product_id(),
                mode,
                access: access_of(&info),
                product: info.product_string().map(str::to_string),
                info,
            })
        })
        .collect())
}

/// Every Sony device on one of the [`BETWEEN_PIDS`] that is in none of the modes above. Reads the system's device list
/// only: nothing is sent.
pub fn find_between() -> Result<Vec<Between>, Error> {
    use nusb::MaybeFuture;
    let list = nusb::list_devices()
        .wait()
        .map_err(|e| Error::Transport(format!("listing USB devices: {e}")))?;
    Ok(list
        .filter(|d| is_between(d.vendor_id(), d.product_id()) && mode_of(d).is_none())
        .map(|d| Between {
            vid: d.vendor_id(),
            pid: d.product_id(),
            product: d.product_string().map(str::to_string),
        })
        .collect())
}

/// The one camera in Mass Storage or service mode, or why not (naming a camera between its USB modes).
pub fn the_camera() -> Result<Found, Error> {
    let found = find_cameras()?;
    if found.is_empty() {
        return Err(none_found(
            &find_between().unwrap_or_default(),
            "Mass Storage or service mode",
        ));
    }
    one_camera(found)
}

/// Open a found device for the protocol. A device that needs the driver install is refused.
pub fn open(found: &Found) -> Result<Box<dyn Transport>, Error> {
    match &found.access {
        Access::Native => Ok(Box::new(native::NativeTransport::open(&found.info)?)),
        #[cfg(windows)]
        Access::Libusb0 => Ok(Box::new(libusb0::Libusb0Transport::open(found.vid, found.pid)?)),
        #[cfg(not(windows))]
        Access::Libusb0 => Err(Error::Transport("libusb-win32 is a Windows driver".into())),
        Access::NeedsDriver { driver } => Err(Error::Refused(format!(
            "{:04x}:{:04x} has Windows' {driver} driver: install the camera driver first. Nothing was sent.",
            found.vid, found.pid
        ))),
    }
}

/// Exactly one camera, or why not.
pub fn one_camera(found: Vec<Found>) -> Result<Found, Error> {
    match found.len() {
        1 => Ok(found.into_iter().next().unwrap()),
        0 => Err(Error::Stopped(
            "no Sony camera in Mass Storage or service mode is connected".into(),
        )),
        n => Err(Error::Stopped(format!(
            "{n} Sony devices are connected; exactly one camera is needed"
        ))),
    }
}

/// The switch from Mass Storage to service mode, as the kits do it: check it is a Sony camera (TEST UNIT READY,
/// INQUIRY), send the start request and the first login exchange. The camera drops off the bus part-way, so the
/// exchange's own result is not an error; what counts is the service device appearing afterwards.
pub fn switch_to_service(t: &mut dyn Transport) -> Result<msc::Inquiry, Error> {
    let who = msc::identify(t)?;
    if !who.is_sony_camera() {
        return Err(Error::Refused(format!(
            "the mass-storage device says it is \"{} {}\", not a Sony camera. Nothing else was sent.",
            who.vendor, who.product
        )));
    }
    crate::auth::start(t);
    struct NoKeys;
    impl crate::auth::KeySource for NoKeys {
        fn sha1_key(&self, _: usize) -> Option<&[u8]> {
            None
        }
        fn sha256_key(&self, _: usize) -> Option<&[u8]> {
            None
        }
    }
    let _ = crate::auth::authenticate(t, &NoKeys); // not the keyed id: no key is used here
    Ok(who)
}

/// Wait up to `within` for the camera to come back in service mode.
pub fn wait_for_service(within: Duration) -> Result<Found, Error> {
    let start = Instant::now();
    loop {
        let found: Vec<Found> = find_cameras()?
            .into_iter()
            .filter(|f| f.mode == Mode::Service)
            .collect();
        if !found.is_empty() {
            return one_camera(found);
        }
        if start.elapsed() > within {
            return Err(Error::Stopped(format!(
                "the camera did not come back as a service device within {} seconds",
                within.as_secs()
            )));
        }
        std::thread::sleep(Duration::from_millis(250));
    }
}

/// A Sony camera in PC Remote (or another PTP) mode: its first interface is a still-image one (class 6).
#[derive(Debug, Clone)]
pub struct PtpFound {
    pub vid: u16,
    pub pid: u16,
    pub product: Option<String>,
    // Opened over USB off Windows; on Windows, Windows' own driver is asked instead.
    #[cfg_attr(windows, allow(dead_code))]
    info: nusb::DeviceInfo,
}

impl PtpFound {
    pub fn describe(&self) -> String {
        format!(
            "{:04x}:{:04x} {} · PC Remote (PTP)",
            self.vid,
            self.pid,
            self.product.as_deref().unwrap_or("Sony device")
        )
    }
}

/// Every Sony device in PC Remote (PTP) mode. Reads the system's device list only: nothing is sent.
pub fn find_ptp() -> Result<Vec<PtpFound>, Error> {
    use nusb::MaybeFuture;
    let list = nusb::list_devices()
        .wait()
        .map_err(|e| Error::Transport(format!("listing USB devices: {e}")))?;
    Ok(list
        .filter(|d| d.vendor_id() == SONY_VID && !SERVICE_PIDS.contains(&d.product_id()))
        .filter(|d| d.interfaces().next().map(|i| i.class()) == Some(6))
        .map(|info| PtpFound {
            vid: info.vendor_id(),
            pid: info.product_id(),
            product: info.product_string().map(str::to_string),
            info,
        })
        .collect())
}

/// Which way the model (and firmware) was asked.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Route {
    /// Sony's model query in Mass Storage: the model, not the firmware.
    MassStorage,
    /// PTP GetDeviceInfo in PC Remote mode, over USB.
    Ptp,
    /// PTP device properties from Windows' own camera driver, in PC Remote mode.
    Windows,
}

/// What the camera said about itself. No serial number.
#[derive(Debug, Clone)]
pub struct Identity {
    pub route: Route,
    pub usb_id: (u16, u16),
    pub manufacturer: Option<String>,
    pub model: String,
    pub model_code: Option<String>,
    /// Only in PC Remote mode.
    pub firmware: Option<String>,
    pub log: Vec<String>,
}

fn identify_msc(f: &Found) -> Result<Identity, Error> {
    let mut t = open(f)?;
    let (m, log) = modelinfo::query_model(t.as_mut())?;
    Ok(Identity {
        route: Route::MassStorage,
        usb_id: (f.vid, f.pid),
        manufacturer: Some("Sony".into()),
        model: m.model,
        model_code: Some(m.model_code),
        firmware: None,
        log,
    })
}

#[cfg(windows)]
fn identify_ptp(f: &PtpFound) -> Result<Identity, Error> {
    let cams = wpd::sony_cameras()?;
    let c = cams.into_iter().find(|c| c.pid == f.pid).ok_or_else(|| {
        Error::Stopped(format!(
            "{} is on USB, but Windows has not set it up as a portable device yet. Wait a moment and try again.",
            f.describe()
        ))
    })?;
    let model = c
        .model
        .clone()
        .ok_or_else(|| Error::Stopped("Windows has the camera but no model name for it".into()))?;
    Ok(Identity {
        route: Route::Windows,
        usb_id: (f.vid, f.pid),
        log: vec![format!(
            "Windows' camera driver: {} {}, firmware {}",
            c.manufacturer.as_deref().unwrap_or("?"),
            model,
            c.firmware.as_deref().unwrap_or("not given")
        )],
        manufacturer: c.manufacturer,
        model,
        model_code: None,
        firmware: c.firmware,
    })
}

#[cfg(not(windows))]
fn identify_ptp(f: &PtpFound) -> Result<Identity, Error> {
    let mut t = native::NativeTransport::open(&f.info)?;
    let (d, log) = ptp::device_info(&mut t)?;
    Ok(Identity {
        route: Route::Ptp,
        usb_id: (f.vid, f.pid),
        manufacturer: Some(d.manufacturer),
        model: d.model,
        model_code: None,
        firmware: Some(d.version).filter(|v| !v.is_empty()),
        log,
    })
}

/// Ask the one connected camera its model, and in PC Remote mode its firmware. Read-only: Sony's model query in
/// Mass Storage, or PTP's GetDeviceInfo in PC Remote. A camera in service mode is not asked.
pub fn identify() -> Result<Identity, Error> {
    let msc: Vec<Found> = find_cameras()?
        .into_iter()
        .filter(|f| f.mode == Mode::MassStorage)
        .collect();
    let ptp = find_ptp()?;
    match (msc.len(), ptp.len()) {
        (1, 0) => identify_msc(&msc[0]),
        (0, 1) => identify_ptp(&ptp[0]),
        (0, 0) => Err(none_found(
            &find_between().unwrap_or_default(),
            "Mass Storage or PC Remote mode",
        )),
        (a, b) => Err(Error::Stopped(format!(
            "{} Sony devices are connected; exactly one camera is needed",
            a + b
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_camera_between_modes_is_named_with_what_to_do() {
        assert!(is_between(0x054C, 0x096F));
        assert!(
            !is_between(0x054C, 0x0DA5),
            "Mass Storage is a mode the app uses"
        );
        assert!(
            !is_between(0x054C, 0x0CE6),
            "another Sony device is not a camera between modes"
        );
        assert!(!is_between(0x1234, 0x096F));
        let none = none_found(&[], "Mass Storage or service mode");
        assert_eq!(
            none.text(),
            "no Sony camera in Mass Storage or service mode is connected"
        );
        let b = Between {
            vid: 0x054C,
            pid: 0x096F,
            product: None,
        };
        let t = none_found(&[b], "Mass Storage or service mode")
            .text()
            .to_string();
        assert!(
            t.starts_with(
                "the camera is between USB modes (054c:096f Sony device · between USB modes)"
            ),
            "{t}"
        );
        assert!(
            t.contains("within 3 minutes")
                && t.contains("unplug the USB cable and plug it in again"),
            "{t}"
        );
        assert!(t.ends_with("Nothing was sent."), "{t}");
    }
}
