# External receipt: DMP SMAPH-S30 driver map in ILCE-6400 retail FW 2.00 `libObj.so` (`8.2.5.7`)

Date: 2026-12-05. Contributor: the author of the pull request that adds this file, working with an
AI assistant (Claude). Scope: the OpenGL ES 2.0 / EGL driver for the DMP SMAPH-S30 GPU that is linked
into `libObj.so`, its kernel side in `grm_gles.ko`, and the register names the same vendor driver
carries in its debug information on the ILCE-6000. This record is **not an upstream a6400
milestone**. It does not change the a6400 status snapshot or its test count.

**Offline only. Nothing in this record ran on a camera.** No camera, USB device, debugger or
emulator was used. Extracted binaries were parsed and disassembled as data; no extracted binary was
executed.

## In short

- The GPU driver in `libObj.so` is not exported: there is no `gl*`/`egl*` symbol and no GL library
  dependency. 191 of its 196 API entry points are located here from Sony's API-trace wrappers; the
  `eglGetProcAddress` table agrees, and the captured `8.2.6.0` library has the same 191 entry points
  `0x70` lower.
- Sony's code loads vendor program binaries (`glProgramBinaryOES`, format `0x6000`). The driver can
  also load a GLSL compiler (`libDMPGlslc.so`) at run time, but none of the updater's file systems
  contains it, so GLSL compilation is not expected to work on this build (inference).
- The ILCE-6000 build of the same DMP driver ships with debug information. It names the GPU's
  internal registers (292 names), the PPF transfer descriptor and the request structure. The
  `libObj.so` code uses the same layouts.
- The driver's three list-closing paths end a command list with four writes: `0x116`, `0x117`,
  `0x044`, `0x010 = 0x12345678`. The vendor names for `0x116`/`0x117` are
  `CU_DUMMY_READ_ADDR`/`CU_DUMMY_READ_START`; upstream code names them differently in two places.
  Using the vendor names is proposed, not done here.
- A fixed-function alpha test (register `0x104`) exists in the driver; its setter has no caller.
- A first GPU job from new code that never completes can stall the UI for about 30 s before the
  kernel resets the GPU (inference from the kernel code and a tick measured on `8.2.6.0`).

