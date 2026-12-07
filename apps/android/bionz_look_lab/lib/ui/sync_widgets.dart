import 'dart:async';

import 'package:flutter/material.dart';

import '../l10n/l10n.dart';
import '../models/sync_models.dart';
import 'camera_status.dart';
import 'lab_icons.dart';
import 'lab_widgets.dart';
import 'motion.dart';
import 'sync_mode_widgets.dart';
import 'tokens.dart';

/// What the sync is doing right now, shown above the photos (Home, Gallery).
/// Built only from the snapshot: service state, connection, file in flight,
/// progress, speed and the camera's queue. While files wait on the camera,
/// the whole session's progress leads (done / total, bytes left, time left).
class SyncActivity extends StatelessWidget {
  const SyncActivity({
    super.key,
    required this.snapshot,
    required this.onStartService,
    this.downloads,
  });

  final SyncSnapshot snapshot;
  final VoidCallback onStartService;

  /// Pause / Resume and Cancel of "Download all files"; null: no buttons.
  final DownloadControls? downloads;

  @override
  Widget build(BuildContext context) {
    final s = snapshot;
    final l = context.l10n;
    final connected = s.connectionState == 'Connected';
    final receiving = s.activeFile.isNotEmpty;
    // The card's previews, and full files asked for, with or without a
    // card catalog. Every full file then is one the user asked for,
    // whichever way it comes (the camera's queue or its card): one bar,
    // with Pause and Cancel, counted from the phone's list of files asked
    // for.
    final card = s.serviceRunning && s.catalog != null && s.cardSync.active;
    final live = s.serviceRunning && s.live.active && !card;
    final Widget body;
    if (!s.serviceRunning) {
      // Stopped by itself (Android's limit, no camera): says why.
      final paused = l.syncPausedText(s);
      body = _Line(
        dot: paused == null ? LabColors.tick : LabColors.warning,
        text: paused ?? l.syncOff,
        trailing: TextLink(l.start, onTap: onStartService),
      );
    } else if (s.trouble case final trouble?) {
      // Photos are blocked (a full phone, a refused save): say what and
      // what to do, before any progress.
      body = _Line(
        dot: LabColors.danger,
        text: '${l.troubleTitle(trouble)}. ${l.troubleHint(trouble)}',
      );
    } else if (live) {
      body = _LiveProgress(snapshot: s);
    } else if (card) {
      body = _CardProgress(snapshot: s, downloads: downloads);
    } else if (receiving) {
      body = _Receiving(snapshot: s);
    } else if (s.filesWaiting > 0) {
      body = _Line(
        dot: LabColors.warning,
        text: l.syncFilesWaiting(s.filesWaiting),
      );
    } else if (connected) {
      body = _Line(dot: LabColors.live, halo: true, text: l.syncUpToDate);
    } else {
      body = _Line(
        dot: LabColors.warning,
        text: l.syncWaitingWifi(s.ssid),
        leading: const CameraStatusDot(phase: CameraPhase.searching),
      );
    }

    return EasedSize(
      child: Container(
        color: LabColors.surface,
        padding: const EdgeInsets.fromLTRB(
          Space.sm,
          Space.sm,
          Space.sm,
          Space.sm,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AnimatedSwitcher(
              duration: Motion.of(context, Motion.base),
              child: KeyedSubtree(
                key: ValueKey(
                  live
                      ? 'live'
                      : card
                      ? 'card'
                      : '${s.serviceRunning}-$receiving-${s.trouble}-'
                            '${s.filesWaiting > 0}-$connected',
                ),
                child: body,
              ),
            ),
            // The camera answered but a step failed: the real error, and
            // that the app tries again (not "waiting for the Wi-Fi").
            if (s.serviceRunning && connected && s.lastError.isNotEmpty) ...[
              const SizedBox(height: Space.xs),
              Text(
                l.syncStepFailed(s.lastError),
                key: const ValueKey('syncStepFailed'),
                style: LabType.caption.copyWith(color: LabColors.warning),
              ),
            ],
            // Card files set aside for good: named.
            if (s.cardFailed.isNotEmpty) ...[
              const SizedBox(height: Space.xs),
              Text(
                l.cardFailedLine(s.cardFailed.join(', ')),
                key: const ValueKey('cardFailed'),
                style: LabType.caption.copyWith(color: LabColors.warning),
              ),
            ],
            // WiFiSync runs without its sleep protection on this build.
            if (s.serviceRunning && connected && s.suspendUnprotected) ...[
              const SizedBox(height: Space.xs),
              Text(
                l.syncSuspendUnprotected,
                key: const ValueKey('syncSuspendUnprotected'),
                style: LabType.caption.copyWith(color: LabColors.warning),
              ),
            ],
            if (s.serviceRunning && s.live.unreadable > 0) ...[
              const SizedBox(height: Space.xs),
              Text(
                l.liveUnreadable(s.live.unreadable),
                style: LabType.caption.copyWith(color: LabColors.warning),
              ),
            ],
            if (s.phoneWifiOff) ...[
              const SizedBox(height: Space.xs),
              Text(l.cameraLinkWifiOff, style: LabType.caption),
            ] else if (s.cameraMayBeAsleep) ...[
              const SizedBox(height: Space.xs),
              Text(l.cameraLinkAsleepHint, style: LabType.caption),
            ] else if (s.serviceRunning &&
                s.catalog != true &&
                s.queueLen > 0 &&
                !live) ...[
              // The queue sends the RAW of a pair (not so with a catalog).
              const SizedBox(height: Space.xs),
              Text(l.syncRawJpegNote, style: LabType.caption),
            ],
          ],
        ),
      ),
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({
    required this.dot,
    required this.text,
    this.halo = false,
    this.trailing,
    this.leading,
  });

  final Color dot;
  final String text;
  final bool halo;
  final Widget? trailing;

  /// Replaces the plain dot (the searching pulse).
  final Widget? leading;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        const SizedBox(width: 2),
        leading ?? StatusDot(color: dot, halo: halo),
        const SizedBox(width: Space.xs + 2),
        Expanded(
          child: Text(
            text,
            style: LabType.caption.copyWith(
              color: LabColors.inkSoft,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

/// The first line of a session, true to what moves: "Syncing from the
/// camera" only while something moved in the last few seconds (a byte, a
/// preview, an ack); otherwise what the sync waits for: the camera, or
/// Pause. It turns by itself when that time runs out, with no new snapshot.
class _SessionLine extends StatefulWidget {
  const _SessionLine({required this.snapshot, this.trailing});

  final SyncSnapshot snapshot;
  final Widget? trailing;

  @override
  State<_SessionLine> createState() => _SessionLineState();
}

class _SessionLineState extends State<_SessionLine> {
  Timer? _turn;

  @override
  void initState() {
    super.initState();
    _schedule();
  }

  @override
  void didUpdateWidget(_SessionLine old) {
    super.didUpdateWidget(old);
    _schedule();
  }

  @override
  void dispose() {
    _turn?.cancel();
    super.dispose();
  }

  /// A rebuild once the last move is [SyncSnapshot.movingWindow] old.
  void _schedule() {
    _turn?.cancel();
    _turn = null;
    final s = widget.snapshot;
    final moved = s.movedAtMs;
    if (moved == null || moved <= 0 || s.activeFile.isNotEmpty) return;
    final left =
        SyncSnapshot.movingWindow.inMilliseconds -
        (DateTime.now().millisecondsSinceEpoch - moved);
    if (left < 0) return;
    _turn = Timer(Duration(milliseconds: left + 50), () {
      if (!mounted) return;
      setState(() {});
      _schedule();
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.snapshot;
    final l = context.l10n;
    final connected = s.connectionState == 'Connected';
    final syncing = connected && s.movingAt(DateTime.now());
    return KeyedSubtree(
      key: const ValueKey('sessionLine'),
      child: _Line(
        dot: syncing ? LabColors.live : LabColors.warning,
        halo: syncing,
        text: syncing
            ? l.liveSyncing
            : connected && s.downloadsPaused
            ? l.liveHeld
            : l.livePaused,
        trailing: widget.trailing,
      ),
    );
  }
}

/// The session: done / total, one bar for the whole batch, bytes and time
/// left, then the file in flight (or the preview pass) underneath.
class _LiveProgress extends StatelessWidget {
  const _LiveProgress({required this.snapshot});

  final SyncSnapshot snapshot;

  @override
  Widget build(BuildContext context) {
    final s = snapshot;
    final live = s.live;
    final l = context.l10n;
    final left = LabFormat.bytes(context, live.bytesRemaining);
    final eta = live.eta;
    final code = LabType.code.copyWith(fontSize: 11, color: LabColors.muted);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SessionLine(
          snapshot: s,
          // With two lanes, each lane line carries its own count.
          trailing: live.twoLanes
              ? null
              : AnimatedValueText(
                  l.liveCount(live.filesDone, live.filesTotal),
                  style: LabType.code.copyWith(color: LabColors.ink),
                ),
        ),
        const SizedBox(height: Space.xs),
        EasedProgress(
          value: live.fraction,
          builder: (_, v) => LinearProgressIndicator(value: v, minHeight: 4),
        ),
        const SizedBox(height: 6),
        if (live.twoLanes)
          _Lanes(live: live, style: code)
        else
          Text(
            eta == null
                ? l.liveRemaining(left)
                : l.liveRemainingEta(left, LabFormat.eta(context, eta)),
            style: code,
          ),
        if (s.activeFile.isNotEmpty) ...[
          const SizedBox(height: Space.sm),
          _Receiving(snapshot: s, compact: true),
        ] else if (live.loadingPreviews) ...[
          const SizedBox(height: Space.sm),
          Row(
            children: [
              const LabIcon(LabGlyph.gallery, size: 16, color: LabColors.muted),
              const SizedBox(width: Space.xs),
              Expanded(
                child: Text(
                  l.livePreviews(live.previewsDone, live.previewsTotal),
                  style: code,
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}

/// The card, through its catalog or the camera's queue alone: its list of
/// photos while a catalog is read ("Reading the card in your camera: 140
/// photos found"), the previews ("Loading previews · 60 of 140"), then
/// "Download all files" (how many, what is left, Pause / Resume and
/// Cancel); the file arriving now underneath.
class _CardProgress extends StatelessWidget {
  const _CardProgress({required this.snapshot, this.downloads});

  final SyncSnapshot snapshot;
  final DownloadControls? downloads;

  @override
  Widget build(BuildContext context) {
    final s = snapshot;
    final c = s.cardSync;
    final l = context.l10n;
    final code = LabType.code.copyWith(fontSize: 11, color: LabColors.muted);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _SessionLine(snapshot: s),
        if (c.reading) ...[
          const SizedBox(height: 6),
          Text(
            l.cardReading(c.found),
            key: const ValueKey('cardReading'),
            style: code,
          ),
        ],
        if (c.previewsLeft > 0) ...[
          const SizedBox(height: 6),
          Text(
            // The card's photo count when the service says it.
            c.previewsTotal >= c.previewsLeft
                ? l.livePreviews(
                    c.previewsTotal - c.previewsLeft,
                    c.previewsTotal,
                  )
                : l.previewsComing(c.previewsLeft),
            key: const ValueKey('cardPreviews'),
            style: code,
          ),
        ],
        if (c.downloading) ...[
          const SizedBox(height: Space.sm),
          DownloadsPanel(
            progress: c,
            paused: s.downloadsPaused,
            bytesPerSec: s.measuredRate,
            controls: downloads,
          ),
        ],
        if (s.activeFile.isNotEmpty) ...[
          const SizedBox(height: Space.sm),
          _Receiving(snapshot: s, compact: true),
        ],
      ],
    );
  }
}

/// The two lanes in plain words: "New shots: 1 arriving", then "Older
/// photos: 2,431 of 3,080 downloaded · 6.8 GB still to download".
class _Lanes extends StatelessWidget {
  const _Lanes({required this.live, required this.style});

  final LiveSession live;
  final TextStyle style;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final ink = style.copyWith(color: LabColors.ink);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (live.newArriving > 0)
          Text(l.liveLaneNew(live.newArriving), style: ink),
        if (live.askedArriving > 0)
          Text(l.liveLaneAsked(live.askedArriving), style: ink),
        if (live.olderTotal > live.olderDone)
          Text(
            l.liveLaneOlder(
              live.olderDone,
              live.olderTotal,
              LabFormat.bytes(context, live.olderBytesRemaining),
            ),
            style: style,
          ),
      ],
    );
  }
}

/// The file in flight: name, eased progress, speed, and how many follow.
/// [compact] inside the session block: smaller, speed only.
class _Receiving extends StatelessWidget {
  const _Receiving({required this.snapshot, this.compact = false});

  final SyncSnapshot snapshot;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final s = snapshot;
    final pct = (s.progress.clamp(0.0, 1.0) * 100).round();
    final box = compact ? 32.0 : 40.0;
    return Row(
      children: [
        Container(
          width: box,
          height: box,
          color: LabColors.background,
          alignment: Alignment.center,
          child: LabIcon(LabGlyph.download, size: compact ? 16 : 20),
        ),
        const SizedBox(width: Space.sm),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      context.l10n.syncReceiving(s.activeFile),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: LabType.label.copyWith(fontSize: 13),
                    ),
                  ),
                  AnimatedValueText(
                    '$pct%',
                    style: LabType.code.copyWith(color: LabColors.ink),
                  ),
                ],
              ),
              SizedBox(height: compact ? 5 : 6),
              EasedProgress(
                value: s.progress,
                builder: (_, v) => LinearProgressIndicator(
                  value: v,
                  minHeight: compact ? 2 : 3,
                ),
              ),
              const SizedBox(height: 5),
              Text(
                s.filesWaiting > 0 && !compact
                    ? context.l10n.syncMoreWaiting(
                        LabFormat.speed(context, s.speedMbps),
                        s.filesWaiting,
                      )
                    : LabFormat.speed(context, s.speedMbps),
                style: LabType.code.copyWith(
                  fontSize: 11,
                  color: LabColors.muted,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
