# E3009 - S2C `Astra` tag: 43 mixed-case consumers on `dd8f8d0c`

2026-11-30. Offline static analysis of the packaged ILCE-6400 2.00 updater. No
camera, USB or network. Input `artifacts/qemu-a6400/inputs-a/av-cam.bin`,
16,803,048 bytes, base `0x635c6000`, SHA-256
`dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`. Index
`loop/scratch/avcam-map/avcam_map.sqlite` (image SHA in `meta`). capstone 5.0.7.

This record changes shard `S2C_isp_imaging` item `Astra` from `LOCATED` to
`DECOMPILED`. The uppercase `ASTRA` tag (2 strings) is a separate item and is
untouched. Four read-only workers read disjoint function sets; four independent
read-only verifiers re-derived every cited site, pool word and body from the
image bytes and the index. All four verifications passed.

## Method

1. Every indexed function body (`select va,size from function`) was decoded
   linearly with capstone in Thumb mode (`skipdata` on, literal pools kept as
   data). Each `LDR`/`LDR.W Rt,[pc,#imm]` was paired with the next same-`Rt`
   `ADD`/`ADD.W` carrying the PC operand within 18 instructions. The pool word
   `W` is at `((LDR+4)&~3)+mem.disp`; the target is `W + (ADD+4)`.
2. A whole-image 4-byte-aligned scan also collected every stored word equal to
   one of the 43 `Astra` string VAs. It found zero absolute references.
3. Every one of the 43 indexed `string_tag.tag='Astra'` strings has at least one
   PIC site, so no `MOVW`/`MOVT` pass was required for coverage; the 43-string
   set is closed without an unresolved entry.
4. Tag counts below are the indexed `string_tag` counts; the string text of each
   target was re-read from the index `string` table.
5. Every worker result was re-derived by a separate verifier: raw instruction at
   the cited `LDR`/`ADD`, recomputed pool word and target, function extent,
   string text, and every `BL`/`BLX`/`B.W` callee. The verifiers also confirmed
   the workers changed no tracked file.

## Summary

| Tag | Indexed strings | Verified strings | Verified sites | Functions | State |
| --- | ---: | ---: | ---: | ---: | --- |
| `Astra` | 43 | 43 | 52 (16-bit `LDR` + Thumb-2 `LDR.W`) | 24 | `LOCATED -> DECOMPILED` |

No `Astra` string is referenced only by a rejected or false site. The 52 sites
carry 43 distinct string VAs; `0x63f24366` is shared by three functions,
`0x63f89e6c` by three, `0x63f8a010`/`0x63f8a055` by two each, and
`0x63f8a281`/`0x63f8a2af` by two each.

## Consumer sites

### IDTSA delay

#### `0x638e0f58`
| String | Text | Site |
| --- | --- | --- |
| `0x63f24366` | FW: [Debug][Astra][IDTSA Dualcore] IDTSA Process is delayed for %d msec | `0x638e0fe4` + `0x638e0fec` |

#### `0x638e1144`
| String | Text | Site |
| --- | --- | --- |
| `0x63f24366` | FW: [Debug][Astra][IDTSA Dualcore] IDTSA Process is delayed for %d msec | `0x638e119c` + `0x638e11a4` |

#### `0x638e2d54`
| String | Text | Site |
| --- | --- | --- |
| `0x63f24366` | FW: [Debug][Astra][IDTSA Dualcore] IDTSA Process is delayed for %d msec | `0x638e2d78` + `0x638e2d80` |

### Distortion / PRC entry traces

#### `0x63b179c8`
| String | Text | Site |
| --- | --- | --- |
| `0x63f86f54` | [Astra]ConvertAndSetFrameDistortionCorrection | `0x63b179dc` + `0x63b179e2` |

#### `0x63b17ba8`
| String | Text | Site |
| --- | --- | --- |
| `0x63f86fee` | [Astra]CalcObjFrameDistortion | `0x63b17bc0` + `0x63b17bc6` |

#### `0x63b180b0`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8713d` | [Astra]CalcDistortion | `0x63b180c6` + `0x63b180cc` |

