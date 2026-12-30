// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
//
// The catalog and signing steps follow libwdi by Pete Batard (https://github.com/pbatard/libwdi, LGPL-3.0), the library
// inside Zadig: a WinUSB INF, a catalog holding its hash, a key and self-signed certificate made on this PC, the catalog
// signed, the private key deleted at once, and the certificate trusted on this PC only.

//! The Windows driver install, so no one needs Zadig.
//!
//! WinUSB is Windows' own driver; nothing of ours runs in the kernel. What this adds to the PC:
//! - a driver package (`alpk_camera.inf` and its catalog) in Windows' driver store, bound to the camera's ids only;
//! - one certificate, made on this PC, in the machine's Root and TrustedPublisher stores. Its private key is deleted
//!   right after it signs the catalog, so it can sign nothing else, and no other PC shares it.
//!
//! [`restore`] removes both, and Windows puts its own drivers back on the next connect.
//!
//! [`install`] and [`restore`] need administrator rights: the app runs itself elevated for them ([`run_elevated`]).
//! [`write_package`] and [`create_catalog`] need none.

use crate::Error;
use std::ffi::c_void;
use std::path::{Path, PathBuf};
use std::process::Command;
use windows_sys::core::{GUID, PCSTR, PCWSTR, PSTR, PWSTR};
use windows_sys::Win32::Foundation::{CloseHandle, GetLastError, INVALID_HANDLE_VALUE, SYSTEMTIME};
use windows_sys::Win32::Security::Cryptography::Catalog::*;
use windows_sys::Win32::Security::Cryptography::Sip::SIP_INDIRECT_DATA;
use windows_sys::Win32::Security::Cryptography::*;
use windows_sys::Win32::Security::WinTrust::*;
use windows_sys::Win32::Storage::FileSystem::{
    CreateFileW, FILE_ATTRIBUTE_NORMAL, FILE_GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING,
};

pub const INF_NAME: &str = "alpk_camera.inf";
pub const CAT_NAME: &str = "alpk_camera.cat";
pub const PROVIDER: &str = "Arcane Lantern";
/// The device interface the INF registers (fixed, ours).
pub const INTERFACE_GUID: &str = "{6F1C3A52-9B7E-4D2A-8C41-2E5D7B9A0F63}";
/// The certificate's subject. Every install makes a new key under it; [`restore`] removes every certificate with it.
pub const CERT_SUBJECT: &str = "CN=Arcane Lantern Patch Kit camera driver (made on this PC)";
const KEY_CONTAINER: &str = "Arcane Lantern Patch Kit driver key";
/// The INF member's subject type in a catalog (libwdi's inf_guid).
const INF_SUBJECT: GUID = GUID::from_u128(0xDE351A42_8E59_11D0_8C47_00C04FC295EE);

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

fn win(what: &str) -> Error {
    // SAFETY: reads the calling thread's last error.
    Error::Transport(format!("{what} failed (Windows error 0x{:08x})", unsafe {
        GetLastError()
    }))
}

/// One device id the driver binds to.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DriverId {
    pub vid: u16,
    pub pid: u16,
    pub name: String,
}

impl DriverId {
    pub fn hardware_id(&self) -> String {
        format!("USB\\VID_{:04X}&PID_{:04X}", self.vid, self.pid)
    }
}

/// The ids for one camera: its Mass Storage id (the switch starts there), and both service-mode ids.
pub fn ids_for(mass_storage_pid: Option<u16>) -> Vec<DriverId> {
    let mut ids = Vec::new();
    if let Some(pid) = mass_storage_pid {
        ids.push(DriverId {
            vid: super::SONY_VID,
            pid,
            name: "Sony camera (Mass Storage, for the Patch Kit)".into(),
        });
    }
    for pid in super::SERVICE_PIDS {
        ids.push(DriverId {
            vid: super::SONY_VID,
            pid,
            name: "Sony camera (service mode)".into(),
        });
    }
    ids
}

/// Today's date as the INF's DriverVer wants it (mm/dd/yyyy), from the system clock in UTC.
fn driver_date() -> String {
    let days = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() / 86_400)
        .unwrap_or(0) as i64;
    // Civil date from days since 1970-01-01 (H. Hinnant's algorithm).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    format!("{m:02}/{d:02}/{y:04}")
}

/// The WinUSB INF: Windows' own winusb.inf does the work (Windows 10 and later need no co-installer).
pub fn inf_text(ids: &[DriverId], date: &str) -> String {
    let mut models = String::new();
    for id in ids {
        models.push_str(&format!(
            "\"{}\" = USB_Install, {}\r\n",
            id.name,
            id.hardware_id()
        ));
    }
    format!(
        "; {INF_NAME}: WinUSB for a Sony camera, made by the Arcane Lantern Patch Kit on this PC\r\n\
         ; Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>. GPL-3.0-only.\r\n\
         \r\n\
         [Version]\r\n\
         Signature = \"$Windows NT$\"\r\n\
         Class = USBDevice\r\n\
         ClassGuid = {{88bae032-5a81-49f0-bc3d-a4ff138216d6}}\r\n\
         Provider = \"{PROVIDER}\"\r\n\
         CatalogFile = {CAT_NAME}\r\n\
         DriverVer = {date}, 1.0.0.0\r\n\
         \r\n\
         [ClassInstall32]\r\n\
         AddReg = WinUSBDeviceClassReg\r\n\
         \r\n\
         [WinUSBDeviceClassReg]\r\n\
         HKR,,,0,\"Universal Serial Bus devices\"\r\n\
         HKR,,Icon,,-20\r\n\
         \r\n\
         [Manufacturer]\r\n\
         \"Sony (Arcane Lantern Patch Kit)\" = Camera,NTamd64,NTarm64\r\n\
         \r\n\
         [Camera.NTamd64]\r\n\
         {models}\
         \r\n\
         [Camera.NTarm64]\r\n\
         {models}\
         \r\n\
         [USB_Install]\r\n\
         Include = winusb.inf\r\n\
         Needs = WINUSB.NT\r\n\
         \r\n\
         [USB_Install.Services]\r\n\
         Include = winusb.inf\r\n\
         Needs = WINUSB.NT.Services\r\n\
         \r\n\
         [USB_Install.HW]\r\n\
         AddReg = Dev_AddReg\r\n\
         \r\n\
         [Dev_AddReg]\r\n\
         HKR,,DeviceInterfaceGUIDs,0x10000,\"{INTERFACE_GUID}\"\r\n"
    )
}

