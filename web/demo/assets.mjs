import {
  copyFileSync,
  cpSync,
  mkdirSync,
  readFileSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { gzipSync, gunzipSync } from "node:zlib";
import { createHash } from "node:crypto";
import { basename } from "node:path";

// Copy only the browser runtimes needed by the standalone demo. Nothing uses a CDN.
const output = "out/ResolveIQ";
const runtime = output + "/runtime";
mkdirSync(runtime, { recursive: true });
for (const file of [
  "onnxruntime-web/dist/ort.wasm.min.mjs",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
  "pyodide/pyodide.mjs",
  "pyodide/pyodide.asm.mjs",
  "pyodide/pyodide-lock.json",
  "pyodide/python_stdlib.zip",
  "tesseract.js/dist/worker.min.js",
  "tesseract.js-core/tesseract-core-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-simd-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js",
  "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz",
  "pdfjs-dist/build/pdf.worker.min.mjs",
]) {
  copyFileSync("../node_modules/" + file, runtime + "/" + basename(file));
}
function packRuntime(prefix, path) {
  const wasm = readFileSync("../node_modules/" + path);
  const packed = gzipSync(wasm, { level: 9 });
  if (!gunzipSync(packed).equals(wasm))
    throw new Error(prefix + " runtime changed during compression");
  const sha256 = createHash("sha256").update(wasm).digest("hex");
  const file = prefix + "-" + sha256.slice(0, 16) + ".bin";
  writeFileSync(output + "/" + file, packed);
  return { file, bytes: wasm.length, sha256 };
}

const python = packRuntime("python", "pyodide/pyodide.asm.wasm");
writeFileSync(
  runtime + "/python.mjs",
  "export default " + JSON.stringify(python) + ";\n",
);
const manifest = JSON.parse(readFileSync(output + "/vision.json", "utf8"));
manifest.runtime = packRuntime(
  "ort",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
);
writeFileSync(output + "/vision.json", JSON.stringify(manifest));
for (const worker of [
  "vision-worker.mjs",
  "policy-worker.mjs",
  "compressed.mjs",
])
  copyFileSync(worker, runtime + "/" + worker);
// Budget the first photo run, including Python. Invoice OCR and PDF rendering
// are separate, lazy downloads. Use file sizes so the check is independent of CDN gzip.
const investigation = [
  manifest.file,
  manifest.runtime.file,
  python.file,
  "vision.json",
  "rules.zip",
  ...[
    "vision-worker.mjs",
    "policy-worker.mjs",
    "ort.wasm.min.mjs",
    "ort-wasm-simd-threaded.mjs",
    "pyodide.mjs",
    "pyodide.asm.mjs",
    "python.mjs",
    "compressed.mjs",
    "pyodide-lock.json",
    "python_stdlib.zip",
  ].map((name) => "runtime/" + name),
];
const bytes = investigation.reduce(
  (total, name) => total + statSync(output + "/" + name).size,
  0,
);
console.log("First photo investigation assets: " + bytes + " bytes");
if (bytes > 82_000_000)
  throw new Error("First photo investigation exceeds 82 MB");

cpSync("licenses", output + "/licenses", { recursive: true });
for (const file of [
  "pdfjs-dist/LICENSE",
  "tesseract.js/LICENSE.md",
  "tesseract.js-core/LICENSE",
]) {
  copyFileSync(
    "../node_modules/" + file,
    output + "/licenses/" + file.split("/")[0] + ".txt",
  );
}
