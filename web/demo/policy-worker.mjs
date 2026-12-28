import { loadPyodide } from "./pyodide.mjs";

async function loadRules() {
  const [python, archive] = await Promise.all([
    loadPyodide({ indexURL: new URL("./", import.meta.url).href }),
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
