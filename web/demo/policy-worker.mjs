import { loadPyodide } from "./pyodide.mjs";

import pythonRuntime from "./python.mjs";
import { unpack } from "./compressed.mjs";

async function loadPython() {
  const [wasm, library] = await Promise.all([
    unpack(pythonRuntime.interpreter),
    unpack(pythonRuntime.library),
  ]);
  const indexURL = new URL("./", import.meta.url).href;
  const interpreterURL = new URL("pyodide.asm.wasm", indexURL).href;
  const libraryURL = new URL("python_stdlib.zip", indexURL).href;
  // Resolve only Pyodide's startup requests from verified local bytes.
  // The override is scoped to this private worker and restored on failure.
  const fetchResource = self.fetch;
  self.fetch = async (resource, options) => {
    const href = resource instanceof Request ? resource.url : String(resource);
    if (href === interpreterURL)
      return new Response(wasm, {
        headers: { "Content-Type": "application/wasm" },
      });
    if (href === libraryURL)
      return new Response(library, {
        headers: { "Content-Type": "application/zip" },
      });
    return fetchResource.call(self, resource, options);
  };
  try {
    return await loadPyodide({ indexURL });
  } finally {
    self.fetch = fetchResource;
  }
}

async function loadRules() {
  const [python, archive] = await Promise.all([
    loadPython(),
    fetch(new URL("../rules.zip", import.meta.url)),
  ]);
  if (!archive.ok) throw new Error("Missing policy bundle");
  python.unpackArchive(await archive.arrayBuffer(), "zip");
  // User content crosses this boundary only as serialized function arguments.
  return python.pyimport("policy").run;
}

let engine;
self.onmessage = async ({ data }) => {
  try {
    engine ??= loadRules();
    const run = await engine;
    const result = JSON.parse(run(JSON.stringify(data)));
    self.postMessage({ result });
  } catch (error) {
    engine = undefined;
    console.error("Decision engine failed", error.name);
    self.postMessage({
      error:
        "Couldn’t run the decision rules. Check your connection and retry.",
    });
  }
};
