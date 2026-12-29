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

// Only join byte ranges from a versioned, checksum-verified asset. The smaller
// policy archive and vision manifest have mutable URLs and always start at 0.
async function openStream(url, size, offset, signal, attempt) {
  const response = await fetch(url, {
    signal,
    cache: attempt ? "reload" : "default",
    headers: offset ? { Range: `bytes=${offset}-` } : {},
  });
  if (response.status === 206) {
    const expected = `bytes ${offset}-${size - 1}/${size}`;
    if (!size || response.headers.get("Content-Range") !== expected)
      throw new Error("Unexpected download range");
  } else if (response.status !== 200) {
    throw new Error("Asset unavailable");
  }
  // A server can ignore Range and return the full file. Feed only the unseen
  // suffix to the decoder, even if the repeated prefix spans multiple chunks.
  return {
    reader: response.body.getReader(),
    skip: response.status === 200 ? offset : 0,
  };
}

export function download(url, size, retry) {
  let offset = 0;
  let controller;
  let cancelled = false;
  return new Response(
    new ReadableStream({
      async start(stream) {
        for (let attempt = 0; attempt < 3; attempt++) {
          controller = new AbortController();
          let deadline;
          const touch = () => {
            clearTimeout(deadline);
            deadline = setTimeout(() => controller.abort(), 15000);
          };
          try {
            touch();
            let { reader, skip } = await openStream(
              url,
              size,
              offset,
              controller.signal,
              attempt,
            );
            while (true) {
              touch();
              const { done, value } = await reader.read();
              if (done) break;
              const chunk = value.subarray(skip);
              skip = Math.max(0, skip - value.length);
              if (!chunk.length) continue;
              offset += chunk.length;
              if (size && offset > size) throw new Error("Oversized download");
              stream.enqueue(chunk);
            }
            if (size && offset !== size) throw new Error("Incomplete download");
            stream.close();
            return;
          } catch (error) {
            controller.abort();
            if (cancelled) return;
            if (attempt === 2 || (offset && (!size || offset >= size)))
              throw error;
            retry?.();
            await new Promise((resolve) =>
              setTimeout(resolve, 350 * (attempt + 1)),
            );
            if (cancelled) return;
          } finally {
            clearTimeout(deadline);
          }
        }
      },
      cancel() {
        cancelled = true;
        controller?.abort();
      },
    }),
  );
}

async function verify(response, asset, report, cached) {
  if (!response.ok) throw new Error("Asset unavailable");
  const bytes =
    asset.format === "br"
      ? await readRuntime(response, asset)
      : await readModel(response, asset, report, cached);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const hex = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join(
    "",
  );
  if (bytes.length !== asset.bytes || hex !== asset.sha256)
    throw new Error("Invalid asset");
  return bytes;
}

// Only verified public assets enter the cache. A corrupt entry is repaired
// in this investigation, without requiring another tap.
export async function unpack(asset, report, retry) {
  const url = new URL("../" + asset.file, import.meta.url);
  let cache;
  try {
    cache = await self.caches?.open("resolveiq-vision");
  } catch {
    // Some private browsing modes block access to CacheStorage itself.
  }
  const cached = await cache?.match(url).catch(() => null);
  if (cached) {
    try {
      return await verify(cached, asset, report, true);
    } catch {
      await cache.delete(url).catch(() => {});
    }
  }
  const response = download(url, asset.packedSize, retry);
  const saved = cache ? response.clone() : null;
  try {
    const bytes = await verify(response, asset, report, false);
    if (saved) await cache.put(url, saved).catch(() => {});
    return bytes;
  } catch (error) {
    // Release the cache branch of the stream if decoding failed mid-transfer.
    saved?.body.cancel().catch(() => {});
    throw error;
  }
}
