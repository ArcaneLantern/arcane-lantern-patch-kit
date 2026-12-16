// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! The camera, read-only: which Sony cameras are connected and how each would be reached, and (Windows) which of our
//! driver packages are installed. Both only read what the system already knows: nothing is sent to a camera, and
//! nothing on the computer is changed.
//!
//! `identify_camera` asks the camera its model (and in PC Remote mode its firmware) with the engine's read-only
//! queries (`alpk_engine::usb::identify`). It changes nothing on the camera, and the serial number is not read.
//!
//! `driver_install` and `driver_restore` (Windows) are the only commands that change the computer: the camera's USB
//! driver, through the engine's `usb::winsetup`. The interface asks the person first, and Windows asks again for
//! administrator rights: the app runs a copy of itself elevated (`elevated_driver_step`), which makes the change and
//! exits before any window opens.

use alpk_engine::usb::{self, Access, Found, Mode, PtpFound, Route};
use serde::Serialize;

/// One connected Sony device, as the interface shows it (`src/lib/usb.ts` has the same shape).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UsbCamera {
    pub vid: u16,
    pub pid: u16,
    /// "msc" (USB Connection Mode: Mass Storage), "service", "ptp" (PC Remote), or "between" (a camera between its USB
    /// modes after a service session, `alpk_engine::usb::BETWEEN_PIDS`: nothing can be sent to it).
    pub mode: &'static str,
    /// "ready" (WinUSB, IOKit or usbfs), "zadig" (Zadig's libusb-win32 driver), or "needs-driver".
    pub access: &'static str,
    /// The driver Windows has bound now, when it is not one the app can use.
    pub driver: Option<String>,
    /// The device's own product name, when it gives one.
    pub product: Option<String>,
    /// One line for the log.
    pub text: String,
}

/// The interface's view of what the engine found.
pub fn view(
    mode: Mode,
    access: &Access,
    vid: u16,
    pid: u16,
    product: Option<String>,
    text: String,
) -> UsbCamera {
    let (access, driver) = match access {
        Access::Native => ("ready", None),
        Access::Libusb0 => ("zadig", None),
        Access::NeedsDriver { driver } => ("needs-driver", Some(driver.clone())),
    };
    UsbCamera {
        vid,
        pid,
        mode: match mode {
            Mode::MassStorage => "msc",
            Mode::Service => "service",
        },
        access,
        driver,
        product,
        text,
    }
}

fn of(f: &Found) -> UsbCamera {
    view(
        f.mode,
        &f.access,
        f.vid,
        f.pid,
        f.product.clone(),
        f.describe(),
    )
}

/// A camera in PC Remote mode: the app asks it (or Windows) its model and firmware, but applies nothing in this mode.
fn of_ptp(f: &PtpFound) -> UsbCamera {
    UsbCamera {
        vid: f.vid,
        pid: f.pid,
        mode: "ptp",
        access: "ready",
        driver: None,
        product: f.product.clone(),
        text: f.describe(),
    }
}

/// A camera between its USB modes: named so the interface can say to wait or replug; never opened.
fn of_between(b: &usb::Between) -> UsbCamera {
    UsbCamera {
        vid: b.vid,
        pid: b.pid,
        mode: "between",
        access: "ready",
        driver: None,
        product: b.product.clone(),
        text: b.describe(),
    }
}

fn all_cameras() -> Result<Vec<UsbCamera>, alpk_engine::Error> {
    let mut v: Vec<UsbCamera> = usb::find_cameras()?.iter().map(of).collect();
    v.extend(usb::find_ptp()?.iter().map(of_ptp));
    v.extend(usb::find_between()?.iter().map(of_between));
    Ok(v)
}

/// Every Sony camera in Mass Storage, service or PC Remote mode, and one between its USB modes. Reads the system's USB
/// device list only.
#[tauri::command]
pub async fn find_cameras() -> Result<Vec<UsbCamera>, String> {
    tauri::async_runtime::spawn_blocking(all_cameras)
        .await
        .map_err(|e| format!("Looking for the camera stopped: {e}"))?
        .map_err(|e| e.to_string())
}

/// The camera driver on this computer. Reads Windows' driver list only.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DriverStatus {
    /// Only Windows needs a driver for the camera.
    pub needed: bool,
    /// Our driver packages in Windows' driver store (oemNN.inf), if any.
    pub installed: Vec<String>,
}

#[tauri::command]
pub async fn driver_status() -> Result<DriverStatus, String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(|| {
            usb::winsetup::installed_packages().map(|installed| DriverStatus {
                needed: true,
                installed,
            })
        })
        .await
        .map_err(|e| format!("Reading the driver list stopped: {e}"))?
        .map_err(|e| e.to_string())
    }
    #[cfg(not(windows))]
    {
        Ok(DriverStatus {
            needed: false,
            installed: Vec::new(),
        })
    }
}

