"""Sony DSC-ZV1 (ZV-1) reference target profile."""
from __future__ import annotations

from src.a6400.targets.profile import (
    PID_TIER_OBSERVED,
    STATUS_REFERENCE,
    EvidenceRef,
    ModuleComponent,
    TargetProfile,
    UsbIdentity,
    UsbPid,
)

E2800001 = "docs/evidence/2800001-dsc-zv1-offline-profile-and-usb-identity.md"
E0479 = "docs/evidence/0479-uvc-is-a-module-package-delta.md"
E0480 = "docs/evidence/0480-ten-bodies-gain-kernel-symbols-offline.md"

DSC_ZV1 = TargetProfile(
    target_id="dsc_zv1",
    model_name="Sony DSC-ZV1 (ZV-1)",
    status=STATUS_REFERENCE,
    soc_verified=True,
    firmware_version="2.01",
    kernel_version="3.0.27_nl-rt106+ SMP preempt mod_unload ARMv7",
    kallsyms={
        "do_PrefetchAbort": 0x601085EC,
        "do_page_fault": 0x60116D94,
        "make_config_desc": 0x602BFF38,
        "ret_to_user": 0x6010DF34,
        "setup_req": 0x602BD70C,
        "usb_gadgetcore_ioctl": 0x602BCA2C,
        "usb_gadgetcore_register_driver": 0x602BC7E0,
        "usb_gadgetcore_unregister_driver": 0x602BC730,
        "usb_gcw_start": 0x602C1B80,
        "usb_gcw_stop": 0x602C1BBC,
    },
    uipc_queues={},
    usb=UsbIdentity(
        vid=0x054C,
        pids={
            "mass_storage": UsbPid(0x0C1A, PID_TIER_OBSERVED),
            "mtp": UsbPid(0x0C1B, PID_TIER_OBSERVED),
            "pc_remote": UsbPid(0x0C44, PID_TIER_OBSERVED),
            "usb_streaming": UsbPid(0x0DE4, PID_TIER_OBSERVED),
        },
        bcd_device=0x0200,
    ),
    modules={
        "usbg_video.ko": ModuleComponent(
            size=20680,
            sha256="fa9405dcc0b4165f1a8460271f16058f9f190ac722870dffb82ec0e81fc54ff8",
            role="UVC gadget video driver (DSC-ZV1 2.01 stock package)",
        ),
        "usbg_audio.ko": ModuleComponent(
            size=20468,
            sha256="18e182ac6aa9992f73738fcee8b2de70222aba6e7ac1270c1c3e3e69aeb45939",
            role="UVC audio gadget driver (DSC-ZV1 2.01 stock package)",
        ),
        "libInfraStreamingUsb.so": ModuleComponent(
            size=52424,
            sha256="bd883ca8fe72930072fbc04570008732c33b351cda9f1f15e469e3a2b824c0cb",
            role="USB streaming host start/stop and UVC state machine library",
        ),
        "libInfraUsbCmn.so": ModuleComponent(
            size=93816,
            sha256="159f5a8931f19fa46c97fc65a29c92043a1c26c938c4dd3ceee9f4a81d8adbc2",
            role="USB gadget common streaming and buffer API library",
        ),
        "devno.ko": ModuleComponent(
            size=4368,
            sha256="df6eecc5e3a8dd9ac8655e406e7b2f676b3c707a56bf53786f8007fc2876627b",
            role="Device-node registration module (nflasha7 / initrd.img)",
        ),
    },
    sources={
        "firmware_version": (
            EvidenceRef(E2800001, "Update_DSCZV1V201.exe (6b32c867) config.yaml version 2.01, model 0x91020014"),
        ),
        "kernel_version": (
            EvidenceRef(E2800001, "vermagic in vmlinux.bin af6d4e97"),
        ),
        "kallsyms.do_PrefetchAbort": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
        ),
        "kallsyms.do_page_fault": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
        ),
        "kallsyms.make_config_desc": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602bff38"),
        ),
        "kallsyms.ret_to_user": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
        ),
        "kallsyms.setup_req": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602bd70c"),
        ),
        "kallsyms.usb_gadgetcore_ioctl": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602bca2c"),
        ),
        "kallsyms.usb_gadgetcore_register_driver": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602bc7e0"),
        ),
        "kallsyms.usb_gadgetcore_unregister_driver": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
        ),
        "kallsyms.usb_gcw_start": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602c1b80"),
        ),
        "kallsyms.usb_gcw_stop": (
            EvidenceRef(E2800001, "decoded from vmlinux.bin af6d4e97"),
            EvidenceRef(E0480, "offline ZV-1 8.2.6.0 kallsyms table: 0x602c1bbc"),
        ),
        "usb": (
            EvidenceRef(
                E2800001,
                "read-only host lsusb -v on physical DSC-ZV1 2.01 (bcdDevice 0x0200): 054C:0C1A (Mass Storage), 0C1B (MTP), 0C44 (PC Remote), 0DE4 (USB Streaming UVC/UAC1)",
            ),
        ),
        "modules.usbg_video.ko": (
            EvidenceRef(E2800001, "extracted from Update_DSCZV1V201.exe nflasha15"),
            EvidenceRef(E0479, "ZV-1 usbg_video.ko 20,680 B fa9405dc"),
        ),
        "modules.usbg_audio.ko": (
            EvidenceRef(E2800001, "extracted from Update_DSCZV1V201.exe nflasha15"),
            EvidenceRef(E0479, "ZV-1 usbg_audio.ko 20,468 B 18e182ac"),
        ),
        "modules.libInfraStreamingUsb.so": (
            EvidenceRef(E2800001, "extracted from Update_DSCZV1V201.exe nflasha15"),
        ),
        "modules.libInfraUsbCmn.so": (
            EvidenceRef(E2800001, "extracted from Update_DSCZV1V201.exe nflasha15"),
        ),
        "modules.devno.ko": (
            EvidenceRef(E2800001, "extracted from Update_DSCZV1V201.exe nflasha7 / initrd.img"),
        ),
    },
    boundaries=(
        "Offline packaged firmware plus host-side read-only lsusb only: no live /proc, /dev/mem, GetModelInfo, or flash capture has been run on this body.",
        "uipc_queues is empty until a live read-only /proc/osal/uipc capture or body-specific disassembly is recorded.",
        "product_code remains unknown until a native GetModelInfo pass is recorded.",
    ),
    notes="Reference CXD90045 UVC-capable body (DSC-ZV1 2.01, model 0x91020014).",
)
