import { readFile } from "fs/promises";
import path from "path";
import { NextRequest } from "next/server";
import { DATA_DIR } from "@/lib/data-path";

export async function GET(
  _req: NextRequest,
  ctx: RouteContext<"/api/results/[scenario]/[state]">
) {
  const { scenario, state } = await ctx.params;

  const filePath = path.join(DATA_DIR, "results", scenario, `${state}.json`);
  try {
    const raw = await readFile(filePath, "utf-8");
    return Response.json(JSON.parse(raw));
  } catch {
    return Response.json(
      { error: `No data for scenario="${scenario}", state="${state}"` },
      { status: 404 }
    );
  }
}