/// Write the INF (UTF-16 with a byte-order mark, as libwdi writes it) into `dir`.
pub fn write_package(dir: &Path, ids: &[DriverId]) -> Result<PathBuf, Error> {
    std::fs::create_dir_all(dir)
        .map_err(|e| Error::Transport(format!("{}: {e}", dir.display())))?;
    let path = dir.join(INF_NAME);
    let mut bytes = vec![0xFF, 0xFE];
    for u in inf_text(ids, &driver_date()).encode_utf16() {
        bytes.extend_from_slice(&u.to_le_bytes());
    }
    std::fs::write(&path, bytes)
        .map_err(|e| Error::Transport(format!("{}: {e}", path.display())))?;
    Ok(path)
}

unsafe fn encode(struct_type: PCSTR, info: *const c_void) -> Result<Vec<u8>, Error> {
    let mut n = 0u32;
    if CryptEncodeObject(
        X509_ASN_ENCODING,
        struct_type,
        info,
        std::ptr::null_mut(),
        &mut n,
    ) == 0
    {
        return Err(win("CryptEncodeObject"));
    }
    let mut out = vec![0u8; n as usize];
    if CryptEncodeObject(
        X509_ASN_ENCODING,
        struct_type,
        info,
        out.as_mut_ptr(),
        &mut n,
    ) == 0
    {
        return Err(win("CryptEncodeObject"));
    }
    out.truncate(n as usize);
    Ok(out)
}

const ATTR: u32 = CRYPTCAT_ATTR_AUTHENTICATED | CRYPTCAT_ATTR_NAMEASCII | CRYPTCAT_ATTR_DATAASCII;

/// The catalog: the INF's hash as its one member, with libwdi's catalog and member attributes. Needs no rights.
pub fn create_catalog(dir: &Path, ids: &[DriverId]) -> Result<PathBuf, Error> {
    let inf = dir.join(INF_NAME);
    let cat = dir.join(CAT_NAME);
    let _ = std::fs::remove_file(&cat);
    // SAFETY: Windows catalog calls on buffers that outlive them; every handle is closed on every path.
    unsafe {
        let mut prov = 0usize;
        if CryptAcquireContextW(
            &mut prov,
            std::ptr::null(),
            std::ptr::null(),
            PROV_RSA_FULL,
            CRYPT_VERIFYCONTEXT,
        ) == 0
        {
            return Err(win("CryptAcquireContext"));
        }
        let cat_w = wide(&cat.to_string_lossy());
        let h = CryptCATOpen(cat_w.as_ptr(), CRYPTCAT_OPEN_CREATENEW, prov, 0, 0);
        if h == INVALID_HANDLE_VALUE || h.is_null() {
            CryptReleaseContext(prov, 0);
            return Err(win("CryptCATOpen"));
        }
        let result = (|| {
            let put_cat = |name: &str, value: &str| -> Result<(), Error> {
                let mut v = wide(value);
                let n = wide(name);
                if CryptCATPutCatAttrInfo(
                    h,
                    n.as_ptr(),
                    ATTR,
                    (v.len() * 2) as u32,
                    v.as_mut_ptr().cast(),
                )
                .is_null()
                {
                    return Err(win("CryptCATPutCatAttrInfo"));
                }
                Ok(())
            };
            if let Some(first) = ids.first() {
                put_cat("HWID1", &first.hardware_id().to_lowercase())?;
            }
            put_cat("OS", "10_X64,10_ARM64,_v100_X64,_v100_ARM64")?;

            // The INF's Authenticode (SHA-1) hash, as CryptCATAdminCalcHashFromFileHandle gives it.
            let inf_w = wide(&inf.to_string_lossy());
            let file = CreateFileW(
                inf_w.as_ptr(),
                FILE_GENERIC_READ,
                FILE_SHARE_READ,
                std::ptr::null(),
                OPEN_EXISTING,
                FILE_ATTRIBUTE_NORMAL,
                std::ptr::null_mut(),
            );
            if file == INVALID_HANDLE_VALUE {
                return Err(win("opening the INF"));
            }
            let mut hash = [0u8; 20];
            let mut hlen = hash.len() as u32;
            let ok = CryptCATAdminCalcHashFromFileHandle(file, &mut hlen, hash.as_mut_ptr(), 0);
            CloseHandle(file);
            if ok == 0 || hlen != 20 {
                return Err(win("hashing the INF"));
            }
            let tag = wide(&hash.iter().map(|b| format!("{b:02X}")).collect::<String>());

            let mut obsolete = wide("<<<Obsolete>>>");
            let link = SPC_LINK {
                dwLinkChoice: SPC_FILE_LINK_CHOICE,
                Anonymous: SPC_LINK_0 {
                    pwszFile: obsolete.as_mut_ptr(),
                },
            };
            let mut link_der = encode(SPC_CAB_DATA_OBJID, (&link as *const SPC_LINK).cast())?;
            let mut sip = SIP_INDIRECT_DATA {
                Data: CRYPT_ATTRIBUTE_TYPE_VALUE {
                    pszObjId: SPC_CAB_DATA_OBJID as PSTR,
                    Value: CRYPT_INTEGER_BLOB {
                        cbData: link_der.len() as u32,
                        pbData: link_der.as_mut_ptr(),
                    },
                },
                DigestAlgorithm: CRYPT_ALGORITHM_IDENTIFIER {
                    pszObjId: szOID_OIWSEC_sha1 as PSTR,
                    Parameters: std::mem::zeroed(),
                },
                Digest: CRYPT_INTEGER_BLOB {
                    cbData: 20,
                    pbData: hash.as_mut_ptr(),
                },
            };
            let mut subject = INF_SUBJECT;
            let member = CryptCATPutMemberInfo(
                h,
                std::ptr::null(),
                tag.as_ptr(),
                &mut subject,
                0x200,
                std::mem::size_of::<SIP_INDIRECT_DATA>() as u32,
                (&mut sip as *mut SIP_INDIRECT_DATA).cast(),
            );
            if member.is_null() {
                return Err(win("CryptCATPutMemberInfo"));
            }
            for (name, value) in [
                ("File", INF_NAME.to_string()),
                ("OSAttr", "2:10.0".to_string()),
            ] {
                let n = wide(name);
                let mut v = wide(&value);
                if CryptCATPutAttrInfo(
                    h,
                    member,
                    n.as_ptr(),
                    ATTR,
                    (v.len() * 2) as u32,
                    v.as_mut_ptr().cast(),
                )
                .is_null()
                {
                    return Err(win("CryptCATPutAttrInfo"));
                }
            }
            if CryptCATPersistStore(h) == 0 {
                return Err(win("CryptCATPersistStore"));
            }
            Ok(())
        })();
        CryptCATClose(h);
        CryptReleaseContext(prov, 0);
        result.map(|_| cat)
    }
}

