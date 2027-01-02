"""Sony ILCE-7RM4 (a7R IV) offline-sourced reference target profile.

The original a7R IV (updater model 0x91030010, firmware 1.20), not the a7R IVA
(0x91030003, registered in ilce_7rm4a.py). Different kernel build; no value is
shared between the two bodies. Every claim is decoded from this body's own
packaged 1.20 image — see docs/evidence/2800006-ilce-7rm4-offline-sourced-profile.md.
"""
from __future__ import annotations

from src.a6400.targets.profile import (
    EvidenceRef,
    PID_TIER_STOCK,
    STATUS_REFERENCE,
    TargetProfile,
    UsbIdentity,
    UsbPid,
)

# Provisional evidence id; renumber with the doc on merge.
E2800006 = "docs/evidence/2800006-ilce-7rm4-offline-sourced-profile.md"

_IMG = "this body's own nflasha3/vmlinux.bin a2cf963b25e69a083d97324c381dec22f920ce6438ac3cdd189725f536304ca0 (build Sony CE Linux 8.2.6.0, jp10239@dic-build-scm-353, 2020-07-15)"

ILCE_7RM4 = TargetProfile(
    target_id="ilce_7rm4",
    model_name="Sony ILCE-7RM4 (a7R IV)",
    status=STATUS_REFERENCE,
    soc_verified=True,
    firmware_version="1.20",
    kernel_version="3.0.27_nl-rt106+ SMP preempt mod_unload ARMv7",
    kallsyms={
        "usb_gadgetcore_ioctl": 0x602BB810,
        "usb_gadgetcore_register_driver": 0x602BB5DC,
        "usb_gadgetcore_unregister_driver": 0x602BB52C,
        "usb_gcw_start": 0x602C07C4,
        "usb_gcw_stop": 0x602C0800,
        "setup_req": 0x602BC470,
        "make_config_desc": 0x602BEC20,
    },
    uipc_queues={},
    usb=UsbIdentity(
        vid=0x054C,
        pids={
            "stock_0448": UsbPid(0x0448, PID_TIER_STOCK),
            "stock_047d": UsbPid(0x047D, PID_TIER_STOCK),
            "stock_03e2": UsbPid(0x03E2, PID_TIER_STOCK),
            "stock_0bee": UsbPid(0x0BEE, PID_TIER_STOCK),
            "stock_0bef": UsbPid(0x0BEF, PID_TIER_STOCK),
            "stock_0bfe": UsbPid(0x0BFE, PID_TIER_STOCK),
            "stock_0bff": UsbPid(0x0BFF, PID_TIER_STOCK),
            "stock_0c13": UsbPid(0x0C13, PID_TIER_STOCK),
            "stock_0c14": UsbPid(0x0C14, PID_TIER_STOCK),
            "stock_0ca7": UsbPid(0x0CA7, PID_TIER_STOCK),
            "stock_0ca8": UsbPid(0x0CA8, PID_TIER_STOCK),
            "stock_0cc9": UsbPid(0x0CC9, PID_TIER_STOCK),
            "stock_0cca": UsbPid(0x0CCA, PID_TIER_STOCK),
            "stock_0d0d": UsbPid(0x0D0D, PID_TIER_STOCK),
            "stock_0d0e": UsbPid(0x0D0E, PID_TIER_STOCK),
            "stock_0d11": UsbPid(0x0D11, PID_TIER_STOCK),
            "stock_0d12": UsbPid(0x0D12, PID_TIER_STOCK),
        },
        bcd_device=0x0200,
    ),
    modules={},
    sources={
        "firmware_version": (
            EvidenceRef(E2800006, "packaged updater 1.20; config.yaml fdat.version '1.20', model 0x91030010"),
        ),
        "kernel_version": (EvidenceRef(E2800006, f"vermagic banner in {_IMG}"),),
        "kallsyms.usb_gadgetcore_ioctl": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.usb_gadgetcore_register_driver": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.usb_gadgetcore_unregister_driver": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.usb_gcw_start": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.usb_gcw_stop": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.setup_req": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "kallsyms.make_config_desc": (EvidenceRef(E2800006, f"decoded from {_IMG}"),),
        "usb": (
            EvidenceRef(
                E2800006,
                "normalUsbDescriptors in this body's config.yaml "
                "9c56e2ccce97413166a94aae8c7205df7b05ff8d1fb7066a1a38f0e3eace62e6; 17 pairs, vid 0x54C",
            ),
        ),
    },
    boundaries=(
        "Offline packaged firmware only (E2800006): no camera, USB, /proc, module or memory read was "
        "performed. The kernel, symbol and descriptor claims are exact for the packaged 1.20 image, "
        "not for an arbitrary boot.",
        "This is the original ILCE-7RM4 (fdat.model 0x91030010), a distinct kernel build from the "
        "ILCE-7RM4A (0x91030003, E0570). Do not copy an address between the two bodies.",
        "The 1.20 toolchain is Sony CE Linux 8.2.6.0 (2020-07-15) — the a6400/a6100/a6600 generation, "
        "older than the a7R IVA's 8.2.7.6. The 8.2.6.0 bodies are the closer address reference.",
        "A resolved kallsyms symbol is presence evidence, not loadability or callability proof.",
        "soc_verified rests on the package's own crypterName: CXD90045 statement, stronger than a model "
        "name and weaker than reading /proc/cpuinfo on the body.",
        "product_code is unknown: it needs a physical GetModelInfo read (as E0646 did for the a7R IVA), "
        "which has not been done on this body.",
        "No observed mass-storage or PC-remote PID is claimed: the 17 PIDs are the stock descriptor set "
        "from config.yaml, and no physical USB capture of this body exists yet.",
        "uipc_queues is empty: those handles come from a live /proc/osal/uipc read and are per-boot.",
        "No modules are claimed: the module set was not inventoried against a live load.",
        "av-cam.bin / libmpr.so / libObj.so hook addresses are NOT mapped here and must be re-derived "
        "from this 1.20 image before any mod can target the body.",
    ),
    notes=(
        "Offline-sourced from its own packaged updater (ILCE-7RM4 firmware 1.20). libJiritsu.so in this "
        "image carries the literal /tmp/jiritsu/libJit.so path and the dlopen import — the same "
        "SET_FILE2 -> dlopen scaffolding the a7R IVA RAM-only install route uses (E0895/E0901) — but "
        "this is a static presence observation only; nothing was run and the AdjustControl command map "
        "was not re-derived for 1.20."
    ),
)
