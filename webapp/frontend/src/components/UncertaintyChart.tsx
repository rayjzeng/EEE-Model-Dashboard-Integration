"use client";

import dynamic from "next/dynamic";
import type { Data, Layout } from "plotly.js";
import type { QuantileBand, ObservedSeries } from "@/lib/types";

const Plot = dynamic(() => import("react-plotly.js"), { ssr: false });

interface Props {
  title: string;
  years: number[];
  forecastStartYear: number;
  baseline: QuantileBand;
  intervention: QuantileBand;
  observed?: ObservedSeries;
  yAxisFormat: "percent" | "count";
}

const BASELINE_COLOR = "rgb(156, 163, 175)";
const BASELINE_FILL = "rgba(156, 163, 175, 0.18)";
const INTERVENTION_COLOR = "rgb(59, 130, 246)";
const INTERVENTION_FILL = "rgba(59, 130, 246, 0.18)";
const OBSERVED_COLOR = "rgb(0, 0, 0)";
const FORECAST_COLOR = "rgba(219, 234, 254, 0.45)";

export default function UncertaintyChart({
  title,
  years,
  forecastStartYear,
  baseline,
  intervention,
  observed,
  yAxisFormat,
}: Props) {
  const traces: Data[] = [];

  // Baseline uncertainty band
  traces.push({
    x: [...years, ...years.toReversed()],
    y: [...baseline.q975, ...baseline.q025.toReversed()],
    fill: "toself",
    fillcolor: BASELINE_FILL,
    line: { color: "transparent" },
    showlegend: false,
    hoverinfo: "skip",
    type: "scatter",
  });

  // Baseline median
  traces.push({
    x: years,
    y: baseline.q50,
    mode: "lines",
    line: { color: BASELINE_COLOR, width: 2 },
    name: "Baseline",
    type: "scatter",
  });

  // Intervention uncertainty band
  traces.push({
    x: [...years, ...years.toReversed()],
    y: [...intervention.q975, ...intervention.q025.toReversed()],
    fill: "toself",
    fillcolor: INTERVENTION_FILL,
    line: { color: "transparent" },
    showlegend: false,
    hoverinfo: "skip",
    type: "scatter",
  });

  // Intervention median
  traces.push({
    x: years,
    y: intervention.q50,
    mode: "lines",
    line: { color: INTERVENTION_COLOR, width: 2 },
    name: "Intervention",
    type: "scatter",
  });

  // Observed data points
  if (observed && observed.years.length > 0) {
    traces.push({
      x: observed.years,
      y: observed.values,
      mode: "markers",
      marker: { color: OBSERVED_COLOR, size: 6 },
      name: "Observed",
      type: "scatter",
    });
  }

  const yRange =
    yAxisFormat === "percent" ? [0, 1] : undefined;
  const tickFormat =
    yAxisFormat === "percent" ? ".0%" : ",";

  const layout: Partial<Layout> = {
    title: { text: title, font: { size: 14 } },
    xaxis: {
      title: { text: "Year" },
      dtick: yAxisFormat === "percent" ? 4 : 5,
    },
    yaxis: {
      range: yRange,
      tickformat: tickFormat,
    },
    shapes: [
      {
        type: "rect",
        xref: "x",
        yref: "paper",
        x0: forecastStartYear,
        x1: years[years.length - 1],
        y0: 0,
        y1: 1,
        fillcolor: FORECAST_COLOR,
        line: { width: 0 },
        layer: "below",
      },
      {
        type: "line",
        xref: "x",
        yref: "paper",
        x0: forecastStartYear,
        x1: forecastStartYear,
        y0: 0,
        y1: 1,
        line: { color: "rgb(107, 114, 128)", width: 1.2, dash: "dot" },
      },
    ],
    legend: {
      orientation: "h",
      y: -0.2,
      x: 0.5,
      xanchor: "center",
    },
    margin: { t: 40, r: 20, b: 60, l: 60 },
    autosize: true,
  };

  return (
    <Plot
      data={traces}
      layout={layout}
      config={{ responsive: true, displayModeBar: false }}
      useResizeHandler
      className="w-full"
      style={{ height: 300 }}
    />
  );
}