// mssign32.dll's SignerSignEx: documented, but not in windows-sys, so loaded by name with its documented structures.
#[repr(C)]
struct SignerFileInfo {
    cb_size: u32,
    file_name: PCWSTR,
    file: *mut c_void,
}
#[repr(C)]
struct SignerSubjectInfo {
    cb_size: u32,
    index: *mut u32,
    subject_choice: u32,
    file_info: *mut SignerFileInfo,
}
#[repr(C)]
struct SignerCertStoreInfo {
    cb_size: u32,
    signing_cert: *const CERT_CONTEXT,
    cert_policy: u32,
    cert_store: HCERTSTORE,
}
#[repr(C)]
struct SignerCert {
    cb_size: u32,
    cert_choice: u32,
    store_info: *mut SignerCertStoreInfo,
    hwnd: *mut c_void,
}
#[repr(C)]
struct SignerSignatureInfo {
    cb_size: u32,
    alg_hash: u32,
    attr_choice: u32,
    attr_authcode: *mut c_void,
    authenticated: *const CRYPT_ATTRIBUTES,
    unauthenticated: *const CRYPT_ATTRIBUTES,
}
type SignerSignExFn = unsafe extern "system" fn(
    u32,
    *mut SignerSubjectInfo,
    *mut SignerCert,
    *mut SignerSignatureInfo,
    *mut c_void,
    PCWSTR,
    *const CRYPT_ATTRIBUTES,
    *mut c_void,
    *mut *mut c_void,
) -> i32;
type SignerFreeFn = unsafe extern "system" fn(*mut c_void) -> i32;
const SIGNER_SUBJECT_FILE: u32 = 1;
const SIGNER_CERT_STORE: u32 = 2;
const SIGNER_CERT_POLICY_CHAIN: u32 = 2;
const SIGNER_NO_ATTR: u32 = 0;

unsafe fn acquire_key(machine: bool, delete: bool) -> Result<usize, Error> {
    let name = wide(KEY_CONTAINER);
    let base = CRYPT_SILENT | if machine { CRYPT_MACHINE_KEYSET } else { 0 };
    let mut prov = 0usize;
    if delete {
        CryptAcquireContextW(
            &mut prov,
            name.as_ptr(),
            std::ptr::null(),
            PROV_RSA_FULL,
            base | CRYPT_DELETEKEYSET,
        );
        return Ok(0);
    }
    if CryptAcquireContextW(
        &mut prov,
        name.as_ptr(),
        std::ptr::null(),
        PROV_RSA_FULL,
        base,
    ) == 0
        && CryptAcquireContextW(
            &mut prov,
            name.as_ptr(),
            std::ptr::null(),
            PROV_RSA_FULL,
            base | CRYPT_NEWKEYSET,
        ) == 0
    {
        return Err(win("CryptAcquireContext (key container)"));
    }
    Ok(prov)
}

/// Make a new key and a self-signed code-signing certificate, sign the catalog with it, then delete the key.
/// Returns the certificate (DER), which [`trust_certificate`] adds to the machine's stores. `machine` puts the key in
/// the machine's key store (needs administrator rights) instead of the user's; either way it is gone afterwards.
pub fn sign_catalog(cat: &Path, machine: bool) -> Result<Vec<u8>, Error> {
    // SAFETY: CryptoAPI calls on locals that outlive them; the key container is deleted on every path after it is made.
    unsafe {
        let prov = acquire_key(machine, false)?;
        let result = (|| {
            let mut key = 0usize;
            if CryptGenKey(
                prov,
                AT_SIGNATURE,
                (3072u32 << 16) | CRYPT_EXPORTABLE,
                &mut key,
            ) == 0
            {
                return Err(win("CryptGenKey"));
            }
            CryptDestroyKey(key);

            let subject = wide(CERT_SUBJECT);
            let mut n = 0u32;
            CertStrToNameW(
                X509_ASN_ENCODING,
                subject.as_ptr(),
                CERT_X500_NAME_STR,
                std::ptr::null(),
                std::ptr::null_mut(),
                &mut n,
                std::ptr::null_mut(),
            );
            let mut name = vec![0u8; n as usize];
            if CertStrToNameW(
                X509_ASN_ENCODING,
                subject.as_ptr(),
                CERT_X500_NAME_STR,
                std::ptr::null(),
                name.as_mut_ptr(),
                &mut n,
                std::ptr::null_mut(),
            ) == 0
            {
                return Err(win("CertStrToName"));
            }
            let blob = CRYPT_INTEGER_BLOB {
                cbData: n,
                pbData: name.as_mut_ptr(),
            };

            let mut code_signing = *b"1.3.6.1.5.5.7.3.3\0";
            let mut usages: [PSTR; 1] = [code_signing.as_mut_ptr()];
            let eku = CTL_USAGE {
                cUsageIdentifier: 1,
                rgpszUsageIdentifier: usages.as_mut_ptr(),
            };
            let mut eku_der = encode(X509_ENHANCED_KEY_USAGE, (&eku as *const CTL_USAGE).cast())?;
            let mut ext = [CERT_EXTENSION {
                pszObjId: szOID_ENHANCED_KEY_USAGE as PSTR,
                fCritical: 1,
                Value: CRYPT_INTEGER_BLOB {
                    cbData: eku_der.len() as u32,
                    pbData: eku_der.as_mut_ptr(),
                },
            }];
            let exts = CERT_EXTENSIONS {
                cExtension: 1,
                rgExtension: ext.as_mut_ptr(),
            };

            let mut container = wide(KEY_CONTAINER);
            let prov_info = CRYPT_KEY_PROV_INFO {
                pwszContainerName: container.as_mut_ptr(),
                pwszProvName: std::ptr::null_mut::<u16>() as PWSTR,
                dwProvType: PROV_RSA_FULL,
                dwFlags: if machine { CRYPT_MACHINE_KEYSET } else { 0 },
                cProvParam: 0,
                rgProvParam: std::ptr::null_mut(),
                dwKeySpec: AT_SIGNATURE,
            };
            let alg = CRYPT_ALGORITHM_IDENTIFIER {
                pszObjId: szOID_RSA_SHA256RSA as PSTR,
                Parameters: std::mem::zeroed(),
            };
            let end = SYSTEMTIME {
                wYear: 2056,
                wMonth: 1,
                wDayOfWeek: 0,
                wDay: 1,
                wHour: 0,
                wMinute: 0,
                wSecond: 0,
                wMilliseconds: 0,
            };
            let cert = CertCreateSelfSignCertificate(
                prov,
                &blob,
                0,
                &prov_info,
                &alg,
                std::ptr::null(),
                &end,
                &exts,
            );
            if cert.is_null() {
                return Err(win("CertCreateSelfSignCertificate"));
            }
            let der =
                std::slice::from_raw_parts((*cert).pbCertEncoded, (*cert).cbCertEncoded as usize)
                    .to_vec();
            let signed = sign_with(cat, cert);
            CertFreeCertificateContext(cert);
            signed.map(|_| der)
        })();
        CryptReleaseContext(prov, 0);
        acquire_key(machine, true)?; // the private key is deleted here, signed or not
        result
    }
}

