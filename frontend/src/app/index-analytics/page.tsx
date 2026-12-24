'use client';

import { useEffect, useState, useMemo } from 'react';
import { api } from '@/lib/api';
import {
  DataMode,
  NationalAggregateIndex,
  ElementaryRouteIndex,
  RouteWeight,
  RouteWeightsResponse,
} from '@/types';
import { StateBoundary } from '@/components/StateBoundary';
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from 'recharts';
import { BarChart3, Scale, Info } from 'lucide-react';
import { clsx } from 'clsx';

const BOOKING_HORIZONS = ['T+1', 'T+7', 'T+15', 'T+30', 'T+45'];
const ROUTE_COLORS = ['#06b6d4', '#f59e0b', '#a78bfa', '#34d399', '#fb7185', '#60a5fa', '#f97316', '#c084fc', '#4ade80'];

export default function IndexAnalyticsPage() {
  const [jevonsIndices, setJevonsIndices] = useState<NationalAggregateIndex[]>([]);
  const [youngIndices, setYoungIndices] = useState<NationalAggregateIndex[]>([]);
  const [routeIndices, setRouteIndices] = useState<ElementaryRouteIndex[]>([]);
  const [routeWeights, setRouteWeights] = useState<RouteWeight[]>([]);
  const [weightStatus, setWeightStatus] = useState<RouteWeightsResponse | null>(null);
  const [dataMode, setDataMode] = useState<DataMode | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedHorizon, setSelectedHorizon] = useState<string>('T+1');

  const loadData = async () => {
    try {
      setLoading(true);
      setError(null);
      const summary = await api.getHorizonSummary();
      const mode = summary.data_mode ?? undefined;
      const [jev, yng, rts, weights] = await Promise.all([
        api.getNationalIndices(undefined, mode, 'JEVONS'),
        api.getNationalIndices(undefined, mode, 'YOUNG_MODIFIED_LASPEYRES'),
        api.getRouteIndices(undefined, mode),
        api.getRouteWeights(),
      ]);
      setJevonsIndices(jev);
      setYoungIndices(yng);
      setRouteIndices(rts);
      setRouteWeights(weights.routes);
      setWeightStatus(weights);
      setDataMode(summary.data_mode);
    } catch (err: any) {
      setError(err.message || 'Failed to load index analytics data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  // Merge Jevons and Young indices for chart comparison
  const chartData = useMemo(() => {
    const filteredJev = jevonsIndices.filter(i => i.booking_horizon === selectedHorizon);
    const filteredYng = youngIndices.filter(i => i.booking_horizon === selectedHorizon);

    const dates = Array.from(new Set([
      ...filteredJev.map(i => i.calculation_date),
      ...filteredYng.map(i => i.calculation_date)
    ])).sort();

    return dates.map(d => {
      const jMatch = filteredJev.find(i => i.calculation_date === d);
      const yMatch = filteredYng.find(i => i.calculation_date === d);
      return {
        date: d,
        jevons: jMatch ? parseFloat(jMatch.index_value.toString()) : null,
        young: yMatch ? parseFloat(yMatch.index_value.toString()) : null,
      };
    });
  }, [jevonsIndices, youngIndices, selectedHorizon]);

  const activeRouteIndices = useMemo(
    () => routeIndices.filter(index =>
      index.data_mode === dataMode
      && index.booking_horizon === selectedHorizon
      && index.methodology === 'JEVONS',
    ),
    [routeIndices, dataMode, selectedHorizon],
  );
  const routeIds = useMemo(
    () => Array.from(new Set(activeRouteIndices.map(index => index.route_id))).sort(),
    [activeRouteIndices],
  );
  const routeChartData = useMemo(() => {
    const dates = Array.from(new Set(activeRouteIndices.map(index => index.calculation_date))).sort();
    return dates.map(date => {
      const row: Record<string, string | number | null> = { date };
      routeIds.forEach(routeId => {
        const index = activeRouteIndices.find(
          item => item.route_id === routeId && item.calculation_date === date,
        );
        row[routeId] = index ? Number(index.index_value) : null;
      });
      return row;
    });
  }, [activeRouteIndices, routeIds]);
  const latestRouteRows = useMemo(
    () => routeIds.map(routeId => {
      const history = activeRouteIndices
        .filter(index => index.route_id === routeId)
        .sort((left, right) => left.calculation_date.localeCompare(right.calculation_date));
      return history[history.length - 1];
    }).filter((index): index is ElementaryRouteIndex => Boolean(index)),
    [activeRouteIndices, routeIds],
  );
  const latestJevonsHistory = jevonsIndices
    .filter(index => index.booking_horizon === selectedHorizon)
    .sort((left, right) => left.calculation_date.localeCompare(right.calculation_date));
  const latestYoungHistory = youngIndices
    .filter(index => index.booking_horizon === selectedHorizon)
    .sort((left, right) => left.calculation_date.localeCompare(right.calculation_date));
  const latestJevons = latestJevonsHistory[latestJevonsHistory.length - 1];
  const latestYoung = latestYoungHistory[latestYoungHistory.length - 1];
  const officialWeightsAvailable = weightStatus?.official_weights_available === true;
  const latestNationalJevons = officialWeightsAvailable ? latestJevons : undefined;
  const latestNationalYoung = officialWeightsAvailable ? latestYoung : undefined;
  const nationalUnavailableReason = weightStatus?.reason
    ?? 'National weighted aggregation requires an auditable official DGCA route-weight source.';

  return (
    <div className="min-h-[calc(100vh-5rem)] p-6 flex flex-col gap-6 max-w-[1600px] mx-auto w-full fade-in">
      <header className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <h2 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase mb-1">Methodological Analytics</h2>
          <h1 className="text-3xl font-bold tracking-tight text-soft-white flex items-center gap-3">
            <BarChart3 className="w-8 h-8 text-electric-cyan" /> Index Aggregation Engine
          </h1>
        </div>

        {/* Horizon Filter Tabs */}
        <div className="flex bg-card border border-border p-1 rounded-lg">
          {BOOKING_HORIZONS.map(h => (
            <button
              key={h}
              onClick={() => setSelectedHorizon(h)}
              className={clsx(
                'px-4 py-1.5 text-xs font-mono rounded-md transition-all',
                selectedHorizon === h
                  ? 'bg-electric-cyan/20 border border-electric-cyan/40 text-electric-cyan font-bold shadow-sm'
                  : 'text-muted-silver hover:text-soft-white'
              )}
            >
              {h}
            </button>
          ))}
        </div>
      </header>

      <StateBoundary
        loading={loading}
        error={error}
        onRetry={loadData}
        isEmpty={!loading && jevonsIndices.length === 0 && routeIndices.length === 0}
      >
        {!officialWeightsAvailable && (
          <div className="p-4 rounded-lg bg-surface border border-amber-400/30 flex items-start gap-3">
            <Info className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
            <p className="text-sm text-muted-silver">
              <span className="text-amber-400 font-bold">NATIONAL WEIGHTED AGGREGATION UNAVAILABLE.</span>{' '}
              {nationalUnavailableReason} Elementary route indices below remain available and are not national indices.
            </p>
          </div>
        )}

        {/* KPI Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="p-5 bg-card border border-border rounded-xl">
            <span className="text-[10px] uppercase tracking-widest text-muted-silver block mb-1">Tier 2 Jevons Aggregate</span>
            <span className="text-3xl font-mono text-electric-cyan font-bold">
              {!officialWeightsAvailable
                ? 'UNAVAILABLE'
                : latestNationalJevons
                  ? parseFloat(latestNationalJevons.index_value.toString()).toFixed(2)
                  : 'NO DATA'}
            </span>
            <span className="text-xs text-muted-silver block mt-1">National Jevons (T={selectedHorizon})</span>
          </div>

          <div className="p-5 bg-card border border-border rounded-xl">
            <span className="text-[10px] uppercase tracking-widest text-muted-silver block mb-1">Tier 2 Young / Laspeyres</span>
            <span className="text-3xl font-mono text-amber-400 font-bold">
              {!officialWeightsAvailable
                ? 'UNAVAILABLE'
                : latestNationalYoung
                  ? parseFloat(latestNationalYoung.index_value.toString()).toFixed(2)
                  : 'NO DATA'}
            </span>
            <span className="text-xs text-muted-silver block mt-1">National weighted index (T={selectedHorizon})</span>
          </div>

          <div className="p-5 bg-card border border-border rounded-xl">
            <span className="text-[10px] uppercase tracking-widest text-muted-silver block mb-1">Routes with Elementary Indices</span>
            <span className="text-3xl font-mono text-soft-white font-bold">
              {routeIds.length}
            </span>
            <span className="text-xs text-muted-silver block mt-1">Actual route rows for {selectedHorizon}</span>
          </div>

          <div className="p-5 bg-card border border-border rounded-xl">
            <span className="text-[10px] uppercase tracking-widest text-muted-silver block mb-1">National Coverage</span>
            <span className="text-3xl font-mono text-emerald-400 font-bold">
              {!officialWeightsAvailable
                ? 'UNAVAILABLE'
                : latestNationalJevons
                  ? `${latestNationalJevons.coverage_pct}%`
                  : 'NO DATA'}
            </span>
            <span className="text-xs text-muted-silver block mt-1">Requires official national aggregation</span>
          </div>
        </div>

        <div className="p-6 bg-card border border-border rounded-xl">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase">
                National Aggregate Comparison ({selectedHorizon})
              </h3>
              <p className="text-xs text-muted-silver mt-1">
                Officially weighted series only; base period {latestNationalJevons?.base_date ?? 'NO DATA'}
              </p>
            </div>
          </div>

          <div className="h-[300px] w-full">
            {!officialWeightsAvailable ? (
              <div className="h-full flex flex-col items-center justify-center text-center text-muted-silver gap-2">
                <span className="text-amber-400 font-mono font-bold">NATIONAL SERIES UNAVAILABLE</span>
                <span className="text-sm">{nationalUnavailableReason}</span>
              </div>
            ) : chartData.length === 0 ? (
              <div className="h-full flex items-center justify-center text-muted-silver">
                No national aggregate observations are available for this horizon.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 10, right: 20, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                  <YAxis domain={['auto', 'auto']} stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#18181b', borderColor: '#27272a', borderRadius: '8px', color: '#f8fafc' }}
                    labelStyle={{ color: '#94a3b8', fontSize: '12px' }}
                  />
                  <Legend />
                  <Line type="monotone" dataKey="jevons" name="National Jevons" stroke="#06b6d4" strokeWidth={2.5} dot={{ r: 4, fill: '#06b6d4' }} />
                  <Line type="monotone" dataKey="young" name="National Young / Laspeyres" stroke="#f59e0b" strokeWidth={2.5} strokeDasharray="4 4" dot={{ r: 4, fill: '#f59e0b' }} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="p-6 bg-card border border-border rounded-xl">
          <div className="flex items-center justify-between mb-6">
            <div>
              <h3 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase">
                Elementary Route Index Trends ({selectedHorizon})
              </h3>
              <p className="text-xs text-muted-silver mt-1">
                Route-level Jevons indices · {dataMode ?? 'No active data mode'} · not a national aggregate
              </p>
            </div>
            <span className="text-xs font-mono text-electric-cyan">{routeIds.length} routes</span>
          </div>
          {routeChartData.length === 0 ? (
            <div className="h-[300px] flex items-center justify-center text-muted-silver">
              No elementary route indices are available for {selectedHorizon}.
            </div>
          ) : (
            <div className="h-[380px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={routeChartData} margin={{ top: 10, right: 20, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                  <YAxis domain={['auto', 'auto']} stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#18181b', borderColor: '#27272a', borderRadius: '8px', color: '#f8fafc' }}
                    labelStyle={{ color: '#94a3b8', fontSize: '12px' }}
                  />
                  <Legend />
                  {routeIds.map((routeId, index) => (
                    <Line
                      key={routeId}
                      type="monotone"
                      dataKey={routeId}
                      name={routeId}
                      stroke={ROUTE_COLORS[index % ROUTE_COLORS.length]}
                      strokeWidth={2}
                      dot={{ r: 2 }}
                      connectNulls={false}
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="overflow-x-auto mt-6">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-border text-muted-silver">
                  <th className="py-2 pr-4 uppercase">Route</th>
                  <th className="py-2 pr-4 uppercase">Latest Elementary Index</th>
                  <th className="py-2 uppercase">Calculation Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {latestRouteRows.map(index => (
                  <tr key={`${index.route_id}-${index.calculation_date}`} className="text-soft-white">
                    <td className="py-3 pr-4 font-bold text-electric-cyan">{index.route_id}</td>
                    <td className="py-3 pr-4">{Number(index.index_value).toFixed(2)}</td>
                    <td className="py-3">{index.calculation_date}</td>
                  </tr>
                ))}
                {latestRouteRows.length === 0 && (
                  <tr><td colSpan={3} className="py-5 text-center text-muted-silver">No route indices for this horizon.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Configured route basket remains separate from national aggregation. */}
        <div className="p-6 bg-card border border-border rounded-xl">
          <div className="flex items-center gap-2 mb-4">
            <Scale className="w-5 h-5 text-electric-cyan" />
            <h3 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase">
              Configured Route Reference Weights
            </h3>
          </div>

          <div className="mb-4 p-4 rounded-lg bg-surface border border-border flex items-start gap-3">
            <Info className="w-5 h-5 text-electric-cyan flex-shrink-0 mt-0.5" />
            <p className="text-xs text-muted-silver leading-relaxed">
              <span className="text-soft-white font-bold">
                {weightStatus?.official_weights_available ? 'VERIFIED SOURCE:' : 'WEIGHTS UNAVAILABLE:'}
              </span>{' '}
              {weightStatus?.reason ??
                'Route weights are not approved for national aggregation until an auditable official DGCA source is configured.'}{' '}
              Stored values are not household expenditure shares or an official statistical series.
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-border text-muted-silver">
                  <th className="pb-3 uppercase">Corridor Code</th>
                  <th className="pb-3 uppercase">Corridor Region</th>
                  <th className="pb-3 uppercase">Reference Weight</th>
                  <th className="pb-3 uppercase">Normalized Share</th>
                  <th className="pb-3 uppercase">Passenger Volume</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {routeWeights.map((route) => (
                  <tr key={route.route_id} className="text-soft-white hover:bg-white/5 transition-colors">
                    <td className="py-3 font-bold text-electric-cyan">{route.route_id}</td>
                    <td className="py-3">{route.corridor_region}</td>
                    <td className="py-3 font-bold">{route.reference_weight}</td>
                    <td className="py-3 text-muted-silver">
                      {!officialWeightsAvailable || route.normalized_weight_pct == null
                        ? 'UNAVAILABLE'
                        : `${parseFloat(route.normalized_weight_pct).toFixed(2)}%`}
                    </td>
                    <td className="py-3 text-muted-silver">{route.passenger_volume > 0 ? route.passenger_volume.toLocaleString() : 'NO DATA'}</td>
                  </tr>
                ))}
                {routeWeights.length === 0 && (
                  <tr><td colSpan={5} className="py-6 text-center text-muted-silver">No route weights are available from the database.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </StateBoundary>
    </div>
  );
}
