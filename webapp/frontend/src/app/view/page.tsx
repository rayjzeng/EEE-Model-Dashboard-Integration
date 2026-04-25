"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { fetchResults, fetchScenarios } from "@/lib/api";
import type { ResultData, ScenarioDef } from "@/lib/types";
import UncertaintyChart from "@/components/UncertaintyChart";

function ResultsContent() {
  const searchParams = useSearchParams();
  const scenarioId = searchParams.get("scenario") ?? "";
  const stateId = searchParams.get("state") ?? "";

  const [data, setData] = useState<ResultData | null>(null);
  const [scenarioLabel, setScenarioLabel] = useState(scenarioId);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!scenarioId || !stateId) return;

    fetchResults(scenarioId, stateId)
      .then(setData)
      .catch((e) => setError(e.message));

    fetchScenarios().then((s) => {
      const match = s.scenarios.find(
        (sc: ScenarioDef) => sc.id === scenarioId
      );
      if (match) setScenarioLabel(match.label);
    });
  }, [scenarioId, stateId]);

  if (!scenarioId || !stateId) {
    return <p className="p-8 text-center text-gray-500">Missing scenario or state parameter.</p>;
  }

  if (error) {
    return <p className="p-8 text-center text-red-600">Error: {error}</p>;
  }

  if (!data) {
    return <p className="p-8 text-center text-gray-400">Loading...</p>;
  }

  const isBaseline = scenarioId === "baseline";

  return (
    <>
      <header className="border-b border-gray-200 bg-white px-6 py-4 flex items-center gap-4">
        <Link
          href="/"
          className="text-sm text-blue-600 hover:text-blue-800 shrink-0"
        >
          &larr; Back
        </Link>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold truncate">
            {scenarioLabel} &mdash; {stateId}
          </h1>
          <p className="text-xs text-gray-400">
            {isBaseline
              ? "Baseline projection (no intervention)"
              : "Gray = baseline, Blue = intervention"}
          </p>
        </div>
      </header>

      <main className="flex-1 p-6 space-y-10 overflow-auto">
        {/* SEM variables: 2×4 grid */}
        <section>
          <h2 className="text-base font-semibold mb-4">
            SEM Variables (Socio-Behavioral)
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {data.sem.variables.map((varName) => (
              <UncertaintyChart
                key={`sem-${varName}`}
                title={data.sem.labels[varName] ?? varName}
                years={data.sem.years}
                forecastStartYear={data.sem.forecast_start_year}
                baseline={data.sem.baseline[varName]}
                intervention={data.sem.intervention[varName]}
                observed={data.sem.observed[varName]}
                yAxisFormat="percent"
              />
            ))}
          </div>
        </section>

        {/* CDC variables: 1×3 row */}
        <section>
          <h2 className="text-base font-semibold mb-4">
            CDC Outcomes (Epidemiological)
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {data.cdc.variables.map((varName) => (
              <UncertaintyChart
                key={`cdc-${varName}`}
                title={data.cdc.labels[varName] ?? varName}
                years={data.cdc.years}
                forecastStartYear={data.cdc.forecast_start_year}
                baseline={data.cdc.baseline[varName]}
                intervention={data.cdc.intervention[varName]}
                observed={data.cdc.observed[varName]}
                yAxisFormat="count"
              />
            ))}
          </div>
        </section>
      </main>
    </>
  );
}

export default function ViewPage() {
  return (
    <Suspense fallback={<p className="p-8 text-center text-gray-400">Loading...</p>}>
      <ResultsContent />
    </Suspense>
  );
}
