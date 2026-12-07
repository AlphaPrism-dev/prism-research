import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../l10n/l10n.dart';
import '../models/card_models.dart';
import '../models/library.dart';
import '../models/sync_models.dart';
import 'camera_status.dart';
import 'lab_icons.dart';
import 'lab_widgets.dart';
import 'motion.dart';
import 'photo_widgets.dart';
import 'tokens.dart';

// The gallery's library widgets (marks, summary card, Downloads sheet).
part 'library_widgets.dart';

/// What the buttons of "Download all files" do while it runs.
class DownloadControls {
  const DownloadControls({required this.onPauseResume, required this.onCancel});

  final VoidCallback onPauseResume;
  final VoidCallback onCancel;
}

/// The full files on their way: how many, how much is left, and Pause /
/// Resume and Cancel (the file arriving now always finishes).
class DownloadsPanel extends StatelessWidget {
  const DownloadsPanel({
    super.key,
    required this.progress,
    required this.paused,
    required this.bytesPerSec,
    this.controls,
  });

  final CardSyncProgress progress;
  final bool paused;
  final double bytesPerSec;
  final DownloadControls? controls;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final p = progress;
    final total = p.filesDone + p.filesLeft;
    final all = p.bytesDone + p.bytesLeft;
    final rate = p.rateBytesPerSec > 0 ? p.rateBytesPerSec : bytesPerSec;
    final left = LabFormat.bytes(context, p.bytesLeft);
    final eta = rate > 0 && p.bytesLeft > 0
        ? Duration(seconds: (p.bytesLeft / rate).ceil())
        : null;
    final code = LabType.code.copyWith(fontSize: 11, color: LabColors.ink);
    return Column(
      key: const ValueKey('downloadsPanel'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          paused
              ? l.dlPausedTitle(p.filesDone, total)
              : l.dlTitle(p.filesDone, total),
          style: LabType.label.copyWith(
            fontSize: 13,
            color: paused ? LabColors.warning : LabColors.ink,
          ),
        ),
        const SizedBox(height: Space.xs),
        LinearProgressIndicator(
          value: all > 0 ? p.bytesDone / all : 0,
          minHeight: 4,
        ),
        const SizedBox(height: 6),
        Text(
          eta == null || paused
              ? l.liveRemaining(left)
              : l.liveRemainingEta(left, LabFormat.eta(context, eta)),
          style: code,
        ),
        if (paused) ...[
          const SizedBox(height: 4),
          Text(
            l.dlPausedNote,
            key: const ValueKey('downloadsPausedNote'),
            style: LabType.caption,
          ),
        ],
        if (controls case final c?) ...[
          const SizedBox(height: Space.xs),
          DownloadButtons(paused: paused, controls: c),
        ],
      ],
    );
  }
}

/// Cancel, and Pause or Resume, of the full files on their way.
class DownloadButtons extends StatelessWidget {
  const DownloadButtons({
    super.key,
    required this.paused,
    required this.controls,
  });

  final bool paused;
  final DownloadControls controls;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return Row(
      mainAxisAlignment: MainAxisAlignment.end,
      children: [
        TextButton(
          key: const ValueKey('downloadsCancel'),
          onPressed: controls.onCancel,
          child: Text(l.dlCancel),
        ),
        const SizedBox(width: Space.xs),
        OutlinedButton(
          key: const ValueKey('downloadsPause'),
          onPressed: controls.onPauseResume,
          style: OutlinedButton.styleFrom(
            visualDensity: VisualDensity.compact,
            padding: const EdgeInsets.symmetric(horizontal: Space.md),
          ),
          child: Text(paused ? l.dlResume : l.dlPause),
        ),
      ],
    );
  }
}

/// The gallery's filters for the card: not on the phone yet, RAW or JPEG,
/// protected (when the camera says). The days are the gallery's titles.
class CardFilterBar extends StatelessWidget {
  const CardFilterBar({
    super.key,
    required this.filter,
    required this.protectionKnown,
    required this.onChanged,
  });

