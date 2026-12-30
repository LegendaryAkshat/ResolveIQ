// This module runs in a dedicated worker so CPU inference never blocks the form.
import * as ort from "./ort.wasm.min.mjs";
import { crop, traySlots } from "./photo-inputs.mjs";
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

function pixels(rgba) {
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

function surfaceReview(model, full, combined) {
  const [scope, damage, ...subtypes] = model.weights.map(
    (row, i) => dot(row, combined) + model.bias[i],
  );
  return {
    package: 100 * Math.max(...model.packaging.map((row) => dot(row, full))),
    scope,
    damage,
    types: Object.fromEntries(
      model.classes.map((key, i) => [key, subtypes[i]]),
    ),
  };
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
    surface: model.surface && surfaceReview(model.surface, full, combined),
    similarities,
    combined: predict(model, combined),
    scene: predict(model, full),
    detail: predict(model, detail),
    hardwareGap:
      100 * (dot(prompts.hardware, detail) - dot(prompts.empty, detail)),
  };
}

let runtime;
self.onmessage = async ({ data: { image, views } }) => {
  try {
    runtime ??= loadModel();
    const { model, session } = await runtime;
    self.postMessage({
      progress: "Comparing the full photo and a close-up with the catalog…",
    });
    const encode = async (rgba) => {
      const output = await session.run({
        pixel_values: pixels(rgba),
      });
      return output.image_embeds.data;
    };
    const result = measure(
      model,
      await encode(views?.scene ?? crop(image, 1)),
      await encode(views?.detail ?? crop(image, 0.6)),
    );
    // The center crop may show an intact seat while the broken leg is near
    // the floor. Only conflicting views need another pass through the model.
    if (
      result.scene.label === "break" &&
      result.detail.label === "intact" &&
      result.combined.margin < 0.2
    ) {
      result.lower = predict(
        model,
        await encode(views?.lower ?? crop(image, 0.8, true)),
      );
    }
    self.postMessage({
      result: { ...result, slots: views?.slots ?? traySlots(image) },
    });
  } catch {
    self.postMessage({
      error:
        "Couldn’t run the photo model. Check your connection or try a recent desktop browser.",
    });
  } finally {
    image?.close();
  }
};