## Inputs

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha15_unpacked/lib/libObj.so` (`8.2.5.7`) | `20,860,436` | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `nflasha15_unpacked/kmod/grm_gles.ko` (`8.2.5.7`) | `16,040` | `a8d1dbe8c66be365d32371b13f35a0e7d598c415c0ff17f2c8f544084ccc6882` |
| captured `libObj.so` (`8.2.6.0`, cross-check only) | `20,862,756` | `e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1` |
| `Update_ILCE6000V321.exe` (Sony public updater, ILCE-6000 3.21) | `216,393,792` | `0c3e61b03daafa469f4dfcb04decf0983088e609d7c32a29f356dab57ce45d57` |
| ILCE-6000 `nflasha16` `lib/egl/libGLESv2_dmp.so` (symbols, DWARF) | `1,214,700` | `633f8b3041c4b51ad744dec807a42ef9f14fdd5cf958d70d1666426622c627ce` |
| ILCE-6000 `nflasha16` `lib/libDMPSUGIRM.so` (symbols, DWARF) | `100,076` | `29249bfc99516cd66529e94220d4dc521c89ccaea696b8b2605e430463f85834` |
| ILCE-6000 `nflasha15` `lib/libObj.so` | `17,436,172` | `8e8a937aed23c2783e7bbee8a4afa2fb4bcd897606f190b17dccadd207d05b6a` |

Build identities:

- The `8.2.5.7` `libObj.so` is the file of [docs/LIBOBJ_RESEARCH_MAP.md](../../LIBOBJ_RESEARCH_MAP.md),
  E0298 and the "updater" row of [E0795](../0795-a6400-libmpr-libobj-opengate-swarm.md). Its
  `.comment` names `Sony CE Linux 8.2.5.7`.
- The `8.2.6.0` file has the SHA-256 that E0795 records for the library captured from the
  maintainer's body (`artifacts/dumps/a6400-live-lib/libObj.so`). It is used only to check offsets.
- `grm_gles.ko` is the file of the Sugilite parity note
  [docs/architecture/cxd90045-sugilite-cross-gen-parity.md](../../architecture/cxd90045-sugilite-cross-gen-parity.md)
  (headed "E0510"; the evidence file numbered 0510 is a different record).
- The ILCE-6000 updater is the one of the [ILCE-6000 emulator receipt](../external-a6000-emulator/README.md);
  its `libObj.so` has the hash listed in the [ILCE-6000 Mods receipt](../external-a6000-mods/README.md).

Tools: `tools.research.bl_disasm` from repository `main` (`e1c78c3bb`, unchanged at `7349170d3`),
Python 3.15.2 with pyelftools 0.33 and Capstone 5.0.7 (the repository `.venv`), and short data-only
scripts shown in Reproduce. Addresses are virtual addresses in the library; an odd address is a Thumb
entry. In `libObj.so`, `.text` and `.rodata` addresses equal file offsets and `.data` addresses are
file offset + `0x8000`.

## Method

1. ELF headers, `.dynsym`, `.rel.plt`, `.rel.dyn`, `.dynamic` and `.comment` of `libObj.so` read
   with pyelftools.
2. The API-trace name table and the trace wrappers of `libObj.so` decoded with Capstone (section 2).
3. DWARF enums, structures and subprogram prototypes of the ILCE-6000 `libGLESv2_dmp.so` and
   `libDMPSUGIRM.so` read with pyelftools; their named functions disassembled at their symbols.
4. The `libObj.so` functions with the same role found from the entry points, from the BAR offsets
   in the Sugilite parity note and from byte or instruction patterns, then disassembled with
   `tools.research.bl_disasm`. "No caller" means: no Thumb `BL`, `B.W` or `BLX` in `.text` targets
   the function, no aligned 32-bit word in the file equals its address with or without the Thumb
   bit, and no `.rel.dyn`/`.rel.plt` relocation points at such a word (a data-only scan;
   `bl_disasm xrefs` alone checks `BL` targets and literal words, and only for the even address).
5. `grm_gles.ko` `.text` disassembled as ARM with its `.rel.text` relocations.
6. String and byte searches over the raw partition images and the unpacked files of the updater.

## Observations

### 1. Identity and linkage

- `.rodata` strings at `0xFDF0E0`..`0xFDF114`: `OpenGL ES 2.0`, `SMAPH-S30`, `OpenGL ES GLSL ES 1.00`,
  `Digital Media Professionals Inc.` (E0298 already records `SMAPH-S30` at `0xFDF0F0`).
- `.dynsym` holds no symbol whose name starts with `gl` or `egl`, defined or undefined, and there is
  no `.symtab`. `DT_NEEDED` lists 20 libraries, none of them a GL or EGL library. The driver is
  linked into `libObj.so` and its API is not exported.
- The driver's low layer exports a few names: `rm_reg_init` `0x72AE21`, `rm_reg_exit` `0x72AD61`,
  `rm_kick_thread_init` `0x72BDA1`, `rm_rqueue_init` `0x72BF81`, `rm_rqueue_hw_log_init` `0x72CBD1`,
  `grm_init` `0x65ECD9`, `grm_sus` `0x65EEE9`, `grm_res` `0x65EF75`, the `GRM_*` family and
  `dmp_allocator_*`.

Extension strings:

| Address | Content |
| --- | --- |
| `0xFDF138` (GL) | `GL_OES_get_program_binary GL_OES_compressed_ETC1_RGB8_texture GL_OES_packed_depth_stencil GL_OES_EGL_sync GL_OES_EGL_image GL_ARM_rgba8 GL_DMP_rgb_422 GL_DMP_program_binary GL_DMP_texture_format_ABGR8888 GL_DMP_texture_lod GL_DMP_texture_load GL_DMP_border_clamp` |
| `0xFDF240` (GL, second list) | `GL_OES_read_format GL_OES_compressed_ETC1_RGB8_texture GL_OES_packed_depth_stencil` |
| `0xFDE624` (EGL) | `EGL_KHR_image EGL_KHR_image_base EGL_KHR_image_pixmap EGL_KHR_fence_sync EGL_DMP_display_query EGL_DMP_commandbuffer_attributes EGL_DMP_cw90_surface EGL_DMP_resume EGL_DMP_hw_state EGL_DMP_hw_read_after_write_workaround EGL_ANGLE_query_surface_pointer` |

No DXT/S3TC or PVRTC extension string is present; ETC1 is the only compressed texture format named.

### 2. GL and EGL entry points

- An API name table of 198 records of `0x30` bytes sits at `0x1382D8C` (file `0x137AD8C`): record 0
  is `OpenGL ES2.0`, record 1 `EGL`, then 146 `gl*` names (records 2..147) and 50 `egl*` names
  (records 148..197).
- Every traced API function has a wrapper of this shape (instruction order of the two `mov`s varies):

  ```text
  movw r0, #ID ; movs r1, #0 ; bl 0x73E9F0        entry trace
  ... bl <API function> ...
  movw r0, #ID ; movs r1, #2 ; b.w 0x73E9F0       exit trace
  ```

  `ID` `0x4001..0x4092` selects record `ID - 0x3FFF`, `ID` `0x8001..0x8032` record `ID - 0x7F6D`.
  `0x73E9F1` is the trace logger; 382 `movw/mov.w r0,#ID` sites branch to it (191 with `r1 = 0`,
  191 with `r1 = 2`).
- Reading the API function on both sides resolves **191 of 196** names, each from both the entry and
  the exit trace with the same target. No name resolves to two targets.
- Unresolved: `eglAsyncSwapBuffersDMP`, `eglDrawFrameModeDMP`, `eglQueryFrameDMP`,
  `eglInvalidateImageDMP`, `eglSignalSyncKHR` (no trace site with their ID).
- Cross-check 1: the `eglGetProcAddress` extension table at `0x1382CCC` (11 `{name, function}`
  pairs, from `eglCreateImageKHR` to `eglQuerySurfacePointerANGLE`) gives the same 11 addresses.
- Cross-check 2: the same method on the `8.2.6.0` file (name table at file `0x137B6CC`, extension
  table at `0x137B60C`, logger `0x73E981`) resolves the same 191 names, each at the `8.2.5.7`
  address minus `0x70`, also 11/11 against its extension table. E0795 lists `-0x70` as one of the
  delta clusters between the two builds.
- Cross-check 3 (naming): the expected GL constants occur in the function or its callees (up to
  three call levels): `glGetString` `0x1F00`..`0x1F03` and `0x8B8C`, `glTexParameteri`
  `0x2800`..`0x2803`, `glClear` `0x4500`.

Representative entry points (the Reproduce script prints all 191; every row is located from both
sides of its trace wrapper):

| Function | `8.2.5.7` | `8.2.6.0` | Also in the extension table |
| --- | --- | --- | --- |
| `eglGetDisplay` | `0x733651` | `0x7335E1` | |
| `eglCreateContext` | `0x736F51` | `0x736EE1` | |
| `eglMakeCurrent` | `0x7376E1` | `0x737671` | |
| `eglSwapBuffers` | `0x738601` | `0x738591` | |
| `eglCreateSyncKHR` | `0x732941` | `0x7328D1` | yes |
| `glCompileShader` | `0x76B1D1` | `0x76B161` | |
| `glProgramBinaryOES` | `0x764E51` | `0x764DE1` | |
| `glTexImage2D` | `0x766891` | `0x766821` | |
| `glDrawArrays` | `0x76A0D1` | `0x76A061` | |
| `glFinish` | `0x769D61` | `0x769CF1` | |

