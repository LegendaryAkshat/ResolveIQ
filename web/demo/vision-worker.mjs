// This module runs in a dedicated worker so CPU inference never blocks the form.
import * as ort from "./ort.wasm.min.mjs";
import { download, unpack } from "./compressed.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./", import.meta.url).href;

async function loadModel() {
  const model = await download(
    new URL("../vision.json", import.meta.url),
  ).json();
  const [weights, wasm] = await Promise.all([
    unpack(
      model,
      (percent, saved) => {
        const action = saved ? "Opening saved model" : "Loading photo model";
        self.postMessage({ progress: action + " · " + percent + "%" });
      },
      () => self.postMessage({ progress: "Reconnecting to the photo model…" }),
    ),
    unpack(model.runtime),
  ]);
  self.postMessage({ progress: "Starting photo analysis…" });
  ort.env.wasm.wasmBinary = wasm;
  const session = await ort.InferenceSession.create(weights, {
    executionProviders: ["wasm"],
  });
  return { model, session };
}

function pixels(image, fraction, lower) {
  const canvas = new OffscreenCanvas(224, 224);
  const ctx = canvas.getContext("2d");
  const side = Math.min(image.width, image.height) * fraction;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(
    image,
    (image.width - side) / 2,
    lower ? image.height - side : (image.height - side) / 2,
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

function predict(model, feature) {
  const { weights, bias, classes } = model;
  const ranked = weights
    .map((row, i) => ({
      label: classes[i],
      score: dot(row, feature) + bias[i],
    }))
    .sort((a, b) => b.score - a.score);
  const [first, second] = ranked;
  return { label: first.label, margin: first.score - second.score };
}

function measure(model, full, detail) {
  const { prompts, references } = model;
  const combined = full.map((x, i) => (x + detail[i]) / 2);
  // CLIP's pinned logit scale is 100. Keep prompt evidence separate from the fitted head.
  const scores = Object.fromEntries(
    Object.entries(prompts).map(([key, v]) => [key, 100 * dot(v, full)]),
  );
  const similarities = Object.fromEntries(
    Object.entries(references).map(([key, v]) => [
      key,
      Math.min(1, dot(v, full)),
    ]),
  );
  // Keep the two independent votes for close calls without another model pass.
  return {
    scores,
    similarities,
    combined: predict(model, combined),
    scene: predict(model, full),
    detail: predict(model, detail),
    hardwareGap:
      100 * (dot(prompts.hardware, detail) - dot(prompts.empty, detail)),
  };
}

let runtime;
self.onmessage = async ({ data: { image } }) => {
  try {
    runtime ??= loadModel();
    const { model, session } = await runtime;
    self.postMessage({
      progress: "Comparing the full photo and a close-up with the catalog…",
    });
    const encode = async (fraction, lower = false) => {
      const output = await session.run({
        pixel_values: pixels(image, fraction, lower),
      });
      return output.image_embeds.data;
    };
    const result = measure(model, await encode(1), await encode(0.6));
    // The center crop may show an intact seat while the broken leg is near
    // the floor. Only conflicting views need another pass through the model.
    if (
      result.scene.label === "break" &&
      result.detail.label === "intact" &&
      result.combined.margin < 0.2
    ) {
      result.lower = predict(model, await encode(0.8, true));
    }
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
