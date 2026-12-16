// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

//! Windows: the model and firmware of a Sony camera in PC Remote (PTP) mode, from Windows' own camera driver (Windows
//! Portable Devices). Windows' driver talks to the camera as it does when the camera shows up in File Explorer; this
//! asks it for three device properties, read-only, and installs or changes nothing.
//!
//! Windows names each device by a path that includes its serial number. That path is never logged or returned: only
//! the product id is taken from it.

use crate::Error;
use windows::core::{PCWSTR, PWSTR};
use windows::Win32::Devices::PortableDevices::{
    IPortableDevice, IPortableDeviceKeyCollection, IPortableDeviceManager, IPortableDeviceValues,
    PortableDeviceFTM, PortableDeviceKeyCollection, PortableDeviceManager, PortableDeviceValues,
    WPD_CLIENT_DESIRED_ACCESS, WPD_CLIENT_NAME, WPD_DEVICE_FIRMWARE_VERSION,
    WPD_DEVICE_MANUFACTURER, WPD_DEVICE_MODEL, WPD_DEVICE_OBJECT_ID,
};
use windows::Win32::Foundation::{GENERIC_READ, PROPERTYKEY};
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, CLSCTX_INPROC_SERVER,
    COINIT_MULTITHREADED,
};

/// A Sony camera Windows knows as a portable device. No serial number.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WpdCamera {
    pub pid: u16,
    pub manufacturer: Option<String>,
    pub model: Option<String>,
    pub firmware: Option<String>,
}

fn com(what: &str, e: windows::core::Error) -> Error {
    Error::Transport(format!("{what}: {e}"))
}

/// The product id in a Windows device path such as `\\?\usb#vid_054c&pid_0da7#…`, when its vendor is Sony.
pub fn sony_pid(path: &str) -> Option<u16> {
    let p = path.to_ascii_lowercase();
    if !p.contains("vid_054c") {
        return None;
    }
    let i = p.find("pid_")? + 4;
    u16::from_str_radix(p.get(i..i + 4)?, 16).ok()
}

/// A string Windows allocated: copied, then freed.
unsafe fn take(s: PWSTR) -> Option<String> {
    if s.is_null() {
        return None;
    }
    let out = s.to_string().ok();
    CoTaskMemFree(Some(s.0 as *const _));
    out.map(|v| v.trim().to_string()).filter(|v| !v.is_empty())
}

/// Manufacturer, model and firmware, as Windows gives them.
type Props = (Option<String>, Option<String>, Option<String>);

unsafe fn read_one(id: PCWSTR) -> Result<Props, Error> {
    let client: IPortableDeviceValues =
        CoCreateInstance(&PortableDeviceValues, None, CLSCTX_INPROC_SERVER)
            .map_err(|e| com("client info", e))?;
    client
        .SetStringValue(
            &WPD_CLIENT_NAME,
            windows::core::w!("Arcane Lantern Patch Kit"),
        )
        .map_err(|e| com("client name", e))?;
    client
        .SetUnsignedIntegerValue(&WPD_CLIENT_DESIRED_ACCESS, GENERIC_READ.0)
        .map_err(|e| com("read-only access", e))?;
    let device: IPortableDevice = CoCreateInstance(&PortableDeviceFTM, None, CLSCTX_INPROC_SERVER)
        .map_err(|e| com("portable device", e))?;
    device
        .Open(id, &client)
        .map_err(|e| com("opening the camera through Windows", e))?;
    let read = (|| -> Result<_, Error> {
        let props = device
            .Content()
            .and_then(|c| c.Properties())
            .map_err(|e| com("device properties", e))?;
        let keys: IPortableDeviceKeyCollection =
            CoCreateInstance(&PortableDeviceKeyCollection, None, CLSCTX_INPROC_SERVER)
                .map_err(|e| com("key list", e))?;
        for k in [
            &WPD_DEVICE_MANUFACTURER,
            &WPD_DEVICE_MODEL,
            &WPD_DEVICE_FIRMWARE_VERSION,
        ] {
            keys.Add(k as *const PROPERTYKEY)
                .map_err(|e| com("key list", e))?;
        }
        let values = props
            .GetValues(WPD_DEVICE_OBJECT_ID, &keys)
            .map_err(|e| com("reading the device properties", e))?;
        let get = |k: &PROPERTYKEY| values.GetStringValue(k).ok().and_then(|s| take(s));
        Ok((
            get(&WPD_DEVICE_MANUFACTURER),
            get(&WPD_DEVICE_MODEL),
            get(&WPD_DEVICE_FIRMWARE_VERSION),
        ))
    })();
    let _ = device.Close();
    read
}

/// Every Sony camera Windows has as a portable device, with its model and firmware as Windows reports them.
pub fn sony_cameras() -> Result<Vec<WpdCamera>, Error> {
    unsafe {
        // A thread that already chose another COM model still works with the call's own answer; only undo ours.
        let inited = CoInitializeEx(None, COINIT_MULTITHREADED).is_ok();
        let result = (|| -> Result<Vec<WpdCamera>, Error> {
            let mgr: IPortableDeviceManager =
                CoCreateInstance(&PortableDeviceManager, None, CLSCTX_INPROC_SERVER)
                    .map_err(|e| com("Windows' portable device list", e))?;
            let mut n = 0u32;
            mgr.GetDevices(std::ptr::null_mut(), &mut n)
                .map_err(|e| com("listing portable devices", e))?;
            let mut ids = vec![PWSTR::null(); n as usize];
            if n > 0 {
                mgr.GetDevices(ids.as_mut_ptr(), &mut n)
                    .map_err(|e| com("listing portable devices", e))?;
            }
            let mut out = Vec::new();
            for id in ids.into_iter().take(n as usize) {
                if id.is_null() {
                    continue;
                }
                let pid = id.to_string().ok().as_deref().and_then(sony_pid);
                if let Some(pid) = pid {
                    let (manufacturer, model, firmware) = read_one(PCWSTR(id.0))?;
                    out.push(WpdCamera {
                        pid,
                        manufacturer,
                        model,
                        firmware,
                    });
                }
                CoTaskMemFree(Some(id.0 as *const _));
            }
            Ok(out)
        })();
        if inited {
            CoUninitialize();
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_sony_paths_give_a_product_id() {
        assert_eq!(
            sony_pid(r"\\?\usb#vid_054c&pid_0da7#0000#{6ac27878-a6fa-4155-ba85-f98f491d4f33}"),
            Some(0x0DA7)
        );
        assert_eq!(sony_pid(r"\\?\USB#VID_054C&PID_0DA7#x"), Some(0x0DA7));
        assert_eq!(sony_pid(r"\\?\usb#vid_04a9&pid_3218#x"), None);
        assert_eq!(sony_pid("swd#wpdbusenum#x"), None);
    }
}
