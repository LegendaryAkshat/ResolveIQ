// This module runs in a dedicated worker so CPU inference never blocks the form.
import * as ort from "./ort.wasm.min.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = new URL("./", import.meta.url).href;

async function loadModel(size) {
  const url = new URL("../clip-vision-q8.onnx", import.meta.url);
  const response = await fetch(url, { cache: "force-cache" });
  if (!response.ok) throw new Error("Photo model unavailable");
  const bytes = new Uint8Array(size);
  const reader = response.body.getReader();
  let length = 0,
    last = -1;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    bytes.set(value, length);
    length += value.length;
    const percent = Math.floor((100 * length) / bytes.length);
    if (percent > last) {
      self.postMessage({ progress: "Loading photo model · " + percent + "%" });
      last = percent;
    }
  }
  if (length !== bytes.length) throw new Error("Incomplete photo model");
  return ort.InferenceSession.create(bytes, { executionProviders: ["wasm"] });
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

function classify(model, full, detail, category) {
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
  const best = Object.keys(references).sort((a, b) => scores[b] - scores[a])[0];
  const similarity = Math.min(1, dot(references[category], full));
  let broken = Math.max(scores.crack, scores.snapped);
  let intact = scores.intact;
  if (
    scores[best] >= 27 &&
    scores["broken_" + best] > scores["intact_" + best] &&
    scores["broken_" + best] > broken
  ) {
    broken = scores["broken_" + best];
    intact = Math.max(intact, scores["intact_" + best]);
  }
  const defects = [
    ["break", broken],
    ["scratch", scores.scratch - 0.8],
    ["dent", scores.dent - 1.5],
  ].sort((a, b) => b[1] - a[1]);
  const signals = [
    defects[0],
    ["intact", intact],
    ["unrelated", scores.unrelated],
    ["hardware", scores.hardware],
    ["empty", scores.empty],
  ].sort((a, b) => b[1] - a[1]);
  const [prompt, peak] = signals[0];
  const strength =
    1 / signals.reduce((sum, [, x]) => sum + Math.exp(x - peak), 0);
  const hardware = prompt === "hardware" || prompt === "empty";
  const unrelated = prompt === "unrelated" && strength >= 0.5;
  const mismatch =
    unrelated ||
    (!hardware &&
      similarity < 0.95 &&
      scores[best] >= 27 &&
      scores[best] - scores[category] >= 2.5 &&
      scores[best] > Math.max(scores.scratch, scores.dent));
  const agreement =
    first.label === prompt &&
    strength >= 0.75 &&
    margin >= 0.2 &&
    defects[0][1] - defects[1][1] >= 0.5;
  const damage =
    agreement && prompt !== "intact" && similarity >= 0.72 && !mismatch;
  const label =
    unrelated || hardware ? prompt : margin < 0.05 ? "uncertain" : first.label;
  return { label, prompt, similarity, mismatch, damage, margin, strength };
}

self.onmessage = async ({ data: { image, category } }) => {
  try {
    const metadata = await fetch(new URL("../vision.json", import.meta.url));
    if (!metadata.ok) throw new Error("Missing references");
    const model = await metadata.json();
    const session = await loadModel(model.bytes);
    self.postMessage({
      progress: "Comparing the full photo and a close-up with the catalog…",
    });
    const encode = async (fraction) => {
      const output = await session.run({
        pixel_values: pixels(image, fraction),
      });
      return output.image_embeds.data;
    };
    const result = classify(
      model,
      await encode(1),
      await encode(0.6),
      category,
    );
    self.postMessage({ result });
  } catch {
    self.postMessage({
      error:
        "Couldn’t run the photo model. Check your connection or try a recent desktop browser.",
    });
  } finally {
    image.close();
  }
};