  final CardFilter filter;
  final bool protectionKnown;
  final ValueChanged<CardFilter> onChanged;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final f = filter;
    Widget chip(String label, bool selected, CardFilter next) => Padding(
      padding: const EdgeInsets.only(right: 6),
      child: LabChip(
        label: label,
        selected: selected,
        onTap: () => onChanged(next),
      ),
    );
    // A few chips: all built, scrolled sideways when they do not fit.
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      clipBehavior: Clip.none,
      child: Row(
        children: [
          chip(l.filterAll, f.isEmpty, const CardFilter()),
          chip(
            l.filterNotOnPhone,
            f.notOnPhone,
            f.copyWith(notOnPhone: !f.notOnPhone),
          ),
          chip(
            l.filterRaw,
            f.kind == CardKind.raw,
            f.copyWith(
              kind: f.kind == CardKind.raw ? CardKind.all : CardKind.raw,
            ),
          ),
          chip(
            l.filterJpeg,
            f.kind == CardKind.jpeg,
            f.copyWith(
              kind: f.kind == CardKind.jpeg ? CardKind.all : CardKind.jpeg,
            ),
          ),
          if (protectionKnown)
            chip(
              l.filterProtected,
              f.protectedOnly,
              f.copyWith(protectedOnly: !f.protectedOnly),
            ),
        ],
      ),
    );
  }
}

/// Size, and time at the measured speed when known: "33 MB · about 1 min".
String estimateText(BuildContext context, TransferEstimate e) {
  final size = LabFormat.bytes(context, e.bytes);
  final d = e.duration;
  return d == null
      ? size
      : context.l10n.cardSizeEta(size, LabFormat.eta(context, d));
}

/// A photo of the card, held: its preview, where its full file is, the
/// file to download (both, the JPEG or the RAW of a pair) with its size
/// and time, then Edit and Download side by side. With the camera off, a
/// line says to turn it back on; with a camera without a catalog, only the
/// files its queue lists can be downloaded, and a photo it does not list
/// says why.
class CardPhotoSheet extends StatefulWidget {
  const CardPhotoSheet({
    super.key,
    required this.photo,
    required this.preview,
    required this.cameraReachable,
    required this.bytesPerSec,
    required this.onDownload,
    this.onEdit,
    this.queueOnly = false,
  });

  final CardPhoto photo;
  final Future<Uint8List?> preview;
  final bool cameraReachable;
  final double bytesPerSec;
  final ValueChanged<CardPick> onDownload;

  /// Connected to a camera without a catalog ([SyncSnapshot.queueOnly]).
  final bool queueOnly;

  /// Opens the editor; null when there is nothing to open yet.
  final VoidCallback? onEdit;

  /// Its width on a wide window, preview and details side by side.
  static const double wideWidth = 720;

  @override
  State<CardPhotoSheet> createState() => _CardPhotoSheetState();
}

class _CardPhotoSheetState extends State<CardPhotoSheet> {
  CardPick? _pick;