### 3. How shaders are supplied

- `libObj.so` contains 17 program binaries in the DMP container: `AF BE`, u32 format `0x6000`, u8
  type, u16 `0x0900` (in all 17), then one u32 offset per section (4 sections for type 0, 6 for type
  1); each section starts with its own u32 length. Six type-1 containers start at `0xFDFEA4`,
  `0xFDFFE8`, `0xFE01AC`, `0xFE03B8`, `0xFE0520` and `0xFE0764` (`.rodata`); eleven type-0
  containers lie at file `0x137F86C`..`0x1381AAA` (`.data`), and each of their parsed lengths ends
  exactly where the next one starts.
- All 17 are byte-identical (SHA-256 of each container) to containers in the ILCE-6000 `libObj.so`,
  which holds 19.
- Sony code calls `glProgramBinaryOES` (`0x764E51`) from seven sites (`0x77E29C`, `0x77E3AE`,
  `0x77E458`, `0x77E52A`, `0x77E65C`, `0x77E734`, `0x79172A`); its trace wrapper has no caller. At
  `0x77E29C` the arguments are format `0x6000`, data `0xFE03B8` (PC-relative literal) and length
  `0xED` (237), the parsed length of the container at `0xFE03B8`. Two `glBindAttribLocation`
  (`0x76BE01`) calls precede it, and `glGetProgramiv` (`0x7687F1`) with `0x8B82` (`GL_LINK_STATUS`)
  follows.
- Sony code also has a GLSL source path: `glCreateShader`, `glShaderSource` and `glCompileShader` at
  `0x79785E`/`0x797886`/`0x79788C`, a second `glCreateShader` at `0x79AFD6` followed by
  `glShaderSource`/`glCompileShader` at `0x79B042`/`0x79B048`, then `glGetShaderiv` (`0x768521`)
  with `0x8B81` (`GL_COMPILE_STATUS`); `glLinkProgram` is called at `0x794958`. Eight `.rodata`
  strings contain `void main` (`0xFE1F46`..`0xFE31E0`).
- `glShaderBinary` and `glGetProgramBinaryOES` have no caller other than their trace wrappers (a
  `.text` word at `0x8D38DC` equals `0x764F41` but carries no relocation, so it is not a pointer).
- The GLSL compiler is loaded at run time. `0xFDFDA0` holds `libDMPGlslc.so`, followed by
  `glslc_initialize`, `glslc_terminate`, `glslc_compile_shader`, `glslc_link_program`,
  `glslc_shader_assembly`, `glslc_release_asm_info`. The function at `0x773A00` passes
  `libDMPGlslc.so` to `0x72E550` (a tail call to the `dlopen` PLT stub) and returns 0 when the
  handle is null; otherwise it looks up `glslc_initialize` and calls it with `0x200`. Six functions
  (`0x773AE0`, `0x773B50`, `0x773BB0`, `0x773C20`, `0x773C70`, `0x773CC0`) call `0x773A00` first.
  The ILCE-6000 driver has the same structure under its symbols: `dmp_glslc_initialize` (`0xBC81`,
  `OsWrap_DLOpen` of the same string) and six `dmp_glslc_*` wrappers that return 0 when it fails.
- No compiler library is in the updater's file systems. In the raw images `nflasha3` (FAT),
  `nflasha7` and `nflasha15` (ext2), `glslc_compile_shader` and `libDMPGlslc` each occur once,
  inside `libObj.so`, and no unpacked file other than `libObj.so` contains them. `nflasha5` is a
  partly compressed `WBI1` snapshot; a raw search finds neither name there, which is not conclusive.
  Partitions the updater does not ship were not searched here; E0707 records `nflasha16` (the
  partition that holds `lib/egl/` on the ILCE-6000) as all zero on the captured ILCE-6400. The
  ILCE-6000 3.21 updater ships no `libDMPGlslc*` file either.

### 4. Request path from GL to the GPU (`rm` layer)

The ILCE-6000 `libDMPSUGIRM.so` DWARF gives the structures and prototypes; `libObj.so` uses the
same offsets.

- `SUGILITE_REQUEST` (128 bytes): `+0x00 msg`, `+0x04 req` (kind), `+0x08 pid`, `+0x0C tid`,
  `+0x10 display`, `+0x14 context`, `+0x18 surface`, `+0x1C`..`+0x2C` callback and fence lists,
  `+0x30 priority`, `+0x34 draw_cnt`, `+0x38 data_ptr`, `+0x3C data` (payload union),
  `+0x74 user_info`, `+0x78 mutex`, `+0x7C cond`. `_RM_RQUEUE` is 140 bytes with the request at
  `+0x0C`.
- Request kinds (`REQKIND_*`): 0 NONE, 1 GL, 2 PPF, 3 PSC, 4 INIT, 5 CALLBACK, 6 SWAPBUFFERS,
  7 FLUSH, 8 FINISH, 9 RW_BYPASS_ON, 10 RW_BYPASS_OFF.
- The `libObj.so` dispatcher `0x72B7A0` switches on `[r0+4] - 1` (`tbh`): kinds 1, 7, 8 call
  `0x72B5C0`; 2 calls `0x72B430`; 3 writes BAR registers directly; 6 calls `0x72D8F0`; 9 and 10
  call `0x72AD10`; 4 and 5 take the default path. ILCE-6000 prototypes:
  `rm_reg_kick(SUGILITE_REQUEST*)`, `rm_reg_kick_3d(SUGILITE_COMMAND*)`,
  `rm_reg_kick_ppf(SUGILITE_PPF_INFO*)`, `rm_swap_buffers(SUGILITE_REQUEST*)`,
  `rm_reg_write(uint32_t addr, uint32_t value)`.
