import 'dart:isolate';
import 'dart:math' as math;
import 'dart:typed_data';

/// Two small maps of the editor photo for `shaders/spektrafilm_raw.frag`,
/// built once per photo at a quarter of its size, RGBA8 stored Log2 like a
/// RAW texture, and sampled with bilinear filtering:
///
/// - [glow]: the light above the halation threshold, soft-kneed, averaged and
///   blurred, at three thresholds (`threshold` x 2.5, x 1, / 2.5 in R, G, B)
///   so the shader can follow exposure. Halation then spreads smoothly around
///   a bright area, where sampling the photo at eight fixed offsets copied
///   every bright line (text on a screen) as orange dots.
/// - [mean]: the local mean colour, for Structure, for the same reason.
class ShaderMaps {
  const ShaderMaps({
    required this.glow,
    required this.mean,
    required this.toneBase,
    required this.width,
    required this.height,
  });

  final Uint8List glow;
  final Uint8List mean;
  final Uint8List toneBase;
  final int width;
  final int height;

  /// Photo pixels per map pixel, along each side.
  static const int cell = 4;

  /// Halation threshold on luminance (0.35 R + 0.55 G + 0.10 B), as in the
  /// shader and SpektraFilmEngine.
  static const double threshold = 0.62;

  /// Ratio between two neighbouring thresholds of [glow].
  static const double levelStep = 2.5;

  /// Half-width of the soft knee around a threshold.
  static const double knee = 0.08;

  /// [build] on another isolate, so the editor stays responsive. A static
  /// method: the closure sent over holds only these arguments.
  static Future<ShaderMaps> buildInBackground(
    Uint8List rgba,
    int width,
    int height, {
    required bool isLog2,
    bool isFloat32 = false,
  }) => Isolate.run(
    () => build(rgba, width, height, isLog2: isLog2, isFloat32: isFloat32),
  );

  /// [rgba] is the editor texture: Float32 linear ([isFloat32]), Log2 for a
  /// RAW ([isLog2]), or sRGB otherwise.
  static ShaderMaps build(
    Uint8List rgba,
    int width,
    int height, {
    required bool isLog2,
    bool isFloat32 = false,
  }) {
    final Float32List? floats = isFloat32
        ? (rgba.offsetInBytes % 4 == 0
            ? Float32List.sublistView(rgba)
            : Uint8List.fromList(rgba).buffer.asFloat32List())
        : null;
    final toLinear = isFloat32 ? null : Float64List(256);
    if (toLinear != null) {
      for (var i = 0; i < 256; i++) {
        final c = i / 255.0;
        toLinear[i] = isLog2 ? _log2Decode(c) : _srgbDecode(c);
      }
    }
    final gw = (width + cell - 1) ~/ cell;
    final gh = (height + cell - 1) ~/ cell;
    final n = gw * gh;
    final high = Float64List(n), mid = Float64List(n), low = Float64List(n);
    final meanR = Float64List(n),
        meanG = Float64List(n),
        meanB = Float64List(n);
    final count = Int32List(n);
    const tauHigh = threshold * levelStep;
    const tauLow = threshold / levelStep;
    for (var y = 0; y < height; y++) {
      final rowCell = (y ~/ cell) * gw;
      var i = y * width * 4;
      for (var x = 0; x < width; x++, i += 4) {
        final double r;
        final double g;
        final double b;
        if (floats != null) {
          r = floats[i].clamp(0.0, 16.0);
          g = floats[i + 1].clamp(0.0, 16.0);
          b = floats[i + 2].clamp(0.0, 16.0);
        } else {
          r = toLinear![rgba[i]];
          g = toLinear[rgba[i + 1]];
          b = toLinear[rgba[i + 2]];
        }
        final c = rowCell + x ~/ cell;
        final l = 0.35 * r + 0.55 * g + 0.10 * b;
        high[c] += softKnee(l - tauHigh);
        mid[c] += softKnee(l - threshold);
        low[c] += softKnee(l - tauLow);
        meanR[c] += r;
        meanG[c] += g;
        meanB[c] += b;
        count[c]++;
      }
    }
    for (final plane in [high, mid, low, meanR, meanG, meanB]) {
      for (var c = 0; c < n; c++) {
        plane[c] /= math.max(1, count[c]);
      }
    }
    final logL = Float64List(n);
    for (var c = 0; c < n; c++) {
      final lum = 0.2126 * meanR[c] + 0.7152 * meanG[c] + 0.0722 * meanB[c];
      logL[c] = math.log(math.max(lum, 1e-5)) / math.ln2;
    }
    final guided = _guidedFilterLogL(logL, gw, gh, radius: 12, eps: 0.25);
    final toneBaseF32 = Float32List(n * 4);
    for (var c = 0, j = 0; c < n; c++, j += 4) {
      toneBaseF32[j] = guided[c];
      toneBaseF32[j + 3] = 1.0;
    }
    for (final plane in [high, mid, low]) {
      for (var pass = 0; pass < 2; pass++) {
        _blur(plane, gw, gh, const [1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16]);
      }
    }
    for (final plane in [meanR, meanG, meanB]) {
      _blur(plane, gw, gh, const [1 / 4, 2 / 4, 1 / 4]);
    }
    return ShaderMaps(
      glow: _pack(high, mid, low),
      mean: _pack(meanR, meanG, meanB),
      toneBase: Uint8List.view(toneBaseF32.buffer),
      width: gw,
      height: gh,
    );
  }

