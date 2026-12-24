'use client';

import { useEffect, useState, useMemo } from 'react';
import { api } from '@/lib/api';
import {
  ElementaryRouteIndex,
  HorizonSummaryResponse,
  NationalAggregateIndex,
  RouteWeightsResponse,
} from '@/types';
import { StateBoundary } from '@/components/StateBoundary';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Clock, Info } from 'lucide-react';
import { clsx } from 'clsx';

export default function BookingHorizonPage() {
  const [indices, setIndices] = useState<NationalAggregateIndex[]>([]);
  const [routeIndices, setRouteIndices] = useState<ElementaryRouteIndex[]>([]);
  const [weightStatus, setWeightStatus] = useState<RouteWeightsResponse | null>(null);
  const [horizonSummary, setHorizonSummary] = useState<HorizonSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedHorizon, setSelectedHorizon] = useState<string | null>(null);
  const [selectedRoute, setSelectedRoute] = useState<string | null>(null);

  const loadData = async () => {
    try {
      setLoading(true);
      setError(null);
      const summary = await api.getHorizonSummary();
      const mode = summary.data_mode ?? undefined;
      const [nationalData, elementaryData, weights] = await Promise.all([
        api.getNationalIndices(undefined, mode, 'JEVONS'),
        api.getRouteIndices(undefined, mode),
        api.getRouteWeights(),
      ]);
      setHorizonSummary(summary);
      setIndices(nationalData.filter(index => index.methodology === 'JEVONS'));
      setRouteIndices(elementaryData);
      setWeightStatus(weights);
    } catch (err: any) {
      setError(err.message || 'Failed to load horizon data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const horizons = useMemo(() => horizonSummary?.horizons ?? [], [horizonSummary]);
  const availableHorizons = useMemo(() => horizons.map(item => item.horizon), [horizons]);
  const activeRouteIndices = useMemo(
    () => routeIndices.filter(index => index.data_mode === horizonSummary?.data_mode),
    [routeIndices, horizonSummary],
  );

  useEffect(() => {
    if (availableHorizons.length > 0 && !selectedHorizon) {
      setSelectedHorizon(availableHorizons[0]);
    }
  }, [availableHorizons, selectedHorizon]);

  const availableRoutes = useMemo(
    () => Array.from(new Set(
      activeRouteIndices
        .filter(index => index.booking_horizon === selectedHorizon)
        .map(index => index.route_id),
    )).sort(),
    [activeRouteIndices, selectedHorizon],
  );

  useEffect(() => {
    if (availableRoutes.length > 0 && (!selectedRoute || !availableRoutes.includes(selectedRoute))) {
      setSelectedRoute(availableRoutes[0]);
    }
  }, [availableRoutes, selectedRoute]);

  const selectedRouteHistory = useMemo(
    () => activeRouteIndices
      .filter(index => index.booking_horizon === selectedHorizon && index.route_id === selectedRoute)
      .sort((left, right) => left.calculation_date.localeCompare(right.calculation_date)),
    [activeRouteIndices, selectedHorizon, selectedRoute],
  );
  const selectedNationalHistory = indices
    .filter(index => index.booking_horizon === selectedHorizon)
    .sort((left, right) => left.calculation_date.localeCompare(right.calculation_date));
  const selectedNationalIndex = selectedNationalHistory[selectedNationalHistory.length - 1];
  const officialWeightsAvailable = weightStatus?.official_weights_available === true;

  return (
    <div className="min-h-[calc(100vh-5rem)] p-6 flex flex-col gap-6 max-w-[1600px] mx-auto w-full fade-in">
      <header className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-border pb-6">
        <div>
          <h2 className="text-xs font-semibold text-muted-silver tracking-[0.2em] uppercase mb-1">Temporal Analysis</h2>
          <h1 className="text-3xl font-bold tracking-tight text-soft-white flex items-center gap-3">
            <Clock className="w-8 h-8 text-amber-400" /> Booking Horizon Index Trends
          </h1>
        </div>
      </header>

      <StateBoundary loading={loading} error={error} onRetry={loadData}>
        <div className="flex flex-col gap-6">
          <section className="bg-card border border-border rounded-xl p-5 flex items-start gap-3">
            <Info className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
            <div>
              <h3 className="text-xs font-semibold text-amber-400 tracking-[0.15em] uppercase">
                National weighted index: {officialWeightsAvailable ? 'CHECKING DATA' : 'UNAVAILABLE'}
              </h3>
              <p className="text-sm text-muted-silver mt-2">
                {officialWeightsAvailable
                  ? selectedNationalIndex
                    ? `Latest official aggregate for ${selectedHorizon}: ${selectedNationalIndex.index_value}.`
                    : `No national aggregate is available for ${selectedHorizon}.`
                  : weightStatus?.reason ?? horizonSummary?.national_aggregation_reason ??
                    'No auditable official DGCA route-weight source and approved weight map are configured.'}
              </p>
              <p className="text-xs text-muted-silver mt-1">
                Elementary route indices below are route-level measures, not national indices.
              </p>
            </div>
          </section>

          <section className="bg-card border border-border rounded-xl p-6">
            <h3 className="text-xs font-semibold text-muted tracking-[0.2em] uppercase mb-5">
              Horizon Availability — {horizonSummary?.data_mode ?? 'NO ACTIVE DATA MODE'}
            </h3>
            <div className="flex items-center w-full relative mb-6">
              <div className="absolute top-1/2 left-0 w-full h-px bg-border -z-10" />
              {horizons.map(item => {
                const routeAvailable = item.index_observation_count > 0;
                const nationalAvailable = item.national_availability_state === 'AVAILABLE';
                return (
                  <div key={item.horizon} className="flex-1 flex justify-center relative">
                    <button
                      onClick={() => setSelectedHorizon(item.horizon)}
                      aria-pressed={selectedHorizon === item.horizon}
                      className="flex flex-col items-center gap-2 group outline-none"
                    >
                      <span className={clsx(
                        'w-4 h-4 rounded-full border-2 transition-all duration-300',
                        selectedHorizon === item.horizon
                          ? 'bg-warning border-warning shadow-[0_0_12px_rgba(245,158,11,0.8)] scale-125'
                          : 'bg-background border-border group-hover:border-warning/50',
                      )} />
                      <span className={clsx(
                        'text-xs font-mono transition-colors mt-2',
                        selectedHorizon === item.horizon
                          ? 'text-warning font-bold'
                          : 'text-muted group-hover:text-white',
                      )}>
                        {item.horizon}
                      </span>
                      <span className="text-[9px] font-mono text-muted">
                        ROUTE {routeAvailable ? 'AVAILABLE' : 'NO DATA'}
                      </span>
                      <span className="text-[9px] font-mono text-muted">
                        NATIONAL {nationalAvailable ? 'AVAILABLE' : 'UNAVAILABLE'}
                      </span>
                    </button>
                  </div>
                );
              })}
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-border text-muted-silver">
                    <th className="py-2 pr-4 uppercase">Horizon</th>
                    <th className="py-2 pr-4 uppercase">Observations</th>
                    <th className="py-2 pr-4 uppercase">Elementary Index Rows</th>
                    <th className="py-2 pr-4 uppercase">Routes</th>
                    <th className="py-2 uppercase">Historical Date Range</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {horizons.map(item => (
                    <tr key={item.horizon} className="text-soft-white">
                      <td className="py-3 pr-4 font-bold">{item.horizon}</td>
                      <td className="py-3 pr-4">{item.observation_count}</td>
                      <td className="py-3 pr-4">{item.index_observation_count}</td>
                      <td className="py-3 pr-4">{item.route_count}</td>
                      <td className="py-3">
                        {item.date_range.start ?? 'NO DATA'} – {item.date_range.end ?? 'NO DATA'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-4 gap-6">
            <div className="lg:col-span-1 bg-card border border-border rounded-xl p-6 flex flex-col gap-4">
              <div>
                <h3 className="text-xs font-semibold text-muted tracking-[0.15em] uppercase">
                  Elementary Route Index
                </h3>
                <p className="text-xs text-muted-silver mt-1">
                  {selectedHorizon} · {horizonSummary?.data_mode ?? 'NO MODE'}
                </p>
              </div>
              <label className="text-[10px] uppercase tracking-widest text-muted-silver">
                Route
                <select
                  aria-label="Select route"
                  value={selectedRoute ?? ''}
                  onChange={event => setSelectedRoute(event.target.value)}
                  disabled={availableRoutes.length === 0}
                  className="mt-2 w-full bg-background border border-border rounded-md px-3 py-2 text-sm text-soft-white"
                >
                  {availableRoutes.map(route => <option key={route} value={route}>{route}</option>)}
                </select>
              </label>
              {selectedRouteHistory.length > 0 ? (
                <>
                  <div>
                    <span className="text-[10px] uppercase tracking-widest text-muted">Latest route index</span>
                    <p className="text-3xl font-mono text-white font-bold">
                      {selectedRouteHistory[selectedRouteHistory.length - 1].index_value}
                    </p>
                  </div>
                  <p className="text-xs text-muted-silver">
                    {selectedRouteHistory.length} actual elementary records · {selectedRouteHistory[0].calculation_date}
                    {' – '}{selectedRouteHistory[selectedRouteHistory.length - 1].calculation_date}
                  </p>
                </>
              ) : (
                <p className="text-sm text-muted-silver">No elementary route index exists for this selection.</p>
              )}
            </div>

            <div className="lg:col-span-3 bg-card border border-border rounded-xl p-6">
              <h3 className="text-xs font-semibold text-muted tracking-[0.2em] uppercase mb-6">
                {selectedRoute ? `${selectedRoute} Elementary Index History` : 'Elementary Route Index History'}
              </h3>
              <div className="h-[360px] w-full">
                {selectedRouteHistory.length === 0 ? (
                  <div className="h-full flex items-center justify-center text-muted font-mono text-sm">
                    No route-level index data for this horizon.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={selectedRouteHistory.map(index => ({
                        date: index.calculation_date,
                        value: Number(index.index_value),
                      }))}
                      margin={{ top: 10, right: 20, left: -10, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                      <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                      <YAxis domain={['auto', 'auto']} stroke="#94a3b8" fontSize={10} tickLine={false} axisLine={false} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#18181b', borderColor: '#27272a', borderRadius: '8px', color: '#f8fafc' }}
                        labelStyle={{ color: '#94a3b8', fontSize: '12px' }}
                        formatter={value => [
                          typeof value === 'number' ? value.toFixed(2) : String(value ?? 'NO DATA'),
                          'Elementary route index',
                        ]}
                      />
                      <Line
                        type="monotone"
                        dataKey="value"
                        name={`${selectedRoute} route index`}
                        stroke="#f59e0b"
                        strokeWidth={2.5}
                        dot={{ r: 4, fill: '#f59e0b' }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                )}
              </div>
            </div>
          </section>
        </div>
      </StateBoundary>
    </div>
  );
}
