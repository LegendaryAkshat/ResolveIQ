import type { Worker as OcrWorker } from "tesseract.js";
import { prepareViews } from "../photo-inputs.mjs";
import type { Measurement } from "./decision";

export const imageTypes = ["image/jpeg", "image/png", "image/webp"];
export const maxBytes = 4 * 1024 * 1024;
export const maxPhotoBytes = 8 * 1024 * 1024;
type Progress = (text: string) => void;

// Some file pickers leave File.type blank even for WebP. Use the extension
// only to select a decoder. The file still has to pass size and content checks.
export function withMediaType(file: File) {
  if (file.type && file.type !== "application/octet-stream") return file;
  const match = /\.(jpe?g|png|webp|pdf|txt)$/i.exec(file.name);
  if (!match) return file;
  const types: Record<string, string> = {
    jpg: "image/jpeg",
    jpeg: "image/jpeg",
    png: "image/png",
    webp: "image/webp",
    pdf: "application/pdf",
    txt: "text/plain",
  };
  return new File([file], file.name, {
    type: types[match[1].toLowerCase()],
    lastModified: file.lastModified,
  });
}

async function bitmap(file: File, largePhoto = false) {
  const image = await createImageBitmap(file).catch(() => null);
  if (!image) throw new Error("Use a readable JPEG, PNG or WebP image.");
  const pixels = image.width * image.height;
  const limit = largePhoto ? 32 : 16;
  if (pixels > limit * 1_000_000 || Math.min(image.width, image.height) < 64) {
    image.close();
    throw new Error(
      `Use images at least 64 pixels per side and up to ${limit} megapixels.`,
    );
  }
  if (pixels <= 16_000_000) return image;

  // Keep full-size phone photos out of the inference worker. The user's
  // original file is still used for the preview and duplicate detection.
  const scale = 2000 / Math.max(image.width, image.height);
  try {
    return await createImageBitmap(image, {
      resizeWidth: Math.round(image.width * scale),
      resizeHeight: Math.round(image.height * scale),
      resizeQuality: "high",
    });
  } finally {
    image.close();
  }
}

function checkContrast(image: ImageBitmap) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext("2d")!;
  ctx.drawImage(image, 0, 0, 128, 128);
  const data = ctx.getImageData(0, 0, 128, 128).data;
  let sum = 0,
    squares = 0,
    edge = 0;
  const gray = new Float32Array(128 * 128);
  for (let i = 0; i < gray.length; i++) {
    const value =
      0.299 * data[4 * i] + 0.587 * data[4 * i + 1] + 0.114 * data[4 * i + 2];
    sum += value;
    squares += value * value;
    if (i % 128) edge = Math.max(edge, Math.abs(value - gray[i - 1]));
    if (i >= 128) edge = Math.max(edge, Math.abs(value - gray[i - 128]));
    gray[i] = value;
  }
  if (squares / gray.length - (sum / gray.length) ** 2 < 25 || edge < 9) {
    throw new Error(
      "Too little detail in the photo. Use a sharper, well-lit view.",
    );
  }
}

// A File identifies a single immutable attachment. Only measurements survive a
// form edit. The order, dates, product, stock and policy are evaluated every time.
export async function inspect(
  files: File[],
  progress: Progress,
  signal: AbortSignal,
  measured: WeakMap<File, Measurement>,
) {
  if (!files.length) return [];
  if (files.length > 1) {
    const seen = new Set<string>();
    for (const file of files) {
      signal.throwIfAborted();
      const hash = await crypto.subtle.digest(
        "SHA-256",
        await file.arrayBuffer(),
      );
      const id = String(new Uint8Array(hash));
      if (seen.has(id))
        throw new Error("Choose distinct photos. This view is attached twice.");
      seen.add(id);
    }
  }
  let worker: Worker | undefined;
  const results: Measurement[] = [];
  try {
    for (const file of files) {
      signal.throwIfAborted();
      const saved = measured.get(file);
      if (saved) {
        results.push(saved);
        continue;
      }
      const image = await bitmap(file, file.type === "image/jpeg");
      try {
        checkContrast(image);
        signal.throwIfAborted();
        worker ??= new Worker("./runtime/vision-worker.mjs", {
          type: "module",
        });
        const label =
          "Photo " + (results.length + 1) + " of " + files.length + " · ";
        const result = await measure(
          worker,
          image,
          (text) => progress(label + text),
          signal,
        );
        signal.throwIfAborted();
        measured.set(file, result);
        results.push(result);
      } finally {
        image.close();
      }
    }
    return results;
  } finally {
    worker?.terminate();
  }
}

function measure(
  worker: Worker,
  image: ImageBitmap,
  progress: Progress,
  signal: AbortSignal,
) {
  const cleanup = new AbortController();
  return new Promise<Measurement>((resolve, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), {
      signal: cleanup.signal,
    });
    worker.onmessage = ({ data }) => {
      if (data.progress) progress(data.progress);
      else if (data.error) reject(new Error(data.error));
      else resolve(data.result);
    };
    worker.onerror = () =>
      reject(
        new Error(
          "Photo analysis couldn’t start. Try a recent browser with WebAssembly.",
        ),
      );
    if (typeof OffscreenCanvas !== "undefined") {
      worker.postMessage({ image }, [image]);
    } else {
      const { views, buffers } = prepareViews(image);
      worker.postMessage({ views }, buffers);
    }
  }).finally(() => cleanup.abort());
}

