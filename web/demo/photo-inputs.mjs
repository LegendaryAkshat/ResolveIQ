// Browsers without worker canvases prepare the same views on the page.
// Only the small pixel buffers cross the worker boundary in that case.
function context(size) {
  if (typeof document === "undefined")
    return new OffscreenCanvas(size, size).getContext("2d");
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  return canvas.getContext("2d");
}

// Match Mitchell-Netravali interpolation (B = C = 1/3) when enlarging a
// small crop. Canvas "high" uses different cubic filters across engines.
function mitchell(x) {
  x = Math.abs(x);
  if (x < 1) return ((21 * x - 36) * x * x + 16) / 18;
  return (((-7 * x + 36) * x - 60) * x + 32) / 18;
}

function axis(start, side, length) {
  return Array.from({ length: 224 }, (_, index) => {
    const at = start + ((index + 0.5) * side) / 224 - 0.5;
    const base = Math.floor(at);
    // Use 8-bit bilinear weights for reductions. The destination buffer
    // rounds each color channel once, after both axes have been applied.
    if (side >= 224) {
      const part = Math.round((at - base) * 256) / 256;
      return [
        { pixel: base, weight: 1 - part },
        { pixel: Math.min(length - 1, base + 1), weight: part },
      ];
    }
    return [-1, 0, 1, 2].map((delta) => ({
      pixel: Math.min(length - 1, Math.max(0, base + delta)),
      weight: mitchell(at - base - delta),
    }));
  });
}

// The reference canvas rounds near half-steps differently from JS. These
// offsets come from a synthetic grayscale ramp, independent of the photo
// labels. See docs/photo-evaluation.md for the calibration procedure.
function channel(value) {
  const byte = Math.floor(value);
  let offset;
  if (byte < 32) offset = 64;
  else if (byte < 128) offset = 127;
  else offset = byte % 2 ? 637 : 382;
  return Math.round(value - (offset - byte) / 65536);
}

function resample(image, left, top, side) {
  // Keep a two-pixel border for the cubic filter and a fractional origin.
  const size = Math.ceil(side) + 5;
  const x0 = Math.floor(left) - 2;
  const y0 = Math.floor(top) - 2;
  const ctx = context(size);
  ctx.drawImage(image, -x0, -y0);
  const data = ctx.getImageData(0, 0, size, size).data;
  const xs = axis(left, side, image.width);
  const ys = axis(top, side, image.height);
  const result = new Uint8ClampedArray(224 * 224 * 4);
  let pos = 0;
  for (const rows of ys) {
    for (const cols of xs) {
      let red = 0,
        green = 0,
        blue = 0;
      for (const y of rows) {
        for (const x of cols) {
          const i = 4 * ((y.pixel - y0) * size + x.pixel - x0);
          const weight = x.weight * y.weight;
          red += data[i] * weight;
          green += data[i + 1] * weight;
          blue += data[i + 2] * weight;
        }
      }
      result[pos++] = channel(red);
      result[pos++] = channel(green);
      result[pos++] = channel(blue);
      result[pos++] = 255;
    }
  }
  return result;
}

export function crop(image, fraction, lower = false) {
  const side = Math.min(image.width, image.height) * fraction;
  const left = (image.width - side) / 2;
  const top = lower ? image.height - side : (image.height - side) / 2;
  // Keep the fallback's scratch buffer around 4 MB or smaller on phones.
  // Large camera images stay on the native canvas scaling path.
  if (typeof document !== "undefined" && side < 1024)
    return resample(image, left, top, side);
  const ctx = context(224);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(image, left, top, side, side, 0, 0, 224, 224);
  return ctx.getImageData(0, 0, 224, 224).data;
}

// Prepare all candidate crops before handing them off. The model still
// evaluates the lower crop only when the other two disagree.
export function prepareViews(image) {
  const views = {
    scene: crop(image, 1),
    detail: crop(image, 0.6),
    lower: crop(image, 0.8, true),
    slots: traySlots(image),
  };
  return {
    views,
    buffers: [views.scene.buffer, views.detail.buffer, views.lower.buffer],
  };
}

// Grayscale statistics for the four-bay hardware tray used by server.vision.
export function traySlots(image) {
  const ctx = context(160);
  ctx.drawImage(image, 0, 0, 160, 160);
  return [0, 1, 2, 3].map((slot) => {
    const { data, width, height } = ctx.getImageData(40 * slot + 5, 45, 30, 75);
    const columns = new Float64Array(width);
    let sum = 0,
      squares = 0;
    for (let i = 0; i < data.length; i += 4) {
      const gray = Math.round(
        0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2],
      );
      columns[(i / 4) % columns.length] += gray;
      sum += gray;
      squares += gray * gray;
    }
    const count = data.length / 4;
    const mean = sum / count;
    const columnVariance =
      columns.reduce(
        (total, value) => total + (value / height - mean) ** 2,
        0,
      ) / columns.length;
    return [
      Math.sqrt(Math.max(0, squares / count - mean * mean)),
      mean,
      Math.sqrt(columnVariance),
    ];
  });
}
