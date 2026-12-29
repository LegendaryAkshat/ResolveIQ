// Run a second, read-only photo review on demand. External requests only download pinned model files.
import {
  AutoProcessor,
  RawImage,
  SmolVLMForConditionalGeneration,
  env,
} from "./transformers.min.js";

const modelId = "HuggingFaceTB/SmolVLM-256M-Instruct";
const revision = "d039ab0d4b9311b617e8ffec1d06c8464364aeb3";
const root = "https://huggingface.co/" + modelId + "/resolve/" + revision + "/";
const files = {
  "added_tokens.json":
    "74135b8664b56088c0006f1c8e848d79a8eba003411f72ebf1dc2ee96227be3a",
  "chat_template.json":
    "12462caec000542ca1bb73cd0ba25aaf320d90335fc46731fa6a8355ea34bd26",
  "config.json":
    "b70fb4bfde88df9eeebc9d8ff523733b8bf70d6c9b06c610325960e06ae9db52",
  "generation_config.json":
    "067a2a54e5f87162ecac6e0e911cc4665fc8f7f3324794ecbac0f76badb56636",
  "onnx/decoder_model_merged_q4.onnx":
    "e3fd81130e30715580cf148398e48e2925b6219bff75e17d2a77add35a363f65",
  "onnx/embed_tokens_quantized.onnx":
    "4b919b829fe2bf225e42431230c56891116f0149e5170e36c99bcc0cfae0d2ef",
  "onnx/vision_encoder_quantized.onnx":
    "f82adc84246fbfe8651038470166385452682cc889538f5106544e622e5f1595",
  "preprocessor_config.json":
    "6cb6e36d6fcb88ca1502c4a26750715dc3e7dedddc9a8f17b27d8d167d1457e7",
  "processor_config.json":
    "e7bff42da73ae9eec9042ef20e066e11f1ee20f025358ff79131e3c0fb549b46",
  "special_tokens_map.json":
    "aa0ff906077086dfa9734a7f97f68c825877a48f9468807be65504495cdeef09",
  "tokenizer.json":
    "5ece781dc8d2b2f3e2f289ca0ae50b17cfc27dd27bfe7971bb8241e0b964331a",
  "tokenizer_config.json":
    "8a68fb58021bc3df79d70f3d5fa79d2e709083872be1f6965cc9bcd12f3ba66a",
  "vocab.json":
    "82b84012e3add4d01d12ba14442026e49b8cbbaead1f79ecf3d919784f82dc79",
};

const hex = (buffer) =>
  Array.from(new Uint8Array(buffer), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");

async function modelFile(input) {
  const url = String(input);
  const name = url.slice(root.length);
  if (!url.startsWith(root) || !Object.hasOwn(files, name))
    return new Response(null, { status: 404 });
  const cache = await self.caches
    ?.open("resolveiq-review-v1")
    .catch(() => null);
  const cached = await cache?.match(url).catch(() => null);
  const source =
    cached ??
    (await fetch(url, { credentials: "omit", referrerPolicy: "no-referrer" }));
  if (!source.ok) throw new Error("Model download failed");
  const bytes = await source.arrayBuffer();
  if (hex(await crypto.subtle.digest("SHA-256", bytes)) !== files[name]) {
    await cache?.delete(url);
    throw new Error("Model integrity check failed");
  }
  const result = new Response(bytes, {
    headers: { "content-length": String(bytes.byteLength) },
  });
  if (!cached) await cache?.put(url, result.clone()).catch(() => {});
  return result;
}

env.allowLocalModels = false;
env.useBrowserCache = false;
env.fetch = modelFile;
const wasm = env.backends.onnx.wasm;
wasm.numThreads = 1;
wasm.wasmPaths = {
  mjs: new URL("./ort-wasm-simd-threaded.asyncify.mjs", import.meta.url).href,
  wasm: new URL("./ort-wasm-simd-threaded.asyncify.wasm", import.meta.url).href,
};

async function review(file, context) {
  const processor = await AutoProcessor.from_pretrained(modelId, { revision });
  processor.image_processor.size = { longest_edge: 512 };
  const model = await SmolVLMForConditionalGeneration.from_pretrained(modelId, {
    revision,
    device: "wasm",
    dtype: {
      embed_tokens: "q8",
      vision_encoder: "q8",
      decoder_model_merged: "q4",
    },
  });
  self.postMessage({ status: "Reading the photo and references…" });
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 512 / Math.max(bitmap.width, bitmap.height));
  const canvas = new OffscreenCanvas(
    Math.round(bitmap.width * scale),
    Math.round(bitmap.height * scale),
  );
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const image = await RawImage.fromBlob(await canvas.convertToBlob());
  const text =
    "Product guide and policy: " +
    context +
    "\nDescribe the photo in one sentence. What part of the object is visible and where does it look damaged? Mention only what you see.";
  const prompt = processor.apply_chat_template(
    [{ role: "user", content: [{ type: "image" }, { type: "text", text }] }],
    { add_generation_prompt: true },
  );
  const inputs = await processor(prompt, image, { do_image_splitting: false });
  const tokens = await model.generate({
    ...inputs,
    max_new_tokens: 40,
    do_sample: false,
    no_repeat_ngram_size: 3,
    repetition_penalty: 1.15,
  });
  const [answer] = processor.batch_decode(
    tokens.slice(null, [inputs.input_ids.dims.at(-1), null]),
    { skip_special_tokens: true },
  );
  return answer.trim();
}

self.onmessage = async ({ data }) => {
  try {
    const observation = await review(data.file, data.context);
    self.postMessage({ observation });
  } catch {
    self.postMessage({ error: true });
  }
};
