part of 'sync_mode_widgets.dart';

// The gallery as one library: one mark per photo, a summary card that
// becomes the progress, and the Downloads sheet over the gallery.

/// "62%", "62 %" in French.
String percentText(BuildContext context, double share) =>
    NumberFormat.percentPattern(Localizations.localeOf(context).toLanguageTag())
        .format(share.clamp(0.0, 1.0));

/// A thin ring of progress: [value] of a full turn, from the top.
class ProgressRing extends StatelessWidget {
  const ProgressRing({
    super.key,
    required this.value,
    required this.size,
    this.stroke = 2.5,
    this.track = LabColors.sunken,
    this.color = LabColors.ink,
  });

  final double value;
  final double size;
  final double stroke;
  final Color track;
  final Color color;

  @override
  Widget build(BuildContext context) => SizedBox.square(
    dimension: size,
    child: CustomPaint(
      painter: _RingPainter(value.clamp(0.0, 1.0), stroke, track, color),
    ),
  );
}

class _RingPainter extends CustomPainter {
  const _RingPainter(this.value, this.stroke, this.track, this.color);

  final double value;
  final double stroke;
  final Color track;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = (Offset.zero & size).deflate(stroke / 2);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..isAntiAlias = true;
    canvas.drawArc(rect, 0, 2 * math.pi, false, paint..color = track);
    if (value <= 0) return;
    canvas.drawArc(
      rect,
      -math.pi / 2,
      2 * math.pi * value,
      false,
      paint
        ..color = color
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) =>
      old.value != value ||
      old.stroke != stroke ||
      old.track != track ||
      old.color != color;
}

/// The one mark of a photo, bottom left: a camera for a preview, a green
/// check once the full file is on the phone, a clock while it waits, its
/// share while it arrives, "Up next" for a photo asked for alone.
class TileMarkBadge extends StatelessWidget {
  const TileMarkBadge({super.key, required this.mark, this.progress = 0});

  final TileMark mark;
  final double progress;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final onPhone = mark == TileMark.onPhone;
    Widget glyph(LabGlyph g, Color c) =>
        LabIcon(g, size: 13, color: c, strokeWidth: 2.1);
    final text = LabType.badge.copyWith(letterSpacing: 0);
    final children = switch (mark) {
      TileMark.preview => [glyph(LabGlyph.camera, LabColors.inkSoft)],
      TileMark.onPhone => [glyph(LabGlyph.check, LabColors.onAccent)],
      TileMark.waiting => [glyph(LabGlyph.clock, LabColors.inkSoft)],
      TileMark.failed => [glyph(LabGlyph.alert, LabColors.danger)],
      TileMark.upNext => [
        glyph(LabGlyph.clock, LabColors.live),
        const SizedBox(width: 4),
        Text(l.markUpNext, style: text.copyWith(color: LabColors.live)),
      ],
      TileMark.downloading => [
        ProgressRing(value: progress, size: 13, stroke: 2.4),
        const SizedBox(width: 4),
        Text(percentText(context, progress), style: text),
      ],
    };
    return Container(
      height: 22,
      constraints: const BoxConstraints(minWidth: 22),
      padding: const EdgeInsets.symmetric(horizontal: 4),
      decoration: BoxDecoration(
        color: onPhone ? LabColors.live : const Color(0xEDFFFFFF),
        borderRadius: Radii.xsAll,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: children,
      ),
    );
  }
}

/// One square of the gallery: the photo (or an empty frame with a camera
/// while nothing has come), its mark, and a bar along the bottom while its
/// full file arrives. A tap opens the editor, a long press its sheet.
class LibraryTile extends StatelessWidget {
  const LibraryTile({
    super.key,
    required this.bytes,
    required this.mark,
    required this.label,
    required this.onTap,
    this.onLongPress,
    this.progress = 0,
    this.small = false,
    this.heroTag,
  });

  final Uint8List? bytes;
  final TileMark mark;
  final double progress;

