// Build a Vercel Build Output API v3 deployment solely from the tested static export.
import {
  copyFileSync,
  mkdirSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const source = fileURLToPath(new URL("./out/ResolveIQ/", import.meta.url));
const output = fileURLToPath(
  new URL("./out/mirror/.vercel/output/", import.meta.url),
);
const pages = "https://legendaryakshat.github.io/ResolveIQ/";
const redirect = (src, location) => ({
  src,
  status: 307,
  headers: { Location: location },
});
// Keep sign-in on the trusted origin. Offload two large, optional downloads to Pages.
const shared = new Set([
  "workspace.html",
  "resolveiq.mp4",
  "runtime/ort-wasm-simd-threaded.asyncify.wasm",
]);
const routes = [
  redirect("^/(?:ResolveIQ)?$", "/ResolveIQ/"),
  { src: "^/ResolveIQ/$", dest: "/ResolveIQ/index.html" },
  ...Array.from(shared, (name) =>
    redirect("^/ResolveIQ/" + name.replaceAll(".", "\\.") + "$", pages + name),
  ),
  { handle: "filesystem" },
];

let size = 0;
function pack(folder = "") {
  for (const item of readdirSync(join(source, folder), {
    withFileTypes: true,
  })) {
    const path = folder + item.name;
    if (item.name.startsWith(".") || item.isSymbolicLink())
      throw new Error("Unexpected export: " + path);
    if (item.isDirectory()) {
      pack(path + "/");
      continue;
    }
    if (!item.isFile() || shared.has(path)) continue;
    const destination = join(output, "static", "ResolveIQ", path);
    mkdirSync(dirname(destination), { recursive: true });
    copyFileSync(join(source, path), destination);
    size += statSync(destination).size;
  }
}

for (const file of [
  "index.html",
  "vision.json",
  "rules.zip",
  "runtime/review-worker.mjs",
  ...shared,
]) {
  if (!statSync(join(source, file)).size)
    throw new Error("Empty demo file: " + file);
}
// Only replace the generated output, retaining any existing Vercel project link.
rmSync(output, { recursive: true, force: true });
pack();
// Verify the public alias serves this exact CI build after Vercel switches it.
if (process.env.GITHUB_SHA) {
  const revision = process.env.GITHUB_SHA;
  if (!/^[a-f0-9]{40}$/.test(revision)) throw new Error("Invalid Git revision");
  writeFileSync(
    join(output, "static", "ResolveIQ", "revision.txt"),
    revision + "\n",
  );
  size += revision.length + 1;
}
if (size > 100_000_000)
  throw new Error("Mirror exceeds its 100 MB upload budget");
writeFileSync(
  join(output, "config.json"),
  JSON.stringify({ version: 3, routes }, null, 2),
);
console.log("Vercel static mirror: " + size + " bytes");