- P3D kick `0x72B5C0`: `0x1804` = `[r0+4]`, then `0x1800` = `[r0+8]`, through the register writer
  `0x72B3F0` (`*(base + addr) = value`, with a byte-flag guard on `0x1800` that the Sugilite parity
  note calls a tv-mode guard).

PPF descriptor (`SUGILITE_PPF_INFO`, 56 bytes) and what `0x72B430` does with each field
(`r0` = descriptor):

| Offset | DWARF name | Use in `libObj.so` `0x72B430` |
| --- | --- | --- |
| `+0x00` | `srcAdr` | BAR `0xC00` = value `>> 2` |
| `+0x04` | `dstAdr` | BAR `0xC04` = value `>> 2` |
| `+0x08` | `srcABGR` | not read by this function |
| `+0x0C` | `srcFormat` | CPU path only (selects 16 or 32 bits per pixel) |
| `+0x10` | `dstFormat` | not read by this function |
| `+0x14` | `config` | BAR `0xC10`; bit 3 selects the copy mode, bit 0 is used by the CPU path |
| `+0x18`, `+0x1C` | `width`, `height` | BAR `0xC08` = `width \| height << 16` |
| `+0x20`, `+0x24` | `vWidth`, `vHeight` | BAR `0xC0C` = `vWidth \| vHeight << 16` |
| `+0x28` | `ppfCmd` | BAR `0xC18` (start) = `ppfCmd`, or 1 when it is 0 |
| `+0x2C` | `dmaSize` | copy mode: BAR `0xC20` |
| `+0x30` | `ppfData` (8-byte union) | copy mode: BAR `0xC24` = `[+0x30]`, `0xC28` = `[+0x34]` |

When `ppfData` word 0 (`+0x30`) or word 1 (`+0x34`) is below 32 and `config` bits 1 and 3 are both
clear, the copy is done by the CPU (`0x72A910`) and no BAR register is written. The BAR offsets
themselves are already in the Sugilite parity note; this table adds the field names.

### 5. Register names

- The ILCE-6000 `libGLESv2_dmp.so` DWARF (compile unit `command_buffer.c`) has the enum
  `F3D_CONF_REG_ADDR`: 293 enumerators with distinct values, including the count
  `F3D_CONF_REG_ADDR_NUM = 0x5E5`, so **292 register names** from `SYS_BACK_PORT0 = 0x000` to
  `TEX_SMP7 = 0x5E4`. The full list is the vendor's and is not copied here; the Reproduce snippet
  prints the count and seven of the names from the reader's own copy.
- The command-buffer writer `__exe_store_data` (`0xC1BD`) stores `(reg << 16) | 0xF000` then the
  value, 8 bytes per entry: the framing E0298 recorded. The `libObj.so` helper `0x77B9B0` has the
  same body (`lsls r6, r1, #0x10`; `orr r5, r6, #0xF000`; 8-byte store).
- `sugilite_register_init` (`grm_gles.ko` `.text+0x54`, writes listed in the Sugilite parity note)
  writes `0x76543210` to BAR `0x1114` and `0xFEDCBA98` to BAR `0x1118`. With BAR =
  `0x1000 + 4 x index` these land on `RAS_REORDER0`/`RAS_REORDER1`, two registers whose names fit a
  permutation table, and each of the other init writes in `0x1000`..`0x17FF` lands on a named
  register (table below). The P3D kick writes `0x1804`/`0x1800` = `GLM_CMDL_ADDRESS`/
  `GLM_CMDL_LENGTH` under the same rule. This mirror rule is an inference from the coincidences,
  not a decoded address map.

Registers that matter for the driver path. "Upstream" is the name or role in
`src/a6400/execution/dmp_p3d.py`, `src/a6400/execution/dmp_rasterizer.py`,
`emulators/qemu-a6400/qemu-overlay/hw/display/dmp_smaph.c` or `dmp_shader.c`.

| Index | DMP name | Where it appears here | Upstream |
| --- | --- | --- | --- |
| `0x000` | `SYS_BACK_PORT0` | BAR `0x1000`: init 0; kernel P3D acknowledge (parity note) | P3D ack `+0x1000` |
| `0x010` | `SYS_FRONT_PORT0` | last write of the three list closers, `0x12345678` (section 6) | `P3D_REG_FINALIZE` (`dmp_p3d.py`), `REG_GPU_FLUSH` (`dmp_rasterizer.py`) |
| `0x020` | `SYS_INT_VAL0` | BAR `0x1080`: init `0x12345678` | none |
| `0x030`, `0x031` | `SYS_INT_MASK_0_7`, `SYS_INT_MASK_8_F` | BAR `0x10C0`, `0x10C4`: init | none |
| `0x034` | `SYS_INT_CLK` | BAR `0x10D0`: init 0 | none |
| `0x040` | `RAS_ON` | BAR `0x1100`: init 1 | none |
| `0x044` | `RAS_ITERATOR` | BAR `0x1110`: init 0; third write of the list closers | none |
| `0x045`, `0x046` | `RAS_REORDER0`, `RAS_REORDER1` | BAR `0x1114`, `0x1118`: identity permutations | none |
| `0x04A` | `RAS_ZBIAS` | BAR `0x1128`: init 0 | none |
| `0x104` | `CU_ALPHA_TEST` | BAR `0x1410`: init 0; section 7 | alpha test in `dmp_smaph.c` |
| `0x110` | `CU_BIT_WIDTH_COLOR` | colour buffer bit width | `P3D_REG_FB_FORMAT` |
| `0x112` | `CU_MEM_OFFSET_COLOR` | colour buffer address | colour buffer address in `dmp_smaph.c` (`p3d_target_open`) |
| `0x116` | `CU_DUMMY_READ_ADDR` | first write of the list closers (section 6) | `P3D_REG_SYNC_PA_SHIFT4`; `REG_COLOR_BUFFER_0` |
| `0x117` | `CU_DUMMY_READ_START` | second write of the list closers, value 1 | `P3D_REG_SYNC_ENABLE`; `REG_COLOR_FORMAT_0` |
| `0x200` | `GLM_CMDL_LENGTH` | BAR `0x1800`: list length, written last by the kick | P3D size + kick |
| `0x201` | `GLM_CMDL_ADDRESS` | BAR `0x1804`: list address | P3D list address |
| `0x202` | `GLM_START` | draw start inside a list | `P3D_REG_DRAW_KICK` |
| `0x442`, `0x443` | `SIMD_EADDR0`, `SIMD_EADDR1` | shader entry points (`SIMD_EADDR0..3` at `0x442..0x445`) | VS / FS entry (`dmp_shader.c`) |
| `0x450` | `SIMD_CRGADDR` | constant file index (`SIMD_CRGDATA0..6` follow) | constant index (`dmp_shader.c`) |
| `0x458`, `0x459` | `SIMD_PRGADDR`, `SIMD_PRGDATA0` | code load address and data port | code index / port |
| `0x460` | `SIMD_SWZADDR` | operand-descriptor index (`SIMD_SWZDATA0..6` follow) | descriptor index (`dmp_shader.c`); `REG_UNIFORM_FLOAT_INDEX` (`dmp_rasterizer.py`) |
| `0x580` | `TEX_ON` | texture enable | `P3D_REG_TEX_USE`; `REG_GP_START` (`dmp_rasterizer.py`) |