  /// What a screen reader says: its name and where it is.
  final String label;
  final VoidCallback onTap;
  final VoidCallback? onLongPress;

  /// A JPEG's small EXIF preview, shown as it is, never blown up.
  final bool small;
  final Object? heroTag;

  @override
  Widget build(BuildContext context) {
    final arriving = mark == TileMark.downloading;
    final thumb = bytes == null
        ? const ColoredBox(
            color: LabColors.sunken,
            child: Center(
              child: LabIcon(LabGlyph.camera, size: 18, color: LabColors.muted),
            ),
          )
        : PhotoThumb(
            bytes: bytes,
            fit: small ? BoxFit.scaleDown : BoxFit.cover,
          );
    final tag = Motion.heroTag(context, heroTag);
    return Semantics(
      button: true,
      excludeSemantics: true,
      label: label,
      child: Pressable(
        child: GestureDetector(
          onTap: onTap,
          onLongPress: onLongPress,
          behavior: HitTestBehavior.opaque,
          child: AspectRatio(
            aspectRatio: 1,
            child: Stack(
              fit: StackFit.expand,
              children: [
                if (tag == null || bytes == null)
                  thumb
                else
                  Hero(tag: tag, child: thumb),
                Positioned(
                  left: 5,
                  bottom: arriving ? 9 : 5,
                  child: TileMarkBadge(mark: mark, progress: progress),
                ),
                if (arriving)
                  Positioned(
                    left: 0,
                    right: 0,
                    bottom: 0,
                    child: EasedProgress(
                      value: progress,
                      builder: (_, v) => LinearProgressIndicator(
                        value: v,
                        minHeight: 4,
                        backgroundColor: const Color(0x99FFFFFF),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// What the marks mean, above the photos.
class MarkLegend extends StatelessWidget {
  const MarkLegend({super.key, required this.downloading});

  /// Files are on their way, or wait: the clock is said too.
  final bool downloading;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    Widget item(TileMark mark, String text) => Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        TileMarkBadge(mark: mark),
        const SizedBox(width: 6),
        Text(
          text,
          style: LabType.caption.copyWith(
            fontSize: 11.5,
            color: LabColors.inkSoft,
          ),
        ),
      ],
    );
    return Wrap(
      key: const ValueKey('markLegend'),
      spacing: 14,
      runSpacing: 6,
      children: [
        item(
          TileMark.preview,
          downloading ? l.legendPreviewShort : l.legendPreview,
        ),
        if (downloading) item(TileMark.waiting, l.legendWaiting),
        item(TileMark.onPhone, l.legendOnPhone),
      ],
    );
  }
}

/// "TODAY · 12": a spaced mono label and a hairline after it.
class DayHeader extends StatelessWidget {
  const DayHeader(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Text(text.toUpperCase(), style: LabType.divider),
        const SizedBox(width: Space.xs),
        const Expanded(child: Divider()),
      ],
    );
  }
}

/// A day's title: today, yesterday, else "Mon, Dec 1" in the language.
String dayLabel(BuildContext context, DateTime? day) {
  final l = context.l10n;
  if (day == null) return l.dayUnknown;
  final now = labClock();
  final today = DateTime(now.year, now.month, now.day);
  final d = DateTime(day.year, day.month, day.day);
  if (d == today) return l.dayToday;
  if (d == today.subtract(const Duration(days: 1))) return l.dayYesterday;
  final locale = Localizations.localeOf(context).toLanguageTag();
  return d.year == today.year
      ? DateFormat.MMMEd(locale).format(d)
      : DateFormat.yMMMEd(locale).format(d);
}

/// The Downloads button, right of the title: an arrow at rest; while files
/// come, a ring of the batch's progress and how many files are left.
class DownloadsButton extends StatelessWidget {
  const DownloadsButton({
    super.key,
    required this.left,
    required this.fraction,
    required this.onTap,
  });

  /// Files still to come; 0 at rest.
  final int left;
  final double fraction;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final busy = left > 0;
    return Tooltip(
      message: l.galleryDownloads,
      child: Semantics(
        button: true,
        excludeSemantics: true,
        label: busy ? l.galleryDownloadsLeft(left) : l.galleryDownloads,
        child: SizedBox.square(
          dimension: 52,
          child: Stack(
            clipBehavior: Clip.none,
            alignment: Alignment.center,
            children: [
              if (busy)
                EasedProgress(
                  value: fraction,
                  builder: (_, v) => ProgressRing(value: v, size: 52),
                ),
              Material(
                key: const ValueKey('downloadsButton'),
                color: LabColors.surface,
                shape: const CircleBorder(
                  side: BorderSide(color: LabColors.line),
                ),
                child: InkWell(
                  customBorder: const CircleBorder(),
                  onTap: onTap,
                  child: const SizedBox.square(
                    dimension: 42,
                    child: Center(child: LabIcon(LabGlyph.download, size: 18)),
                  ),
                ),
              ),
              if (busy)
                Positioned(
                  top: -3,
                  right: -7,
                  child: IgnorePointer(
                    child: Container(
                      key: const ValueKey('downloadsLeft'),
                      constraints: const BoxConstraints(minWidth: 26),
                      height: 18,
                      padding: const EdgeInsets.symmetric(horizontal: 5),
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: LabColors.ink,
                        borderRadius: Radii.pillAll,
                        border: Border.all(
                          color: LabColors.background,
                          width: 2,
                        ),
                      ),
                      child: Text(
                        NumberFormat.decimalPattern(
                          Localizations.localeOf(context).toLanguageTag(),
                        ).format(left),
                        style: LabType.badge.copyWith(
                          color: LabColors.onAccent,
                          letterSpacing: 0,
                          fontFeatures: LabType.tabular,
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The connection in one line, under the count of photos: "Connected to
/// a6400 · previews up to date", "· 3 files arriving", "Looking for your
/// camera…", or why the sync is off.
class GalleryStatusLine extends StatelessWidget {
  const GalleryStatusLine({
    super.key,
    required this.snapshot,
    required this.camera,
    required this.vowel,
    required this.onStartService,
  });

  final SyncSnapshot snapshot;

  /// The camera's short name ("a6400"), and whether it starts with a vowel
  /// (for the French "à l'a6400").
  final String camera;
  final String vowel;
  final VoidCallback onStartService;

  @override
  Widget build(BuildContext context) {
    final s = snapshot;
    final l = context.l10n;
    final Color dot;
    final String text;
    Widget? leading;
    Widget? trailing;
    var halo = false;
    if (!s.serviceRunning) {
      dot = l.syncPausedText(s) == null ? LabColors.tick : LabColors.warning;
      text = l.syncPausedText(s) ?? l.syncOff;
      trailing = TextLink(l.start, onTap: onStartService);
    } else if (s.trouble case final trouble?) {
      dot = LabColors.danger;
      text = '${l.troubleTitle(trouble)}. ${l.troubleHint(trouble)}';
    } else if (s.connectionState != 'Connected') {
      dot = LabColors.warning;
      text = l.stateWaiting;
      leading = const CameraStatusDot(phase: CameraPhase.searching);
    } else {
      dot = LabColors.live;
      halo = true;
      final c = s.cardSync;
      final arriving = DownloadState.of(s).arriving;
      final String state;
      if (arriving > 0) {
        state = l.galleryStateArriving(arriving);
      } else if (c.downloading && s.downloadsPaused) {
        state = l.galleryStatePaused;
      } else if (c.reading) {
        state = l.galleryStateReading;
      } else if (c.previewsLeft > 0 || s.live.loadingPreviews) {
        state = l.galleryStatePreviews;
      } else {
        state = l.galleryStateUpToDate;
      }
      text = l.galleryConnected(camera, vowel, state);
    }
    return Row(
      key: const ValueKey('galleryStatus'),
      children: [
        leading ?? StatusDot(color: dot, size: 8, halo: halo),
        const SizedBox(width: Space.xs),
        Expanded(
          child: Text(
            text,
            style: LabType.caption.copyWith(
              fontSize: 12.5,
              fontWeight: FontWeight.w600,
              color: LabColors.inkSoft,
            ),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

/// A small button of the gallery's cards: filled orange, or outlined.
class _SmallButton extends StatelessWidget {
  const _SmallButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.glyph,
    this.filled = false,
  });

  final String label;
  final LabGlyph? glyph;
  final bool filled;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final fg = filled ? LabColors.onAccent : LabColors.ink;
    final child = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (glyph case final g?) ...[
          LabIcon(g, size: 16, color: fg),
          const SizedBox(width: 7),
        ],
        Text(label),
      ],
    );
    final style = ButtonStyle(
      minimumSize: const WidgetStatePropertyAll(Size(0, 34)),
      padding: const WidgetStatePropertyAll(
        EdgeInsets.symmetric(horizontal: Space.sm),
      ),
      textStyle: WidgetStatePropertyAll(LabType.label.copyWith(fontSize: 13)),
      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      visualDensity: VisualDensity.compact,
    );
    return filled
        ? FilledButton(onPressed: onPressed, style: style, child: child)
        : OutlinedButton(onPressed: onPressed, style: style, child: child);
  }
}

/// The card above the photos. At rest: how many photos are not on the
/// phone yet, their size and time, and "Download all". While files come:
/// the progress in three lines, Pause or Resume, and "See the list".
class GallerySummaryCard extends StatelessWidget {
  const GallerySummaryCard({
    super.key,
    required this.progress,
    required this.toDownload,
    required this.bytesPerSec,
    required this.onDownloadAll,
    required this.onSeeList,
    this.onPauseResume,
  });

  /// The files on their way; null at rest.
  final BatchProgress? progress;

  /// The card's photos not on the phone yet (what "Download all" asks).
  final List<CardPhoto> toDownload;

  /// The phone's measured speed, for the estimate at rest; 0 unknown.
  final double bytesPerSec;
  final VoidCallback? onDownloadAll;
  final VoidCallback onSeeList;
  final VoidCallback? onPauseResume;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final p = progress;
    final Widget body;
    if (p != null) {
      final left = LabFormat.bytes(context, p.bytesLeft);
      final eta = p.eta;
      body = Column(
        key: const ValueKey('galleryProgress'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  p.paused
                      ? l.galleryProgressPaused(p.done, p.total)
                      : l.galleryProgress(p.done, p.total),
                  style: LabType.label.copyWith(
                    fontSize: 13.5,
                    color: p.paused ? LabColors.warning : LabColors.ink,
                    fontFeatures: LabType.tabular,
                  ),
                ),
              ),
              if (p.canPause && onPauseResume != null)
                _SmallButton(
                  key: const ValueKey('galleryPause'),
                  label: p.paused ? l.dlResume : l.dlPause,
                  glyph: p.paused ? LabGlyph.play : LabGlyph.pause,
                  onPressed: onPauseResume,
                ),
            ],
          ),
          const SizedBox(height: Space.xs),
          EasedProgress(
            value: p.fraction,
            builder: (_, v) => LinearProgressIndicator(value: v, minHeight: 4),
          ),
          const SizedBox(height: Space.xs),
          Row(
            children: [
              Expanded(
                child: Text(
                  eta == null
                      ? l.liveRemaining(left)
                      : l.liveRemainingEta(left, LabFormat.eta(context, eta)),
                  style: LabType.code.copyWith(
                    fontSize: 11,
                    color: LabColors.ink,
                  ),
                ),
              ),
              InkWell(
                key: const ValueKey('gallerySeeList'),
                onTap: onSeeList,
                borderRadius: Radii.xsAll,
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        l.gallerySeeList,
                        style: LabType.label.copyWith(fontSize: 12.5),
                      ),
                      const SizedBox(width: 2),
                      const LabIcon(
                        LabGlyph.chevronRight,
                        size: 14,
                        strokeWidth: 2.1,
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ],
      );
    } else {
      final files = [for (final p in toDownload) ...p.filesFor(CardPick.both)];
      final e = TransferEstimate.of(files, bytesPerSec);
      body = Row(
        key: const ValueKey('gallerySummary'),
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l.gallerySummary(toDownload.length),
                  style: LabType.label.copyWith(
                    fontSize: 13.5,
                    fontFeatures: LabType.tabular,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  estimateText(context, e),
                  style: LabType.caption.copyWith(
                    fontFeatures: LabType.tabular,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: Space.sm),
          _SmallButton(
            key: const ValueKey('cardDownloadAll'),
            label: l.downloadAll,
            glyph: LabGlyph.download,
            filled: true,
            onPressed: onDownloadAll,
          ),
        ],
      );
    }
    return EasedSize(
      child: Container(
        color: LabColors.surface,
        padding: const EdgeInsets.fromLTRB(14, Space.sm, 14, Space.sm),
        child: body,
      ),
    );
  }
}

/// "1 file didn't arrive · See the list", under the summary card.
class FailedLine extends StatelessWidget {
  const FailedLine({super.key, required this.count, required this.onTap});

  final int count;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return InkWell(
      key: const ValueKey('galleryFailed'),
      onTap: onTap,
      child: Container(
        color: _warnSoft,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        child: Row(
          children: [
            const LabIcon(LabGlyph.alert, size: 16, color: LabColors.warning),
            const SizedBox(width: Space.xs),
            Expanded(
              child: Text(
                l.galleryFailed(count),
                style: LabType.label.copyWith(
                  fontSize: 12.5,
                  color: LabColors.warning,
                ),
              ),
            ),
            Text(
              l.gallerySeeList,
              style: LabType.label.copyWith(fontSize: 12.5),
            ),
            const LabIcon(LabGlyph.chevronRight, size: 14, strokeWidth: 2.1),
          ],
        ),
      ),
    );
  }
}

const Color _warnSoft = Color(0xFFFBF1E3);
const Color _liveSoft = Color(0xFFE3F3E9);

/// What the Downloads sheet can do: Pause / Resume, Cancel all, and try a
/// file again.
class DownloadsActions {
  const DownloadsActions({
    required this.onPauseResume,
    required this.onCancelAll,
    required this.onRetry,
  });

  final VoidCallback onPauseResume;
  final VoidCallback onCancelAll;
  final ValueChanged<DownloadRow> onRetry;
}

/// The Downloads sheet, over the gallery: the total and what is left,
/// Pause / Resume and Cancel all (the file in progress finishes first),
/// the files that did not arrive with Try again, then the file in progress
/// and those waiting.
class DownloadsSheet extends StatelessWidget {
  const DownloadsSheet({
    super.key,
    required this.progress,
    required this.lists,
    required this.thumbFor,
    required this.actions,
    this.onClose,
  });

  /// As a side sheet (wide windows): a close button in the title row
  /// instead of the grab handle; null under the gallery's floating sheet.
  final VoidCallback? onClose;

  /// The files on their way; null when nothing is.
  final BatchProgress? progress;
  final DownloadLists lists;
  final Uint8List? Function(CardPhoto) thumbFor;
  final DownloadsActions actions;

  /// Waiting files listed at most; the rest are counted.
  static const maxWaitingShown = 40;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final p = progress;
    final paused = p?.paused ?? false;
    final eta = p?.eta;
    const gutter = EdgeInsets.symmetric(horizontal: Space.md);
    final mono = LabType.code.copyWith(fontSize: 11, color: LabColors.ink);
    final close = onClose;
    final children = <Widget>[
      if (close == null) ...[
        const SheetHandle(),
        const SizedBox(height: Space.sm),
      ] else
        const SizedBox(height: Space.md),
      Padding(
        padding: gutter,
        child: Row(
          children: [
            Expanded(
              child: Text(
                l.galleryDownloads,
                style: LabType.headline.copyWith(
                  fontSize: 20,
                  letterSpacing: -0.4,
                ),
              ),
            ),
            if (p != null)
              Text(
                paused
                    ? l.dlCountPaused(p.done, p.total)
                    : l.dlCount(p.done, p.total),
                key: const ValueKey('downloadsCount'),
                style: mono.copyWith(
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                  color: paused ? LabColors.warning : LabColors.ink,
                ),
              ),
            if (close != null) ...[
              const SizedBox(width: Space.sm),
              RoundIconButton(
                key: const ValueKey('downloadsClose'),
                glyph: LabGlyph.close,
                tooltip: l.close,
                onPressed: close,
              ),
            ],
          ],
        ),
      ),
      if (p != null) ...[
        const SizedBox(height: 10),
        Padding(
          padding: gutter,
          child: EasedProgress(
            value: p.fraction,
            builder: (_, v) => LinearProgressIndicator(value: v, minHeight: 4),
          ),
        ),
        const SizedBox(height: 6),
        Padding(
          padding: gutter,
          child: Text(
            eta == null
                ? l.liveRemaining(LabFormat.bytes(context, p.bytesLeft))
                : l.liveRemainingEta(
                    LabFormat.bytes(context, p.bytesLeft),
                    LabFormat.eta(context, eta),
                  ),
            style: mono,
          ),
        ),
        if (p.canPause) ...[
          const SizedBox(height: 10),
          Padding(
            padding: gutter,
            child: Row(
              children: [
                _SmallButton(
                  key: const ValueKey('downloadsPause'),
                  label: paused ? l.dlResume : l.dlPause,
                  glyph: paused ? LabGlyph.play : LabGlyph.pause,
                  onPressed: actions.onPauseResume,
                ),
                const SizedBox(width: Space.xxs),
                TextButton(
                  key: const ValueKey('downloadsCancel'),
                  onPressed: actions.onCancelAll,
                  style: TextButton.styleFrom(
                    minimumSize: const Size(0, 34),
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                    textStyle: LabType.label.copyWith(fontSize: 13),
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                  child: Text(l.dlCancelAll),
                ),
              ],
            ),
          ),
          const SizedBox(height: Space.xxs),
          Padding(
            padding: gutter,
            child: Text(
              l.dlFinishFirst,
              key: const ValueKey('downloadsFinishFirst'),
              style: LabType.caption,
            ),
          ),
        ],
      ] else if (lists.isEmpty) ...[
        const SizedBox(height: Space.sm),
        Padding(
          padding: gutter,
          child: Text(
            l.dlEmpty,
            key: const ValueKey('downloadsEmpty'),
            style: LabType.body,
          ),
        ),
      ],
      if (lists.failed.isNotEmpty) ...[
        const SizedBox(height: Space.sm),
        _FailedBlock(rows: lists.failed, onRetry: actions.onRetry),
      ],
      if (lists.inProgress.isNotEmpty) ...[
        _ListHeader(l.dlInProgress(lists.inProgress.length)),
        for (final r in lists.inProgress)
          _FileRow(
            row: r,
            thumb: r.photo == null ? null : thumbFor(r.photo!),
            detail: paused ? l.dlFinishingThenPause : _kindSize(context, r),
            progress: r.progress,
          ),
      ],
      if (lists.waiting.isNotEmpty) ...[
        _ListHeader(l.dlWaiting(lists.waiting.length)),
        for (final r in lists.waiting.take(maxWaitingShown))
          _FileRow(
            row: r,
            thumb: r.photo == null ? null : thumbFor(r.photo!),
            detail: _kindSize(context, r),
          ),
        if (lists.waiting.length > maxWaitingShown)
          Padding(
            padding: const EdgeInsets.fromLTRB(Space.md, Space.xs, Space.md, 0),
            child: Text(
              l.dlWaitingMore(lists.waiting.length - maxWaitingShown),
              style: LabType.caption,
            ),
          ),
      ],
      const SizedBox(height: Space.md),
    ];
    return Column(
      key: const ValueKey('downloadsSheet'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );
  }
}

/// "RAW · 24 MB".
String _kindSize(BuildContext context, DownloadRow r) {
  final l = context.l10n;
  final kind = r.isRaw ? l.filterRaw : l.filterJpeg;
  return r.sizeBytes > 0
      ? l.dlKindSize(kind, LabFormat.bytes(context, r.sizeBytes))
      : kind;
}

class _ListHeader extends StatelessWidget {
  const _ListHeader(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(Space.md, 14, Space.md, Space.xs),
    child: DayHeader(text),
  );
}

/// A file of the Downloads sheet: thumbnail, name, kind and size (or that
/// it finishes before the pause), and its bar and share while it arrives.
class _FileRow extends StatelessWidget {
  const _FileRow({
    required this.row,
    required this.thumb,
    required this.detail,
    this.progress,
  });

  final DownloadRow row;
  final Uint8List? thumb;
  final String detail;
  final double? progress;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final p = progress;
    return Container(
      key: ValueKey('downloadRow:${row.key}'),
      decoration: const BoxDecoration(
        color: LabColors.surface,
        border: Border(bottom: BorderSide(color: LabColors.line)),
      ),
      padding: const EdgeInsets.symmetric(horizontal: Space.md, vertical: 8),
      child: Row(
        children: [
          SizedBox.square(dimension: 40, child: PhotoThumb(bytes: thumb)),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        row.name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: LabType.code.copyWith(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: LabColors.ink,
                        ),
                      ),
                    ),
                    if (row.upNext) ...[
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 3,
                        ),
                        decoration: const BoxDecoration(
                          color: _liveSoft,
                          borderRadius: Radii.xsAll,
                        ),
                        child: Text(
                          l.markUpNext,
                          style: LabType.badge.copyWith(
                            fontSize: 9,
                            letterSpacing: 0,
                            color: const Color(0xFF1F6B3D),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 2),
                Text(detail, style: LabType.caption.copyWith(fontSize: 11.5)),
                if (p != null) ...[
                  const SizedBox(height: 6),
                  EasedProgress(
                    value: p,
                    builder: (_, v) =>
                        LinearProgressIndicator(value: v, minHeight: 3),
                  ),
                ],
              ],
            ),
          ),
          if (p != null)
            SizedBox(
              width: 48,
              child: Text(
                percentText(context, p),
                textAlign: TextAlign.end,
                style: LabType.code.copyWith(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  color: LabColors.ink,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// The files that did not arrive: what happened, and Try again for each.
class _FailedBlock extends StatelessWidget {
  const _FailedBlock({required this.rows, required this.onRetry});

  final List<DownloadRow> rows;
  final ValueChanged<DownloadRow> onRetry;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final warn = LabType.label.copyWith(
      fontSize: 12.5,
      color: LabColors.warning,
    );
    return Container(
      key: const ValueKey('downloadsFailed'),
      color: _warnSoft,
      padding: const EdgeInsets.fromLTRB(Space.md, 10, Space.xs, 10),
      child: Column(
        children: [
          for (final (i, r) in rows.indexed)
            Padding(
              padding: EdgeInsets.only(top: i == 0 ? 0 : Space.xs),
              child: Row(
                children: [
                  SizedBox(
                    width: 16,
                    child: i == 0
                        ? const LabIcon(
                            LabGlyph.alert,
                            size: 16,
                            color: LabColors.warning,
                          )
                        : null,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (i == 0)
                          Text(l.galleryFailed(rows.length), style: warn),
                        Text(
                          '${r.name} · ${l.dlFailedWhy}',
                          style: LabType.caption.copyWith(
                            fontSize: 11.5,
                            color: LabColors.warning,
                          ),
                        ),
                      ],
                    ),
                  ),
                  TextButton(
                    key: ValueKey('downloadsRetry:${r.key}'),
                    onPressed: () => onRetry(r),
                    style: TextButton.styleFrom(
                      minimumSize: const Size(0, 34),
                      padding: const EdgeInsets.symmetric(horizontal: 10),
                      textStyle: LabType.label.copyWith(fontSize: 13),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    ),
                    child: Text(l.dlRetry),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