unsafe fn sign_with(cat: &Path, cert: *const CERT_CONTEXT) -> Result<(), Error> {
    let lib = libloading::Library::new("mssign32.dll")
        .map_err(|e| Error::Transport(format!("mssign32.dll: {e}")))?;
    let sign: libloading::Symbol<SignerSignExFn> = lib
        .get(b"SignerSignEx\0")
        .map_err(|e| Error::Transport(format!("SignerSignEx: {e}")))?;
    let free: libloading::Symbol<SignerFreeFn> = lib
        .get(b"SignerFreeSignerContext\0")
        .map_err(|e| Error::Transport(format!("SignerFreeSignerContext: {e}")))?;

    // Authenticated attributes, as signtool and libwdi add them: an empty opus info and the "individual" statement type.
    let opus = SPC_SP_OPUS_INFO {
        pwszProgramName: std::ptr::null(),
        pMoreInfo: std::ptr::null_mut(),
        pPublisherInfo: std::ptr::null_mut(),
    };
    let mut opus_der = encode(
        SPC_SP_OPUS_INFO_OBJID,
        (&opus as *const SPC_SP_OPUS_INFO).cast(),
    )?;
    let mut individual: [PSTR; 1] = [SPC_INDIVIDUAL_SP_KEY_PURPOSE_OBJID as PSTR];
    let statement = SPC_STATEMENT_TYPE {
        cKeyPurposeId: 1,
        rgpszKeyPurposeId: individual.as_mut_ptr(),
    };
    let mut statement_der = encode(
        SPC_STATEMENT_TYPE_OBJID,
        (&statement as *const SPC_STATEMENT_TYPE).cast(),
    )?;
    let mut opus_blob = CRYPT_INTEGER_BLOB {
        cbData: opus_der.len() as u32,
        pbData: opus_der.as_mut_ptr(),
    };
    let mut statement_blob = CRYPT_INTEGER_BLOB {
        cbData: statement_der.len() as u32,
        pbData: statement_der.as_mut_ptr(),
    };
    let mut attrs = [
        CRYPT_ATTRIBUTE {
            pszObjId: SPC_SP_OPUS_INFO_OBJID as PSTR,
            cValue: 1,
            rgValue: &mut opus_blob,
        },
        CRYPT_ATTRIBUTE {
            pszObjId: SPC_STATEMENT_TYPE_OBJID as PSTR,
            cValue: 1,
            rgValue: &mut statement_blob,
        },
    ];
    let attributes = CRYPT_ATTRIBUTES {
        cAttr: 2,
        rgAttr: attrs.as_mut_ptr(),
    };

    let cat_w = wide(&cat.to_string_lossy());
    let mut file = SignerFileInfo {
        cb_size: std::mem::size_of::<SignerFileInfo>() as u32,
        file_name: cat_w.as_ptr(),
        file: std::ptr::null_mut(),
    };
    let mut index = 0u32;
    let mut subject = SignerSubjectInfo {
        cb_size: std::mem::size_of::<SignerSubjectInfo>() as u32,
        index: &mut index,
        subject_choice: SIGNER_SUBJECT_FILE,
        file_info: &mut file,
    };
    let mut store = SignerCertStoreInfo {
        cb_size: std::mem::size_of::<SignerCertStoreInfo>() as u32,
        signing_cert: cert,
        cert_policy: SIGNER_CERT_POLICY_CHAIN,
        cert_store: std::ptr::null_mut(),
    };
    let mut signer = SignerCert {
        cb_size: std::mem::size_of::<SignerCert>() as u32,
        cert_choice: SIGNER_CERT_STORE,
        store_info: &mut store,
        hwnd: std::ptr::null_mut(),
    };
    let mut sig = SignerSignatureInfo {
        cb_size: std::mem::size_of::<SignerSignatureInfo>() as u32,
        alg_hash: CALG_SHA_256,
        attr_choice: SIGNER_NO_ATTR,
        attr_authcode: std::ptr::null_mut(),
        authenticated: &attributes,
        unauthenticated: std::ptr::null(),
    };
    let mut context: *mut c_void = std::ptr::null_mut();
    let hr = sign(
        0,
        &mut subject,
        &mut signer,
        &mut sig,
        std::ptr::null_mut(),
        std::ptr::null(),
        std::ptr::null(),
        std::ptr::null_mut(),
        &mut context,
    );
    if !context.is_null() {
        free(context);
    }
    if hr != 0 {
        return Err(Error::Transport(format!(
            "SignerSignEx failed (0x{:08x})",
            hr as u32
        )));
    }
    Ok(())
}

unsafe fn open_machine_store(name: &str) -> Result<HCERTSTORE, Error> {
    let n = wide(name);
    let store = CertOpenStore(
        CERT_STORE_PROV_SYSTEM_W,
        X509_ASN_ENCODING,
        0,
        CERT_SYSTEM_STORE_LOCAL_MACHINE,
        n.as_ptr().cast(),
    );
    if store.is_null() {
        return Err(win(&format!("opening the machine's {name} store")));
    }
    Ok(store)
}