  /// What can be downloaded, in the sheet's order: both, the JPEG, the RAW.
  List<CardPick> _options(CardPhoto sendable) {
    if (!sendable.isPair) {
      return sendable.filesFor(CardPick.both).isEmpty
          ? const []
          : const [CardPick.both];
    }
    return [
      if (sendable.filesFor(CardPick.both).length > 1) CardPick.both,
      if (sendable.filesFor(CardPick.jpeg).isNotEmpty) CardPick.jpeg,
      if (sendable.filesFor(CardPick.raw).isNotEmpty) CardPick.raw,
    ];
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final photo = widget.photo;
    final date = photo.time;
    final sendable = photo.sendable(queueOnly: widget.queueOnly);
    final options = _options(sendable);
    final pick = options.contains(_pick)
        ? _pick!
        : (options.isEmpty ? CardPick.both : options.first);
    final estimate = TransferEstimate.of(
      sendable.filesFor(pick),
      widget.bytesPerSec,
    );
    final onPhone = photo.allOnPhone;
    String size(CardPick p) => LabFormat.bytes(context, sendable.bytesFor(p));
    String chipLabel(CardPick p) => switch (p) {
      CardPick.both => l.sheetPickBoth(size(p)),
      CardPick.jpeg => l.dlKindSize(l.filterJpeg, size(p)),
      CardPick.raw => l.dlKindSize(l.filterRaw, size(p)),
    };
    final eta = estimate.duration;
    final warn = LabType.caption.copyWith(
      color: LabColors.warning,
      fontWeight: FontWeight.w600,
    );
    final edit = widget.onEdit;
    final String where;
    if (onPhone) {
      where = l.sheetFullOnPhone;
    } else if (photo.requested) {
      where = l.cardAsked;
    } else {
      where = l.sheetStillOnCamera;
    }
    final preview = AspectRatio(
      aspectRatio: 3 / 2,
      child: FutureBuilder<Uint8List?>(
        future: widget.preview,
        builder: (ctx, snap) => PhotoThumb(
          bytes: snap.data,
          fit: photo.smallPreview ? BoxFit.scaleDown : BoxFit.cover,
        ),
      ),
    );
    final details = <Widget>[
      Row(
        children: [
          Expanded(
            child: Text(
              photo.stem,
              style: LabType.code.copyWith(
                fontSize: 14,
                color: LabColors.ink,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          _Pill(onPhone: photo.onPhone),
        ],
      ),
      const SizedBox(height: Space.xxs),
      Text(
        [
          for (final f in photo.files)
            '${f.isRaw ? 'RAW' : 'JPEG'} ${LabFormat.bytes(context, f.sizeBytes)}',
          if (date != null)
            MaterialLocalizations.of(context).formatMediumDate(date),
        ].join(' · '),
        style: LabType.caption.copyWith(fontFeatures: LabType.tabular),
      ),
      const SizedBox(height: Space.xs),
      Text(
        where,
        key: const ValueKey('sheetWhere'),
        style: LabType.caption.copyWith(
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
          color: LabColors.inkSoft,
        ),
      ),
      if (photo.smallPreview && !onPhone) ...[
        const SizedBox(height: Space.xxs),
        Text(
          l.cardSmallPreview,
          key: const ValueKey('cardSmallPreview'),
          style: LabType.caption,
        ),
      ],
      if (!widget.cameraReachable && !onPhone) ...[
        const SizedBox(height: Space.xs),
        Text(
          l.cardCameraOff,
          key: const ValueKey('cardCameraOff'),
          style: warn,
        ),
      ],
      if (widget.queueOnly && photo.outOfQueue) ...[
        const SizedBox(height: Space.xs),
        Text(
          l.cardNeedsCatalog,
          key: const ValueKey('cardNeedsCatalog'),
          style: warn,
        ),
      ],
      if (options.length > 1) ...[
        const SizedBox(height: 14),
        Text(
          l.sheetFileToDownload,
          style: LabType.caption.copyWith(fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: Space.xs),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final p in options)
              LabChip(
                key: ValueKey('sheetPick:${p.name}'),
                label: chipLabel(p),
                selected: p == pick,
                outlined: true,
                onTap: () => setState(() => _pick = p),
              ),
          ],
        ),
      ],
      if (options.isNotEmpty) ...[
        const SizedBox(height: Space.xs),
        Text(
          eta == null
              ? l.sheetGoesFirst
              : l.sheetEtaGoesFirst(_capitalized(LabFormat.eta(context, eta))),
          key: const ValueKey('sheetEstimate'),
          style: LabType.caption,
        ),
      ],
      const SizedBox(height: 14),
      Row(
        children: [
          if (edit != null)
            Expanded(
              child: OutlinedButton.icon(
                key: const ValueKey('sheetEdit'),
                onPressed: edit,
                icon: const LabIcon(LabGlyph.sliders, size: 16),
                label: Text(l.cardEdit),
              ),
            ),
          if (edit != null && options.isNotEmpty)
            const SizedBox(width: Space.xs),
          if (options.isNotEmpty)
            Expanded(
              child: FilledButton.icon(
                key: const ValueKey('sheetDownload'),
                onPressed: () => widget.onDownload(pick),
                icon: const LabIcon(
                  LabGlyph.download,
                  size: 16,
                  color: LabColors.onAccent,
                ),
                label: Text(l.batchAction),
              ),
            ),
        ],
      ),
    ];
    return Padding(
      padding: const EdgeInsets.all(Space.md),
      child: LayoutBuilder(
        builder: (ctx, c) {
          // A wide sheet: the preview on the left, the rest beside it.
          if (c.maxWidth >= 600) {
            return Row(
              key: const ValueKey('cardPhotoSheet'),
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(flex: 5, child: preview),
                const SizedBox(width: Space.md),
                Expanded(
                  flex: 4,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: details,
                  ),
                ),
              ],
            );
          }
          return Column(
            key: const ValueKey('cardPhotoSheet'),
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              preview,
              const SizedBox(height: Space.sm),
              ...details,
            ],
          );
        },
      ),
    );
  }

  static String _capitalized(String s) =>
      s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);
}