export function scanInvoice(
  file: File,
  progress: Progress,
  signal: AbortSignal,
) {
  return Promise.race([
    readDocument(file, progress, signal),
    new Promise<never>((_, reject) =>
      signal.addEventListener("abort", () => reject(signal.reason), {
        once: true,
      }),
    ),
  ]);
}

async function readDocument(
  file: File,
  progress: Progress,
  signal: AbortSignal,
) {
  progress("Reading your invoice…");
  const runtime = new URL("./runtime/", location.href).href;
  let worker: OcrWorker | undefined;
  type Span = {
    text: string;
    x: number;
    y: number;
    size: number;
    bold: boolean;
  };
  const pages: {
    spans: Span[];
    width: number;
    height: number;
    ocr: boolean;
  }[] = [];
  async function recognize(canvas: HTMLCanvasElement) {
    signal.throwIfAborted();
    progress("Reading the printed text on this device…");
    if (!worker) {
      const { createWorker } = await import("tesseract.js");
      worker = await createWorker("eng", 1, {
        workerPath: runtime + "worker.min.js",
        corePath: runtime,
        langPath: runtime,
        workerBlobURL: false,
        cacheMethod: "none",
        errorHandler: () => progress("Couldn’t read the printed invoice."),
      });
      signal.throwIfAborted();
      signal.addEventListener("abort", () => void worker?.terminate(), {
        once: true,
      });
    }
    const { data } = await worker.recognize(
      canvas,
      {},
      { text: true, blocks: true },
    );
    const spans: Span[] = [];
    for (const block of data.blocks ?? [])
      for (const para of block.paragraphs)
        for (const line of para.lines) {
          const { x0, y0, y1 } = line.bbox;
          spans.push({
            text: line.text.trim(),
            x: x0,
            y: y0,
            size: Math.max(1, y1 - y0),
            bold: false,
          });
        }
    pages.push({
      spans,
      width: canvas.width,
      height: canvas.height,
      ocr: true,
    });
    return data.text;
  }
  try {
    if (file.type === "text/plain") {
      const text = await file.text();
      if (text.includes("\0") || text.length > 60_000)
        throw new Error("Use a short plain-text invoice.");
      return { text, method: "Text" };
    }
    if (imageTypes.includes(file.type)) {
      const image = await bitmap(file);
      const scale = Math.min(2, 2000 / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = image.width * scale;
      canvas.height = image.height * scale;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      image.close();
      return { text: await recognize(canvas), method: "English OCR", pages };
    }
    const pdf = await import("pdfjs-dist");
    pdf.GlobalWorkerOptions.workerSrc = runtime + "pdf.worker.min.mjs";
    const task = pdf.getDocument({
      data: await file.arrayBuffer(),
      maxImageSize: 16_000_000,
      stopAtErrors: true,
      useWorkerFetch: false,
      useWasm: false,
      enableXfa: false,
      disableWorkerRendering: true,
    });
    signal.addEventListener("abort", () => void task.destroy(), { once: true });
    try {
      const doc = await task.promise;
      if (doc.numPages > 3)
        throw new Error("Choose an invoice with at most 3 pages.");
      const headers = [];
      for (let n = 1; n <= doc.numPages; n++) {
        signal.throwIfAborted();
        const page = await doc.getPage(n);
        const { items } = await page.getTextContent();
        const text = items
          .map((item) =>
            "str" in item ? item.str + (item.hasEOL ? "\n" : " ") : "",
          )
          .join("");
        const base = page.getViewport({ scale: 1 });
        if (text.trim()) {
          headers.push(text);
          const spans: Span[] = [];
          for (const item of items)
            if ("str" in item && item.str.trim()) {
              const [, , , , x, y] = item.transform;
              spans.push({
                text: item.str.trim(),
                x,
                y: base.height - y,
                size: Math.max(1, item.height),
                bold: /bold/i.test(item.fontName),
              });
            }
          pages.push({
            spans,
            width: base.width,
            height: base.height,
            ocr: false,
          });
        } else {
          const scale = Math.min(3, 2000 / Math.max(base.width, base.height));
          const viewport = page.getViewport({ scale });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          await page.render({ canvas, viewport }).promise;
          headers.push(await recognize(canvas));
        }
        page.cleanup();
      }
      return {
        text: headers.join("\n"),
        pages,
        method: worker ? "PDF + English OCR" : "PDF text",
      };
    } finally {
      await task.destroy();
    }
  } catch (error) {
    if (error instanceof Error && /^(Use |Choose )/.test(error.message))
      throw error;
    throw new Error(
      "Couldn’t read the invoice. Try an unlocked PDF, a clearer image or a text file.",
    );
  } finally {
    await worker?.terminate();
  }
}