/// What the camera said about itself (`src/lib/usb.ts` has the same shape). No serial number.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CameraIdentity {
    /// "mass-storage" (Sony's model query: model only), "ptp" (GetDeviceInfo over USB) or "windows" (Windows' camera
    /// driver, PTP).
    pub route: &'static str,
    pub vid: u16,
    pub pid: u16,
    pub manufacturer: Option<String>,
    pub model: String,
    pub model_code: Option<String>,
    pub firmware: Option<String>,
    pub log: Vec<String>,
}

pub fn identity_view(id: usb::Identity) -> CameraIdentity {
    CameraIdentity {
        route: match id.route {
            Route::MassStorage => "mass-storage",
            Route::Ptp => "ptp",
            Route::Windows => "windows",
        },
        vid: id.usb_id.0,
        pid: id.usb_id.1,
        manufacturer: id.manufacturer,
        model: id.model,
        model_code: id.model_code,
        firmware: id.firmware,
        log: id.log,
    }
}

/// Ask the one connected camera its model, and in PC Remote mode its firmware. Read-only queries; nothing on the
/// camera changes.
#[tauri::command]
pub async fn identify_camera() -> Result<CameraIdentity, String> {
    tauri::async_runtime::spawn_blocking(|| usb::identify().map(identity_view))
        .await
        .map_err(|e| format!("Asking the camera stopped: {e}"))?
        .map_err(|e| e.to_string())
}

/// The flag the app gives the copy of itself that Windows runs with administrator rights for a driver change.
#[cfg(windows)]
pub const DRIVER_FLAG: &str = "--alpk-driver";

/// When this process is that elevated copy: make the change, leave the report, and give the exit code. None for a
/// normal start. Runs before any window opens.
#[cfg(windows)]
pub fn elevated_driver_step() -> Option<i32> {
    use usb::winsetup::{run_step, write_report, DriverStep};
    let args: Vec<String> = std::env::args().collect();
    if !args.iter().any(|a| a == "--elevated-report") {
        return None;
    }
    Some(match DriverStep::parse(&args, DRIVER_FLAG)? {
        Ok((step, report)) => {
            let (ok, text) = run_step(step);
            match write_report(&report, &text) {
                Ok(()) if ok => 0,
                _ => 1,
            }
        }
        Err(_) => 2,
    })
}

/// What a driver change did (`src/lib/usb.ts` has the same shape).
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DriverChange {
    pub ok: bool,
    /// The elevated step's report, device serials removed.
    pub report: String,
    /// Our driver packages afterwards.
    pub installed: Vec<String>,
}

/// The one camera to install for: in Mass Storage, with Windows' own driver on it.
#[cfg(windows)]
/// With `replace`, the one camera in Mass Storage that has Zadig's driver instead.
fn install_target(found: &[(u16, Mode, &Access)], replace: bool) -> Result<u16, String> {
    let msc: Vec<&(u16, Mode, &Access)> =
        found.iter().filter(|f| f.1 == Mode::MassStorage).collect();
    match msc.as_slice() {
        [] => Err("No camera in Mass Storage mode is connected. Set USB Connection Mode to Mass Storage, connect it, and try again. Nothing was changed.".into()),
        [one] => match (one.2, replace) {
            (Access::NeedsDriver { .. }, false) | (Access::Libusb0, true) => Ok(one.0),
            (_, true) => Err("The camera doesn't have Zadig's driver, so there is nothing to replace. Nothing was changed.".into()),
            (_, false) => Err("The camera already has a driver the app can use. Nothing was changed.".into()),
        },
        _ => Err("More than one Sony camera is connected. Leave only one plugged in. Nothing was changed.".into()),
    }
}

#[cfg(windows)]
fn change_driver(step: usb::winsetup::DriverStep) -> Result<DriverChange, String> {
    use usb::winsetup::{ask_elevated, installed_packages, is_admin, run_step};
    let (ok, report) = if is_admin() {
        run_step(step)
    } else {
        let exe =
            std::env::current_exe().map_err(|e| format!("Finding the app's own file: {e}"))?;
        ask_elevated(&exe, DRIVER_FLAG, step).map_err(|e| e.to_string())?
    };
    Ok(DriverChange {
        ok,
        report,
        installed: installed_packages().unwrap_or_default(),
    })
}

#[cfg(windows)]
fn install_for_camera(replace: bool) -> Result<DriverChange, String> {
    use usb::winsetup::DriverStep;
    let found = usb::find_cameras().map_err(|e| e.to_string())?;
    let seen: Vec<(u16, Mode, &Access)> =
        found.iter().map(|f| (f.pid, f.mode, &f.access)).collect();
    let pid = install_target(&seen, replace)?;
    change_driver(if replace {
        DriverStep::Replace { pid }
    } else {
        DriverStep::Install { pid }
    })
}

