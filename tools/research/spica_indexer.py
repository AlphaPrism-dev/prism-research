#!/usr/bin/env python3
"""Seed the SPICA/CCNR shard map from the av-cam index (Phase 0).

The SPICA map is a *reading* of the shared av-cam index, restricted to the
declared register windows and to the addresses that an evidence record or the
committed knowledge-map source pins exactly. It measures only what the index
already measures (which 4 KiB pages exist in a window, which candidate
functions load them) and copies the addresses a record names. It does not
decompile, name a register, or decide what a kick sequence is.

What it writes, all under ``--out``:

* ``spica_denominators.json`` - the denominator export: windows, measured MMIO
  pages, tags, per-shard function assignment, and the record-pinned anchor ids.
  This is the file a reviewed copy of ``docs/spica-map/denominators.json`` holds.
* ``spica_index_report.md`` / ``.json`` - the measured profile of this build.
* ``--map-out/*.json`` - one shard skeleton per shard of the recipe, every item
  still ``UNMAPPED`` unless a record pins it, and every item carrying the source
  that put it there.

A count here is a denominator. A state here is what the cited source says, no
more: ``UNMAPPED`` (address or subject named, contract unknown), ``LOCATED``
(address and role known), ``DECOMPILED`` (control flow and data written down),
``SPEC_READY`` (a replayable contract exists).

Usage::

    python -m tools.research.spica_indexer build <av-cam.bin> \
        --avcam-db artifacts/analysis/avcam-map/avcam_map.sqlite \
        --out artifacts/analysis/spica-map \
        --map-out artifacts/analysis/spica-map/tmp_shards
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

SCHEMA_VERSION = 1
STATES = ("UNMAPPED", "LOCATED", "DECOMPILED", "SPEC_READY")
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}

# The map build this recipe was written against (E0602/E0604/E1816/E2128 all pin
# this identity). A different image is a different map: refuse instead of
# producing denominators for the wrong body.
IMAGE_SHA256 = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
IMAGE_SIZE = 16_674_456

# Register windows and the shard that owns each. ``evidence`` names why the
# window is in the map at all; an empty page is not invented, only measured.
WINDOWS = (
    {"id": "spica-unit0", "start": 0xF3810000, "end": 0xF3811FFF,
     "shard": "P1A_spica_core", "title": "SPICA unit 0",
     "evidence": ["map:spica#SPC01"], "note": "unit base and +0x100..+0x148 monomial block"},
    {"id": "spica-unit1", "start": 0xF3910000, "end": 0xF3911FFF,
     "shard": "P1A_spica_core", "title": "SPICA unit 1",
     "evidence": ["map:spica#SPC01"], "note": "second unit, same offset layout as unit 0"},
    {"id": "ccnr-apl0", "start": 0xF3850000, "end": 0xF3851FFF,
     "shard": "P1B_ccnr_block", "title": "CCNR engine / APL units 0 and 1",
     "evidence": ["map:spica#SPC03", "map:spica#SPC05"],
     "note": "one base, two firmware names; identity is open (SPC07)"},
    {"id": "apl1", "start": 0xF3950000, "end": 0xF3951FFF,
     "shard": "P1B_ccnr_block", "title": "APL unit pair 1",
     "evidence": ["map:spica#SPC03"], "note": "0xF3950000/0xF3951000"},
    {"id": "apl2", "start": 0xF3A50000, "end": 0xF3A51FFF,
     "shard": "P1B_ccnr_block", "title": "APL selector 2",
     "evidence": ["map:spica#SPC03"], "note": "0xF3A50000/0xF3A51000"},
    {"id": "stripe-left", "start": 0xF3011000, "end": 0xF3011FFF,
     "shard": "P2A_dual_stripe_split", "title": "dual-stripe 4K left tile",
     "evidence": ["handoff:open-gate#2"],
     "note": "left stripe geometry, 0xF3011204..10 in the handoff"},
    {"id": "stripe-right", "start": 0xF3111000, "end": 0xF3111FFF,
     "shard": "P2A_dual_stripe_split", "title": "dual-stripe 4K right tile",
     "evidence": ["handoff:open-gate#2"],
     "note": "right stripe geometry, 0xF3111204..10 in the handoff"},
)

SHARDS = (
    {
        "id": "P1A_spica_core", "title": "SPICA core: units 0 and 1 register block",
        "phase": 1,
        "summary": "The 0xF3810000/0xF3910000 polynomial engine: control, kick and IRQ "
                   "layout, the Q11 monomial inputs, and the Open Gate height limits.",
        "questions": [
            "Which addresses inside 0xF3810000..0xF3811FFF carry the control word, the "
            "kick/start bit and the completion or IRQ source, and in what order may they "
            "be written?",
            "What are the 3:2 Open Gate height limits of the engine: does it constrain the "
            "tile height, the number of tiles, or only the output frame?",
            "What do +0x34 (pbl_clkctl) and +0x38 (SYSV slot) select, and what breaks when "
            "they disagree with the SYSV frame clock?",
        ],
        "deliverable": "Register map with write order, completion condition and the "
                       "height limit for a 3:2 dual-stripe frame.",
    },
    {
        "id": "P1B_ccnr_block", "title": "CCNR engine and APL register banks",
        "phase": 1,
        "summary": "The 0xF3850000 engine the QEMU models call CCNR and the 2F APL banks "
                   "at 0xF3850000/0xF3950000/0xF3A50000, including the stripe overlap "
                   "geometry and the 2160 versus 3:2 height checks.",
        "questions": [
            "How do the stripe overlap rows combine when two tiles are written into one "
            "output: by discard, by blend, or by a programmed overlap height?",
            "What is the 2160 check (3840x2160 canvas) versus the 3:2 Open Gate height, and "
            "which register carries the limit?",
            "Is the engine at 0xF3850000 one block named CCNR and APL, or two roles over one "
            "window (SPC07)? Which offsets belong to which role?",
            "What do +0x418/+0x428 and +0x420/+0x42C/+0x450 address (input strips and two "
            "alternating frames), and where does chroma live?",
        ],
        "deliverable": "Stripe geometry contract: overlap rule, height checks and the "
                       "input/output frame addresses.",
    },
    {
        "id": "P1C_open_scope", "title": "SPICA/CCNR ingest and loader path (scope open)",
        "phase": 1,
        "summary": "E3000001 follows a cached movie tap record to the SPICA AIF registers. "
                   "E3000002 separates the adjacent DCV pointer and replays saved HD tasks. "
                   "Scheduled 4K transfer and scaling remain open.",
        "questions": [
            "Does the 4K tap loader write the four /usr/sabin sizes into spica_4k_sizes "
            "before or after the engine is armed, and who reads the table afterwards?",
            "Which shard owns the shared dcv_psf/spica loader global at 0x6435cc38: this one "
            "or the imaging pipeline?",
            "Does a scheduled 4K frame fetch the selected span on channel 0x34 or 0x37, "
            "and does any path beyond the tested HD workers read the VD_Pre tap copy at 0x64355f24?",
        ],
        "deliverable": "Correlate the programmed tap address and length with a DMA read "
                       "and a measured output change.",
    },
    {
        "id": "P2A_dual_stripe_split", "title": "Dual-stripe 4K left/right tile split",
        "phase": 2,
        "summary": "The two stripe geometry words at 0xF3011000/0xF3111000 that the Open "
                   "Gate resizer programs, and how a left/right tile pair is handed to "
                   "SPICA/CCNR.",
        "questions": [
            "How is a 4K frame split into the left and right tiles, and does each tile carry "
            "its own SPICA/CCNR job or one job with two strip descriptors?",
            "Which of 0xF301118C/0xF3011198 and 0xF3011204 is in_h, v_step and stride, and "
            "what does the difference between the stripe bases change?",
            "Where does the split hand off to 0xF3810000/0xF3850000, and what signals that a "
            "stripe is complete?",
        ],
        "deliverable": "Tile-split contract: geometry words, handoff point and completion.",
    },
    {
        "id": "P2B_yc_pin_handoff", "title": "4K 3:2 Open Gate YC_PIN handoff",
        "phase": 2,
        "summary": "The named but unlocated YC_PIN handoff that the mass-research backlog "
                   "calls the unlock for 4K 3:2 Open Gate. No record yet names the symbol, a "
                   "direction, or a register.",
        "questions": [
            "Where in av-cam.bin (or in the YC descriptors) does the name YC_PIN occur, and "
            "what produces and consumes it?",
            "Which producer ISR chain and which descriptor rings carry the YC pin, and what "
            "is the exact trigger that advances ENC_WAIT_ENCODE out of "
            "\"state yc pin waiting\"?",
            "Is the QEMU-only ENC_WAIT_ENCODE stall a missing model, a missing ring, or a "
            "genuinely unprogrammed SPICA/CCNR handoff?",
        ],
        "deliverable": "A located YC_PIN producer/consumer chain with the advance trigger, or "
                       "a reviewed statement that the handoff is not in this image.",
    },
    {
        "id": "P2C_open_scope", "title": "SPICA/CCNR reporting and diagnostics (scope open)",
        "phase": 2,
        "summary": "The two YC SPICA diagnostic windows and the values they expose. Scope is "
                   "explicitly open: the report tags live in the residue shard until a "
                   "reviewed move names their owner.",
        "questions": [
            "Which caller stages the live zoom, threshold and noise values that the two "
            "report windows format?",
            "Do the TapStep and noise reports gate a hardware path, or only a log line?",
            "Should the report windows, the formats and the logger move here from P9R, or "
            "stay in the residue with the tags?",
        ],
        "deliverable": "A scoped reporting note, or a reviewed decision that this shard has "
                       "no items.",
    },
    {
        "id": "P9R_residue", "title": "Residue: SPICA-adjacent items without an owner yet",
        "phase": 2,
        "summary": "Items a record pins but whose owning shard is not decided: the shared "
                   "loader state, the tap-file loader and the two report windows with their "
                   "formats and tags.",
        "questions": [
            "Which shard owns the shared 0x6435cc38 global once the imaging pipeline also "
            "claims it?",
            "Does the tap loader belong to P1C, the sensor readout, or the encoder path?",
        ],
        "deliverable": "Each residue item moved to an owner in a reviewed change, or kept "
                       "here with a reason.",
    },
)

# Record-pinned anchors. ``state`` is what the cited source establishes; ``goal``
# is the question a worker must answer. An anchor without an address is a named
# handoff that no record locates yet, and it must stay UNMAPPED.
ANCHOR_SEEDS = (
    # P1A - SPICA unit 0/1 offsets (SPC01)
    {"id": "spica.unit0.pbl_clkctl", "shard": "P1A_spica_core", "address": 0xF3810034,
     "kind": "register", "title": "SPICA unit 0 pbl_clkctl selector",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "What does pbl_clkctl gate, and must it be set before a kick?",
     "note": "+0x34 selects pbl_clkctl (SPC01); the value is not decoded."},
    {"id": "spica.unit0.sysv_slot", "shard": "P1A_spica_core", "address": 0xF3810038,
     "kind": "register", "title": "SPICA unit 0 SYSV slot selector",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Which SYSV slot does +0x38 select, and how does it relate to the VPH frame?",
     "note": "+0x38 selects a SYSV slot (SPC01)."},
    {"id": "spica.unit0.monomials.start", "shard": "P1A_spica_core", "address": 0xF3810100,
     "kind": "register", "title": "SPICA unit 0 monomial block start",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Which monomial lives at each word of +0x100..+0x148, and who reads them?",
     "note": "0x63d709c4 writes Q11 monomials to +0x100..+0x148 (SPC01)."},
    {"id": "spica.unit0.monomials.end", "shard": "P1A_spica_core", "address": 0xF3810148,
     "kind": "register", "title": "SPICA unit 0 monomial block end",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Is +0x148 the last monomial or the first control word after the block?",
     "note": "last address of the +0x100..+0x148 block (SPC01)."},
    {"id": "spica.unit1.pbl_clkctl", "shard": "P1A_spica_core", "address": 0xF3910034,
     "kind": "register", "title": "SPICA unit 1 pbl_clkctl selector",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Does unit 1 clock independently of unit 0?",
     "note": "same offset as unit 0 (SPC01)."},
    {"id": "spica.unit1.sysv_slot", "shard": "P1A_spica_core", "address": 0xF3910038,
     "kind": "register", "title": "SPICA unit 1 SYSV slot selector",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Which slot does unit 1 use, and can it share one with unit 0?",
     "note": "same offset as unit 0 (SPC01)."},
    {"id": "spica.unit1.monomials.start", "shard": "P1A_spica_core", "address": 0xF3910100,
     "kind": "register", "title": "SPICA unit 1 monomial block start",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Is the unit 1 layout byte-identical to unit 0?",
     "note": "+0x100 monomial block (SPC01)."},
    {"id": "spica.unit1.monomials.end", "shard": "P1A_spica_core", "address": 0xF3910148,
     "kind": "register", "title": "SPICA unit 1 monomial block end",
     "state": "LOCATED", "evidence": ["map:spica#SPC01"],
     "goal": "Is +0x148 shared with unit 1 control words?",
     "note": "last address of the +0x100..+0x148 block (SPC01)."},
    {"id": "spica.base_table", "shard": "P1A_spica_core", "address": 0x63E2374C,
     "kind": "table", "title": "SPICA/aif_drv base-address table",
     "state": "LOCATED", "evidence": ["map:spica#SPC02"],
     "goal": "Which entry feeds channels 0x33..0x38, and is the table indexed per unit?",
     "note": "aif_drv channels 0x33..0x38 reach the units through this table (SPC02)."},
    # P1B - CCNR/APL registers and sub-function ranges (SPC03, SPC05)
    {"id": "ccnr.out_width", "shard": "P1B_ccnr_block", "address": 0xF3850024,
     "kind": "register", "title": "CCNR output width",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Confirm width in a stock recording; 0x780 read on ILCE-7RM4A 1.13.",
     "note": "+0x24 read 0x780 (1920) during movie recording; semantics are SPC06 inference."},
    {"id": "ccnr.out_height", "shard": "P1B_ccnr_block", "address": 0xF3850028,
     "kind": "register", "title": "CCNR output height",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Confirm height; 0x438 read on ILCE-7RM4A 1.13.",
     "note": "+0x28 read 0x438 (1080); semantics are SPC06 inference."},
    {"id": "ccnr.out_pitch", "shard": "P1B_ccnr_block", "address": 0xF385002C,
     "kind": "register", "title": "CCNR output pitch",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Confirm pitch; 0x780 and a still-capture pitch of 0 both appear.",
     "note": "+0x2C read 0x780; still capture programs pitch 0 (SPC05/SPC06)."},
    {"id": "ccnr.luma_plane", "shard": "P1B_ccnr_block", "address": 0xF38504A4,
     "kind": "register", "title": "CCNR panel luma plane",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Does +0x4A4 rotate through the six VPH ch51 planes one per frame?",
     "note": "+0x4A4 cycled through the six VPH ch51 luma planes (SPC05)."},
    {"id": "ccnr.sram_in0", "shard": "P1B_ccnr_block", "address": 0xF3850418,
     "kind": "register", "title": "CCNR SRAM input strip A",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Which frame feeds +0x418, and is it 0xFE060000 or a moving address?",
     "note": "+0x418/+0x428 = 0xFE060000/0xFE073B00 swapping (SPC05)."},
    {"id": "ccnr.sram_in1", "shard": "P1B_ccnr_block", "address": 0xF3850428,
     "kind": "register", "title": "CCNR SRAM input strip B",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Which frame feeds +0x428, and what is the strip stride?",
     "note": "pairs with +0x418; values above (SPC05)."},
    {"id": "ccnr.frame0", "shard": "P1B_ccnr_block", "address": 0xF3850420,
     "kind": "register", "title": "CCNR alternating frame 0",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Is +0x420 an input or the noise-reduction reference?",
     "note": "+0x420 alternated between 0x1F1B6800 and 0x1F33AC00 (SPC05)."},
    {"id": "ccnr.frame1", "shard": "P1B_ccnr_block", "address": 0xF385042C,
     "kind": "register", "title": "CCNR alternating frame 1",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "Is +0x42C the other member of the alternating pair?",
     "note": "alternates with +0x420 (SPC05)."},
    {"id": "ccnr.aux", "shard": "P1B_ccnr_block", "address": 0xF3850450,
     "kind": "register", "title": "CCNR auxiliary frame word",
     "state": "LOCATED", "evidence": ["map:spica#SPC05"],
     "goal": "What third address does +0x450 hold, and why three?",
     "note": "+0x450 alternates with the pair (SPC05); semantics open (F04)."},
    {"id": "apl.subfn_range", "shard": "P1B_ccnr_block", "address": 0x6374F904,
     "kind": "function-range", "title": "APL sub-function 0x6374f904",
     "state": "LOCATED", "evidence": ["map:spica#SPC03"],
     "goal": "What does this sub-function compute, and which bank does it pick?",
     "note": "SPC03 lists it with the 64 sub-functions in 0x63751294..0x63751ff4."},
    {"id": "apl.subfn_block", "shard": "P1B_ccnr_block", "address": 0x63751294,
     "kind": "function-range", "title": "APL sub-function block 0x63751294..0x63751ff4",
     "state": "LOCATED", "evidence": ["map:spica#SPC03"],
     "goal": "Which coefficient-table branch does each selector branch take?",
     "note": "64 replayed sub-functions across four selector branches (SPC03)."},
    # P2A - stripe geometry words (handoff row 2; measured by the index)
    {"id": "stripe.left.in_h", "shard": "P2A_dual_stripe_split", "address": 0xF301118C,
     "kind": "register", "title": "left stripe height word",
     "state": "LOCATED", "evidence": ["index:avcam_map", "handoff:open-gate#2"],
     "goal": "Is this in_h, and does a 3:2 Open Gate tile change it?",
     "note": "loaded by 0x63951512/0x6395162a; handoff measures in_h=4016 and v_step=6888."},
    {"id": "stripe.left.v_step", "shard": "P2A_dual_stripe_split", "address": 0xF3011198,
     "kind": "register", "title": "left stripe v_step word",
     "state": "LOCATED", "evidence": ["index:avcam_map", "handoff:open-gate#2"],
     "goal": "Is 0x1198 v_step_q12 (6888 for 4016 lines), and what is the 3:2 value?",
     "note": "measured literal; handoff pair for mode 16."},
    {"id": "stripe.left.mode_word", "shard": "P2A_dual_stripe_split", "address": 0xF3011204,
     "kind": "register", "title": "left stripe geometry word 0x1204",
     "state": "LOCATED", "evidence": ["handoff:open-gate#2"],
     "goal": "Which field of the 0xF3011204..10 group is the encode size?",
     "note": "handoff names 0xF3011204..10 as the left stripe's computed geometry."},
    {"id": "stripe.right.in_h", "shard": "P2A_dual_stripe_split", "address": 0xF311118C,
     "kind": "register", "title": "right stripe height word",
     "state": "LOCATED", "evidence": ["index:avcam_map", "handoff:open-gate#2"],
     "goal": "Does the right stripe use the same height as the left?",
     "note": "measured literal at the matching offset."},
    {"id": "stripe.right.v_step", "shard": "P2A_dual_stripe_split", "address": 0xF3111198,
     "kind": "register", "title": "right stripe v_step word",
     "state": "LOCATED", "evidence": ["index:avcam_map", "handoff:open-gate#2"],
     "goal": "Do the two stripes always carry equal v_step?",
     "note": "measured literal at the matching offset."},
    {"id": "stripe.right.mode_word", "shard": "P2A_dual_stripe_split", "address": 0xF3111204,
     "kind": "register", "title": "right stripe geometry word 0x1204",
     "state": "LOCATED", "evidence": ["handoff:open-gate#2"],
     "goal": "Which field of 0xF3111204..10 is the encode size?",
     "note": "handoff names 0xF3111204..10 as the right stripe's computed geometry."},
    # P2B - the named handoff with no address (must stay UNMAPPED)
    {"id": "yc-pin", "shard": "P2B_yc_pin_handoff", "address": None,
     "kind": "question", "title": "YC_PIN producer/consumer handoff",
     "state": "UNMAPPED", "evidence": ["map:spica#F03", "handoff:open-gate#2"],
     "goal": "Find the YC_PIN name or an equivalent producer in this image: which "
             "descriptor rings and producer ISR chain carry it, and what trigger advances "
             "ENC_WAIT_ENCODE out of \"state yc pin waiting\"?",
     "note": "No evidence record names YC_PIN, a direction, or a carrying register "
             "(map:spica#F03). The QEMU-only stall is a model boundary, not a located site."},
    # P1C - retain the reviewed record when rebuilding the Phase 0 skeleton.
    {"id": "tap.4k.record", "shard": "P1C_open_scope", "address": 0x64351E44,
     "kind": "field", "title": "16-byte 4K SPICA tap descriptor record (0x64350f04 + 0xf40)",
     "state": "SPEC_READY",
     "evidence": ["E0846", "E0863", "E0869", "E0880", "E0886", "E9637", "E9640", "E3000001",
                  "E3000002"],
     "goal": "Who reads the 16-byte 4K SPICA tap descriptor record at 0x64351e44, and how "
             "does the loaded four-file record reach an engine input?",
     "note": "The movie reader at 0x6392d7b2 uses 0x64351e44 or the HS copy at 0x6434dce4. "
             "E3000001 verifies AIF programming on both units with cached fixtures. In E3000002 "
             "the YC worker reads 0x64355f20 for DCV. No tested publisher or worker reads "
             "0x64355f24. Scheduled 4K selection, DMA and scaling remain open."},
    # P9R - shared loader state, tap loader and the two report windows
    {"id": "loader.global", "shard": "P9R_residue", "address": 0x6435CC38,
     "kind": "field", "title": "shared dcv_psf/spica loader global",
     "state": "LOCATED", "evidence": ["E0604"],
     "goal": "Which fields of this global are SPICA's, and who frees them?",
     "note": "GOT[0x3eb0] -> 0x645a6094 resolves to 0x6435cc38, PA 0x0435cc38 (E0604)."},
    {"id": "loader.spica_4k_sizes", "shard": "P9R_residue", "address": 0x6435FE90,
     "kind": "field", "title": "spica_4k_sizes (four uint16 file sizes)",
     "state": "LOCATED", "evidence": ["E0604", "E0605"],
     "goal": "Read this PA in 4K movie mode and confirm the tuple changes from the MSC "
             "idle values to 48000/40000/48000/40000.",
     "note": "VA 0x6435fe90, PA 0x0435fe90; MSC reads 65129/64973/65213/521 (E0605)."},
    {"id": "report.tap.format", "shard": "P9R_residue", "address": 0x63F296FE,
     "kind": "format", "title": "TapStep/Zoom/ZoomTH report format",
     "state": "DECOMPILED", "evidence": ["E1816", "E2128"],
     "goal": "Confirm the consumer that receives the formatted line at 0x6393f794.",
     "note": "exact text and arguments verified; native buffer compared (E2128)."},
    {"id": "report.noise.format", "shard": "P9R_residue", "address": 0x63F297AF,
     "kind": "format", "title": "zoom/noiseY/noiseC report format",
     "state": "DECOMPILED", "evidence": ["E1816", "E2128"],
     "goal": "Where do the staged zoom, noiseY and count values come from?",
     "note": "binary32 count*scale then binary64 widening, six decimals (E1816/E2128)."},
    {"id": "report.logger", "shard": "P9R_residue", "address": 0x6393FF0C,
     "kind": "function", "title": "logger entry used by both report windows",
     "state": "LOCATED", "evidence": ["E1816", "E2128"],
     "goal": "Which message class reaches the consumer, and is the line rate limited?",
     "note": "both windows BL here; the tag reporting contract is SPEC_READY, not this "
             "function (E2128 gives no function credit)."},
)

# Functions a record names by entry address but that load no in-window page.
FUNCTION_SEEDS = {
    0x63D709C4: {"shard": "P1A_spica_core", "evidence": ["map:spica#SPC01"],
                 "note": "writes the Q11 monomial block through a pointer argument."},
    0x6398E8A8: {"shard": "P9R_residue", "evidence": ["E0604"],
                 "note": "populates the four-slot 4K tap file descriptor when [r0,#4]==4."},
    0x63992540: {"shard": "P9R_residue", "evidence": ["E1816", "E2128"],
                 "note": "TapStep report window; no function credit (E2128)."},
    0x63993C14: {"shard": "P9R_residue", "evidence": ["E1816", "E2128"],
                 "note": "noise report window; no function credit (E2128)."},
}

# Function maturity credited by a source, keyed by entry address. Everything not
# listed stays UNMAPPED: the aggregate counts must be attributable.
FUNCTION_CREDIT = {
    0x63A1B9F4: {"state": "SPEC_READY", "evidence": ["map:spica#SPC01"],
                 "note": "SpicaHwAccess init replayed across unit 0, unit 1 and invalid "
                         "unit 2 with original instructions (SPC01)."},
    0x63D709C4: {"state": "DECOMPILED", "evidence": ["map:spica#SPC01"],
                 "note": "Q11 monomial computation documented; register consumers open."},
}

# Tags the index must hold and the record that pins their meaning.
TAG_SEEDS = {
    "Zoom": {"shard": "P9R_residue", "state": "SPEC_READY", "evidence": ["E2128"],
             "note": "SPEC_READY only for the local finite-value reporting contract "
                     "(two tags, E2128); no function credit."},
    "Vol": {"shard": "P9R_residue", "state": "SPEC_READY", "evidence": ["E2128"],
            "note": "one tag; SPEC_READY for the local reporting contract (E2128)."},
}

KNOWN_SHARDS = tuple(shard["id"] for shard in SHARDS)
KNOWN_WINDOWS = {window["id"]: window for window in WINDOWS}


class SpicaIndexError(RuntimeError):
    """The image or index cannot support this map build."""


def _hex(value: int) -> str:
    return f"0x{value:08x}"


def verify_image(path: Path) -> dict:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != IMAGE_SIZE or digest != IMAGE_SHA256:
        raise SpicaIndexError(
            f"refusing {path}: size {len(data):,} B sha256 {digest}; the SPICA recipe is "
            f"written for {IMAGE_SIZE:,} B sha256 {IMAGE_SHA256}")
    return {"image_sha256": digest, "image_size": len(data)}


def _connect(db: Path) -> sqlite3.Connection:
    if not Path(db).is_file():
        raise SpicaIndexError(f"no av-cam index at {db}; build it first with "
                              f"`python -m tools.research.avcam_indexer index <av-cam.bin> "
                              f"--out artifacts/analysis/avcam-map`")
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def load_index(db: Path, identity: dict) -> dict:
    """Read only the index facts this map needs, and fail closed on a mismatched image."""
    connection = _connect(db)
    try:
        meta = dict(connection.execute("SELECT key, value FROM meta"))
        if meta.get("schema_version") != str(SCHEMA_VERSION):
            raise SpicaIndexError(f"{db}: unsupported index schema_version "
                                  f"{meta.get('schema_version')!r}")
        if (meta.get("image_sha256") != identity["image_sha256"]
                or int(meta.get("image_size", "0")) != identity["image_size"]):
            raise SpicaIndexError(
                f"{db}: index was built for sha256 {meta.get('image_sha256')} size "
                f"{meta.get('image_size')}, not the supplied image; rebuild the index")
        functions = {row[0] for row in connection.execute("SELECT va FROM function")}
        mmio = list(connection.execute("SELECT function_va, address, page FROM mmio_ref"))
        tags = {row[0]: row[1] for row in connection.execute(
            "SELECT tag, COUNT(*) FROM string_tag GROUP BY tag")}
    finally:
        connection.close()
    return {"meta": meta, "functions": functions, "mmio": mmio, "tags": tags}


def measured_windows(index: dict) -> dict[str, dict]:
    """For each window: the measured 4 KiB pages, their load counts and consumers."""
    result = {window["id"]: {"pages": {}, "functions": set(), "consumers": {}}
              for window in WINDOWS}
    for function_va, _address, page in index["mmio"]:
        for window in WINDOWS:
            if window["start"] <= page <= window["end"]:
                entry = result[window["id"]]
                entry["pages"][page] = entry["pages"].get(page, 0) + 1
                entry["functions"].add(function_va)
                entry["consumers"].setdefault(page, set()).add(function_va)
                break
    return result


def function_shards(index: dict, windows: dict[str, dict]) -> dict[int, str]:
    """Assign every measured function to the shard of the window it loads."""
    assignment: dict[int, str] = {}
    for window in WINDOWS:
        for function_va in windows[window["id"]]["functions"]:
            assignment.setdefault(function_va, window["shard"])
    for function_va, seed in FUNCTION_SEEDS.items():
        if function_va not in index["functions"]:
            raise SpicaIndexError(f"record names function {_hex(function_va)} but the index "
                                  f"has no such function start")
        assignment[function_va] = seed["shard"]
    missing = set(assignment) - index["functions"]
    if missing:
        raise SpicaIndexError(f"assigned functions absent from the index: "
                              f"{sorted(_hex(va) for va in missing)}")
    return assignment


def build_denominators(index: dict, windows: dict[str, dict]) -> dict:
    assignment = function_shards(index, windows)
    pages = sorted({page for entry in windows.values() for page in entry["pages"]})
    tags = []
    for tag in sorted(TAG_SEEDS):
        if tag not in index["tags"]:
            raise SpicaIndexError(f"record pins tag {tag!r} but the index has no string "
                                  f"tag with that name; refusing to drop an evidence item")
        tags.append(tag)
    return {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "image_sha256": index["meta"]["image_sha256"],
            "image_size": int(index["meta"]["image_size"]),
            "oril_base": index["meta"]["oril_base"],
            "avcam_index_schema_version": index["meta"]["schema_version"],
            "source_tool": "tools.research.spica_indexer",
        },
        "windows": [
            {"id": window["id"], "shard": window["shard"], "start": _hex(window["start"]),
             "end": _hex(window["end"]), "title": window["title"],
             "evidence": list(window["evidence"]), "note": window["note"]}
            for window in WINDOWS
        ],
        "shards": list(KNOWN_SHARDS),
        "mmio": [_hex(page) for page in pages],
        "tags": tags,
        "anchors": [seed["id"] for seed in ANCHOR_SEEDS],
        "functions": {_hex(va): assignment[va] for va in sorted(assignment)},
    }


def _empty_shard(shard: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "shard": shard["id"],
        "title": shard["title"],
        "phase": shard["phase"],
        "summary": shard["summary"],
        "owner": "unassigned",
        "status": "UNMAPPED",
        "questions": list(shard["questions"]),
        "deliverable": shard["deliverable"],
        "scope": {"mmio": 0, "tags": 0, "anchors": 0, "functions": 0},
        "items": {"mmio": [], "tags": [], "anchors": []},
        "functions": {"total": 0, "unmapped": 0, "located": 0, "decompiled": 0,
                      "spec_ready": 0, "entry_points": [], "credit": []},
        "notes": [],
    }


def build_shards(index: dict, windows: dict[str, dict], denominators: dict) -> dict[str, dict]:
    shards = {shard["id"]: _empty_shard(shard) for shard in SHARDS}

    for window in WINDOWS:
        entry = windows[window["id"]]
        target = shards[window["shard"]]["items"]["mmio"]
        for page in sorted(entry["pages"]):
            target.append({
                "page": _hex(page),
                "window": window["id"],
                "literal_loads": entry["pages"][page],
                "consumers": sorted(_hex(va) for va in entry["consumers"][page]),
                "state": "LOCATED",
                "evidence": list(window["evidence"]),
                "goal": f"Name the registers on {_hex(page)} and the write order the "
                        f"block needs.",
                "note": "",
            })

    for tag in denominators["tags"]:
        seed = TAG_SEEDS[tag]
        shards[seed["shard"]]["items"]["tags"].append({
            "tag": tag,
            "strings": index["tags"][tag],
            "state": seed["state"],
            "evidence": list(seed["evidence"]),
            "goal": "",
            "note": seed["note"],
        })

    for seed in ANCHOR_SEEDS:
        shards[seed["shard"]]["items"]["anchors"].append({
            "id": seed["id"],
            "address": None if seed["address"] is None else _hex(seed["address"]),
            "kind": seed["kind"],
            "title": seed["title"],
            "state": seed["state"],
            "evidence": list(seed["evidence"]),
            "goal": seed["goal"],
            "note": seed["note"],
        })

    for function_va, shard_id in denominators["functions"].items():
        shard = shards[shard_id]
        shard["functions"]["total"] += 1
        shard["functions"]["entry_points"].append(function_va)
    for seed_va, credit in FUNCTION_CREDIT.items():
        shard_id = denominators["functions"].get(_hex(seed_va))
        if shard_id is None:
            raise SpicaIndexError(f"credit for {_hex(seed_va)} but it is assigned to no shard")
        shards[shard_id]["functions"]["credit"].append({
            "va": _hex(seed_va), "state": credit["state"], "evidence": list(credit["evidence"]),
            "note": credit["note"],
        })
    for shard in shards.values():
        functions = shard["functions"]
        credited = {"LOCATED": 0, "DECOMPILED": 0, "SPEC_READY": 0}
        for entry in functions["credit"]:
            credited[entry["state"]] += 1
        functions["located"] = credited["LOCATED"]
        functions["decompiled"] = credited["DECOMPILED"]
        functions["spec_ready"] = credited["SPEC_READY"]
        functions["unmapped"] = functions["total"] - sum(credited.values())
        functions["entry_points"].sort()
        scope = shard["scope"]
        scope["mmio"] = len(shard["items"]["mmio"])
        scope["tags"] = len(shard["items"]["tags"])
        scope["anchors"] = len(shard["items"]["anchors"])
        scope["functions"] = functions["total"]
    return shards


def _report(denominators: dict, shards: dict[str, dict], windows: dict[str, dict]) -> tuple[str, dict]:
    totals = {state: 0 for state in STATES}
    for shard in shards.values():
        for kind in ("mmio", "tags", "anchors"):
            for item in shard["items"][kind]:
                totals[item["state"]] += 1
        for state in STATES:
            key = state.lower()
            totals[state] += shard["functions"][key]
    objects = sum(totals.values())
    score = (sum(MATURITY[state] * count for state, count in totals.items()) / objects
             if objects else 0.0)
    lines = [
        "# SPICA/CCNR shard map - measured denominators",
        "",
        f"- image sha256 `{denominators['meta']['image_sha256']}` "
        f"({denominators['meta']['image_size']:,} B), "
        f"ORIL base `{denominators['meta']['oril_base']}`",
        f"- {len(denominators['windows'])} declared windows, {len(denominators['mmio'])} "
        f"measured MMIO pages, {len(denominators['tags'])} tags, "
        f"{len(denominators['anchors'])} record-pinned anchors, "
        f"{len(denominators['functions'])} functions",
        f"- {objects} tracked objects read {score * 100:.2f} % maturity "
        f"(a reading aid, not the av-cam five-metric KPI)",
        "",
        "## Windows",
        "",
        "| Window | Range | Shard | Measured pages | Loads |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for window in WINDOWS:
        entry = windows[window["id"]]
        lines.append(f"| {window['title']} (`{window['id']}`) | "
                     f"`{_hex(window['start'])}..{_hex(window['end'])}` | "
                     f"{window['shard']} | {len(entry['pages'])} | "
                     f"{sum(entry['pages'].values())} |")
    lines += [
        "",
        "## Measured pages",
        "",
        "| Page | Window | Loads | Consumers |",
        "| --- | --- | ---: | --- |",
    ]
    for window in WINDOWS:
        entry = windows[window["id"]]
        for page in sorted(entry["pages"]):
            consumers = sorted(_hex(va) for va in entry["consumers"][page])
            lines.append(f"| `{_hex(page)}` | {window['id']} | {entry['pages'][page]} | "
                         f"{', '.join(consumers)} |")
    lines += [
        "",
        "## States",
        "",
        "| State | Items + functions |",
        "| --- | ---: |",
    ]
    for state in STATES:
        lines.append(f"| {state} | {totals[state]:,} |")
    lines += [
        "",
        "## Method and limits",
        "",
        "- A page is in the denominator only when the av-cam index records an MMIO literal "
        "load inside a declared window; an unmeasured page is not invented.",
        "- A function is in the denominator when it loads a measured page, or when a record "
        "names its entry address exactly. The function counts are an aggregate; only the "
        "addresses in `credit` are above `UNMAPPED`, and each cites its source.",
        "- An anchor is an address, offset, format or range that a cited source pins "
        "exactly. `UNMAPPED` means the address or subject is named but its contract is not.",
        "- `YC_PIN` has no address and no evidence record: it is one `UNMAPPED` question "
        "item, and the handoff calls the QEMU stall a model boundary, not a located site.",
        "- The index measures; the records interpret. A state here repeats what its source "
        "says and is not a new verification.",
        "",
    ]
    payload = {
        "schema_version": SCHEMA_VERSION,
        "meta": denominators["meta"],
        "windows": denominators["windows"],
        "counts": {
            "mmio": len(denominators["mmio"]),
            "tags": len(denominators["tags"]),
            "anchors": len(denominators["anchors"]),
            "functions": len(denominators["functions"]),
            "objects": objects,
        },
        "states": totals,
        "maturity": round(score, 6),
        "shards": {
            shard_id: {
                "scope": shard["scope"],
                "functions": {key: shard["functions"][key]
                              for key in ("total", "unmapped", "located", "decompiled",
                                          "spec_ready")},
            }
            for shard_id, shard in shards.items()
        },
    }
    return "\n".join(lines), payload


def write(out_dir: Path, map_out: Path, db: Path, image: Path) -> dict:
    out_dir = Path(out_dir).resolve()
    map_out = Path(map_out).resolve()
    if out_dir.name == "docs" or "docs" in out_dir.parts:
        raise SpicaIndexError(f"refusing to write into {out_dir}: generated map output "
                              f"never goes under docs/")
    if not map_out.is_relative_to(out_dir):
        raise SpicaIndexError(f"--map-out {map_out} must be inside --out {out_dir}")

    identity = verify_image(Path(image))
    index = load_index(Path(db), identity)
    windows = measured_windows(index)
    denominators = build_denominators(index, windows)
    shards = build_shards(index, windows, denominators)

    out_dir.mkdir(parents=True, exist_ok=True)
    map_out.mkdir(parents=True, exist_ok=True)
    (out_dir / "spica_denominators.json").write_text(
        json.dumps(denominators, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    markdown, payload = _report(denominators, shards, windows)
    (out_dir / "spica_index_report.md").write_text(markdown, encoding="utf-8")
    (out_dir / "spica_index_report.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    for shard_id, shard in shards.items():
        (map_out / f"{shard_id}.json").write_text(
            json.dumps(shard, indent=2) + "\n", encoding="utf-8")
    return {"denominators": denominators, "shards": shards, "report": payload}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="export denominators and write shard skeletons")
    build.add_argument("image", type=Path)
    build.add_argument("--avcam-db", type=Path,
                       default=Path("artifacts/analysis/avcam-map/avcam_map.sqlite"))
    build.add_argument("--out", type=Path, default=Path("artifacts/analysis/spica-map"))
    build.add_argument("--map-out", type=Path,
                       default=Path("artifacts/analysis/spica-map/tmp_shards"))
    args = parser.parse_args(argv)
    try:
        result = write(args.out, args.map_out, args.avcam_db, args.image)
    except SpicaIndexError as error:
        print(f"spica_indexer: {error}", file=sys.stderr)
        return 2
    report = result["report"]
    print(f"{report['counts']['mmio']} pages, {report['counts']['anchors']} anchors, "
          f"{report['counts']['tags']} tags, {report['counts']['functions']} functions; "
          f"{report['maturity'] * 100:.2f} % maturity over "
          f"{report['counts']['objects']} objects")
    print(f"denominators: {Path(args.out) / 'spica_denominators.json'}")
    print(f"shards: {args.map_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
