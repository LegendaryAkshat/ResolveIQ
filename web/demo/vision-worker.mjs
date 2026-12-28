// This module runs in a dedicated worker so CPU inference never blocks the form.
import * as ort from "./ort.wasm.min.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./", import.meta.url).href;

// Cache only versioned, public weights. Evidence never enters the cache.
async function unpack(asset, report = false) {
  const url = new URL("../" + asset.file, import.meta.url);
  const cache = await self.caches?.open("resolveiq-vision").catch(() => null);
  const cached = await cache?.match(url).catch(() => null);
  const response = cached || (await fetch(url));
  if (!response.ok) throw new Error("Model download failed");
  const saved = !cached && cache ? response.clone() : null;
  const reader = response.body
    .pipeThrough(new DecompressionStream("gzip"))
    .getReader();
  const bytes = new Uint8Array(asset.bytes);
  let length = 0,
    last = -1;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes.set(value, length);
      length += value.length;
      const percent = Math.floor((100 * length) / bytes.length);
      if (report && percent > last) {
        self.postMessage({
          progress:
            (cached ? "Opening saved model" : "Loading photo model") +
            " · " +
            percent +
            "%",
        });
        last = percent;
      }
    }
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const hex = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join(
      "",
    );
    if (length !== bytes.length || hex !== asset.sha256)
      throw new Error("Invalid asset");
    if (saved) await cache.put(url, saved).catch(() => {});
    return bytes;
  } catch (error) {
    if (cached) await cache.delete(url).catch(() => {});
    throw error;
  }
}

async function loadModel() {
  const metadata = await fetch(new URL("../vision.json", import.meta.url));
  if (!metadata.ok) throw new Error("Missing references");
  const model = await metadata.json();
  const [weights, wasm] = await Promise.all([
    unpack(model, true),
    unpack(model.runtime),
  ]);
  ort.env.wasm.wasmBinary = wasm;
  const session = await ort.InferenceSession.create(weights, {
    executionProviders: ["wasm"],
  });
  return { model, session };
}

function pixels(image, fraction) {
  const canvas = new OffscreenCanvas(224, 224);
  const ctx = canvas.getContext("2d");
  const side = Math.min(image.width, image.height) * fraction;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(
    image,
    (image.width - side) / 2,
    (image.height - side) / 2,
    side,
    side,
    0,
    0,
    224,
    224,
  );
  const rgba = ctx.getImageData(0, 0, 224, 224).data;
  const size = 224 * 224;
  const input = new Float32Array(3 * size);
  const mean = [0.48145466, 0.4578275, 0.40821073];
  const std = [0.26862954, 0.26130258, 0.27577711];
  for (let c = 0; c < 3; c++) {
    for (let i = 0; i < size; i++)
      input[c * size + i] = (rgba[4 * i + c] / 255 - mean[c]) / std[c];
  }
  return new ort.Tensor("float32", input, [1, 3, 224, 224]);
}

function dot(a, b) {
  return a.reduce((sum, x, i) => sum + x * b[i], 0);
}

// Grayscale statistics for the four-bay hardware tray used by server.vision.
function traySlots(image) {
  const ctx = new OffscreenCanvas(160, 160).getContext("2d");
  ctx.drawImage(image, 0, 0, 160, 160);
  return [0, 1, 2, 3].map((slot) => {
    const { data } = ctx.getImageData(40 * slot + 5, 45, 30, 75);
    let sum = 0,
      squares = 0;
    for (let i = 0; i < data.length; i += 4) {
      const gray = Math.round(
        0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2],
      );
      sum += gray;
      squares += gray * gray;
    }
    const count = data.length / 4;
    const mean = sum / count;
    return [Math.sqrt(Math.max(0, squares / count - mean * mean)), mean];
  });
}

function measure(model, full, detail, category) {
  const { prompts, references, weights, bias, classes } = model;
  const feature = full.map((x, i) => (x + detail[i]) / 2);
  const ranked = weights
    .map((row, i) => ({
      label: classes[i],
      score: dot(row, feature) + bias[i],
    }))
    .sort((a, b) => b.score - a.score);
  const [first, second] = ranked;
  const margin = first.score - second.score;
  // CLIP's pinned logit scale is 100. Keep prompt evidence separate from the fitted head.
  const scores = Object.fromEntries(
    Object.entries(prompts).map(([key, v]) => [key, 100 * dot(v, full)]),
  );
  const similarity = references[category]
    ? Math.min(1, dot(references[category], full))
    : null;
  return { label: first.label, scores, similarity, margin };
}

let runtime;
self.onmessage = async ({ data: { image, category } }) => {
  try {
    runtime ??= loadModel();
    const { model, session } = await runtime;
    self.postMessage({
      progress: "Comparing the full photo and a close-up with the catalog…",
    });
    const encode = async (fraction) => {
      const output = await session.run({
        pixel_values: pixels(image, fraction),
      });
      return output.image_embeds.data;
    };
    const result = measure(model, await encode(1), await encode(0.6), category);
    self.postMessage({ result: { ...result, slots: traySlots(image) } });
  } catch {
    self.postMessage({
      error:
        "Couldn’t run the photo model. Check your connection or try a recent desktop browser.",
    });
  } finally {
    image.close();
  }
};