/// Remove every certificate with our subject from the machine's Root and TrustedPublisher stores. Needs administrator
/// rights. Returns how many were removed.
pub fn remove_certificates() -> Result<usize, Error> {
    let mut removed = 0;
    // SAFETY: store handles are closed; each found context is consumed by CertDeleteCertificateFromStore.
    unsafe {
        let subject = wide(CERT_SUBJECT);
        let mut n = 0u32;
        CertStrToNameW(
            X509_ASN_ENCODING,
            subject.as_ptr(),
            CERT_X500_NAME_STR,
            std::ptr::null(),
            std::ptr::null_mut(),
            &mut n,
            std::ptr::null_mut(),
        );
        let mut name = vec![0u8; n as usize];
        if CertStrToNameW(
            X509_ASN_ENCODING,
            subject.as_ptr(),
            CERT_X500_NAME_STR,
            std::ptr::null(),
            name.as_mut_ptr(),
            &mut n,
            std::ptr::null_mut(),
        ) == 0
        {
            return Err(win("CertStrToName"));
        }
        let blob = CRYPT_INTEGER_BLOB {
            cbData: n,
            pbData: name.as_mut_ptr(),
        };
        for store_name in ["Root", "TrustedPublisher"] {
            let store = open_machine_store(store_name)?;
            loop {
                let found = CertFindCertificateInStore(
                    store,
                    X509_ASN_ENCODING,
                    0,
                    CERT_FIND_SUBJECT_NAME,
                    (&blob as *const CRYPT_INTEGER_BLOB).cast(),
                    std::ptr::null(),
                );
                if found.is_null() {
                    break;
                }
                if CertDeleteCertificateFromStore(found) != 0 {
                    removed += 1;
                } else {
                    break;
                }
            }
            CertCloseStore(store, 0);
        }
    }
    Ok(removed)
}

/// Add the certificate to the machine's Root and TrustedPublisher stores, so Windows accepts the catalog it signed.
/// Earlier certificates of ours are removed first. Needs administrator rights.
pub fn trust_certificate(der: &[u8]) -> Result<(), Error> {
    remove_certificates()?;
    // SAFETY: as above.
    unsafe {
        for store_name in ["Root", "TrustedPublisher"] {
            let store = open_machine_store(store_name)?;
            let ok = CertAddEncodedCertificateToStore(
                store,
                X509_ASN_ENCODING,
                der.as_ptr(),
                der.len() as u32,
                CERT_STORE_ADD_REPLACE_EXISTING,
                std::ptr::null_mut(),
            );
            CertCloseStore(store, 0);
            if ok == 0 {
                return Err(win(&format!("adding the certificate to {store_name}")));
            }
        }
    }
    Ok(())
}

fn pnputil(args: &[&str]) -> Result<(i32, String), Error> {
    let exe = std::env::var("SystemRoot")
        .map(|r| PathBuf::from(r).join("System32").join("pnputil.exe"))
        .unwrap_or_else(|_| "pnputil.exe".into());
    let out = Command::new(exe)
        .args(args)
        .output()
        .map_err(|e| Error::Transport(format!("pnputil: {e}")))?;
    let text =
        String::from_utf8_lossy(&out.stdout).into_owned() + &String::from_utf8_lossy(&out.stderr);
    Ok((out.status.code().unwrap_or(-1), text))
}

pub fn is_admin() -> bool {
    // SAFETY: no arguments.
    unsafe { windows_sys::Win32::UI::Shell::IsUserAnAdmin() != 0 }
}

/// The whole install for these ids, from a working folder: INF, catalog, key, signature, key deleted, certificate
/// trusted, driver added and installed on any matching device that is connected. Needs administrator rights.
pub fn install(dir: &Path, ids: &[DriverId]) -> Result<String, Error> {
    install_with(dir, ids, false)
}

/// ERROR_NO_SUCH_DEVINST, from SetupAPI: no connected device has the id.
const ERROR_NO_SUCH_DEVINST: u32 = 0xE000_020B;

/// Put the driver package on the connected device with this hardware id even when another driver (Zadig's) has it,
/// as libwdi does: `UpdateDriverForPlugAndPlayDevicesW` with `INSTALLFLAG_FORCE`. True when Windows wants a restart to
/// finish. Needs administrator rights.
pub fn force_onto_device(inf: &Path, hardware_id: &str) -> Result<bool, Error> {
    use windows_sys::Win32::Devices::DeviceAndDriverInstallation::{
        UpdateDriverForPlugAndPlayDevicesW, INSTALLFLAG_FORCE,
    };
    let hw = wide(hardware_id);
    let path = wide(&inf.to_string_lossy());
    let mut reboot = 0;
    // SAFETY: both strings are NUL-terminated and outlive the call; no parent window.
    let ok = unsafe {
        UpdateDriverForPlugAndPlayDevicesW(
            std::ptr::null_mut(),
            hw.as_ptr(),
            path.as_ptr(),
            INSTALLFLAG_FORCE,
            &mut reboot,
        )
    };
    if ok != 0 {
        return Ok(reboot != 0);
    }
    // SAFETY: reads the calling thread's last error.
    if unsafe { GetLastError() } == ERROR_NO_SUCH_DEVINST {
        return Err(Error::Refused(format!(
            "the camera ({hardware_id}) isn't connected, so its driver wasn't replaced"
        )));
    }
    Err(win("putting the driver on the camera"))
}

/// [`install`], and with `replace` the package is then forced onto the connected Mass Storage id (`ids[0]`), taking it
/// from the driver it had (Zadig's). Needs administrator rights.
pub fn install_with(dir: &Path, ids: &[DriverId], replace: bool) -> Result<String, Error> {
    if !is_admin() {
        return Err(Error::Refused(
            "the driver install needs administrator rights; nothing was changed".into(),
        ));
    }
    let inf = write_package(dir, ids)?;
    let cat = create_catalog(dir, ids)?;
    let der = sign_catalog(&cat, true)?;
    trust_certificate(&der)?;
    let (code, mut text) = pnputil(&["/add-driver", &inf.to_string_lossy(), "/install"])?;
    // 0 = done; 3010 = done, a restart finishes it; 259 = added, no matching device connected now.
    if code == 0 || code == 3010 || code == 259 {
        if replace {
            let first = ids
                .first()
                .ok_or_else(|| Error::Refused("no camera id".into()))?;
            let hw = first.hardware_id();
            let reboot = force_onto_device(&inf, &hw)?;
            text += &format!(
                "\nThe app's driver now has {hw} (it had another driver).{}\n",
                if reboot {
                    " Windows asks for a restart to finish."
                } else {
                    ""
                }
            );
        }
        Ok(text)
    } else {
        Err(Error::Transport(format!(
            "pnputil /add-driver ended with {code}: {}",
            text.trim()
        )))
    }
}

