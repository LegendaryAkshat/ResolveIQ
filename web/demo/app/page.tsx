import { readFileSync } from "node:fs";
import Walkthrough from "../../app/walkthrough";

export default function Demo() {
  const samples = JSON.parse(readFileSync("samples.json", "utf8"));
  return <Walkthrough samples={samples} />;
}
