import { loadPyodide } from "./pyodide.mjs";

import pythonRuntime from "./python.mjs";
import { unpack } from "./compressed.mjs";

async function loadPython() {
  const wasm = await unpack(pythonRuntime);
  const indexURL = new URL("./", import.meta.url).href;
  const url = new URL("pyodide.asm.wasm", indexURL).href;
  // Pyodide resolves its interpreter at a fixed URL. Serve only that exact
  // request from the verified bytes, scoped to startup in this private worker.
  const fetchResource = self.fetch;
  self.fetch = (resource, options) => {
    const href = resource instanceof Request ? resource.url : String(resource);
    if (href !== url) return fetchResource.call(self, resource, options);
    return Promise.resolve(
      new Response(wasm, { headers: { "Content-Type": "application/wasm" } }),
    );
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