/// The driver store's names (oemNN.inf) of every package of ours.
pub fn installed_packages() -> Result<Vec<String>, Error> {
    let (_, text) = pnputil(&["/enum-drivers"])?;
    Ok(packages_in(&text))
}

/// Our packages in the list `pnputil /enum-drivers` prints. Its labels are in Windows' own language and code page
/// ("Published Name", "Nome pubblicato"), so no label is read, only the file name each line ends with: a package's
/// lines stand together, first its name in the driver store, then the one it came with. An empty line ends a package, so
/// a neighbour is never taken for ours ([`restore`] removes what this returns).
fn packages_in(text: &str) -> Vec<String> {
    let mut found = Vec::new();
    let mut in_store: Option<&str> = None;
    for line in text.lines() {
        if line.trim().is_empty() {
            in_store = None;
            continue;
        }
        let name = line
            .rsplit(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-')))
            .find(|w| !w.is_empty())
            .unwrap_or_default();
        if is_store_name(name) {
            in_store = Some(name);
        } else if name.to_ascii_lowercase().ends_with(".inf") {
            let ours = name.eq_ignore_ascii_case(INF_NAME);
            found.extend(in_store.take().filter(|_| ours).map(String::from));
        }
    }
    found
}

/// oem, a number, .inf: how Windows names every package in the driver store.
fn is_store_name(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    name.strip_prefix("oem")
        .and_then(|n| n.strip_suffix(".inf"))
        .is_some_and(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit()))
}

/// Undo [`install`]: remove our driver packages (Windows puts its own drivers back on the next connect) and our
/// certificates. Needs administrator rights.
pub fn restore() -> Result<String, Error> {
    if !is_admin() {
        return Err(Error::Refused(
            "restoring Windows' drivers needs administrator rights; nothing was changed".into(),
        ));
    }
    let mut report = String::new();
    for oem in installed_packages()? {
        let (code, text) = pnputil(&["/delete-driver", &oem, "/uninstall", "/force"])?;
        report.push_str(&format!(
            "{oem}: {}\n",
            if code == 0 {
                "removed".to_string()
            } else {
                format!("pnputil ended with {code}: {}", text.trim())
            }
        ));
    }
    let n = remove_certificates()?;
    report.push_str(&format!("certificates removed: {n}\n"));
    Ok(report)
}

/// Run a program with administrator rights (Windows asks the user) and wait for it: the app runs itself this way for
/// [`install`] and [`restore`]. Returns its exit code.
pub fn run_elevated(exe: &Path, args: &str) -> Result<u32, Error> {
    use windows_sys::Win32::System::Threading::{
        GetExitCodeProcess, WaitForSingleObject, INFINITE,
    };
    use windows_sys::Win32::UI::Shell::{
        ShellExecuteExW, SEE_MASK_NOCLOSEPROCESS, SHELLEXECUTEINFOW,
    };
    let verb = wide("runas");
    let file = wide(&exe.to_string_lossy());
    let params = wide(args);
    // SAFETY: the info block and its strings outlive the call; the process handle is closed after the wait.
    unsafe {
        let mut info: SHELLEXECUTEINFOW = std::mem::zeroed();
        info.cbSize = std::mem::size_of::<SHELLEXECUTEINFOW>() as u32;
        info.fMask = SEE_MASK_NOCLOSEPROCESS;
        info.lpVerb = verb.as_ptr();
        info.lpFile = file.as_ptr();
        info.lpParameters = params.as_ptr();
        info.nShow = 0;
        if ShellExecuteExW(&mut info) == 0 {
            // ERROR_CANCELLED: the person said no to Windows' prompt.
            if GetLastError() == 1223 {
                return Err(Error::Refused(
                    "Windows' permission prompt was declined; nothing was changed".into(),
                ));
            }
            return Err(win("starting the elevated helper"));
        }
        WaitForSingleObject(info.hProcess, INFINITE);
        let mut code = 0u32;
        GetExitCodeProcess(info.hProcess, &mut code);
        CloseHandle(info.hProcess);
        Ok(code)
    }
}

/// One driver change, made with administrator rights. A program starts a copy of itself elevated with
/// [`DriverStep::args`] ([`ask_elevated`]); the copy reads them back with [`DriverStep::parse`], makes the change with
/// [`run_step`] and leaves its report in a file the first program reads and deletes. The app and `alpk-dev` both work
/// this way.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DriverStep {
    /// Install WinUSB for one camera, by its Mass Storage product id (and the service-mode ids, as [`ids_for`]).
    Install { pid: u16 },
    /// The same, and then take the camera's Mass Storage id from the driver it has (Zadig's) ([`install_with`]).
    Replace { pid: u16 },
    /// Remove our driver packages and certificates; Windows puts its own drivers back on the next connect.
    Restore,
}

/// The report file's name starts with this; the elevated copy writes no other file.
pub const REPORT_PREFIX: &str = "alpk-driver-";

impl DriverStep {
    /// The elevated copy's arguments: `{flag} install --pid 3493 --elevated-report "<report>"`.
    pub fn args(&self, flag: &str, report: &Path) -> String {
        let what = match self {
            DriverStep::Install { pid } => format!("install --pid {pid}"),
            DriverStep::Replace { pid } => format!("replace --pid {pid}"),
            DriverStep::Restore => "restore".into(),
        };
        format!("{flag} {what} --elevated-report \"{}\"", report.display())
    }

