import { render, screen, waitFor } from '@testing-library/react';
import BacktestPage from '@/app/backtest/page';
import { api } from '@/lib/api';
import {
  BacktestRun,
  ElementaryRouteIndex,
  RouteWeightsResponse,
} from '@/types';

jest.mock('@/lib/api', () => ({
  api: {
    getBacktestResults: jest.fn(),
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
    Line: Nothing,
    Tooltip: Nothing,
    XAxis: Nothing,
    YAxis: Nothing,
  };
});

const unavailableWeights: RouteWeightsResponse = {
  status: 'UNAVAILABLE',
  official_weights_available: false,
  weight_source: null,
  reason: 'No auditable DGCA weight map is configured.',
  total_weight: 0,
  routes: [],
};

const routeIndices: ElementaryRouteIndex[] = [
  {
    route_index_id: 'route-index-1',
    calculation_date: '2026-01-15',
    route_id: 'DEL-BOM',
    booking_horizon: 'T+1',
    methodology: 'JEVONS',
    data_mode: 'SYNTHETIC',
    index_value: '100.1667',
    observation_count: 1,
    coverage_pct: '100.00',
    base_date: '2026-01-14',
    created_at: '2026-01-15T00:00:00Z',
  },
  {
    route_index_id: 'route-index-2',
    calculation_date: '2026-01-16',
    route_id: 'DEL-BOM',
    booking_horizon: 'T+1',
    methodology: 'JEVONS',
    data_mode: 'SYNTHETIC',
    index_value: '100.3333',
    observation_count: 1,
    coverage_pct: '100.00',
    base_date: '2026-01-14',
    created_at: '2026-01-16T00:00:00Z',
  },
];

const validatedRun: BacktestRun = {
  backtest_id: 'test-backtest',
  start_date: '2026-01-15',
  end_date: '2026-02-13',
  methodology: 'JEVONS',
  reference_source: 'DEMO SYNTHETIC BENCHMARK',
  booking_horizon: 'T+1',
  route_id: 'DEL-BOM',
  data_mode: 'SYNTHETIC',
  sample_count: 30,
  match_count: 30,
  coverage_pct: '100.00',
  mape: '0.0167',
  rmse: '0.0175',
  pearson_r: '1.0000',
  mean_bias_pct: '0.0167',
  directional_accuracy: '100.0000',
  status: 'VALIDATED',
  created_at: '2026-02-14T00:00:00Z',
};

const apiMock = jest.mocked(api);

beforeEach(() => {
  jest.clearAllMocks();
  apiMock.getBacktestResults.mockResolvedValue([]);
  apiMock.getRouteIndices.mockResolvedValue([]);
  apiMock.getRouteWeights.mockResolvedValue(unavailableWeights);
});

describe('Prototype Reference Validation', () => {
  test('shows the detailed not-run state without inventing validation metrics', async () => {
    render(<BacktestPage />);

    expect(await screen.findByText('NOT RUN · REFERENCE UNAVAILABLE')).toBeTruthy();
    expect(screen.getByText('Coverage & Matching')).toBeTruthy();
    expect(screen.getByText('Methodology & Scope')).toBeTruthy();
    expect(screen.getByText('National Aggregation Status')).toBeTruthy();
    expect(screen.getByText('NATIONAL WEIGHTED AGGREGATION UNAVAILABLE')).toBeTruthy();
    expect(screen.getByTestId('metric-MAPE').textContent).toBe('—');
    expect(screen.getByTestId('metric-RMSE').textContent).toBe('—');
    expect(screen.getByTestId('metric-Pearson r').textContent).toBe('—');
    expect(screen.getByTestId('metric-Mean Bias').textContent).toBe('—');
    expect(screen.getByTestId('metric-Directional Accuracy').textContent).toBe('—');
    expect(screen.getByText(/No persisted DEL-BOM T\+1 route-index points/)).toBeTruthy();

    await waitFor(() => {
      expect(apiMock.getBacktestResults).toHaveBeenCalledWith('SYNTHETIC');
      expect(apiMock.getRouteIndices).toHaveBeenCalledWith(undefined, 'SYNTHETIC', 'T+1');
      expect(apiMock.getRouteWeights).toHaveBeenCalledTimes(1);
    });
  });

  test('shows real route-level metrics and matching stats only for a persisted validated run', async () => {
    apiMock.getBacktestResults.mockResolvedValue([validatedRun]);
    apiMock.getRouteIndices.mockResolvedValue(routeIndices);

    render(<BacktestPage />);

    expect(
      await screen.findByText('DEMO SYNTHETIC / ROUTE-LEVEL Validation Complete'),
    ).toBeTruthy();
    expect(screen.getByTestId('metric-MAPE').textContent).toBe('0.0167%');
    expect(screen.getByTestId('metric-RMSE').textContent).toBe('0.0175');
    expect(screen.getByTestId('metric-Pearson r').textContent).toBe('1.0000');
    expect(screen.getByText(/2026-01-15 → 2026-02-13 · 30\/30/)).toBeTruthy();
    expect(screen.getByText('DEL-BOM · T+1 · JEVONS · SYNTHETIC')).toBeTruthy();
    expect(screen.getByText(/not a national index/i)).toBeTruthy();
    expect(screen.getByText(/Plotted values are persisted elementary route indices/)).toBeTruthy();
  });

  test('withholds metrics for a persisted run that fails the backend validation gate', async () => {
    apiMock.getBacktestResults.mockResolvedValue([
      { ...validatedRun, status: 'INSUFFICIENT_DATA', match_count: 1 },
    ]);

    render(<BacktestPage />);

    expect(await screen.findByText('INSUFFICIENT DATA')).toBeTruthy();
    expect(screen.getByTestId('metric-MAPE').textContent).toBe('—');
    expect(screen.getByTestId('metric-RMSE').textContent).toBe('—');
    expect(screen.getByText(/matched 1 of 30 reference dates/)).toBeTruthy();
  });
});