### PRC memory / StartAll

#### `0x63b20214`
| String | Text | Site |
| --- | --- | --- |
| `0x63f87ebe` | [Astra] GetPrcMemory: address = 0x%x, handle = 0x%x, type = 0x%x | `0x63b20260` + `0x63b20264` |

#### `0x63b202fe`
| String | Text | Site |
| --- | --- | --- |
| `0x63f87f0e` | [Astra] FreePrcmemory:0x%x | `0x63b20312` + `0x63b20318` |

#### `0x63b20f6c`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8800d` | [Astra]StartMonitoringFace (is_distortion_valid_flag = %d, distortion_sync_flow_flag = %d) | `0x63b21306` + `0x63b2130a` |

#### `0x63b216f6`
| String | Text | Site |
| --- | --- | --- |
| `0x63f880b9` | [Astra] StartAll param( fc:%d, sa:%d, mem[%d, 0x%x] | `0x63b21722` + `0x63b21724` |
| `0x63f88101` | [Astra] StartAll fc_pic[VGA](0x%x, %d, %d, %d) | `0x63b217ba` + `0x63b217c4` |
| `0x63f88130` | [Astra] StartAll fc_pic[40](0x%x, %d, %d, %d) | `0x63b217de` + `0x63b217e8` |

### Finish / Set / Get / Kick PRC

#### `0x63b2d178`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89983` | [Astra] FinishPrc fac:0x%x, w/r(%d,%d), is_valid[0,1] = (%d,%d) | `0x63b2d1ae` + `0x63b2d1b2` |

#### `0x63b2d332`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89a37` | [Astra]SetDist (update_param_sync = %d, pss_dist_hvectors = 0x%x, pss_dist_vvectors = 0x%x ) | `0x63b2d3e2` + `0x63b2d3ea` |
| `0x63f89a94` | [Astra]SetDistAsync (update_param_async = %d, pss_dist_hvectors = 0x%x, pss_dist_vvectors = 0x%x ) | `0x63b2d48c` + `0x63b2d494` |

#### `0x63b2d50e`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89af7` | [Astra]GetDist (read_bank_sync = %d, pss_dist_hvectors = 0x%x, pss_dist_vvectors = 0x%x ) | `0x63b2d556` + `0x63b2d558` |

#### `0x63b2d658`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89c10` | [Astra] KickPrc param( iib:%d, prc_id:%d, mem[0x%x,0x%x,0x%x], aspect:%d, exp_vfc:%d) | `0x63b2d694` + `0x63b2d69a` |
| `0x63f89c66` | [Astra] KickPrc w/r(%d,%d), is_valid[0,1] = (%d,%d) | `0x63b2d6d4` + `0x63b2d6da` |
| `0x63f89c9a` | [Astra]p_dist_data = NULL_point | `0x63b2d706` + `0x63b2d70c` |
| `0x63f89dbb` | [Astra] KickPrc GetPrcSize( aspect:%d, width:%d, height:%d, offset:%d | `0x63b2d8ee` + `0x63b2d8f4` |
| `0x63f89e15` | [Astra]SetFcStartParam (is_distortion_valid_flag = %d, distortion_sync_flow_flag = %d) | `0x63b2dac8` + `0x63b2dacc` |

### Sdev sync / async / canvas size

#### `0x63b2dc84`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89e6c` | [Astra] CalcSdevOutSize = %d, %d | `0x63b2dcc4` + `0x63b2dcc6` |
| `0x63f89ea5` | [Astra]CheckAndSetAsyncSdevPrc:sdev_valid = %d,%d,%d,%d | `0x63b2ddd6` + `0x63b2ddd8` |
| `0x63f89edd` | [Astra]CheckAndSetAsyncSdevPrc:mdata.rcraw = %d,%d,%d | `0x63b2ddfa` + `0x63b2ddfc` |
| `0x63f89f13` | [Astra]CheckAndSetAsyncSdevPrc:mdata.sdev_resmode = %d,%d | `0x63b2de0c` + `0x63b2de14` |
| `0x63f89f4d` | [Astra]CheckAndSetAsyncSdevPrc:false, %d | `0x63b2de7c` + `0x63b2de84` |

#### `0x63b2decc`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89e6c` | [Astra] CalcSdevOutSize = %d, %d | `0x63b2df0a` + `0x63b2df0c` |
| `0x63f89f76` | [Astra]CheckAndSetSyncSdevPrc:sdev_modify=%d,%d,%d,%d | `0x63b2dff4` + `0x63b2dff6` |
| `0x63f89fac` | [Astra]CheckAndSetSyncSdevPrc:mdata.rcraw=%d,%d,%d | `0x63b2e018` + `0x63b2e01a` |
| `0x63f89fdf` | [Astra]CheckAndSetSyncSdevPrc:sdev_resmode=%d,%d | `0x63b2e02a` + `0x63b2e032` |

#### `0x63b2e118`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a010` | [Astra] CheckCanvasSize: s_canvas_size = %d,%d, canvas_size = %d, %d | `0x63b2e162` + `0x63b2e164` |
| `0x63f8a055` | [Astra]CheckCanvasSize:false, %d, %d | `0x63b2e1bc` + `0x63b2e1c2` |

#### `0x63b2e200`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89e6c` | [Astra] CalcSdevOutSize = %d, %d | `0x63b2e23c` + `0x63b2e23e` |

#### `0x63b2e2a0`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a010` | [Astra] CheckCanvasSize: s_canvas_size = %d,%d, canvas_size = %d, %d | `0x63b2e2ea` + `0x63b2e2ec` |
| `0x63f8a055` | [Astra]CheckCanvasSize:false, %d, %d | `0x63b2e344` + `0x63b2e34a` |

#### `0x63b2e388`
| String | Text | Site |
| --- | --- | --- |
| `0x63f89e6c` | [Astra] CalcSdevOutSize = %d, %d | `0x63b2e3c4` + `0x63b2e3c6` |

### GetPrcRequest / Sync / Async flow

#### `0x63b2e468`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a07a` | [Astra] GetPrcRequest_debug: hs_number = %d | `0x63b2e4de` + `0x63b2e4e2` |
| `0x63f8a0a6` | [Astra] GetPrcRequest_debug = false, hs_number = %d | `0x63b2e4f6` + `0x63b2e4fa` |
| `0x63f8a0ef` | [Astra] GetPrcRequest, request_type PRE | `0x63b2e5c6` + `0x63b2e5ca` |

#### `0x63b2e7be`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a134` | [Astra] SyncGetPrcFlow: canvas_size = %lu, %lu, valid_size = %lu, %lu, %lu, %lu, aspect_rcout = %d | `0x63b2e810` + `0x63b2e812` |
| `0x63f8a197` | [Astra] rc_target = %lu, %lu, %lu, %lu, arc_target = %lu, %lu, %lu, %lu, rc_in = %lu, %lu | `0x63b2e84c` + `0x63b2e84e` |
| `0x63f8a1f1` | [Astra] frm_canvas0 = %lu, %lu, frm_canvas1 = %lu, %lu, fopd_mode = %d, fopd_rate = %d, hs_number = %d | `0x63b2e87e` + `0x63b2e880` |
| `0x63f8a258` | [Astra] CheckSyncGetPrcFlow : PRC_ON_SRC | `0x63b2e8a8` + `0x63b2e8ac` |
| `0x63f8a281` | [Astra] GetPrcRequestPreFlag = false, PRC_OFF | `0x63b2e8e8` + `0x63b2e8ee` |
| `0x63f8a2af` | [Astra]debug_out_phy_addr = 0x%x | `0x63b2e948` + `0x63b2e94c` |

#### `0x63b2e9fa`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a2d0` | [Astra] AsyncGetPrcFlow: canvas_size = %lu, %lu, valid_size = %lu, %lu, %lu, %lu, aspect_rcout = %d | `0x63b2ea4c` + `0x63b2ea4e` |
| `0x63f8a334` | [Astra] frm_canvas0 = %lu, %lu, frm_canvas1 = %lu, %lu, fopd_mode = %d, fopd_rate = %d | `0x63b2ea78` + `0x63b2ea7a` |
| `0x63f8a38b` | [Astra] sync_rcin = %lu,%lu, sync_rctar = %lu,%lu,%lu,%lu, sync_arc_target = %lu,%lu,%lu,%lu, sync_valid = %lu,%lu | `0x63b2eac4` + `0x63b2eac6` |
| `0x63f8a432` | [Astra] CheckAsyncGetPrcFlow : PRC_ON_SRC | `0x63b2eb18` + `0x63b2eb1c` |
| `0x63f8a281` | [Astra] GetPrcRequestPreFlag = false, PRC_OFF | `0x63b2eb4c` + `0x63b2eb52` |
| `0x63f8a2af` | [Astra]debug_out_phy_addr = 0x%x | `0x63b2ebc0` + `0x63b2ebc4` |

#### `0x63b2ef50`
| String | Text | Site |
| --- | --- | --- |
| `0x63f8a47e` | [Astra] SetSyncSdevParamStatic, %d | `0x63b2f03a` + `0x63b2f03e` |

## Behaviour read from the bodies

- **IDTSA delay (`0x638e0f58`, `0x638e1144`, `0x638e2d54`).** Each runs a
  stage-machine step (state fields at `+0x825`/`+0x9a8`/`+0x9b4` and
  `Stage_OPD.cpp` fatal lines) and logs `0x63f24366` only while the low nibble
  of a global debug byte is non-zero, passing `10*nibble` as the delay value to
  `0x635dced8`. The same three bodies share the fatal/abort formats
  `0x63f243ae`/`0x63f243d6` and a common logger path.
- **Distortion entry traces (`0x63b179c8`, `0x63b17ba8`, `0x63b180b0`).** Each
  logs its `[Astra]` name once at entry while the per-call debug flag
  (`[arg+6]&8`, `[this+0x126]&8`, `[this+0x202]&8`) is set, through
  `0x63b2cbc4` with module string `FC/Alg/fc_alg_distortion.cpp`. The bodies
  then run the actual PRC work: `0x63b179c8` compares four edge midpoints and
  four `Left/Right`×`Up/Down` branches; `0x63b17ba8` and `0x63b180b0` fill the
  distortion parameter struct, call `0x63b15168`/`0x63b179c8` per element, and
  write result pairs at `+0x1f4/+0x1f6`, `+0x220/+0x222`, `+0x1fc/+0x1fe`,
  `+0x248/+0x24a`.
- **PRC memory (`0x63b20214`, `0x63b202fe`).** Both are gated by
  `(*(u8*)(obj+0xf7) & 4)`: `0x63b20214` logs `GetPrcMemory` after
  `0x63b2c158` returns a non-zero handle and stores three result fields,
  while `0x63b202fe` logs `FreePrcmemory` before delegating the real free to
  `0x63b2c2a0`.
- **StartAll (`0x63b20f6c`, `0x63b216f6`).** `0x63b20f6c` logs
  `StartMonitoringFace` when `(*(u8*)(obj+0xf9) & 8)` is set, with the two
  struct bytes `+0x206`/`+0x207`; `0x63b216f6` logs the `StartAll param` line
  under the `+0xf7 & 4` gate and the two `StartAll fc_pic` lines for the VGA
  and 40 descriptors.
- **Finish/Set/Get/Kick PRC (`0x63b2d178`, `0x63b2d332`, `0x63b2d50e`,
  `0x63b2d658`).** These populate and consume two-entry circular buffers of
  `0xf2`-byte records. `0x63b2d332` logs `SetDist`/`SetDistAsync` under
  `+0xf9 & 8`; `0x63b2d50e` logs `GetDist` under the same gate on its
  non-zero branch; `0x63b2d658` logs `KickPrc param`/`KickPrc w/r` under
  `+0xf7 & 4`, `p_dist_data = NULL_point` under `+0xf9 & 8` with a null
  stack argument, `KickPrc GetPrcSize` under `+0xf7 & 4`, and
  `SetFcStartParam` under `+0xf9 & 8`. `0x63b2d178` logs `FinishPrc` under
  `+0xf7 & 4` before advancing its table slot.
- **Sdev and canvas (`0x63b2dc84`, `0x63b2decc`, `0x63b2e118`,
  `0x63b2e200`, `0x63b2e2a0`, `0x63b2e388`).** `0x63b2dc84` (async) and
  `0x63b2decc` (sync) both call `0x637769c0` and log `CalcSdevOutSize` plus
  their `sdev_valid`/`sdev_modify`, `mdata.rcraw` and `mdata.sdev_resmode`
  fields under `+0xf7 & 2` and `+0xf7 & 1` respectively; the async path logs
  `false, %d` on a non-zero result, the sync path returns 0 silently.
  `0x63b2e118` and `0x63b2e2a0` compare a cached canvas pair (`+0x9304` and
  `+0x4194`) against the incoming pair, log `s_canvas_size` under `+0xf7 & 4`,
  and log `false, %d, %d` on failure; `0x63b2e200` and `0x63b2e388` are the
  documented wrappers that call `0x63b2e118` and `0x63b2e2a0` after the same
  `CalcSdevOutSize` entry log.
- **GetPrcRequest and Sync/Async flow (`0x63b2e468`, `0x63b2e7be`,
  `0x63b2e9fa`).** `0x63b2e468` logs the two `GetPrcRequest_debug` lines while
  `[config+0xf6] != 0` and `GetPrcRequest, request_type PRE` under
  `+0xf7 & 4`. `0x63b2e7be` and `0x63b2e9fa` switch on `[config+0xf4]-1`;
  case `f4==1` dumps the canvas/rc/frame (or canvas/frame/sync) lines under
  `+0xf7 & 1` and `+0xf7 & 2`, log `CheckSync`/`CheckAsync ... PRC_ON_SRC`
  after the corresponding sdev function returns 0, log
  `GetPrcRequestPreFlag = false, PRC_OFF` after `0x63b2e464` returns 0, and
  log `debug_out_phy_addr` on success while `[config+0xf3] != 0`.
- **SetSyncSdevParamStatic (`0x63b2ef50`).** Builds a 0x1c-byte request header
  from the global byte at `+0xf8` (value 1 copies four caller halfwords; value
  2 reuses the default type-1 stores; other values use type 1) and logs
  `SetSyncSdevParamStatic, %d` when `0x63dc4528` returns non-zero.

## Verification

- Four workers read disjoint function sets (6 + 8 + 5 + 5 = 24 functions,
  6 + 15 + 14 + 17 = 52 sites).
- Four independent read-only verifiers re-decoded every cited site from raw
  bytes (16-bit `LDR` and 32-bit `LDR.W` forms), recomputed the pool word and
  `ADD-PC` target, re-read each string text, checked every `BL`/`BLX`/`B.W`
  callee, checked the function extents, and confirmed no tracked file was
  modified.
- Verifier corrections folded in: `0x63b216f6` reads the `+0x4c` field as a
  halfword (`ldrh.w`); `0x63b2e118`'s call arguments and the `0x63b2e200`
  call (a `BL`, not a tail call) are stated as observed; `0x63b2ef50` value 2
  reuses the type-1 stores. None of these changes a site or a tag grade.
- Result: `Astra` 43/43 indexed strings attributed; 0 cited site reverted.

## Limits

- Static analysis only. The bodies were read as instruction traces; no runtime
  replay was executed for this record. Object meanings beyond the loaded fields
  and logged formats are not claimed.
- The census iterates the index `function` rows. A reference sitting in a byte
  range that the index does not list as a function body would be missed; the
  only such gap observed is the prologue-less leaf head handled previously for
  other tags, and the whole-image absolute-word scan found no additional
  `Astra` pointer. Literal pools immediately after the studied bodies are data,
  not instructions.
- The 43-string count is the indexed `string_tag.tag='Astra'` count. The
  separate upper-case `ASTRA` tag (2 strings, already `SPEC_READY`) is not part
  of this attribution, matching its own note.
