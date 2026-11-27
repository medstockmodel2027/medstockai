import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type {
  DemandTrend,
  ForecastListResponse,
  ForecastMethod,
  ForecastReliability,
  ForecastSummaryResponse,
  MedicineForecastResponse,
} from '../../types/api'
import { formatApiError, medstockApi } from '../../services/api'
import { ApiStateBanner } from '../common/ApiStateBanner'
import { EmptyState } from '../common/EmptyState'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  Calendar,
  Info,
  RefreshCw,
  Search,
  TrendingDown,
  TrendingUp,
  Zap,
} from 'lucide-react'
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

function reliabilityStyles(rel: ForecastReliability): string {
  switch (rel) {
    case 'HIGH':
      return 'bg-emerald-50 text-emerald-800 border-emerald-200'
    case 'MEDIUM':
      return 'bg-sky-50 text-sky-800 border-sky-200'
    case 'LOW':
      return 'bg-amber-50 text-amber-800 border-amber-200'
    default:
      return 'bg-slate-100 text-slate-600 border-slate-200'
  }
}

function trendBadge(trend: DemandTrend, pct: number | null) {
  if (trend === 'RISING') {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-rose-700 bg-rose-50 px-2 py-0.5 rounded-full border border-rose-200">
        <TrendingUp className="w-3 h-3" />
        Rising{pct !== null ? ` (${pct > 0 ? '+' : ''}${pct}%)` : ''}
      </span>
    )
  }
  if (trend === 'DECLINING') {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-800 bg-amber-50 px-2 py-0.5 rounded-full border border-amber-200">
        <TrendingDown className="w-3 h-3" />
        Declining{pct !== null ? ` (${pct}%)` : ''}
      </span>
    )
  }
  if (trend === 'STABLE') {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
        <Activity className="w-3 h-3" />
        Stable{pct !== null ? ` (${pct > 0 ? '+' : ''}${pct}%)` : ''}
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full border border-slate-200">
      Insufficient Data
    </span>
  )
}

function formatMethodName(method: ForecastMethod): string {
  switch (method) {
    case 'MOVING_AVERAGE':
      return 'Moving Average'
    case 'WEIGHTED_MOVING_AVERAGE':
      return 'Weighted MA'
    case 'EXPONENTIAL_SMOOTHING':
      return 'Exponential Smoothing'
    case 'INSUFFICIENT_DATA':
      return 'Withheld (Insufficient Data)'
    default:
      return 'Auto Select'
  }
}

function formatShortDate(isoDate: string): string {
  return isoDate.slice(5)
}