    /// The step and report file in a program's arguments; None when `flag` is not among them. Only a Sony Mass Storage
    /// id is accepted (never a service-mode id or 0), and only a report file named as ours.
    pub fn parse(args: &[String], flag: &str) -> Option<Result<(DriverStep, PathBuf), Error>> {
        let at = args.iter().position(|a| a == flag)?;
        let rest = &args[at + 1..];
        let value = |name: &str| {
            rest.iter()
                .position(|a| a == name)
                .and_then(|i| rest.get(i + 1))
                .cloned()
        };
        Some((|| {
            let report = PathBuf::from(
                value("--elevated-report")
                    .ok_or_else(|| Error::Refused("no report file given".into()))?,
            );
            let name = report
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or_default();
            if !(name.starts_with(REPORT_PREFIX) && name.ends_with(".txt")) {
                return Err(Error::Refused(format!(
                    "not a driver report file: {}",
                    report.display()
                )));
            }
            let step = match rest.first().map(String::as_str) {
                Some(what @ ("install" | "replace")) => {
                    let pid = value("--pid")
                        .and_then(|p| p.parse::<u16>().ok())
                        .ok_or_else(|| Error::Refused("no camera id".into()))?;
                    if pid == 0 || super::SERVICE_PIDS.contains(&pid) {
                        return Err(Error::Refused(format!(
                            "0x{pid:04x} is not a camera's Mass Storage id"
                        )));
                    }
                    if what == "install" {
                        DriverStep::Install { pid }
                    } else {
                        DriverStep::Replace { pid }
                    }
                }
                Some("restore") => DriverStep::Restore,
                other => {
                    return Err(Error::Refused(format!(
                        "unknown driver step {}",
                        other.unwrap_or("(none)")
                    )))
                }
            };
            Ok((step, report))
        })())
    }
}

/// A new report file's path in the temporary folder.
pub fn report_path() -> PathBuf {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos())
        .unwrap_or_default();
    std::env::temp_dir().join(format!("{REPORT_PREFIX}{}-{nanos}.txt", std::process::id()))
}

/// pnputil can name a device by its instance id, whose last part is often the serial number: keep the ids, drop that
/// part.
pub fn scrub_instance_ids(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(i) = rest.find("PID_") {
        let tail = &rest[i + 4..];
        let hex = tail.chars().take_while(|c| c.is_ascii_hexdigit()).count();
        if hex == 4 && tail[4..].starts_with('\\') {
            out.push_str(&rest[..i + 9]);
            out.push('\u{2026}');
            let after = &tail[5..];
            let end = after
                .find(|c: char| c.is_whitespace() || c == ',' || c == ';')
                .unwrap_or(after.len());
            rest = &after[end..];
        } else {
            out.push_str(&rest[..i + 4]);
            rest = tail;
        }
    }
    out.push_str(rest);
    out
}

/// Make the change (administrator rights needed) and say what happened, always ending with our packages as they are
/// now. True when the change went through.
pub fn run_step(step: DriverStep) -> (bool, String) {
    let mut out = String::new();
    let work = std::env::temp_dir().join(format!("alpk-driver-package-{}", std::process::id()));
    let done = match step {
        DriverStep::Install { pid } | DriverStep::Replace { pid } => {
            let replace = matches!(step, DriverStep::Replace { .. });
            install_with(&work, &ids_for(Some(pid)), replace).map(|t| {
                out += t.trim_end();
                out += "\nInstalled. Unplug the camera and plug it in again.\n";
            })
        }
        DriverStep::Restore => restore().map(|t| out += &t),
    };
    let _ = std::fs::remove_dir_all(&work);
    if let Err(e) = &done {
        out += &format!("FAILED: {e}\n");
    }
    match installed_packages() {
        Ok(p) => out += &format!("our driver packages: {p:?}\n"),
        Err(e) => out += &format!("our driver packages: could not be listed ({e})\n"),
    }
    (done.is_ok(), scrub_instance_ids(&out))
}

/// The elevated copy's last act: its report, into a new file (never over an existing one).
pub fn write_report(path: &Path, text: &str) -> Result<(), Error> {
    use std::io::Write;
    std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .and_then(|mut f| f.write_all(text.as_bytes()))
        .map_err(|e| Error::Transport(format!("writing the driver report: {e}")))
}

