// Only public, content-addressed files go in this cache. No claims or images.
export async function unpack(asset, report) {
  const url = new URL("../" + asset.file, import.meta.url);
  const cache = await self.caches?.open("resolveiq-vision").catch(() => null);
  const cached = await cache?.match(url).catch(() => null);
  const response = cached || (await fetch(url));
  if (!response.ok) throw new Error("Asset download failed");
  const saved = !cached && cache ? response.clone() : null;
  const reader = response.body
    .pipeThrough(new DecompressionStream("gzip"))
    .getReader();
  const bytes = new Uint8Array(asset.bytes);
  let length = 0,
    last = -1;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes.set(value, length);
      length += value.length;
      const percent = Math.floor((100 * length) / bytes.length);
      if (report && percent > last) {
        report(percent, Boolean(cached));
        last = percent;
      }
    }
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const hex = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join(
      "",
    );
    if (length !== bytes.length || hex !== asset.sha256)
      throw new Error("Invalid asset");
    if (saved) await cache.put(url, saved).catch(() => {});
    return bytes;
  } catch (error) {
    if (cached) await cache.delete(url).catch(() => {});
    throw error;
  }
}