export const DemandForecastPage: React.FC = () => {
  const { setCurrentPage, apiError: globalApiError } = useApp()

  const [forecastPeriod, setForecastPeriod] = useState<7 | 15 | 30>(15)
  const [lookbackDays, setLookbackDays] = useState<number>(30)
  const [searchInput, setSearchInput] = useState<string>('')
  const [reliabilityFilter, setReliabilityFilter] = useState<'ALL' | ForecastReliability>('ALL')
  const [methodFilter, setMethodFilter] = useState<ForecastMethod>('AUTO')
  const [sortBy, setSortBy] = useState<string>('expected_demand')

      const [forecastList, setForecastList] = useState<ForecastListResponse | null>(null)
  const [summary, setSummary] = useState<ForecastSummaryResponse | null>(null)
  const [selectedMedicineId, setSelectedMedicineId] = useState<number | null>(null)
  const [selectedDetail, setSelectedDetail] = useState<MedicineForecastResponse | null>(null)

  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [forecastError, setForecastError] = useState<string | null>(null)

  const loadForecasts = useCallback(async () => {
        setIsLoading(true)
        setForecastError(null)
        const query = {
          forecast_period: forecastPeriod,
          lookback_days: lookbackDays,
          search: searchInput.trim() || undefined,
          reliability: reliabilityFilter === 'ALL' ? undefined : reliabilityFilter,
          method: methodFilter,
          sort_by: sortBy,
          limit: 200,
        }
        try {
          const [listRes, summaryRes] = await Promise.all([
            medstockApi.listForecasts(query),
            medstockApi.getForecastSummary(query),
          ])
          setForecastList(listRes)
          setSummary(summaryRes)

          const firstItem = listRes.items[0] || null
          setSelectedMedicineId((prev) => {
            if (prev && listRes.items.some((item) => item.medicine_id === prev)) {
              return prev
            }
            return firstItem ? firstItem.medicine_id : null
          })
        } catch (err) {
          setForecastError(formatApiError(err))
          setForecastList(null)
          setSummary(null)
          setSelectedDetail(null)
        } finally {
          setIsLoading(false)
        }
      }, [forecastPeriod, lookbackDays, methodFilter, reliabilityFilter, searchInput, sortBy])

  useEffect(() => {
  void loadForecasts()
}, [loadForecasts])

// Synchronize selected medicine detail via GET /api/forecasts/{medicine_id}
useEffect(() => {
  if (!selectedMedicineId || forecastError) {
    return
  }
  let cancelled = false
  medstockApi
    .getForecastByMedicine(selectedMedicineId, {
      forecast_period: forecastPeriod,
      lookback_days: lookbackDays,
      method: methodFilter,
    })
    .then((res) => {
      if (!cancelled) {
        setSelectedDetail(res)
      }
    })
    .catch(() => {
      if (!cancelled && forecastList) {
        const fallback =
          forecastList.items.find((i) => i.medicine_id === selectedMedicineId) || null
        setSelectedDetail(fallback)
      }
    })
  return () => {
    cancelled = true
  }
}, [selectedMedicineId, forecastPeriod, lookbackDays, methodFilter, forecastError, forecastList])

const activeForecast = useMemo(() => {
  if (!selectedMedicineId || forecastError) return null
  if (selectedDetail && selectedDetail.medicine_id === selectedMedicineId) return selectedDetail
  if (!forecastList?.items.length) return null
  return (
    forecastList.items.find((f) => f.medicine_id === selectedMedicineId) ||
    forecastList.items[0]
  )
}, [forecastError, forecastList, selectedDetail, selectedMedicineId])

const combinedChartData = useMemo(() => {
  if (!activeForecast) return []
  const historical = activeForecast.historical_series.map((h) => ({
    date: formatShortDate(h.date),
    fullDate: h.date,
    historical: h.is_missing_day ? null : h.quantity_sold,
    predicted: undefined as number | undefined,
    isMissingDay: h.is_missing_day,
    isSpike: h.is_spike,
  }))

  const lastObserved = [...historical]
    .reverse()
    .find((p) => p.historical !== null && p.historical !== undefined)

    const future = activeForecast.forecast_series.map((f, idx) => ({
      date: formatShortDate(f.date),
      fullDate: f.date,
      historical:
        idx === 0 && lastObserved && lastObserved.historical !== null
          ? lastObserved.historical
          : undefined,
      predicted: f.predicted_quantity,
      isMissingDay: false,
      isSpike: false,
    }))

    return [...historical, ...future]
  }, [activeForecast])

  const items = forecastList?.items ?? []

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-xl font-bold tracking-tight text-slate-900">
                Demand Forecasting Engine
              </h2>
                <span className="text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-0.5 rounded-full flex items-center gap-1.5">
                  <BarChart3 className="w-3.5 h-3.5 text-emerald-600" />
                  Statistical POS Time-Series
                </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Transparent 7-, 15-, and 30-day consumption forecasts built directly from imported sales & ledger history.
            </p>
          </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-0.5 shadow-xs">
            {([7, 15, 30] as const).map((period) => (
              <button
                key={period}
                onClick={() => setForecastPeriod(period)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${forecastPeriod === period
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:bg-slate-50'
                  }`}
              >
                {period} Days
              </button>
            ))}
          </div>

              <button
                onClick={() => setCurrentPage('purchase-recommendations')}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
              >
                <span>View PO Drafts</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
          </div>
        </div>

            {/* API Error Banner */}
            {(forecastError || globalApiError) && (
              <ApiStateBanner
                error={forecastError || globalApiError}
                onRetry={() => void loadForecasts()}
              />
            )}

            {/* Honest Statistical & Non-Backtested Disclosure */}
            <div className="p-4 bg-slate-50 border border-slate-200/80 rounded-2xl flex items-start gap-3">
              <Info className="w-5 h-5 text-slate-600 shrink-0 mt-0.5" />
              <div className="text-xs text-slate-700">
                <p className="font-bold text-slate-900">
                  Deterministic Statistical Forecasts — Explainable Baselines
                </p>
                <p className="mt-0.5 leading-relaxed">
                  {summary?.backtesting_note ||
                    'Forecasts use Moving Average, Weighted Moving Average, and Simple Exponential Smoothing over imported POS sales history. Missing dates and pre-stock days are never treated as zero sales. Formal historical backtesting has not been run yet.'}
                </p>
              </div>
            </div>

                  {/* Summary KPI Row */}
                  {summary && (
                    <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
                      <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                          Medicines Evaluated
                        </span>
                        <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
                          {summary.total_medicines_evaluated}
                        </p>
                          <span className="text-[11px] text-slate-500">
                            {summary.forecastable_medicines} forecastable • {summary.insufficient_data_count}{' '}
                            insufficient
                          </span>
                      </div>

                          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                              Expected 7-Day Total
                            </span>
                            <p className="text-2xl font-bold font-mono text-emerald-700 mt-1">
                              {summary.total_expected_7d_demand}
                            </p>
                              <span className="text-[11px] text-slate-500">Units across reliable/low SKUs</span>
                          </div>

                          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
                            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                              Expected 15-Day Total
                            </span>
                            <p className="text-2xl font-bold font-mono text-emerald-700 mt-1">
                              {summary.total_expected_15d_demand}
                            </p>
                            <span className="text-[11px] text-slate-500">Medium-term cycle demand</span>
                          </div>

                              <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
                                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                                  Expected 30-Day Total
                                </span>
                                <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
                                  {summary.total_expected_30d_demand}
                                </p>
                                <span className="text-[11px] text-slate-500">Monthly baseline units</span>
                              </div>

                                  <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
                                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                                      Stock Deficit SKUs
                                    </span>
                                    <p className="text-2xl font-bold font-mono text-rose-600 mt-1">
                                      {summary.medicines_with_stock_deficit}
                                    </p>
                                      <span className="text-[11px] text-slate-500">
                                        Stock below {forecastPeriod}-day demand
                                      </span>
                                  </div>
                              </div>
      )}

                                    {/* Search & Filter Controls */}
                                    <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs flex flex-wrap items-center gap-3">
                                      <div className="relative flex-1 min-w-[200px]">
                                        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                                        <input
                                          type="text"
                                          value={searchInput}
                                          onChange={(e) => setSearchInput(e.target.value)}
                                          placeholder="Search medicine, brand, generic name, category..."
                                          className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-emerald-500/30 focus:border-emerald-500"
                                        />
                                      </div>

                                      <select
                                        value={reliabilityFilter}
                                        onChange={(e) => setReliabilityFilter(e.target.value as 'ALL' | ForecastReliability)}
                                        aria-label="Filter by reliability"
                                        className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 font-medium"
                                      >
                                        <option value="ALL">All Reliability Tiers</option>
                                        <option value="HIGH">High Reliability</option>
                                        <option value="MEDIUM">Medium Reliability</option>
                                        <option value="LOW">Low Reliability</option>
                                        <option value="INSUFFICIENT">Insufficient Data</option>
                                      </select>

                                      <select
                                        value={methodFilter}
                                        onChange={(e) => setMethodFilter(e.target.value as ForecastMethod)}
                                        aria-label="Forecasting method"
                                        className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 font-medium"
                                      >
                                        <option value="AUTO">Method: Auto Select</option>
                                        <option value="MOVING_AVERAGE">Moving Average (SMA)</option>
                                        <option value="WEIGHTED_MOVING_AVERAGE">Weighted Moving Average</option>
                                        <option value="EXPONENTIAL_SMOOTHING">Exponential Smoothing</option>
                                      </select>

                                      <select
                                        value={sortBy}
                                        onChange={(e) => setSortBy(e.target.value)}
                                        aria-label="Sort forecasts"
                                        className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 font-medium"
                                      >
                                        <option value="expected_demand">Sort: Highest Expected Demand</option>
                                        <option value="stock_deficit">Sort: Highest Stock Deficit</option>
                                        <option value="historical_avg">Sort: Historical Avg Daily</option>
                                        <option value="name">Sort: Medicine Name (A-Z)</option>
                                      </select>

                                      <select
                                        value={lookbackDays}
                                        onChange={(e) => setLookbackDays(Number(e.target.value))}
                                        aria-label="Observation window"
                                        className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 font-medium"
                                      >
                                        <option value={14}>Lookback: 14 Days</option>
                                        <option value={30}>Lookback: 30 Days</option>
                                        <option value={60}>Lookback: 60 Days</option>
                                        <option value={90}>Lookback: 90 Days</option>
                                      </select>

                                      <button
                                        onClick={() => void loadForecasts()}
                                        disabled={isLoading}
                                        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors"
                                      >
                                        <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
                                        Refresh
                                      </button>
                                    </div>

                                    {/* Loading / Empty States */}
                                    {isLoading && !forecastList ? (
                                      <div className="bg-white rounded-2xl p-10 border border-slate-200/80 text-center text-xs text-slate-500">
                                        Calculating statistical demand forecasts from live sales history...
                                      </div>
                                    ) : !forecastError && items.length === 0 ? (
                                      <EmptyState
                                        title="No medicines match the forecast filter"
                                        description="Add medicines in Inventory or import daily POS sales CSVs so statistical forecasts can be computed."
                                        icon={Calendar}
                                        actionLabel="Import Sales CSV"
                                        onAction={() => setCurrentPage('sales-imports')}
                                      />
                                    ) : null}

                                    {/* Interactive Medicine Tabs + Detail Card */}
                                    {activeForecast && (
                                      <>
                                        <div className="flex items-center gap-2 overflow-x-auto pb-1">
                                          {items.slice(0, 12).map((f) => (
                                            <button
                                              key={f.medicine_id}
                                              onClick={() => setSelectedMedicineId(f.medicine_id)}
                                              className={`px-3.5 py-2 rounded-xl text-xs font-semibold transition-all shrink-0 flex items-center gap-2 border ${activeForecast.medicine_id === f.medicine_id
                                                  ? 'bg-slate-900 text-white border-slate-900 shadow-sm'
                                                  : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                                                }`}
                                            >
                                              <span>{f.medicine_name}</span>
                                              <span
                                                className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${activeForecast.medicine_id === f.medicine_id
                                                    ? 'bg-emerald-500 text-slate-950'
                                                    : 'bg-slate-100 text-slate-600'
                                                  }`}
                                              >
                                                {f.reliability}
                                              </span>
                                            </button>
                                          ))}
                                        </div>

                                        <div className="bg-white rounded-2xl p-6 border border-slate-200/80 shadow-xs space-y-6">
                                          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-100 pb-5">
                                            <div>
                                              <div className="flex items-center gap-2.5 flex-wrap">
                                                <h3 className="text-lg font-bold text-slate-900">
                                                  {activeForecast.medicine_name}
                                                </h3>
                                                <span
                                                  className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${reliabilityStyles(
                                                    activeForecast.reliability
                                                  )}`}
                                                >
                                                  Reliability: {activeForecast.reliability}
                                                </span>
                                                {trendBadge(activeForecast.demand_trend, activeForecast.trend_change_percent)}
                                                {activeForecast.abnormal_spikes.length > 0 && (
                                                  <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 flex items-center gap-1">
                                                    <Zap className="w-3 h-3 text-amber-600" />
                                                    {activeForecast.abnormal_spikes.length} Spike(s) Despiked
                                                  </span>
                                                )}
                                              </div>
                                              <p className="text-xs text-slate-500 mt-1">
                                                {activeForecast.brand_name ? `Brand: ${activeForecast.brand_name} • ` : ''}
                                                {activeForecast.generic_name ? `Generic: ${activeForecast.generic_name} • ` : ''}
                                                Category: {activeForecast.category || 'Uncategorized'} • Unit: {activeForecast.unit}
                                              </p>
                                            </div>

                                            <div className="flex items-center gap-3">
                                              <div className="text-right">
                                                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                                                  Selected Method
                                                </span>
                                                <span className="text-sm font-bold text-slate-900">
                                                  {formatMethodName(activeForecast.forecasting_method)}
                                                </span>
                                              </div>
                                              <button
                                                onClick={() => setCurrentPage('sales-imports')}
                                                className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-800 transition-colors"
                                              >
                                                Import POS Data
                                              </button>
                                            </div>
                                          </div>

                                          {/* 4 Metric Callout Blocks */}
                                          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                                            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-100 text-xs">
                                              <span className="text-slate-400 text-[10px] uppercase font-bold block">
                                                Available Stock
                                              </span>
                                              <p className="text-xl font-bold font-mono text-slate-900 mt-1">
                                                {activeForecast.current_available_stock} {activeForecast.unit}
                                              </p>
                                              <span className="text-[11px] text-slate-600 mt-0.5 block">
                                                Reorder level: {activeForecast.reorder_level} {activeForecast.unit}
                                              </span>
                                            </div>

                                            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-100 text-xs">
                                              <span className="text-slate-400 text-[10px] uppercase font-bold block">
                                                Historical Avg Daily
                                              </span>
                                              <p className="text-xl font-bold font-mono text-slate-900 mt-1">
                                                {activeForecast.historical_avg_daily_sales !== null
                                                  ? `${activeForecast.historical_avg_daily_sales} / day`
                                                  : '—'}
                                              </p>
                                              <span className="text-[11px] text-slate-500 mt-0.5 block">
                                                {activeForecast.data_coverage.active_sale_days} sale days /{' '}
                                                {activeForecast.data_coverage.observed_days} observed
                                                {activeForecast.data_coverage.missing_days > 0
                                                  ? ` (${activeForecast.data_coverage.missing_days} unrecorded)`
                                                  : ''}
                                              </span>
                                            </div>

                                            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-100 text-xs">
                                              <span className="text-slate-400 text-[10px] uppercase font-bold block">
                                                Expected 7 / 15 / 30d Demand
                                              </span>
                                              {activeForecast.forecast_available ? (
                                                <>
                                                  <p className="text-xl font-bold font-mono text-emerald-700 mt-1">
                                                    {activeForecast.forecasted_quantity} {activeForecast.unit}
                                                  </p>
                                                  <span className="text-[11px] text-slate-600 font-mono mt-0.5 block">
                                                    7d: {activeForecast.expected_7d_demand} • 15d:{' '}
                                                    {activeForecast.expected_15d_demand} • 30d:{' '}
                                                    {activeForecast.expected_30d_demand}
                                                  </span>
                                                </>
                                              ) : (
                                                <>
                                                  <p className="text-lg font-bold text-slate-500 mt-1">Not Forecasted</p>
                                                  <span className="text-[11px] text-amber-700 mt-0.5 block">
                                                    Insufficient sales history
                                                  </span>
                                                </>
                                              )}
                                            </div>

                                            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-100 text-xs">
                                              <span className="text-slate-400 text-[10px] uppercase font-bold block">
                                                Data Coverage & Sparsity
                                              </span>
                                              <p className="text-xl font-bold font-mono text-slate-900 mt-1">
                                                {activeForecast.data_coverage.coverage_percent}%
                                              </p>
                                              <span className="text-[11px] text-slate-500 mt-0.5 block">
                                                {activeForecast.data_coverage.zero_sale_days} zero-sale days
                                                {activeForecast.data_coverage.is_intermittent ? ' • Intermittent' : ''}
                                              </span>
                                            </div>
                                          </div>

                                          {/* Explanation Box */}
                                          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 text-xs text-slate-700 space-y-1.5">
                                            <p className="font-semibold text-slate-900">{activeForecast.explanation}</p>
                                            <p className="text-slate-600">
                                              <strong>Reliability Rule:</strong> {activeForecast.reliability_reason}
                                            </p>
                                            {activeForecast.forecast_available && (
                                              <p className="text-[11px] text-slate-500 font-mono">
                                                Daily Baselines — SMA: {activeForecast.method_estimates_daily.moving_average ?? '—'} | WMA:{' '}
                                                {activeForecast.method_estimates_daily.weighted_moving_average ?? '—'} | SES:{' '}
                                                {activeForecast.method_estimates_daily.exponential_smoothing ?? '—'}
                                              </p>
                                            )}
                                          </div>

                                          {/* Chart */}
                                          <div>
                                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-2">
                                              <h4 className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                                                <TrendingUp className="w-4 h-4 text-emerald-600" />
                                                Historical Daily Sales (Solid) vs Forward {forecastPeriod}-Day Forecast (Dashed)
                                              </h4>
                                              <div className="flex items-center gap-3 text-[11px] text-slate-500">
                                                <span className="flex items-center gap-1">
                                                  <span className="w-2.5 h-2.5 rounded-full bg-slate-700" />
                                                  Actual Daily Sales
                                                </span>
                                                <span className="flex items-center gap-1">
                                                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />
                                                  Statistical Forecast
                                                </span>
                                              </div>
                                            </div>

                                            {!activeForecast.forecast_available ? (
                                              <div className="h-56 rounded-xl border border-dashed border-slate-200 bg-slate-50/70 flex flex-col items-center justify-center p-6 text-center">
                                                <AlertCircle className="w-6 h-6 text-amber-600 mb-2" />
                                                <p className="text-xs font-bold text-slate-800">
                                                  Forecast Withheld Due to Insufficient Historical Sales Data
                                                </p>
                                                <p className="text-[11px] text-slate-500 max-w-md mt-1">
                                                  {activeForecast.reliability_reason} Recorded units in window:{' '}
                                                  {activeForecast.total_units_sold_in_window} {activeForecast.unit}.
                                                </p>
                                              </div>
                                            ) : (
                                              <div className="h-72 w-full">
                                                <ResponsiveContainer width="100%" height="100%">
                                                  <ComposedChart
                                                    data={combinedChartData}
                                                    margin={{ top: 10, right: 10, left: -20, bottom: 0 }}
                                                  >
                                                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                                                    <XAxis
                                                      dataKey="date"
                                                      tick={{ fontSize: 11, fill: '#64748b' }}
                                                      tickLine={false}
                                                    />
                                                    <YAxis
                                                      tick={{ fontSize: 11, fill: '#64748b' }}
                                                      tickLine={false}
                                                      axisLine={false}
                                                    />
                                                    <Tooltip
                                                      content={({ active, payload }) => {
                                                        if (active && payload && payload.length) {
                                                          const data = payload[0].payload
                                                          return (
                                                            <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs space-y-1">
                                                              <p className="font-bold text-slate-300">{data.fullDate}</p>
                                                              {data.isMissingDay && (
                                                                <p className="text-amber-300 text-[11px]">
                                                                  Missing / pre-stock day (excluded from zero-sales)
                                                                </p>
                                                              )}
                                                              {!data.isMissingDay &&
                                                                data.historical !== undefined &&
                                                                data.historical !== null && (
                                                                  <p className="text-slate-100">
                                                                    Actual Billed: <strong>{data.historical} units</strong>
                                                                    {data.isSpike ? ' (Spike despiked)' : ''}
                                                                  </p>
                                                                )}
                                                              {data.predicted !== undefined && (
                                                                <p className="text-emerald-400 font-bold">
                                                                  Forecasted: {data.predicted} units
                                                                </p>
                                                              )}
                                                            </div>
                                                          )
                                                        }
                                                        return null
                                                      }}
                                                    />
                                                    <Line
                                                      type="monotone"
                                                      dataKey="historical"
                                                      stroke="#334155"
                                                      strokeWidth={2.5}
                                                      connectNulls={false}
                                                      dot={{ r: 2.5, fill: '#334155' }}
                                                      name="Historical Sales"
                                                    />
                                                    <Line
                                                      type="monotone"
                                                      dataKey="predicted"
                                                      stroke="#059669"
                                                      strokeWidth={2.5}
                                                      strokeDasharray="4 4"
                                                      dot={{ r: 3, fill: '#059669' }}
                                                      name="Forecasted Demand"
                                                    />
                                                  </ComposedChart>
                                                </ResponsiveContainer>
                                              </div>
                                            )}
                                          </div>
                                        </div>
                                      </>
                                    )}

                                      {/* Multi-Medicine Comparison Table */}
                                      {items.length > 0 && (
                                        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
                                          <div className="p-4 border-b border-slate-100 flex items-center justify-between gap-2">
                                            <div>
                                              <h3 className="text-sm font-bold text-slate-900">
                                                Multi-Medicine Demand Forecast Matrix
                                              </h3>
                                              <p className="text-[11px] text-slate-500">
                                                Click any medicine row to inspect its daily time series and forecasting explanation
                                              </p>
                                            </div>
                                            <span className="text-[11px] text-slate-500 font-mono">
                                              Showing {items.length} of {forecastList?.total ?? items.length}
                                            </span>
                                          </div>

                                                        <div className="overflow-x-auto">
                                                          <table className="w-full text-left text-xs">
                                                            <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                                                              <tr>
                                                                <th className="py-3 px-4">Medicine Name</th>
                                                                <th className="py-3 px-3">Hist. Avg / Day</th>
                                                                <th className="py-3 px-3">7-Day</th>
                                                                <th className="py-3 px-3">15-Day</th>
                                                                <th className="py-3 px-3">30-Day</th>
                                                                <th className="py-3 px-3">Stock / {forecastPeriod}d Gap</th>
                                                                <th className="py-3 px-3">Reliability</th>
                                                                <th className="py-3 px-3">Trend</th>
                                                                <th className="py-3 px-4 text-right">Method</th>
                                                              </tr>
                                                            </thead>
                                                            <tbody className="divide-y divide-slate-100">
                                                              {items.map((f) => {
                                                                const deficit =
                                                                  f.forecast_available && f.forecasted_quantity !== null
                                                                    ? Math.max(0, Math.round((f.forecasted_quantity - f.current_available_stock) * 10) / 10)
                                                                    : null
                                                                const isSelected = activeForecast?.medicine_id === f.medicine_id
                                                                return (
                                                                  <tr
                                                                    key={f.medicine_id}
                                                                    onClick={() => setSelectedMedicineId(f.medicine_id)}
                                                                    className={`cursor-pointer transition-colors ${isSelected ? 'bg-emerald-50/50' : 'hover:bg-slate-50/70'
                                                                      }`}
                                                                  >
                                                                    <td className="py-3 px-4">
                                                                      <div className="font-bold text-slate-900">{f.medicine_name}</div>
                                                                      {f.brand_name && (
                                                                        <div className="text-[11px] text-slate-500">{f.brand_name}</div>
                                                                      )}
                                                                    </td>
                                                                    <td className="py-3 px-3 font-mono text-slate-700">
                                                                      {f.historical_avg_daily_sales !== null
                                                                        ? `${f.historical_avg_daily_sales}/d`
                                                                        : '—'}
                                                                    </td>
                                                                    <td className="py-3 px-3 font-mono font-semibold text-slate-800">
                                                                      {f.expected_7d_demand !== null ? f.expected_7d_demand : '—'}
                                                                    </td>
                                                                    <td className="py-3 px-3 font-mono font-semibold text-emerald-700">
                                                                      {f.expected_15d_demand !== null ? f.expected_15d_demand : '—'}
                                                                    </td>
                                                                    <td className="py-3 px-3 font-mono font-semibold text-slate-800">
                                                                      {f.expected_30d_demand !== null ? f.expected_30d_demand : '—'}
                                                                    </td>
                                                                    <td className="py-3 px-3 font-mono">
                                                                      <span className="text-slate-700">{f.current_available_stock}</span>
                                                                      {deficit !== null && deficit > 0 ? (
                                                                        <span className="ml-1.5 text-rose-600 font-bold">(-{deficit})</span>
                                                                      ) : deficit === 0 ? (
                                                                        <span className="ml-1.5 text-emerald-600 text-[10px]">Covered</span>
                                                                      ) : null}
                                                                    </td>
                                                                    <td className="py-3 px-3">
                                                                      <span
                                                                        className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${reliabilityStyles(
                                                                          f.reliability
                                                                        )}`}
                                                                      >
                                                                        {f.reliability}
                                                                      </span>
                                                        </td>
                                                        <td className="py-3 px-3">
                                                          {trendBadge(f.demand_trend, f.trend_change_percent)}
                                                        </td>
                                                        <td className="py-3 px-4 text-right text-[11px] text-slate-600">
                                                          {formatMethodName(f.forecasting_method)}
                                                        </td>
                                                      </tr>
                                                    )
                })}
                                                  </tbody>
                                                </table>
          </div>
                                      </div>
      )}
                                  </div>
                                  )
}