The DWARF also names the shader stages (`GST_VERTEX`, `GST_FRAGMENT`, `GST_GEOMETRY`,
`GST_GEOMETRY2`), the texture formats (`TXF_TEXTURE_FORMAT`, 12 values, including 12 `TXF_ETC` and
24 `TXF_YUV422`) and the colour formats (`TXF_C_FORMAT`: 0 R8G8B8A8, 2 R5G5B5A1, 3 R5G6B5,
4 R4G4B4A4, 5 A8B8G8R8). Which register field takes the colour-format code was not traced.

### 6. How the driver closes a command list

- ILCE-6000: three sites, inside `__req_debugcb` (entry `0xFD45`, site `0xFDE0`), `__req_fence`
  (entry `0x10029`, site `0x10072`) and `__req_flush_actual` (entry `0x102C5`, site `0x1034C`), each
  append the same four entries through `__exe_store_data`:
  `0x116` = `__mem_get_physical_address_from_buffer(<driver buffer>) >> 4`, `0x117` = 1,
  `0x044` = 0 at the first two sites and a register value in `__req_flush_actual`,
  `0x010` = `0x12345678` (literal at `0x1051C`).
- `libObj.so` `8.2.5.7`: the same four entries, in the same order and through the helper `0x77B9B0`,
  at `0x77C7AE`, `0x77D86E` and `0x77DB28` (`mov.w r1, #0x116` ... `movw r2, #0x5678`;
  `movs r1, #0x10`; `movt r2, #0x1234`). These are the only three `movt #0x1234` in `libObj.so`
  `.text`. The `0x044` value is a register at the first site and 0 at the other two.
- E0298 called `0x10 = 0x12345678` "the only repeated terminator candidate"; the driver code shows
  where it comes from. `sugilite_register_init` writes the same constant to `SYS_INT_VAL0`. That the
  equality raises the completion interrupt is an open hypothesis.

Proposed correction, not made in this PR: use the vendor names for registers `0x116`/`0x117`.

- `src/a6400/execution/dmp_p3d.py` line 31 defines `P3D_REG_SYNC_PA_SHIFT4 = 0x116` and line 32
  `P3D_REG_SYNC_ENABLE = 0x117`, from the a5000 notes cited in its docstring. The values these names
  describe (a physical address `>> 4`, then 1) match the driver code; neither constant is used
  outside that file.
- `src/a6400/execution/dmp_rasterizer.py` line 19 defines `REG_COLOR_BUFFER_0 = 0x116` and line 20
  `REG_COLOR_FORMAT_0 = 0x117`, and line 58 uses `0x116` to find the colour buffer. The same file
  names `0x460` `REG_UNIFORM_FLOAT_INDEX` and `0x580` `REG_GP_START`, where the vendor names are
  `SIMD_SWZADDR` and `TEX_ON`.
- The vendor's names are `CU_DUMMY_READ_ADDR` and `CU_DUMMY_READ_START`, in the fragment/colour-unit
  block `0x100`..`0x117`: a dummy read by the colour unit, not a sync unit and not the colour
  buffer. The colour buffer address is `0x112` `CU_MEM_OFFSET_COLOR`, the register the QEMU model
  already uses (`dmp_smaph.c` `p3d_target_open`). Evidence: the DWARF enum (section 5) and the
  writes above.
- Proposal: rename or annotate the `dmp_p3d.py` constants, and take the colour buffer from `0x112`
  in `dmp_rasterizer.py`. `P3D_REG_FINALIZE = 0x010` (line 22) matches where the driver writes it
  (last); whether that write signals completion is the open hypothesis above. The vendor name
  `SYS_FRONT_PORT0` could be added as a comment.

### 7. Fixed-function alpha test

- ILCE-6000 `cnv_update_cup_register` (`0xEB6D`) builds `CU_ALPHA_TEST` when the dirty halfword at
  context `+0x72C` is set: header `0x0104F000` (literal at `0xF018`), value
  `enable & 1 | code << 4 | round(ref x 255) << 8` (255.0 at `0xF010`), with enable = byte `+0x61C`,
  function = word `+0x620`, ref = float `+0x624`.
