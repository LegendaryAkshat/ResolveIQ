import init, { decompress } from "./brotli_dec_wasm.js";

let decoder;

async function readRuntime(response, asset) {
  const packed = new Uint8Array(await response.arrayBuffer());
  if (packed.length !== asset.packedSize) throw new Error("Incomplete runtime");
  // The interpreter and standard library share one decoder per worker.
  decoder ??= init().catch((error) => {
    decoder = undefined;
    throw error;
  });
  await decoder;
  return decompress(packed);
}

// Keep the large model on the browser's streaming gzip path.
async function readModel(response, asset, report, cached) {
  const reader = response.body
    .pipeThrough(new DecompressionStream("gzip"))
    .getReader();
  const bytes = new Uint8Array(asset.bytes);
  let length = 0,
    last = -1;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    bytes.set(value, length);
    length += value.length;
    const percent = Math.floor((100 * length) / bytes.length);
    if (report && percent > last) {
      report(percent, cached);
      last = percent;
    }
  }
  if (length !== asset.bytes) throw new Error("Incomplete model");
  return bytes;
}

// Only public, content-addressed files go in this cache. No claims or images.
export async function unpack(asset, report) {
  const url = new URL("../" + asset.file, import.meta.url);
  const cache = await self.caches?.open("resolveiq-vision").catch(() => null);
  const cached = await cache?.match(url).catch(() => null);
  const response = cached || (await fetch(url));
  if (!response.ok) throw new Error("Asset download failed");
  const saved = !cached && cache ? response.clone() : null;
  try {
    const bytes =
      asset.format === "br"
        ? await readRuntime(response, asset)
        : await readModel(response, asset, report, Boolean(cached));
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const hex = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join(
      "",
    );
    if (bytes.length !== asset.bytes || hex !== asset.sha256)
      throw new Error("Invalid asset");
    if (saved) await cache.put(url, saved).catch(() => {});
    return bytes;
  } catch (error) {
    if (cached) await cache.delete(url).catch(() => {});
    throw error;
  }
}
