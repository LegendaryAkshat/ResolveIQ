import { readFileSync } from "node:fs";
import { DemoApp } from "./live";

export default function Demo() {
  const samples = JSON.parse(readFileSync("samples.json", "utf8"));
  const catalog = JSON.parse(readFileSync("catalog.json", "utf8"));
  return <DemoApp samples={samples} catalog={catalog} />;
}