- The GL function enum is mapped by the function at `0xC820` through a `tbb` table at `0xC832`
  (bytes `17 06 04 08 0A 0C 0E 10`): `GL_NEVER` 0, `GL_LESS` 4, `GL_EQUAL` 2, `GL_LEQUAL` 5,
  `GL_GREATER` 6, `GL_NOTEQUAL` 3, `GL_GEQUAL` 7, `GL_ALWAYS` 1. These are the codes `p3d_compare`
  in `dmp_smaph.c` (line 675) decodes, and the layout is the one `dmp_smaph.c` line 839 reads
  (bit 0, bits 6:4, bits 15:8).
- ILCE-6000 `__gl_alpha_func` (`0x1541D`) stores the function at `+0x620`, the reference clamped to
  0..1 at `+0x624` and 1 at byte `+0x72D`. Its address appears only in `.dynsym` and `.symtab`.
- `libObj.so` `0x743F21` has the same body (`str.w r4, [r0, #0x620]`; clamp; `strb.w r3, [r0,
  #0x72D]`; `str.w r1, [r0, #0x624]`) and no caller (method step 4). Its first argument is passed
  unchanged to `0x764B70` (which returns early when it is null, `cbnz r4`), and the value returned is
  the base of the three stores; the function arrives in `r1` and the reference in `r2`, moved to
  `s16`.
- `libObj.so` `.text` holds one `strb.w` and one `ldrb.w` with immediate offset `#0x61C`: `0x73B2D2`
  (the context initialiser, among stores to `+0x610`..`+0x620`) and `0x749214` (the register
  builder, which reads `+0x620` and `+0x61C` and switches on `function - 0x200` with `tbh`). Other
  store forms with `#0x61C` exist in `.text` (12 `str.w`, 2 `strh.w`), none in the driver's range.
- Inference: on this build no GLES2 API path sets the enable byte, so the alpha test stays off in
  normal use. `dmp_shader.c` models no fragment-kill instruction; register `0x104` is the
  per-fragment alpha rejection the driver programs.

### 8. EGL use inside `libObj.so`

- EGL state is per thread: `0x732080` calls `0x72F210`, which tail-calls the `pthread_self` PLT
  stub (GOT `0x136ADC0`).
- Three groups of Sony code call EGL (the `0x7422xx`..`0x7429xx` sites are the trace wrappers):
  `0x65D49C`..`0x65D4FA` (`eglGetDisplay`, `eglInitialize`, `eglMakeCurrent`, `eglDestroyContext`,
  `eglTerminate`; no `eglCreateContext`); `0x781546`..`0x781652` (`eglCreatePbufferSurface`
  `0x781628`, `eglCreateContext` `0x78163C`, `eglMakeCurrent` `0x781652`, `eglTerminate`
  `0x781576`); and a window-surface group around `0x793848`..`0x794278` (`eglCreateWindowSurface`,
  `eglCreateContext` `0x793F18`, `0x79409E`, `0x79424C`, `eglMakeCurrent`, `eglSwapBuffers`
  `0x793848`, `eglTerminate` `0x79390A`). These are the only Sony callers of `eglCreateContext` and
  `eglTerminate`. The last group belongs to the class whose vtable is `0x1352718`: its typeinfo name
  is `N6gemini30GraphicsContext3DShaderMusashiE` (`0xFE1DE0`) and its slot 6 (`0x793805`) contains
  the `eglSwapBuffers` call.