/// Install the camera driver for the one connected camera in Mass Storage (Windows asks for administrator rights).
/// The interface asks the person first.
#[tauri::command]
pub async fn driver_install() -> Result<DriverChange, String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(|| install_for_camera(false))
            .await
            .map_err(|e| format!("Setting up the driver stopped: {e}"))?
    }
    #[cfg(not(windows))]
    {
        Err("No driver is needed on this system.".into())
    }
}

/// Developer mode: the same install for the one camera in Mass Storage that has Zadig's driver, taking it from that
/// driver (Windows asks for administrator rights). The interface asks the person first.
#[tauri::command]
pub async fn driver_replace() -> Result<DriverChange, String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(|| install_for_camera(true))
            .await
            .map_err(|e| format!("Replacing the driver stopped: {e}"))?
    }
    #[cfg(not(windows))]
    {
        Err("No driver is needed on this system.".into())
    }
}

/// Put Windows' own drivers back: remove our driver packages and certificates (Windows asks for administrator
/// rights). The interface asks the person first.
#[tauri::command]
pub async fn driver_restore() -> Result<DriverChange, String> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(|| change_driver(usb::winsetup::DriverStep::Restore))
            .await
            .map_err(|e| format!("Putting Windows' drivers back stopped: {e}"))?
    }
    #[cfg(not(windows))]
    {
        Err("No driver is needed on this system.".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_camera_between_modes_is_listed_as_between() {
        let v = of_between(&usb::Between {
            vid: 0x054c,
            pid: 0x096f,
            product: None,
        });
        assert_eq!((v.mode, v.pid), ("between", 0x096f));
        assert!(v.text.contains("between USB modes"), "{}", v.text);
    }

    #[test]
    fn the_view_names_mode_and_access_as_the_interface_expects() {
        let v = view(
            Mode::MassStorage,
            &Access::Native,
            0x054c,
            0x0da5,
            Some("ILCE-7M4".into()),
            "x".into(),
        );
        assert_eq!((v.mode, v.access, v.driver), ("msc", "ready", None));
        let v = view(
            Mode::Service,
            &Access::Libusb0,
            0x054c,
            0x0336,
            None,
            "x".into(),
        );
        assert_eq!((v.mode, v.access), ("service", "zadig"));
        let v = view(
            Mode::MassStorage,
            &Access::NeedsDriver {
                driver: "USBSTOR".into(),
            },
            0x054c,
            1,
            None,
            "x".into(),
        );
        assert_eq!(
            (v.access, v.driver.as_deref()),
            ("needs-driver", Some("USBSTOR"))
        );
    }

    #[test]
    fn the_view_serialises_in_camel_case() {
        let v = view(
            Mode::MassStorage,
            &Access::Native,
            0x054c,
            0x0da5,
            None,
            "t".into(),
        );
        let j = serde_json::to_value(&v).unwrap();
        assert_eq!(j["mode"], "msc");
        assert_eq!(j["vid"], 0x054c);
        assert!(j.get("product").is_some());
    }

    #[cfg(windows)]
    #[test]
    fn the_driver_is_installed_only_for_one_camera_that_needs_it() {
        let needs = Access::NeedsDriver {
            driver: "USBSTOR".into(),
        };
        let msc = Mode::MassStorage;
        assert_eq!(install_target(&[(0x0DA5, msc, &needs)], false), Ok(0x0DA5));
        assert!(install_target(&[], false)
            .unwrap_err()
            .contains("No camera"));
        assert!(install_target(&[(0x0336, Mode::Service, &needs)], false)
            .unwrap_err()
            .contains("No camera"));
        assert!(install_target(&[(0x0DA5, msc, &Access::Libusb0)], false)
            .unwrap_err()
            .contains("already"));
        assert!(
            install_target(&[(0x0DA5, msc, &needs), (0x0DA7, msc, &needs)], false)
                .unwrap_err()
                .contains("More than one")
        );
    }

    #[cfg(windows)]
    #[test]
    fn the_driver_replaces_only_zadigs() {
        let needs = Access::NeedsDriver {
            driver: "USBSTOR".into(),
        };
        let msc = Mode::MassStorage;
        assert_eq!(
            install_target(&[(0x0DA5, msc, &Access::Libusb0)], true),
            Ok(0x0DA5)
        );
        for other in [&needs, &Access::Native] {
            assert!(install_target(&[(0x0DA5, msc, other)], true)
                .unwrap_err()
                .contains("doesn't have Zadig's driver"));
        }
        assert!(
            install_target(&[(0x0336, Mode::Service, &Access::Libusb0)], true)
                .unwrap_err()
                .contains("No camera")
        );
    }
}
