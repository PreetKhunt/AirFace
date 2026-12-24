import { render, screen, waitFor, within } from '@testing-library/react';
import BookingHorizonPage from '@/app/booking-horizon/page';
import IndexAnalyticsPage from '@/app/index-analytics/page';
import { api } from '@/lib/api';
import { ElementaryRouteIndex, HorizonSummaryResponse, RouteWeightsResponse } from '@/types';

jest.mock('@/lib/api', () => ({
  api: {
    getHorizonSummary: jest.fn(),
    getNationalIndices: jest.fn(),
    getRouteIndices: jest.fn(),
    getRouteWeights: jest.fn(),
  },
}));

jest.mock('recharts', () => {
  const Container = ({ children }: { children: React.ReactNode }) => <div>{children}</div>;
  const Nothing = () => null;
  return {
    ResponsiveContainer: Container,
    LineChart: Container,
    CartesianGrid: Nothing,
    Legend: Nothing,
    Line: Nothing,
    Tooltip: Nothing,
    XAxis: Nothing,
    YAxis: Nothing,
  };
});

const horizons = ['T+1', 'T+7', 'T+15', 'T+30', 'T+45'];
const unavailableReason = 'No auditable official DGCA route-weight source and approved weight map are configured.';

const summary: HorizonSummaryResponse = {
  data_mode: 'HISTORICAL',
  national_aggregation_status: 'UNAVAILABLE',
  national_aggregation_reason: unavailableReason,
  horizons: horizons.map(horizon => ({
    horizon,
    data_mode: 'HISTORICAL',
    observation_count: 90,
    route_count: 9,
    index_observation_count: 18,
    route_index_availability_state: 'AVAILABLE',
    national_availability_state: 'DATA_NOT_AVAILABLE',
    coverage_pct: null,
    date_range: { start: '2026-01-14', end: '2026-01-29' },
    availability_state: 'DATA_NOT_AVAILABLE',
    reason: unavailableReason,
  })),
};

const routeIndices: ElementaryRouteIndex[] = horizons.flatMap((horizon, horizonIndex) => [
  {
    route_index_id: `idx-${horizonIndex}-1`,
    calculation_date: '2026-01-14',
    route_id: 'DEL-BOM',
    booking_horizon: horizon,
    methodology: 'JEVONS',
    data_mode: 'HISTORICAL',
    index_value: '101.25',
    observation_count: 8,
    coverage_pct: '88.00',
    base_date: '2026-01-14',
    created_at: '2026-01-14T00:00:00Z',
  },
  {
    route_index_id: `idx-${horizonIndex}-2`,
    calculation_date: '2026-01-29',
    route_id: 'DEL-BOM',
    booking_horizon: horizon,
    methodology: 'JEVONS',
    data_mode: 'HISTORICAL',
    index_value: '103.50',
    observation_count: 9,
    coverage_pct: '92.00',
    base_date: '2026-01-14',
    created_at: '2026-01-29T00:00:00Z',
  },
]);

const weights: RouteWeightsResponse = {
  status: 'UNAVAILABLE',
  official_weights_available: false,
  weight_source: null,
  reason: unavailableReason,
  total_weight: 0,
  routes: [{
    route_id: 'DEL-BOM',
    corridor_region: 'Metro-Metro',
    passenger_volume: 0,
    reference_weight: '0',
    normalized_weight_pct: null,
  }],
};

const apiMock = jest.mocked(api);

beforeEach(() => {
  jest.clearAllMocks();
  apiMock.getHorizonSummary.mockResolvedValue(summary);
  apiMock.getNationalIndices.mockResolvedValue([]);
  apiMock.getRouteIndices.mockResolvedValue(routeIndices);
  apiMock.getRouteWeights.mockResolvedValue(weights);
});

describe('route-level index visibility without national weights', () => {
  test('Booking Horizon shows route history and all five horizons with national indices empty', async () => {
    render(<BookingHorizonPage />);

    expect(await screen.findByText('DEL-BOM Elementary Index History')).toBeTruthy();
    expect(screen.getByText('National weighted index: UNAVAILABLE')).toBeTruthy();
    expect(screen.getByText('103.50')).toBeTruthy();
    expect(screen.getAllByText('90')).toHaveLength(5);
    expect(screen.getByText('Elementary Index Rows')).toBeTruthy();
    expect(screen.getAllByText('2026-01-14 – 2026-01-29')).toHaveLength(5);

    for (const horizon of horizons) {
      expect(screen.getByRole('button', {
        name: new RegExp(`^${horizon.replace('+', '\\+')}\\b`),
      })).toBeTruthy();
    }

    await waitFor(() => {
      expect(apiMock.getRouteIndices).toHaveBeenCalledWith(undefined, 'HISTORICAL');
      expect(apiMock.getNationalIndices).toHaveBeenCalledWith(undefined, 'HISTORICAL', 'JEVONS');
    });
  });

  test('Index Analytics keeps route comparisons visible and never presents route values as national', async () => {
    render(<IndexAnalyticsPage />);

    expect(await screen.findByText(/NATIONAL WEIGHTED AGGREGATION UNAVAILABLE/i)).toBeTruthy();
    expect(screen.getByText('103.50')).toBeTruthy();
    const jevonsCard = screen.getByText('Tier 2 Jevons Aggregate').parentElement;
    const youngCard = screen.getByText('Tier 2 Young / Laspeyres').parentElement;
    expect(jevonsCard).not.toBeNull();
    expect(youngCard).not.toBeNull();
    if (jevonsCard && youngCard) {
      expect(within(jevonsCard).getByText('UNAVAILABLE')).toBeTruthy();
      expect(within(youngCard).getByText('UNAVAILABLE')).toBeTruthy();
    }

    for (const horizon of horizons) {
      expect(screen.getByRole('button', { name: horizon })).toBeTruthy();
    }

    expect(screen.getAllByText(unavailableReason).length).toBeGreaterThan(0);
    expect(screen.getAllByText('DEL-BOM').length).toBeGreaterThan(0);
    expect(screen.getByText('Normalized Share')).toBeTruthy();
    expect(screen.getAllByText('UNAVAILABLE', { exact: true }).length).toBeGreaterThanOrEqual(3);
    await waitFor(() => {
      expect(apiMock.getRouteIndices).toHaveBeenCalledWith(undefined, 'HISTORICAL');
    });
  });
});
