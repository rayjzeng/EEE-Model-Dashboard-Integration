"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchScenarios, fetchStates } from "@/lib/api";
import type { ScenarioDef } from "@/lib/types";

export default function SelectorPage() {
  const router = useRouter();
  const [scenarios, setScenarios] = useState<ScenarioDef[]>([]);
  const [states, setStates] = useState<string[]>([]);
  const [selectedScenario, setSelectedScenario] = useState("");
  const [selectedState, setSelectedState] = useState("");

  useEffect(() => {
    fetchScenarios().then((d) => {
      setScenarios(d.scenarios);
      if (d.scenarios.length > 0) setSelectedScenario(d.scenarios[0].id);
    });
    fetchStates().then((d) => {
      setStates(d.states);
      if (d.states.length > 0) setSelectedState(d.states[0]);
    });
  }, []);

  const selectedDef = scenarios.find((s) => s.id === selectedScenario);

  function handleView() {
    if (selectedScenario && selectedState) {
      router.push(
        `/view?scenario=${encodeURIComponent(selectedScenario)}&state=${encodeURIComponent(selectedState)}`
      );
    }
  }

  return (
    <main className="flex-1 flex items-center justify-center p-6">
      <div className="w-full max-w-lg space-y-8">
        <div className="text-center space-y-2">
          <h1 className="text-2xl font-bold tracking-tight">
            EEE Model Dashboard
          </h1>
          <p className="text-sm text-gray-500">
            Select a scenario and state to view projections
          </p>
        </div>

        <div className="space-y-5">
          <div className="space-y-2">
            <label htmlFor="scenario" className="block text-sm font-medium">
              Intervention Scenario
            </label>
            <select
              id="scenario"
              value={selectedScenario}
              onChange={(e) => setSelectedScenario(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm bg-white text-gray-900"
            >
              {scenarios.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
            {selectedDef && (
              <p className="text-xs text-gray-400">{selectedDef.description}</p>
            )}
          </div>

          <div className="space-y-2">
            <label htmlFor="state" className="block text-sm font-medium">
              State
            </label>
            <select
              id="state"
              value={selectedState}
              onChange={(e) => setSelectedState(e.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm bg-white text-gray-900"
            >
              {states.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={handleView}
            disabled={!selectedScenario || !selectedState}
            className="w-full rounded-md bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            View Results
          </button>
        </div>
      </div>
    </main>
  );
}