/// Ask Windows to run `exe` with administrator rights for this step (Windows shows its permission prompt) and wait.
/// Returns whether the change went through, and the elevated copy's report.
pub fn ask_elevated(exe: &Path, flag: &str, step: DriverStep) -> Result<(bool, String), Error> {
    let report = report_path();
    let code = run_elevated(exe, &step.args(flag, &report))?;
    let text = std::fs::read_to_string(&report)
        .unwrap_or_else(|_| "(the elevated step left no report)\n".into());
    let _ = std::fs::remove_file(&report);
    Ok((code == 0, text))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(s: &str) -> Vec<String> {
        s.split(' ').map(String::from).collect()
    }

    #[test]
    fn a_driver_step_goes_through_its_arguments_and_back() {
        let report = std::env::temp_dir().join("alpk-driver-1-2.txt");
        for step in [
            DriverStep::Install { pid: 0x0DA5 },
            DriverStep::Replace { pid: 0x0DA5 },
            DriverStep::Restore,
        ] {
            let a = step.args("--alpk-driver", &report).replace('"', "");
            let mut list = vec!["app.exe".to_string()];
            list.extend(args(&a));
            if report.to_string_lossy().contains(' ') {
                continue;
            }
            let (back, path) = DriverStep::parse(&list, "--alpk-driver").unwrap().unwrap();
            assert_eq!((back, path), (step, report.clone()));
        }
        assert!(DriverStep::parse(&args("app.exe --other"), "--alpk-driver").is_none());
    }

    #[test]
    fn a_driver_step_refuses_service_ids_and_other_files() {
        let bad = [
            "--alpk-driver install --pid 822 --elevated-report alpk-driver-1.txt",
            "--alpk-driver install --pid 0 --elevated-report alpk-driver-1.txt",
            "--alpk-driver install --elevated-report alpk-driver-1.txt",
            "--alpk-driver install --pid 3493 --elevated-report C:\\Windows\\win.ini",
            "--alpk-driver install --pid 3493",
            "--alpk-driver replace --pid 822 --elevated-report alpk-driver-1.txt",
            "--alpk-driver replace --elevated-report alpk-driver-1.txt",
            "--alpk-driver replace --pid 3493 --elevated-report C:\\Windows\\win.ini",
            "--alpk-driver format --elevated-report alpk-driver-1.txt",
        ];
        for b in bad {
            assert!(
                DriverStep::parse(&args(b), "--alpk-driver")
                    .unwrap()
                    .is_err(),
                "{b}"
            );
        }
    }

    /// Three packages as pnputil lists them, ours in the middle, with these labels.
    fn listed(title: &str, store: &str, original: &str, other: &str) -> String {
        let one = |oem: &str, inf: &str, by: &str| {
            format!("{store}{oem}\r\n{original}{inf}\r\n{other}{by}\r\n{other}12/09/2026 1.0.0.0\r\n\r\n")
        };
        format!("{title}\r\n\r\n")
            + &one("oem2.inf", "netwtw14.inf", "Intel")
            + &one("oem148.inf", INF_NAME, PROVIDER)
            + &one("oem7.inf", "nv_dispi.inf", "NVIDIA")
    }

    #[test]
    fn our_package_is_found_whatever_language_windows_speaks() {
        // As Windows' own language files have them, and in the byte forms its console prints: code page 932 is no UTF-8.
        let japanese = |b: &[u8]| String::from_utf8_lossy(b).into_owned();
        let store = japanese(b"\x8c\xf6\x8a\x4a\x96\xbc:     ");
        let original = japanese(b"\x8c\xb3\x82\xcc\x96\xbc\x91\x4f:      ");
        for (title, store, original, other) in [
            (
                "Microsoft PnP Utility",
                "Published Name:     ",
                "Original Name:      ",
                "Provider Name:      ",
            ),
            ("Microsoft PnP", &store, &original, "x:      "),
            (
                "公開",
                "公開名:     ",
                "元の名前:      ",
                "署名者名:        ",
            ),
            // Made-up forms: a space or a wide colon before the name, a label that holds a file name, no colon, marks behind it.
            (
                "",
                "Nom :\u{a0}",
                "Nom d’origine :\u{a0}",
                "Fournisseur :\u{a0}",
            ),
            ("", "名称：", "原始：", "提供者："),
            ("", "a.inf ", "b.inf ", "oem "),
        ] {
            let text = listed(title, store, original, other);
            assert_eq!(packages_in(&text), ["oem148.inf"], "{text}");
            assert_eq!(packages_in(&text.replace("\r\n", "\n")), ["oem148.inf"]);
            assert_eq!(
                packages_in(&text.replace(".inf\r\n", ".inf\u{200f}\r\n")),
                ["oem148.inf"]
            );
        }
    }

    #[test]
    fn only_our_own_package_is_ever_named() {
        let t = |s: &str| packages_in(s);
        assert!(t("").is_empty());
        assert!(t("Microsoft PnP Utility\r\n\r\nNo driver packages.\r\n").is_empty());
        assert!(t(&listed("", "A: ", "B: ", "C: ").replace(INF_NAME, "camera.inf")).is_empty());
        assert!(
            t(&listed("", "A: ", "B: ", "C: ").replace(INF_NAME, "my_alpk_camera.inf")).is_empty()
        );
        // Two of ours, in capitals too: both.
        let two = listed("", "A: ", "B: ", "C: ").replace("netwtw14.inf", "ALPK_CAMERA.INF");
        assert_eq!(t(&two), ["oem2.inf", "oem148.inf"]);
        // The name it came with stands first, or alone, or a line is missing: nothing is found, never the package before it.
        assert!(t("A: oem2.inf\nB: x.inf\n\nB: alpk_camera.inf\nA: oem148.inf\n").is_empty());
        assert!(t("A: oem2.inf\nB: x.inf\n\nB: alpk_camera.inf\n").is_empty());
        assert!(t("A: oem2.inf\nB: x.inf\nB: alpk_camera.inf\n").is_empty());
        // Not a name of the driver store.
        for bad in [
            "oem.inf",
            "oemx1.inf",
            "oem1.inf2",
            "oem1x.inf",
            "xoem1.inf",
            "oem1.cat",
        ] {
            assert!(t(&format!("A: {bad}\nB: {INF_NAME}\n")).is_empty(), "{bad}");
        }
    }

    #[test]
    fn instance_ids_lose_their_serial_part() {
        let t = "Driver package installed on USB\\VID_054C&PID_0DA5\\1234567890AB.\nUSB\\VID_054C&PID_0336 ok; PID_12";
        let s = scrub_instance_ids(t);
        assert!(!s.contains("1234567890AB"), "{s}");
        assert!(s.contains("USB\\VID_054C&PID_0DA5\\\u{2026}"));
        assert!(s.contains("USB\\VID_054C&PID_0336 ok; PID_12"));
    }

    #[test]
    fn the_report_is_never_written_over_a_file() {
        let p = report_path();
        write_report(&p, "one").unwrap();
        assert!(write_report(&p, "two").is_err());
        assert_eq!(std::fs::read_to_string(&p).unwrap(), "one");
        let _ = std::fs::remove_file(&p);
    }

    #[test]
    fn the_inf_binds_winusb_to_exactly_the_cameras_ids() {
        let ids = ids_for(Some(0x0DA5));
        let t = inf_text(&ids, "12/09/2026");
        for hw in [
            "USB\\VID_054C&PID_0DA5",
            "USB\\VID_054C&PID_0336",
            "USB\\VID_054C&PID_02A9",
        ] {
            assert_eq!(
                t.matches(hw).count(),
                2,
                "{hw} in both architecture sections"
            );
        }
        assert!(t.contains("Include = winusb.inf") && t.contains("Needs = WINUSB.NT"));
        assert!(
            t.contains(&format!("CatalogFile = {CAT_NAME}"))
                && t.contains("DriverVer = 12/09/2026, 1.0.0.0")
        );
        assert!(
            !t.contains("CoInstallers"),
            "Windows 10 and later need no co-installer"
        );
        assert!(t.lines().all(|l| l.is_ascii()));
    }

    #[test]
    fn the_driver_date_looks_like_an_inf_date() {
        let d = driver_date();
        assert_eq!(d.len(), 10);
        assert_eq!(&d[2..3], "/");
        assert!(d[6..].parse::<u32>().unwrap() >= 2026);
    }

    #[test]
    fn the_package_and_its_catalog_are_made_without_rights() {
        let dir = std::env::temp_dir().join(format!("alpk-winsetup-test-{}", std::process::id()));
        let ids = ids_for(Some(0x0DA5));
        let inf = write_package(&dir, &ids).unwrap();
        let raw = std::fs::read(&inf).unwrap();
        assert_eq!(&raw[..2], &[0xFF, 0xFE]);
        let cat = create_catalog(&dir, &ids).unwrap();
        let bytes = std::fs::read(&cat).unwrap();
        assert!(bytes.len() > 200 && bytes[0] == 0x30, "a DER catalog");
        let _ = std::fs::remove_dir_all(&dir);
    }
}
