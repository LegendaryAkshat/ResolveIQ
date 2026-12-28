import { copyFileSync, cpSync, mkdirSync } from "node:fs";
import { basename } from "node:path";

// Copy only the browser runtimes needed by the standalone demo. Nothing uses a CDN.
const output = "out/ResolveIQ";
const runtime = output + "/runtime";
mkdirSync(runtime, { recursive: true });
for (const file of [
  "onnxruntime-web/dist/ort.wasm.min.mjs",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.mjs",
  "onnxruntime-web/dist/ort-wasm-simd-threaded.wasm",
  "tesseract.js/dist/worker.min.js",
  "tesseract.js-core/tesseract-core-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-simd-lstm.wasm.js",
  "tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js",
  "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz",
  "pdfjs-dist/build/pdf.worker.min.mjs",
]) {
  copyFileSync("../node_modules/" + file, runtime + "/" + basename(file));
}
copyFileSync("vision-worker.mjs", runtime + "/vision-worker.mjs");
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
