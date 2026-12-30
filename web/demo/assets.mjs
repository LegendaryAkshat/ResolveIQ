import {
  copyFileSync,
  cpSync,
  mkdirSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { brotliCompressSync, brotliDecompressSync, constants } from "node:zlib";
import { unzipSync, zipSync } from "fflate";
import { createHash } from "node:crypto";
import { basename } from "node:path";

// Copy only the browser runtimes needed by the standalone demo. Optional review weights load separately.
const output = "out/ResolveIQ";
const runtime = output + "/runtime";
// Only publish the selected synthetic photos. The browser fetches one per claim.
const claims = JSON.parse(readFileSync("claims.json", "utf8"));
mkdirSync(output + "/sample-photos", { recursive: true });
for (const { source, photo } of claims) {
  const folder =
    typeof source === "number" ? "../../tests/fixtures/vision" : "../public";
  copyFileSync(
    folder + "/" + source + ".webp",
    output + "/sample-photos/" + photo + ".webp",
  );
}
mkdirSync(runtime, { recursive: true });
for (const file of [
  "@huggingface/transformers/dist/transformers.min.js",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.asyncify.mjs",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.asyncify.wasm",
  "onnxruntime-web/dist/ort.wasm.min.mjs",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
  "pyodide/pyodide.mjs",
  "pyodide/pyodide.asm.mjs",
  "pyodide/pyodide-lock.json",
  "brotli-dec-wasm/pkg/brotli_dec_wasm.js",
  "brotli-dec-wasm/pkg/brotli_dec_wasm_bg.wasm",
  "tesseract.js/dist/worker.min.js",
  "tesseract.js-core/tesseract-core-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-simd-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js",
  "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz",
  "pdfjs-dist/build/pdf.worker.min.mjs",
]) {
  copyFileSync("../node_modules/" + file, runtime + "/" + basename(file));
}

// Store the original files without per-file deflate so Brotli can reuse
// common strings across Python modules. Keep the entire standard library.
function standardLibrary() {
  const modules = unzipSync(
    readFileSync("../node_modules/pyodide/python_stdlib.zip"),
  );
  const zip = zipSync(modules, { level: 0, mtime: new Date(2000, 0, 1) });
  const restored = unzipSync(zip);
  for (const [name, contents] of Object.entries(modules)) {
    if (!Buffer.from(contents).equals(restored[name]))
      throw new Error("Standard library changed: " + name);
  }
  return zip;
}

function packRuntime(prefix, bytes) {
  const packed = brotliCompressSync(bytes, {
    params: { [constants.BROTLI_PARAM_QUALITY]: 10 },
  });
  if (!brotliDecompressSync(packed).equals(bytes))
    throw new Error(prefix + " runtime changed during compression");
  const sha256 = createHash("sha256").update(bytes).digest("hex");
  const file = prefix + "-br-" + sha256.slice(0, 16) + ".bin";
  writeFileSync(output + "/" + file, packed);
  return {
    file,
    format: "br",
    packedSize: packed.length,
    bytes: bytes.length,
    sha256,
  };
}

const python = {
  interpreter: packRuntime(
    "python",
    readFileSync("../node_modules/pyodide/pyodide.asm.wasm"),
  ),
  library: packRuntime("stdlib", standardLibrary()),
};
writeFileSync(
  runtime + "/python.mjs",
  "export default " + JSON.stringify(python) + ";\n",
);
const manifest = JSON.parse(readFileSync(output + "/vision.json", "utf8"));
manifest.packedSize = statSync(output + "/" + manifest.file).size;
manifest.runtime = packRuntime(
  "ort",
  readFileSync(
    "../node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
  ),
);
writeFileSync(output + "/vision.json", JSON.stringify(manifest));
for (const worker of [
  "review-worker.mjs",
  "vision-worker.mjs",
  "photo-inputs.mjs",
  "policy-worker.mjs",
  "compressed.mjs",
])
  copyFileSync(worker, runtime + "/" + worker);
// Budget the first photo run, including Python. Invoice OCR and PDF rendering
// are separate, lazy downloads. Use file sizes so the check is independent of CDN gzip.
const investigation = [
  manifest.file,
  manifest.runtime.file,
  python.interpreter.file,
  python.library.file,
  "vision.json",
  "rules.zip",
  ...[
    "vision-worker.mjs",
    "photo-inputs.mjs",
    "policy-worker.mjs",
    "ort.wasm.min.mjs",
    "ort-wasm-simd-threaded.mjs",
    "pyodide.mjs",
    "pyodide.asm.mjs",
    "python.mjs",
    "compressed.mjs",
    "pyodide-lock.json",
    "brotli_dec_wasm.js",
    "brotli_dec_wasm_bg.wasm",
  ].map((name) => "runtime/" + name),
];
const bytes = investigation.reduce(
  (total, name) => total + statSync(output + "/" + name).size,
  0,
);
console.log("First photo investigation assets: " + bytes + " bytes");
if (bytes > 79_000_000)
  throw new Error("First photo investigation exceeds 79 MB");

// The video is linked separately so investigations never preload it.
copyFileSync("resolveiq.mp4", output + "/resolveiq.mp4");

cpSync("licenses", output + "/licenses", { recursive: true });
for (const file of [
  "@huggingface/transformers/LICENSE",
  "brotli-dec-wasm/LICENSE-MIT.txt",
  "pdfjs-dist/LICENSE",
  "tesseract.js/LICENSE.md",
  "tesseract.js-core/LICENSE",
]) {
  copyFileSync(
    "../node_modules/" + file,
    output + "/licenses/" + file.split("/")[0] + ".txt",
  );
}