- Inference: a new client needs its own context made current in its own `pthread` thread (a thread
  that shares the caller's `pthread_self` would share its EGL state), and should not call
  `eglTerminate` on the display Sony's contexts use. Not tested.

### 9. Job timeout in `grm_gles.ko`

- In `sugilite_ioctl`, `.text+0xC10` is `movw r6, #0xbb8` (3000), followed by a
  `prepare_to_wait`/`schedule_timeout(r6)` loop. When it expires (`.text+0xC88`..`0xCB0`) the module
  calls two stubs that wrap `sugilite_clock_down_internal` (`0x1A8`) and `sugilite_clock_up_internal`
  (`0x248`), then `sugilite_register_init` (`0x54`).
- [E1880](../1880-avcam-live-service-table-irq-routing-and-build-identity.md) measured the Linux
  tick on the maintainer's body (whose captured `libObj.so` is the `8.2.6.0` file of E0795) at
  100.0 Hz, so 3000 jiffies is about 30 s there. Inference for `8.2.5.7`: same kernel series, tick
  not measured on this build.
- [E0530](../0530-gles-tgid-completion-and-shared-memory-boundary.md) already traces the
  `0x01000000` error path from this module into the `libObj.so` recovery code.

### 10. Relation to upstream records

| Record | Relation |
| --- | --- |
| E0298 | Same `libObj.so`. Names the registers E0298 saw in the retained stream and explains the `0x010 = 0x12345678` terminator. E0298's rasterizer boundary (register meaning, draw trigger, colour target/format) is narrowed by the names (`GLM_START`, `CU_BIT_WIDTH_COLOR`, `CU_MEM_OFFSET_COLOR`), not removed: the shader ISA is still partly undecoded. |
| [Sugilite parity note](../../architecture/cxd90045-sugilite-cross-gen-parity.md) | Same `grm_gles.ko`. Its BAR offsets and init writes are re-read here and named. Its boundary reads: "`CXD90045` `libObj.so` P3D command-list register numbers and DMP shader ISA parity remain to be verified against captured or replayed `CXD90045` `gl_common` submissions." This record narrows the register-number part for the list-closing and alpha-test headers only; it uses no captured submission. |
| E0313, E0314 | E0313 read the BAR on the maintainer's body; E0314 decoded its contract offline from those reads. This record adds no physical observation. |
| E0530 | The `0x01000000` recovery path and the event-clearing wait; unchanged. |
| E0531 | QEMU run of the a5000 GPU model with PPF copies to OSD A/B; consistent with the PPF descriptor here; unchanged. |
| E0707 | `nflasha16` all zero on the captured ILCE-6400 (section 3). |
| E0795 | Library identities and the `-0x70` delta cluster, which covers the 191 entry points. |
| `docs/LIBOBJ_RESEARCH_MAP.md`, `docs/libobj-map/` | The shards key on `.dynsym` exports; the GL/EGL entry points are not exports, so they are not added to a shard here (follow-up). Section 2 of the map lists "GLES" among the external imports; `libObj.so` imports no GL/EGL symbol, so that wording may need a fix. |
| `dmp_p3d.py`, `dmp_rasterizer.py`, `dmp_smaph.c`, `dmp_shader.c` | Section 6 proposes a naming correction; section 7 confirms the alpha layout and compare codes. No emulator or execution code is edited. |

## Hazard for the first GPU experiment on a camera

- A job that never completes holds the GPU that Sony's UI shares. The kernel waits 3000 jiffies
  (about 30 s at the 100 Hz tick E1880 measured on the `8.2.6.0` body), then cycles the GPU clock
  and re-runs `sugilite_register_init`. Expect a frozen UI for that time, and plan for a battery pull
  if it repeats.
- Calls from new code only queue requests; the driver's `rm` thread executes them. Do not call
  `/dev/dmpgles2` ioctls directly: the `0xC0048203` event wait clears the events it matches
  (E0530), so a second waiter can take the completion Sony's thread is waiting for.
- The GPU works on physical addresses (PPF `srcAdr`/`dstAdr`, list address). A first experiment
  should use only the API with driver-allocated buffers and an existing Sony program, and give the
  GPU no address computed by new code.

## Not established

- Nothing about the GPU's behaviour: no job was submitted, no register was read or written, no
  pixel was produced. Every "use" above is static code reading; no emulator ran.
- Whether Sony's UI loads its programs through the binary path or tries the GLSL path first; that a
  `glCompileShader` call fails on this build (inferred from the missing library, not traced end to
  end through the `libObj.so` compile path); the contents of body partitions the updater does not
  ship.
- The BAR mirror rule `0x1000 + 4 x index` beyond the init and kick writes.
- How completion is signalled (the `SYS_FRONT_PORT0`/`SYS_INT_VAL0` equality is a hypothesis), and
  whether other code paths close command lists.
- What the dummy read of `0x116`/`0x117` is for in the hardware.
- The effect of register `0x104` when enabled from new code, and whether the alpha test is really
  never enabled at run time.
- The tick rate of the `8.2.5.7` kernel; which `libObj.so` build a given body runs (both show 2.00).
- The 5 unresolved EGL names; the second wait loop of `sugilite_ioctl` (`.text+0xB90`), whose
  timeout value is set elsewhere.
- Whether the ILCE-6000 DWARF names hold for every register of the ILCE-6400 GPU. They match the
  same driver code and the same 17 program binaries, which is strong but indirect. The vendor's full
  register list is not reproduced.
- No proprietary binary and no decompiled function is included; disassembly quotes are limited to
  the instructions that prove an item.

## Reproduce

Commands from the repository root; the two public updaters are the only inputs. Windows users replace
`python` with `.\venv\Scripts\python.exe`. Unpack the ILCE-6400 updater as in the
[WiFiSync receipt](../external-wifisync-retail-200/README.md) (`fwtool.py` at
`cdba742b73eed5981480c326aeb30033aabf0223`, `tools.research.unpack_firmware`), and the ILCE-6000 3.21
updater with fwtool as in the [ILCE-6000 emulator receipt](../external-a6000-emulator/README.md).

```bash
L=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so
K=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/kmod/grm_gles.ko
G=<ILCE-6000 3.21 unpack>/nflasha16/lib/egl/libGLESv2_dmp.so   # exact path depends on the unpacker
shasum -a 256 $L $K $G      # 60ffd2b0...  a8d1dbe8...  633f8b30...

# Identity, compiler name, program binary, list closer, alpha function, P3D kick, PPF programmer
python -m tools.research.bl_disasm str "SMAPH-S30" --file $L --base 0            # 0x00FDF0F0
python -m tools.research.bl_disasm str "libDMPGlslc.so" --file $L --base 0       # 0x00FDFDA0
python -m tools.research.bl_disasm hex 0xFE03B8 0x10 --file $L --base 0          # AF BE 00 60 00 00 01 00 09 ...
python -m tools.research.bl_disasm dis 0x77E28E 0x12 --file $L --base 0          # mov.w r1,#0x6000 ... movs r3,#0xed; bl #0x764e50
python -m tools.research.bl_disasm dis 0x77C7AE 0x2C --file $L --base 0          # 0x116, 0x117, 0x44, 0x10 = 0x12345678
python -m tools.research.bl_disasm dis 0x743F20 0x48 --file $L --base 0          # +0x620, +0x72D, +0x624
python -m tools.research.bl_disasm xrefs 0x743F20 --file $L --base 0             # 0 reference(s) (BL and literal words only)
python -m tools.research.bl_disasm dis 0x72B5C0 0x20 --file $L --base 0          # 0x1804 then 0x1800
python -m tools.research.bl_disasm dis 0x72B430 0x7C --file $L --base 0          # 0xC00..0xC28, 0xC18
python -m tools.research.bl_disasm dis 0x773A20 0x40 --file $L --base 0          # compiler loader
python -m tools.research.bl_disasm dis 0xC10 0x4 --file $K --base -0x34 --arm    # movw r6, #0xbb8
python -m tools.research.bl_disasm hex 0x190 0xC --file $K --base -0x34          # 78 56 34 12 10 32 54 76 98 BA DC FE
```

No `gl*`/`egl*` export, and the vendor register names and request kinds from the ILCE-6000 DWARF
(pyelftools):

```bash
python - "$L" "$G" <<'EOF'
import sys
from elftools.elf.elffile import ELFFile
lib = ELFFile(open(sys.argv[1], "rb"))
print("gl/egl in .dynsym:", sum(s.name.startswith(("gl", "egl")) for s in lib.get_section_by_name(".dynsym").iter_symbols()))
dw = ELFFile(open(sys.argv[2], "rb")).get_dwarf_info()
name = lambda die: die.attributes["DW_AT_name"].value.decode() if "DW_AT_name" in die.attributes else None
done = set()
for cu in dw.iter_CUs():
    for die in cu.iter_DIEs():
        if die.tag == "DW_TAG_enumeration_type":
            m = [(name(c), c.attributes["DW_AT_const_value"].value) for c in die.iter_children()]
            if m and m[0][0] in ("SYS_BACK_PORT0", "REQKIND_NONE") and m[0][0] not in done:
                done.add(m[0][0])
                print(len(m), "enumerators, last", m[-1])
                for n, v in m:
                    if m[0][0] != "SYS_BACK_PORT0" or v in (0x10, 0x44, 0x104, 0x116, 0x117, 0x200, 0x201):
                        print(f"  {v:#05x} {n}")
EOF
```

Expected: `gl/egl in .dynsym: 0`; `11 enumerators, last ('REQKIND_RW_BYPASS_OFF', 10)` with the 11
kinds; `293 enumerators, last ('F3D_CONF_REG_ADDR_NUM', 1509)` with `0x010 SYS_FRONT_PORT0`,
`0x044 RAS_ITERATOR`, `0x104 CU_ALPHA_TEST`, `0x116 CU_DUMMY_READ_ADDR`, `0x117 CU_DUMMY_READ_START`,
`0x200 GLM_CMDL_LENGTH`, `0x201 GLM_CMDL_ADDRESS`. The PPF layout comes the same way from the
`SUGILITE_PPF_INFO` structure of `libDMPSUGIRM.so`.

GL/EGL entry points from the trace wrappers (about 40 s; Capstone):

```bash
python - "$L" glDrawArrays glProgramBinaryOES eglSwapBuffers eglMakeCurrent <<'EOF'
import struct, sys, collections
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
d = open(sys.argv[1], "rb").read()
NAMES, PROC = 0x137AD8C, 0x137ACCC            # file offsets (8.2.6.0: 0x137B6CC, 0x137B60C)
names = [d[NAMES + 0x30 * i:NAMES + 0x30 * (i + 1)].split(b"\0")[0].decode() for i in range(198)]
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB); md.skipdata = True
def one(o):
    return next(md.disasm(d[o:o + 4], o, 1), None)
def tgt(i):
    return int(i.op_str.lstrip("#"), 16) if i and i.mnemonic in ("bl", "b.w") else None
sites = []                                     # (offset, id, r1, first branch after the movw)
for o in range(0x104910, 0xE39C80, 2):
    i = one(o)
    if not i or i.size != 4 or i.mnemonic not in ("movw", "mov.w") or not i.op_str.startswith("r0, #"):
        continue
    v = int(i.op_str[5:], 16)
    if not (0x4001 <= v <= 0x4092 or 0x8001 <= v <= 0x8032):
        continue
    r1, br = None, None
    for j in md.disasm(d[o + 4:o + 44], o + 4):
        if j.mnemonic in ("movs", "mov") and j.op_str in ("r1, #0", "r1, #2"):
            r1 = int(j.op_str[-1])
        if tgt(j) is not None:
            br = (j.address, tgt(j)); break
    if r1 is None:                             # 'movs r1,#k' placed before the movw
        r1 = next((h & 0xFF for b in range(2, 26, 2) for h in [struct.unpack_from("<H", d, o - b)[0]]
                   if h in (0x2100, 0x2102)), None)
    sites.append((o, v, r1, br))
LOG = collections.Counter(b[1] for *_, b in sites if b).most_common(1)[0][0]
found = collections.defaultdict(set)
for o, v, r1, br in sites:
    if not br or br[1] != LOG:
        continue
    n = names[v - 0x3FFF if v < 0x8000 else v - 0x7F6D]
    if r1 == 2:                                # exit trace: the BL just before is the API function
        for b in (4, 6, 8, 10, 12):
            j = one(o - b)
            if j and j.mnemonic == "bl" and tgt(j) != LOG:
                found[n].add(tgt(j)); break
    elif r1 == 0:                              # entry trace: first BL after the log call
        for j in md.disasm(d[br[0] + 4:br[0] + 0x84], br[0] + 4):
            if j.mnemonic == "bl" and tgt(j) != LOG:
                found[n].add(tgt(j)); break
            if j.mnemonic.startswith("pop") or j.mnemonic == "bx":
                break
api = names[2:]
ok = {n: min(found[n]) | 1 for n in api if len(found[n]) == 1}
print(f"log {LOG | 1:#x}; {len(api)} names; resolved {len(ok)}; conflicting {[n for n in api if len(found[n]) > 1]}")
print("unresolved", [n for n in api if not found[n]])
pa = [struct.unpack_from("<II", d, PROC + 8 * k) for k in range(11)]
print("eglGetProcAddress table equal:", sum(ok.get(d[a:d.index(b"\0", a)].decode()) == f for a, f in pa), "/ 11")
for n in sys.argv[2:]:
    print(f"{n} {ok.get(n, 0):#x}")
EOF
```

Expected output:

```text
log 0x73e9f1; 196 names; resolved 191; conflicting []
unresolved ['eglAsyncSwapBuffersDMP', 'eglDrawFrameModeDMP', 'eglQueryFrameDMP', 'eglInvalidateImageDMP', 'eglSignalSyncKHR']
eglGetProcAddress table equal: 11 / 11
glDrawArrays 0x76a0d1
glProgramBinaryOES 0x764e51
eglSwapBuffers 0x738601
eglMakeCurrent 0x7376e1
```

Pass every name as an argument to print all 191. On the captured `8.2.6.0` file, set the two offsets
in the comment; every address is `0x70` lower.
