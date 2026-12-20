# Leads from a third-party FINDINGS.md (owner's ~/Downloads, 2026-12-16; other tester of the same kit, PAL 25p body)

Not verified by us. Relevant leads only:
- Open gate spans four places: av-cam (encoder channel/AVC record size), camera core composite of the crop mode
  ("front end, timing, post-scaler lines per strip"), libmpr.so XAVC size table (18 rows) + `cmp.w r2,#0xf00` at
  0x7bbf12, and dmm.ko frame table (needed only for a 3840x2560 output).
- Their kit tests 25/23/27 (3456x2304, 3840x2560) applied but never recorded on PAL 25p; test 27 had a stable
  live view and REC would not start. Our route keeps the 3840x2160 output (squeezed 3:2), which avoids
  libmpr/dmm; our A2 already records a file.
- "Post-scaler lines per strip": our C0111 (A2) splits at x=1920 (two strips) with wrapped rows - the per-strip
  post-scaler line count is a prime suspect for the A2 over-squeeze/wrap.
- 6K-width readout into a 1080 pipeline wrapped into 3 tiles because the resize blocks were not retargeted;
  pipeline names cited: GetPictureSize, GetPictureAspectForCodecDrv.
- The imaging core has its own I-cache; exec patches need cacheflush and are volatile (we only patch data).