/// "Preview" with a camera, or "On phone" with a check, beside the name.
class _Pill extends StatelessWidget {
  const _Pill({required this.onPhone});

  final bool onPhone;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final color = onPhone ? const Color(0xFF1F6B3D) : LabColors.inkSoft;
    return Container(
      height: 24,
      padding: const EdgeInsets.symmetric(horizontal: 8),
      decoration: BoxDecoration(
        color: onPhone ? const Color(0xFFE3F3E9) : LabColors.sunken,
        borderRadius: Radii.xsAll,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          LabIcon(
            onPhone ? LabGlyph.check : LabGlyph.camera,
            size: 13,
            color: color,
            strokeWidth: 2.1,
          ),
          const SizedBox(width: 5),
          Text(
            onPhone ? l.sheetOnPhone : l.sheetPreview,
            style: LabType.caption.copyWith(
              fontSize: 11.5,
              fontWeight: FontWeight.w700,
              color: color,
            ),
          ),
        ],
      ),
    );
  }
}

/// "Download all files": how many, how big, how long, and for RAW+JPEG
/// photos which files, before anything moves. Pops with the pick, or null.
class BatchDownloadSheet extends StatefulWidget {
  const BatchDownloadSheet({
    super.key,
    required this.photos,
    required this.bytesPerSec,
  });

  final List<CardPhoto> photos;
  final double bytesPerSec;

  @override
  State<BatchDownloadSheet> createState() => _BatchDownloadSheetState();
}

class _BatchDownloadSheetState extends State<BatchDownloadSheet> {
  CardPick _pick = CardPick.both;

  List<CardFile> get _files => [
    for (final p in widget.photos) ...p.filesFor(_pick),
  ];

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final files = _files;
    final photos = widget.photos.where((p) => p.filesFor(_pick).isNotEmpty);
    final e = TransferEstimate.of(files, widget.bytesPerSec);
    final size = LabFormat.bytes(context, e.bytes);
    final d = e.duration;
    final hasPairs = widget.photos.any((p) => p.isPair);
    return Padding(
      padding: const EdgeInsets.all(Space.md),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l.batchTitle(photos.length), style: LabType.heading),
          const SizedBox(height: Space.xs),
          Text(
            d == null
                ? l.batchBodyNoSpeed(size)
                : l.batchBody(size, LabFormat.eta(context, d)),
            key: const ValueKey('batchEstimate'),
            style: LabType.body,
          ),
          const SizedBox(height: Space.xs),
          Text(l.batchNote, style: LabType.caption),
          if (hasPairs) ...[
            const SizedBox(height: Space.md),
            Eyebrow(l.batchPairs),
            const SizedBox(height: Space.xs),
            Wrap(
              spacing: 6,
              children: [
                for (final (pick, label) in [
                  (CardPick.raw, l.filterRaw),
                  (CardPick.jpeg, l.filterJpeg),
                  (CardPick.both, l.pickBoth),
                ])
                  LabChip(
                    label: label,
                    selected: _pick == pick,
                    outlined: true,
                    onTap: () => setState(() => _pick = pick),
                  ),
              ],
            ),
          ],
          const SizedBox(height: Space.md),
          Row(
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              TextButton(
                onPressed: () => Navigator.of(context).pop(),
                child: Text(l.cancel),
              ),
              const SizedBox(width: Space.xs),
              FilledButton(
                onPressed: files.isEmpty
                    ? null
                    : () => Navigator.of(context).pop(_pick),
                child: Text(l.batchAction),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