  static Float64List _boxFilter(Float64List src, int w, int h, int r) {
    final tmp = Float64List(w * h);
    final dst = Float64List(w * h);
    final invW = 1.0 / (2 * r + 1);
    for (var y = 0; y < h; y++) {
      final row = y * w;
      var sum = 0.0;
      for (var k = -r; k <= r; k++) {
        sum += src[row + k.clamp(0, w - 1)];
      }
      tmp[row] = sum * invW;
      for (var x = 1; x < w; x++) {
        sum += src[row + (x + r).clamp(0, w - 1)] -
            src[row + (x - r - 1).clamp(0, w - 1)];
        tmp[row + x] = sum * invW;
      }
    }
    for (var x = 0; x < w; x++) {
      var sum = 0.0;
      for (var k = -r; k <= r; k++) {
        sum += tmp[k.clamp(0, h - 1) * w + x];
      }
      dst[x] = sum * invW;
      for (var y = 1; y < h; y++) {
        sum += tmp[(y + r).clamp(0, h - 1) * w + x] -
            tmp[(y - r - 1).clamp(0, h - 1) * w + x];
        dst[y * w + x] = sum * invW;
      }
    }
    return dst;
  }

  static Float64List _guidedFilterLogL(
    Float64List logL,
    int w,
    int h, {
    required int radius,
    required double eps,
  }) {
    final n = logL.length;
    final logL2 = Float64List(n);
    for (var i = 0; i < n; i++) {
      logL2[i] = logL[i] * logL[i];
    }
    final meanI = _boxFilter(logL, w, h, radius);
    final meanII = _boxFilter(logL2, w, h, radius);
    final a = Float64List(n);
    final b = Float64List(n);
    for (var i = 0; i < n; i++) {
      final varI = math.max(0.0, meanII[i] - meanI[i] * meanI[i]);
      a[i] = varI / (varI + eps);
      b[i] = meanI[i] - a[i] * meanI[i];
    }
    final meanA = _boxFilter(a, w, h, radius);
    final meanB = _boxFilter(b, w, h, radius);
    final q = Float64List(n);
    for (var i = 0; i < n; i++) {
      q[i] = meanA[i] * logL[i] + meanB[i];
    }
    return q;
  }

  /// `max(0, d)` with its corner rounded over [-knee, knee].
  static double softKnee(double d) {
    if (d <= -knee) return 0;
    if (d >= knee) return d;
    return (d + knee) * (d + knee) / (4 * knee);
  }

  /// The shader's Log2 code (0..1) to linear light, and back to a byte.
  static double _log2Decode(double c) =>
      math.max(0.0, (math.pow(2.0, c * 8.0) - 1.0) / 16.0);

  static int log2Encode(double linear) {
    final v = math.log(math.max(linear, 0.0) * 16.0 + 1.0) / math.ln2 / 8.0;
    return (v.clamp(0.0, 1.0) * 255.0 + 0.5).toInt();
  }

  static double _srgbDecode(double c) =>
      c <= 0.04045 ? c / 12.92 : math.pow((c + 0.055) / 1.055, 2.4).toDouble();

  static Uint8List _pack(Float64List r, Float64List g, Float64List b) {
    final out = Uint8List(r.length * 4);
    for (var c = 0, j = 0; c < r.length; c++, j += 4) {
      out[j] = log2Encode(r[c]);
      out[j + 1] = log2Encode(g[c]);
      out[j + 2] = log2Encode(b[c]);
      out[j + 3] = 255;
    }
    return out;
  }

  /// Separable blur with [kernel] (odd length), edges clamped, in place.
  static void _blur(Float64List a, int w, int h, List<double> kernel) {
    final half = kernel.length ~/ 2;
    final tmp = Float64List(a.length);
    for (var y = 0; y < h; y++) {
      for (var x = 0; x < w; x++) {
        var s = 0.0;
        for (var k = 0; k < kernel.length; k++) {
          s += kernel[k] * a[y * w + (x + k - half).clamp(0, w - 1)];
        }
        tmp[y * w + x] = s;
      }
    }
    for (var y = 0; y < h; y++) {
      for (var x = 0; x < w; x++) {
        var s = 0.0;
        for (var k = 0; k < kernel.length; k++) {
          s += kernel[k] * tmp[(y + k - half).clamp(0, h - 1) * w + x];
        }
        a[y * w + x] = s;
      }
    }
  }
}
