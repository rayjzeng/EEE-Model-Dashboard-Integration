export interface QuantileBand {
  q025: number[];
  q50: number[];
  q975: number[];
}

export interface ObservedSeries {
  years: number[];
  values: number[];
}

export interface SemSection {
  variables: string[];
  labels: Record<string, string>;
  years: number[];
  forecast_start_year: number;
  baseline: Record<string, QuantileBand>;
  intervention: Record<string, QuantileBand>;
  observed: Record<string, ObservedSeries>;
}

export interface CdcSection {
  variables: string[];
  labels: Record<string, string>;
  years: number[];
  forecast_start_year: number;
  baseline: Record<string, QuantileBand>;
  intervention: Record<string, QuantileBand>;
  observed: Record<string, ObservedSeries>;
}

export interface ResultData {
  scenario_id: string;
  state: string;
  sem: SemSection;
  cdc: CdcSection;
}

export interface ScenarioDef {
  id: string;
  label: string;
  description: string;
  state_interventions: string[];
  relationship_interventions: string[];
}

export interface ScenariosResponse {
  scenarios: ScenarioDef[];
}

export interface StatesResponse {
  states: string[];
}

export interface MetadataResponse {
  sem_variables: string[];
  sem_labels: Record<string, string>;
  cdc_variables: string[];
  cdc_labels: Record<string, string>;
  cdc_year_range: [number, number];
  sem_year_range: [number, number];
  n_samples: number;
  interventions: {
    state: Record<string, { label: string; variable: string; delta: number }>;
    relationship: Record<
      string,
      { from: string; to: string; delta: number }
    >;
  };
}
