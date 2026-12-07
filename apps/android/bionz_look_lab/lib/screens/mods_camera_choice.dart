import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../l10n/l10n.dart';
import '../models/mods_models.dart';
import '../onboarding/camera_catalog.dart';
import '../onboarding/setup_store.dart';
import '../ui/lab_widgets.dart';
import '../ui/mods_labels.dart';
import '../ui/tokens.dart';
import 'mods_tab.dart';

/// "A6400 · 8.2.5.7": the camera's name and its version (its internal
/// build, or its firmware for a body with a single build); the name alone
/// before the phone knows the version.
String modsCameraLabel(
  AppLocalizations l,
  ModsController c,
  ModsChoice camera,
) {
  final name = modsCameraName(camera.model);
  final build = camera.build;
  if (build != null) return '$name · $build';
  final t = c.phoneMods.manifest?.forModel(camera.model);
  if (t != null && !t.buildProbe) return '$name · ${t.firmware}';
  // Read, and its build was not one the phone knows.
  if (t != null &&
      c.isPluggedIn(camera) &&
      c.status?.usb?.camera?.buildStatus == BuildStatus.unknown) {
    return '$name · ${l.modsUnknownVersion}';
  }
  return name;
}

/// The chip at the top right of the Mods tab: the camera the tab is for,
/// a dot for whether a camera is plugged in, and a tap to change it.
class ModsCameraChip extends StatelessWidget {
  const ModsCameraChip({super.key, required this.controller});

  final ModsController controller;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final c = controller;
    final label = modsCameraLabel(l, c, c.choice);
    final plugged = c.isPlugged;
    final state = plugged ? l.modsValuePlugged : l.modsValueNotConnected;
    return Semantics(
      button: true,
      label: '$label, $state. ${l.changeCamera}',
      excludeSemantics: true,
      onTap: () => showModsCameraChoice(context, c),
      child: Material(
        color: LabColors.surface,
        shape: const StadiumBorder(side: BorderSide(color: LabColors.line)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          key: const ValueKey('modsCameraChip'),
          onTap: () => showModsCameraChoice(context, c),
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 44),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: Space.sm),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  StatusDot(
                    key: ValueKey(plugged ? 'chipPlugged' : 'chipNotPlugged'),
                    color: plugged ? LabColors.live : LabColors.tick,
                    size: 8,
                  ),
                  const SizedBox(width: Space.xs),
                  Flexible(
                    child: Text(
                      label,
                      overflow: TextOverflow.ellipsis,
                      style: LabType.label.copyWith(
                        fontFeatures: LabType.tabular,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// "Your camera": every body and version the phone has mods for, then the
/// other bodies the app knows, which have none yet. The one on screen has
/// a tick, the one plugged in says so. Picking one also makes it the app's
/// camera.
Future<void> showModsCameraChoice(BuildContext context, ModsController c) =>
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (ctx) => ListenableBuilder(
        listenable: c,
        builder: (ctx, _) => _CameraChoice(controller: c),
      ),
    );

class _CameraChoice extends StatelessWidget {
  const _CameraChoice({required this.controller});

  final ModsController controller;

  void _pick(BuildContext context, ModsChoice camera) {
    controller.choose(camera);
    if (CameraCatalog.byCode(camera.model) case final model?) {
      SetupScope.read(context)?.selectCamera(model.id);
    }
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final c = controller;
    final choices = c.choices;
    final byModel = <String, List<ModsChoice>>{};
    for (final choice in choices) {
      (byModel[choice.model] ??= []).add(choice);
    }
    final others = [
      for (final m in CameraCatalog.models)
        if (!byModel.containsKey(m.code)) ModsChoice(m.code),
    ];
    Widget row(ModsChoice camera, {String? subtitle}) {
      final on = camera == c.choice;
      final plugged = c.isPluggedIn(camera);
      return Semantics(
        selected: on,
        button: true,
        child: InkWell(
          key: ValueKey('modsChoice-$camera'),
          onTap: () => _pick(context, camera),
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 52),
            child: Padding(
              padding: const EdgeInsets.symmetric(
                horizontal: Space.md,
                vertical: Space.xs,
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          modsCameraName(camera.model),
                          style: LabType.label,
                        ),
                        if (subtitle != null)
                          Text(subtitle, style: LabType.caption),
                      ],
                    ),
                  ),
                  if (plugged) ...[
                    const StatusDot(color: LabColors.live, size: 8),
                    const SizedBox(width: Space.xxs),
                    Text(
                      l.modsValuePlugged,
                      style: LabType.caption.copyWith(
                        color: LabColors.live,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(width: Space.sm),
                  ],
                  SizedBox(
                    width: 22,
                    child: on
                        ? const Icon(
                            Icons.check,
                            size: 20,
                            color: LabColors.ink,
                          )
                        : null,
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    final height = MediaQuery.sizeOf(context).height;
    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: math.max(320, height * 0.88)),
      child: SafeArea(
        child: SingleChildScrollView(
          key: const ValueKey('modsCameraChoice'),
          padding: const EdgeInsets.fromLTRB(
            Space.gutter,
            0,
            Space.gutter,
            Space.lg,
          ),
          child: MaxWidth(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  l.modsChooseTitle,
                  style: LabType.heading.copyWith(fontSize: 22),
                ),
                const SizedBox(height: Space.xxs),
                Text(
                  l.modsChooseIntro,
                  style: LabType.body.copyWith(color: LabColors.inkSoft),
                ),
                for (final MapEntry(key: model, value: cameras)
                    in byModel.entries) ...[
                  const SizedBox(height: Space.md),
                  _bordered(
                    RowGroup(
                      children: [
                        for (final camera in cameras)
                          row(
                            camera,
                            subtitle: l.modsChooseVersion(
                              camera.build ?? _firmwareOf(c, model),
                            ),
                          ),
                      ],
                    ),
                  ),
                  if (cameras.length > 1)
                    Padding(
                      padding: const EdgeInsets.only(top: Space.xs),
                      child: Text(
                        l.modsChooseSameMenu(_firmwareOf(c, model)),
                        style: LabType.caption,
                      ),
                    ),
                ],
                if (others.isNotEmpty) ...[
                  const SizedBox(height: Space.lg),
                  Eyebrow(l.modsChooseOthers),
                  const SizedBox(height: Space.xs),
                  _bordered(
                    RowGroup(children: [for (final o in others) row(o)]),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  /// The firmware the phone's files (or the catalog) are for.
  String _firmwareOf(ModsController c, String model) =>
      c.phoneMods.manifest?.forModel(model)?.firmware ??
      c.catalog?.exactly(model)?.firmware ??
      '';

  /// The sheet is white: the rows get a hairline frame.
  Widget _bordered(Widget child) => DecoratedBox(
    position: DecorationPosition.foreground,
    decoration: BoxDecoration(border: Border.all(color: LabColors.line)),
    child: child,
  );
}
