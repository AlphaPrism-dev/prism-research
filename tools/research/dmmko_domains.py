#!/usr/bin/env python3
"""Domain definitions for the ``dmm.ko`` kernel module mass-research project.

Covers ``kmod/dmm.ko`` (84,896 B ELF32 ARM relocatable Linux kernel module) on
ILCE-6400 FW 2.00: every named ``STT_FUNC`` symbol, ``__ksymtab`` export,
``STT_OBJECT`` global, ``SHN_UNDEF`` kernel/OSAL import, and ``.rodata`` string.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class DomainDef:
    id: str
    phase: int
    milestone: str
    title: str
    filename: str
    description: str


DOMAINS: tuple[DomainDef, ...] = (
    DomainDef(
        "K1A", 1, "K1", "Module lifecycle, config load & direct-call ABI",
        "K1A_module_config_abi.json",
        "init_module, cleanup_module, dmm_module_*, dmm_config_* (DmmConfig.bin & "
        "DmmConfigExtra.bin), crc32, dmm_pre_suspend, and dmm_direct_call / udif_dmm.",
    ),
    DomainDef(
        "K1B", 1, "K1", "Extent table & DRAM pool allocator (dmm_ext_*)",
        "K1B_extent_allocator.json",
        "dmm_ext_* and dmm_extent_* (38 functions): root/parent/leaf extent tree "
        "parsing, physical DRAM bank bounds, fragmentation, and overlap validation.",
    ),
    DomainDef(
        "K1C", 1, "K1", "Unit table & pipeline unit mapping (dmm_unit_*)",
        "K1C_unit_table.json",
        "dmm_unit_* (29 functions): dmm_unit_tbl_Init, unit ID lookup (e.g. 0x4092e), "
        "extent-chain binding, and Open Gate 3:2 unit sizing rules.",
    ),
    DomainDef(
        "K2A", 2, "K2", "Core DMM controller & reservation FSM (dmm_ctrl_*)",
        "K2A_ctrl_fsm.json",
        "dmm_ctrl_* (43 functions): reserve/acquire/release/share/access state machine, "
        "reference counting, conflict rules, and local/global request queues.",
    ),
    DomainDef(
        "K2B", 2, "K2", "UIPC & Senser IPC command bridge (dmm_uipc/senser)",
        "K2B_uipc_senser_ipc.json",
        "dmm_uipc_* (10) and dmm_senser_* (6): synchronous/asynchronous UIPC message "
        "queues, Senser adjustment callbacks, and av-cam.bin <-> dmm.ko wire ABI.",
    ),
    DomainDef(
        "K2C", 2, "K2", "Memplug, power management & timers (memplug/upm/timer)",
        "K2C_memplug_pm_timer.json",
        "dmm_timer_* (8), dmm_memplug_* (3), dmm_upm_* (3), and dmm_utm_* (2): "
        "memory hotplug/power-save banks, watchdog/lease timers, and resume hooks.",
    ),
    DomainDef(
        "K2D", 2, "K2", "Procfs diagnostics & ring logging (dmm_udm/log)",
        "K2D_procfs_logging.json",
        "dmm_udm_* (19), dmm_log_* (14), and proc_write: /proc/dmm/* readers "
        "(Info, Extents, Units, Units2, Reserve, LocalQue, GlobalQue, Timer, Log).",
    ),
    DomainDef(
        "K9R", 2, "none", "Residue: unclassified dmm.ko symbols & strings",
        "K9R_residue.json",
        "Items not yet attributed to a specific dmm.ko subsystem.",
    ),
)

DOMAIN_IDS = {d.id for d in DOMAINS}
RESIDUE_DOMAIN = "K9R"

CONTRACTS: tuple[tuple[str, str, str], ...] = (
    ("dmm-init-and-module-params", "K1A", "init_module / dmm_module_InitModule boot sequence and __param kernel arguments"),
    ("dmm-config-extra-overlay", "K1A", "How dmm_config_* loads /setting/DmmConfig.bin and optional /setting/DmmConfigExtra.bin"),
    ("dmm-config-crc32-validation", "K1A", "CRC32 / version header verification on DmmConfig.bin load"),
    ("dmm-direct-call-ksym-abi", "K1A", "Exported __ksymtab ABI of udif_dmm, dmm_direct_call, and dmm_pre_suspend"),
    ("dmm-ext-tbl-init-parser", "K1B", "Exact binary parser contract of dmm_ext_tbl_Init (root/parent/leaf extent structs)"),
    ("dmm-ext-phys-noncache-map", "K1B", "Physical address calculation, alignment, and arch_phys_to_noncache mapping"),
    ("dmm-ext-conflict-and-overlap", "K1B", "Extent exclusivity/overlap checks preventing concurrent DMA corruption"),
    ("dmm-unit-tbl-init-parser", "K1C", "Exact binary parser contract of dmm_unit_tbl_Init and unit->extent chains"),
    ("dmm-unit-opengate-override", "K1C", "Whether DmmConfigExtra.bin or runtime unit overrides can expand 4K/3:2 buffers safely"),
    ("dmm-ctrl-reserve-acquire-fsm", "K2A", "dmm_ctrl_* state machine for Reserve, Acquire, Share, Access, and Release"),
    ("dmm-ctrl-queue-arbitration", "K2A", "LocalQue vs GlobalQue request scheduling, priority, and timeout handling"),
    ("dmm-ctrl-refcount-and-leak", "K2A", "Reference-count invariants and error rollback paths on failed allocation"),
    ("dmm-uipc-message-wire-abi", "K2B", "Exact UIPC packet header, opcode table, and reply layout for dmm_uipc_*"),
    ("dmm-senser-adj-callback-abi", "K2B", "dmm_senser_cmd_AdjCB command dispatch and service-mode/factory contract"),
    ("dmm-memplug-and-powersave", "K2C", "dmm_memplug_Main and dmm_upm_* DRAM bank power-gating and resume behavior"),
    ("dmm-timer-watchdog-contract", "K2C", "dmm_timer_* timeout intervals, tick source, and expiration callbacks"),
    ("dmm-procfs-read-schema", "K2D", "Exact output formats of /proc/dmm/{Info,Extents,Units,Units2,Reserve,LocalQue,GlobalQue}"),
    ("dmm-procfs-write-commands", "K2D", "Supported debug/control commands parsed by proc_write in dmm.ko"),
)

_STRING_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("K1A", re.compile(r"DmmConfig|dmm_config|module/|init|exit|suspend|resume|ver\s*:", re.IGNORECASE)),
    ("K1B", re.compile(r"extent|ext_tbl|phys|bank|dram|align", re.IGNORECASE)),
    ("K1C", re.compile(r"unit|unit_tbl", re.IGNORECASE)),
    ("K2A", re.compile(r"reserve|localque|globalque|que\(|rule|ctrl|alloc|free|share|access", re.IGNORECASE)),
    ("K2B", re.compile(r"uipc|senser|msg|sync|direct|cmd", re.IGNORECASE)),
    ("K2C", re.compile(r"timer|memplug|powersave|power|upm|utm|hz=", re.IGNORECASE)),
    ("K2D", re.compile(r"proc|log|info|debug|dump|dmm is active", re.IGNORECASE)),
)


def classify_function(name: str) -> str:
    low = name.lower()
    if low.startswith(("dmm_module_", "dmm_config_", "dmm_pre_", "dmm_direct")) or low in (
        "init_module", "cleanup_module", "crc32", "osal_abort.clone.1", "_osal_abort",
    ) or low.startswith("_osal"):
        return "K1A"
    if low.startswith(("dmm_ext_", "dmm_extent_")):
        return "K1B"
    if low.startswith("dmm_unit_"):
        return "K1C"
    if low.startswith("dmm_ctrl_"):
        return "K2A"
    if low.startswith(("dmm_uipc_", "dmm_senser_")):
        return "K2B"
    if low.startswith(("dmm_timer_", "dmm_memplug_", "dmm_upm_", "dmm_utm_")):
        return "K2C"
    if low.startswith(("dmm_udm_", "dmm_log_")) or low == "proc_write":
        return "K2D"
    return RESIDUE_DOMAIN


def classify_object(name: str) -> str:
    dom = classify_function(name)
    if dom != RESIDUE_DOMAIN:
        return dom
    low = name.lower()
    if any(k in low for k in ("udif_dmm", "module", "param", "config", "version", "ver")):
        return "K1A"
    if "ext" in low:
        return "K1B"
    if "unit" in low:
        return "K1C"
    if any(k in low for k in ("ctrl", "que", "resv")):
        return "K2A"
    if any(k in low for k in ("uipc", "senser")):
        return "K2B"
    if any(k in low for k in ("timer", "plug", "upm", "utm")):
        return "K2C"
    if any(k in low for k in ("proc", "udm", "log")):
        return "K2D"
    return "K1A"


def classify_import(name: str) -> str:
    low = name.lower()
    if any(k in low for k in ("uipc", "msg_queue", "snd_sync", "senser")):
        return "K2B"
    if any(k in low for k in ("timer", "jiffies", "msec", "sleep", "delay")):
        return "K2C"
    if any(k in low for k in ("proc", "seq_", "snprintf", "scnprintf", "printk", "debug")):
        return "K2D"
    if any(k in low for k in ("phys", "ioremap", "kmalloc", "kfree", "vmalloc", "page")):
        return "K1B"
    if any(k in low for k in ("sem", "mutex", "spin", "wait", "lock", "thread", "osal")):
        return "K2A"
    return "K1A"


def classify_string(text: str) -> tuple[str, str]:
    for dom, rx in _STRING_RULES:
        m = rx.search(text)
        if m:
            return dom, m.group(0)
    return "K2D", "rodata"
