import { readFile } from "fs/promises";
import path from "path";
import { DATA_DIR } from "@/lib/data-path";

export async function GET() {
  const raw = await readFile(path.join(DATA_DIR, "scenarios.json"), "utf-8");
  return Response.json(JSON.parse(raw));
}
