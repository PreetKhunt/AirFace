'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Info,
  LineChart as ChartIcon,
} from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { StateBoundary } from '@/components/StateBoundary';
import { api } from '@/lib/api';
import { BacktestRun, ElementaryRouteIndex, RouteWeightsResponse } from '@/types';

const REFERENCE_SOURCE = 'DEMO SYNTHETIC BENCHMARK';
const DEMO_ROUTE_ID = 'DEL-BOM';
const DEMO_HORIZON = 'T+1';
const DEMO_METHODOLOGY = 'JEVONS';

const REFERENCE_DISCLOSURE =
  'The bundled MOCK_BASELINE is a synthetic reference series, not DGCA/MoSPI/NSO data. This prototype benchmark is limited to one synthetic route (DEL-BOM), T+1, and JEVONS. It does not validate national aggregation or production airfare accuracy.';

function messageFrom(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function displayMetric(value: string | null, suffix = ''): string {
  return value === null ? '—' : `${value}${suffix}`;
}

export default function BacktestPage() {
  const [runs, setRuns] = useState<BacktestRun[]>([]);
  const [routeIndices, setRouteIndices] = useState<ElementaryRouteIndex[]>([]);
  const [weightStatus, setWeightStatus] = useState<RouteWeightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [weightError, setWeightError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    setRouteError(null);
    setWeightError(null);

    const [runResult, routeResult, weightResult] = await Promise.allSettled([
      api.getBacktestResults('SYNTHETIC'),
      api.getRouteIndices(undefined, 'SYNTHETIC', DEMO_HORIZON),
      api.getRouteWeights(),
    ]);

    if (runResult.status === 'fulfilled') {
      setRuns(
        runResult.value.sort(
          (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        ),
      );
    } else {
      setRuns([]);
      setError(messageFrom(runResult.reason, 'Failed to load synthetic backtest results.'));
    }

    if (routeResult.status === 'fulfilled') {
      setRouteIndices(routeResult.value);
    } else {
      setRouteIndices([]);
      setRouteError(messageFrom(routeResult.reason, 'Route index history is unavailable.'));
    }

    if (weightResult.status === 'fulfilled') {
      setWeightStatus(weightResult.value);
    } else {
      setWeightStatus(null);
      setWeightError(messageFrom(weightResult.reason, 'Route-weight status is unavailable.'));
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const latestRun = useMemo(
    () =>
      runs.find(
        run =>
          run.reference_source === REFERENCE_SOURCE &&
          run.data_mode === 'SYNTHETIC' &&
          run.route_id === DEMO_ROUTE_ID &&
          run.booking_horizon === DEMO_HORIZON &&
          run.methodology === DEMO_METHODOLOGY,
      ) ?? null,
    [runs],
  );
  const validationComplete = latestRun?.status === 'VALIDATED';
  const routeId = latestRun?.route_id ?? DEMO_ROUTE_ID;
  const chartData = useMemo(
    () =>
      routeIndices
        .filter(
          index =>
            index.route_id === routeId &&
            index.booking_horizon === DEMO_HORIZON &&
            index.methodology === DEMO_METHODOLOGY &&
            index.data_mode === 'SYNTHETIC' &&
            (!latestRun ||
              (index.calculation_date >= latestRun.start_date &&
                index.calculation_date <= latestRun.end_date)),
        )
        .sort((a, b) => a.calculation_date.localeCompare(b.calculation_date))
        .flatMap(index => {
          const value = Number(index.index_value);
          return Number.isFinite(value)
            ? [{ date: index.calculation_date, index: value }]
            : [];
        }),
    [latestRun, routeId, routeIndices],
  );
  const metricsAvailable = validationComplete === true;

  return (
    <div className="min-h-[calc(100vh-5rem)] p-6 flex flex-col gap-6 max-w-[1600px] mx-auto w-full fade-in">
      <header className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <h2 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase mb-1">
            Index Validation
          </h2>
          <h1 className="text-3xl font-bold tracking-tight text-soft-white flex items-center gap-3">
            <ChartIcon className="w-8 h-8 text-accent" /> Prototype Reference Validation
          </h1>
        </div>
      </header>

      <StateBoundary loading={loading} error={error} onRetry={() => void loadData()}>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <section className="lg:col-span-3 grid grid-cols-2 md:grid-cols-5 gap-4 p-4 bg-card border border-border rounded-xl">
            <MetadataItem
              label="Reference Source"
              value={latestRun?.reference_source ?? 'MOCK_BASELINE · configured'}
            />
            <MetadataItem label="Reference Type" value="DEMO SYNTHETIC" accent />
            <MetadataItem label="Data Mode" value={latestRun?.data_mode ?? 'SYNTHETIC'} />
            <MetadataItem
              label="Scope"
              value={`${latestRun?.route_id ?? DEMO_ROUTE_ID} · ${DEMO_HORIZON}`}
            />
            <MetadataItem
              label="Window / Matched"
              value={
                latestRun
                  ? `${latestRun.start_date} → ${latestRun.end_date} · ${latestRun.match_count}/${latestRun.sample_count}`
                  : 'NOT RUN'
              }
            />
          </section>

          <section className="lg:col-span-3 border-l-2 border-warning bg-warning/5 px-5 py-4">
            <div className="text-xs font-bold tracking-[0.2em] text-warning uppercase mb-2">
              Validation Provenance Disclosure
            </div>
            <p className="text-sm text-muted leading-relaxed">{REFERENCE_DISCLOSURE}</p>
            <p className="text-sm text-muted leading-relaxed mt-2">
              Route-level comparison is independent of national route weights. National weighted
              aggregation remains unavailable unless the weight status below reports verified
              official weights; no equal-weight or fabricated national result is substituted.
            </p>
          </section>

          {!latestRun ? (
            <section className="lg:col-span-3 bg-card border border-border rounded-xl p-6 flex gap-4 items-start">
              <AlertTriangle className="w-8 h-8 text-warning shrink-0" />
              <div>
                <h2 className="text-lg font-bold text-white">NOT RUN · REFERENCE UNAVAILABLE</h2>
                <p className="text-sm text-muted mt-2">
                  No persisted DEMO SYNTHETIC / ROUTE-LEVEL backtest run is available. The
                  version-controlled mock baseline is present, but no validation metrics are
                  reported until a real backtest run has been stored. Official external reference
                  data is unavailable.
                </p>
              </div>
            </section>
          ) : validationComplete ? (
            <section className="lg:col-span-3 border-l-2 border-accent bg-accent/5 px-5 py-4">
              <div className="text-xs font-bold tracking-[0.2em] text-accent uppercase">
                DEMO SYNTHETIC / ROUTE-LEVEL Validation Complete
              </div>
              <p className="text-sm text-muted mt-2">
                Metrics below come from the persisted {latestRun.route_id} elementary route
                backtest. They are not national indices or official benchmark accuracy.
              </p>
            </section>
          ) : (
            <section className="lg:col-span-3 bg-card border border-border rounded-xl p-6 flex gap-4 items-start">
              <AlertTriangle className="w-8 h-8 text-warning shrink-0" />
              <div>
                <h2 className="text-lg font-bold text-white">
                  {latestRun.status.replace(/_/g, ' ')}
                </h2>
                <p className="text-sm text-muted mt-2">
                  The persisted run matched {latestRun.match_count} of {latestRun.sample_count}{' '}
                  reference dates. Metrics remain unavailable because the backend validation
                  status is not VALIDATED.
                </p>
              </div>
            </section>
          )}

          <section className="lg:col-span-3 grid grid-cols-2 md:grid-cols-5 gap-4">
            <MetricCard
              title="MAPE"
              value={metricsAvailable ? displayMetric(latestRun?.mape ?? null, '%') : '—'}
              description="Mean absolute percentage error"
            />
            <MetricCard
              title="RMSE"
              value={metricsAvailable ? displayMetric(latestRun?.rmse ?? null) : '—'}
              description="Index points"
            />
            <MetricCard
              title="Pearson r"
              value={metricsAvailable ? displayMetric(latestRun?.pearson_r ?? null) : '—'}
              description="Linear correlation"
            />
            <MetricCard
              title="Mean Bias"
              value={metricsAvailable ? displayMetric(latestRun?.mean_bias_pct ?? null, '%') : '—'}
              description="Percentage bias"
            />
            <MetricCard
              title="Directional Accuracy"
              value={
                metricsAvailable
                  ? displayMetric(latestRun?.directional_accuracy ?? null, '%')
                  : '—'
              }
              description="Consecutive-day trend match"
            />
          </section>

          <section className="lg:col-span-1 p-6 bg-card border border-border rounded-xl flex flex-col gap-6">
            <h3 className="text-xs font-semibold text-muted tracking-[0.2em] uppercase">
              Coverage & Matching
            </h3>
            <div className="space-y-4 font-mono text-sm">
              <CountRow label="Reference Samples" value={latestRun?.sample_count ?? null} />
              <CountRow label="Matched Pairs" value={latestRun?.match_count ?? null} accent />
              <CountRow
                label="Unmatched"
                value={
                  latestRun
                    ? latestRun.sample_count - latestRun.match_count
                    : null
                }
                warning
              />
            </div>
            <div className="mt-auto">
              <div className="flex justify-between items-end mb-2">
                <span className="text-[10px] uppercase tracking-widest text-muted">
                  Matching Rate
                </span>
                <span className="font-mono text-accent">
                  {latestRun ? `${latestRun.coverage_pct}%` : 'NOT RUN'}
                </span>
              </div>
              <div className="w-full h-1.5 bg-background rounded-full overflow-hidden">
                {latestRun && (
                  <div
                    className="h-full bg-accent"
                    style={{ width: `${latestRun.coverage_pct}%` }}
                  />
                )}
              </div>
            </div>
          </section>

          <section className="lg:col-span-2 p-6 bg-card border border-border rounded-xl">
            <div className="flex flex-wrap justify-between gap-3 mb-4">
              <div>
                <h3 className="text-xs font-semibold text-muted tracking-[0.2em] uppercase">
                  Elementary Route Index History
                </h3>
                <p className="text-sm text-accent font-mono mt-2">
                  {routeId} · {DEMO_HORIZON} · {DEMO_METHODOLOGY} · SYNTHETIC
                </p>
              </div>
              <span className="text-xs text-muted">Route series only · not a national index</span>
            </div>
            {routeError ? (
              <p className="h-64 flex items-center justify-center text-sm text-danger">
                Route history unavailable: {routeError}
              </p>
            ) : chartData.length > 0 ? (
              <>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" />
                      <XAxis dataKey="date" stroke="#9ca3af" minTickGap={24} />
                      <YAxis stroke="#9ca3af" domain={['auto', 'auto']} />
                      <Tooltip />
                      <Line
                        type="monotone"
                        dataKey="index"
                        name="Elementary route index"
                        stroke="#22d3ee"
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <p className="text-xs text-muted mt-3">
                  Plotted values are persisted elementary route indices. The reference series is
                  not exposed by the results API and is not synthesized in this chart.
                </p>
              </>
            ) : (
              <div className="h-64 flex items-center justify-center border border-dashed border-border rounded-lg text-sm text-muted text-center px-6">
                No persisted {routeId} {DEMO_HORIZON} route-index points are available to plot.
                No chart values are generated for an empty series.
              </div>
            )}
          </section>

          <section className="lg:col-span-3 grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="p-6 bg-surface border border-border rounded-xl">
              <Info className="w-8 h-8 text-accent mb-4" />
              <h3 className="text-sm font-bold text-white uppercase tracking-widest mb-3">
                Methodology & Scope
              </h3>
              <p className="text-sm text-muted leading-relaxed">
                The validation fixture has 31 synthetic fare observations for DEL-BOM. The
                MOCK_BASELINE contains 30 daily JEVONS reference points for T+1 from 2026-01-15
                through 2026-02-13. A route-specific backtest can match these dates without
                national weights. This one-route synthetic exercise is illustrative only; it is
                not an official statistical validation.
              </p>
            </div>
            <div className="p-6 bg-surface border border-border rounded-xl">
              <h3 className="text-sm font-bold text-white uppercase tracking-widest mb-3">
                National Aggregation Status
              </h3>
              {weightError ? (
                <p className="text-sm text-warning">Status unavailable: {weightError}</p>
              ) : weightStatus?.official_weights_available ? (
                <div>
                  <div className="flex items-center gap-2 text-sm text-accent font-bold">
                    <CheckCircle2 className="w-4 h-4" /> OFFICIAL WEIGHTS AVAILABLE
                  </div>
                  <p className="text-sm text-muted mt-2">
                    Source: {weightStatus.weight_source || 'Not reported by the API'}.
                  </p>
                </div>
              ) : (
                <div>
                  <div className="flex items-center gap-2 text-sm text-warning font-bold">
                    <AlertTriangle className="w-4 h-4" /> NATIONAL WEIGHTED AGGREGATION UNAVAILABLE
                  </div>
                  <p className="text-sm text-muted mt-2">
                    {weightStatus?.reason ||
                      'The API has not confirmed an auditable official DGCA route-weight set.'}
                  </p>
                  <p className="text-sm text-muted mt-2">
                    No national index, route share, or weighted benchmark value is inferred.
                  </p>
                </div>
              )}
            </div>
          </section>
        </div>
      </StateBoundary>
    </div>
  );
}

function MetadataItem({
  label,
  value,
  accent = false,
}: {
  label: string;
  value: string;
  accent?: boolean;
}) {
  return (
    <div className="min-w-0">
      <span className="text-[10px] uppercase tracking-widest text-muted block mb-1">{label}</span>
      <span className={`text-sm font-mono break-words ${accent ? 'text-accent' : 'text-white'}`}>
        {value}
      </span>
    </div>
  );
}

function MetricCard({
  title,
  value,
  description,
}: {
  title: string;
  value: string;
  description: string;
}) {
  return (
    <div className="bg-card border border-border rounded-xl p-5 flex flex-col">
      <h3 className="text-[10px] uppercase tracking-widest text-muted mb-4">{title}</h3>
      <div className="text-3xl font-mono font-bold text-accent mb-1" data-testid={`metric-${title}`}>
        {value}
      </div>
      <div className="text-[10px] uppercase text-muted tracking-wide">{description}</div>
    </div>
  );
}

function CountRow({
  label,
  value,
  accent = false,
  warning = false,
}: {
  label: string;
  value: number | null;
  accent?: boolean;
  warning?: boolean;
}) {
  const valueColor = accent ? 'text-accent' : warning ? 'text-warning' : 'text-white';
  return (
    <div className="flex justify-between border-b border-border pb-2">
      <span className="text-muted">{label}</span>
      <span className={valueColor}>{value === null ? '—' : value}</span>
    </div>
  );
}
