import React, { useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import { KpiCard } from '../common/KpiCard'
import { Badge } from '../common/Badge'
import { ApiStateBanner } from '../common/ApiStateBanner'
import { EmptyState } from '../common/EmptyState'
import {
  Boxes,
  Package,
  AlertTriangle,
  Clock,
  IndianRupee,
  TrendingUp,
  ArrowRight,
  ShieldAlert,
  Truck,
  Receipt,
  Sparkles,
  ChevronRight,
  ArrowUpDown,
} from 'lucide-react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
} from 'recharts'

const CATEGORY_COLORS = ['#059669', '#0ea5e9', '#6366f1', '#f59e0b', '#ec4899', '#8b5cf6']

export const DashboardPage: React.FC = () => {
  const {
    medicines,
    medicineStocks,
    batches,
    transactions,
    purchaseInvoices,
    salesInvoices,
    totalMedicines,
    totalStockUnits,
    lowStockCount,
    nearExpiryBatchesCount,
    inventoryValuation,
    setCurrentPage,
    pharmacyProfile,
    isLoadingData,
    isRefreshing,
    apiError,
    refreshAllData,
  } = useApp()

  const [timeRange, setTimeRange] = useState<'7' | '14' | '30'>('14')

  const lowStockMedicines = useMemo(() => {
    return medicines
      .filter((m) => medicineStocks[m.id]?.is_low_stock)
      .map((m) => {
        const stock = medicineStocks[m.id]
        return {
          medicineId: m.id,
          medicineName: m.medicine_name,
          brandName: m.brand_name,
          availableStock: stock?.available_stock ?? 0,
          totalStock: stock?.total_stock ?? 0,
          reorderLevel: m.reorder_level,
          unit: m.unit,
        }
      })
      .sort((a, b) => a.availableStock - b.availableStock)
  }, [medicines, medicineStocks])

  const expiryRiskBatches = useMemo(() => {
    return batches
      .filter(
        (b) =>
          b.current_stock > 0 &&
          (b.is_expired || b.days_until_expiry <= pharmacyProfile.nearExpiryThresholdDays)
      )
      .sort((a, b) => a.days_until_expiry - b.days_until_expiry)
  }, [batches, pharmacyProfile.nearExpiryThresholdDays])

  // Real ledger & sales activity grouped by date
  const activityChartData = useMemo(() => {
    const days = parseInt(timeRange, 10)
    const today = new Date()
    const buckets = new Map<
      string,
      { date: string; stockIn: number; stockOut: number; salesRevenue: number }
    >()

    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(today)
      d.setDate(today.getDate() - i)
      const iso = d.toISOString().slice(0, 10)
      buckets.set(iso, { date: iso.slice(5), stockIn: 0, stockOut: 0, salesRevenue: 0 })
    }

    transactions.forEach((tx) => {
      const iso = tx.created_at.slice(0, 10)
      const bucket = buckets.get(iso)
      if (!bucket) return
      if (tx.stock_delta > 0) bucket.stockIn += tx.stock_delta
      if (tx.stock_delta < 0) bucket.stockOut += Math.abs(tx.stock_delta)
    })

    salesInvoices
      .filter((inv) => inv.import_status === 'COMPLETED')
      .forEach((inv) => {
        const iso = inv.invoice_datetime.slice(0, 10)
        const bucket = buckets.get(iso)
        if (bucket) {
          bucket.salesRevenue += Number(inv.total_amount || 0)
        }
      })

    return Array.from(buckets.values())
  }, [transactions, salesInvoices, timeRange])

  const hasChartActivity = useMemo(() => {
    return activityChartData.some((d) => d.stockIn > 0 || d.stockOut > 0 || d.salesRevenue > 0)
  }, [activityChartData])

  const categoryBreakdown = useMemo(() => {
    const counts = new Map<string, number>()
    medicines.forEach((m) => {
      const cat = m.category || 'Uncategorized'
      const stock = medicineStocks[m.id]?.total_stock ?? 0
      counts.set(cat, (counts.get(cat) || 0) + (stock > 0 ? stock : 1))
    })
    const entries = Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6)
    const sum = entries.reduce((acc, [, v]) => acc + v, 0)
    return entries.map(([name, raw], idx) => ({
      name,
      value: sum > 0 ? Math.round((raw / sum) * 100) : 0,
      units: raw,
      color: CATEGORY_COLORS[idx % CATEGORY_COLORS.length],
    }))
  }, [medicines, medicineStocks])

  const latestPurchase = purchaseInvoices[0] || null
  const latestSale = salesInvoices[0] || null

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Pharmacy Operations &amp; Inventory Overview
            </h2>
            <span className="text-[11px] font-semibold text-emerald-800 bg-emerald-100 px-2.5 py-0.5 rounded-full">
              {apiError ? 'API Disconnected' : 'FastAPI Live Data'}
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Live stock levels, ledger movements, and expiry risk monitoring for {pharmacyProfile.pharmacyName}.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={() => setCurrentPage('purchase-imports')}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-all"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Import Purchase CSV
          </button>
          <button
            onClick={() => setCurrentPage('risk-center')}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 shadow-2xs transition-all"
          >
            <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
            Risk Center
          </button>
        </div>
      </div>

      <ApiStateBanner
        isLoading={isLoadingData}
        error={apiError}
        onRetry={() => void refreshAllData(false)}
      />

      {/* KPI Cards (5 Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          title="Total Medicines"
          value={totalMedicines}
          subtitle="SKUs in Medicine Master"
          icon={Boxes}
          iconColor="text-blue-600"
          iconBg="bg-blue-50"
          onClick={() => setCurrentPage('inventory')}
        />

        <KpiCard
          title="Total Stock Units"
          value={totalStockUnits.toLocaleString()}
          subtitle="Backend batch stock sum"
          icon={Package}
          iconColor="text-indigo-600"
          iconBg="bg-indigo-50"
          onClick={() => setCurrentPage('inventory')}
        />

        <KpiCard
          title="Low-Stock Alerts"
          value={lowStockCount}
          subtitle="At or below reorder level"
          icon={AlertTriangle}
          iconColor="text-rose-600"
          iconBg="bg-rose-50"
          badgeText={lowStockCount > 0 ? 'Attention' : undefined}
          alertLevel={lowStockCount > 0 ? 'critical' : 'none'}
          onClick={() => setCurrentPage('risk-center')}
        />

        <KpiCard
          title="Near Expiry Batches"
          value={nearExpiryBatchesCount}
          subtitle={`Within ${pharmacyProfile.nearExpiryThresholdDays} days (with stock)`}
          icon={Clock}
          iconColor="text-amber-600"
          iconBg="bg-amber-50"
          badgeText={nearExpiryBatchesCount > 0 ? 'Review' : undefined}
          alertLevel={nearExpiryBatchesCount > 0 ? 'warning' : 'none'}
          onClick={() => setCurrentPage('risk-center')}
        />

        <KpiCard
          title="Inventory Valuation"
          value={`₹${(inventoryValuation / 1000).toFixed(1)}k`}
          subtitle={`Total: ₹${Math.round(inventoryValuation).toLocaleString('en-IN')}`}
          icon={IndianRupee}
          iconColor="text-emerald-600"
          iconBg="bg-emerald-50"
          trend={{ value: 'Purchase Cost', isNeutral: true }}
          onClick={() => setCurrentPage('inventory')}
        />
      </div>

      {/* Main Charts & Analytics Section */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Ledger Activity Chart (2 Cols) */}
        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-200/80 shadow-xs flex flex-col justify-between">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                  <TrendingUp className="w-4 h-4 text-emerald-600" />
                  Inventory Ledger Movements &amp; Sales Activity
                </h3>
                <span className="text-[10px] text-slate-400 font-mono">
                  {transactions.length} ledger txns
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-0.5">
                Daily stock inflows and outflows computed from `/api/transactions` and `/api/sales`
              </p>
            </div>

            <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-xl self-start sm:self-auto">
              {(['7', '14', '30'] as const).map((range) => (
                <button
                  key={range}
                  onClick={() => setTimeRange(range)}
                  className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all ${
                    timeRange === range
                      ? 'bg-white text-slate-900 shadow-2xs'
                      : 'text-slate-500 hover:text-slate-900'
                  }`}
                >
                  {range} Days
                </button>
              ))}
            </div>
          </div>

          {!hasChartActivity ? (
            <EmptyState
              icon={ArrowUpDown}
              title="No ledger movements in selected window"
              description="Import a Purchase CSV or Sales CSV, or record a ledger transaction to visualize real stock movement activity."
              actionLabel="Import Purchase CSV"
              onAction={() => setCurrentPage('purchase-imports')}
            />
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={activityChartData} margin={{ top: 10, right: 10, left: -15, bottom: 0 }}>
                  <defs>
                    <linearGradient id="stockInGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#059669" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="#059669" stopOpacity={0.0} />
                    </linearGradient>
                    <linearGradient id="stockOutGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.2} />
                      <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: '#64748b' }}
                    tickLine={false}
                    axisLine={{ stroke: '#e2e8f0' }}
                  />
                  <YAxis
                    tick={{ fontSize: 11, fill: '#64748b' }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    content={({ active, payload, label }) => {
                      if (active && payload && payload.length) {
                        const row = payload[0].payload
                        return (
                          <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs space-y-1.5 border border-slate-800">
                            <p className="font-bold text-slate-300">Date: {label}</p>
                            <p className="text-emerald-400 font-bold font-mono">
                              Units Added: +{row.stockIn}
                            </p>
                            <p className="text-sky-400 font-mono">Units Deducted: -{row.stockOut}</p>
                            <p className="text-amber-300 font-mono">
                              POS Sales: ₹{row.salesRevenue.toLocaleString('en-IN')}
                            </p>
                          </div>
                        )
                      }
                      return null
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="stockIn"
                    stroke="#059669"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#stockInGradient)"
                    name="Stock In"
                  />
                  <Area
                    type="monotone"
                    dataKey="stockOut"
                    stroke="#0ea5e9"
                    strokeWidth={1.8}
                    strokeDasharray="4 4"
                    fillOpacity={1}
                    fill="url(#stockOutGradient)"
                    name="Stock Out"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}

          <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-600" />
                Units Received (+)
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-sky-500" />
                Units Dispensed / Adjusted (-)
              </span>
            </div>
            <span
              className="text-emerald-700 font-semibold cursor-pointer hover:underline"
              onClick={() => setCurrentPage('sales-imports')}
            >
              View sales imports →
            </span>
          </div>
        </div>

        {/* Category Stock Share (1 Col) */}
        <div className="bg-white rounded-2xl p-5 border border-slate-200/80 shadow-xs flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-bold text-slate-900">Inventory by Category</h3>
              <span className="text-[10px] text-slate-400">Live Master Data</span>
            </div>

            {categoryBreakdown.length === 0 ? (
              <div className="py-12 text-center text-xs text-slate-400">
                No medicines found in database yet.
              </div>
            ) : (
              <>
                <div className="h-44 w-full relative">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={categoryBreakdown}
                        cx="50%"
                        cy="50%"
                        innerRadius={46}
                        outerRadius={68}
                        paddingAngle={4}
                        dataKey="value"
                      >
                        {categoryBreakdown.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(val) => [`${val}% share`, 'Category']}
                        contentStyle={{ borderRadius: '10px', fontSize: '11px' }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                  <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
                    <span className="text-lg font-bold font-mono text-slate-900">
                      {categoryBreakdown.length}
                    </span>
                    <span className="text-[10px] text-slate-500 uppercase tracking-wider">
                      Classes
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-1.5 mt-2">
                  {categoryBreakdown.map((cat) => (
                    <div
                      key={cat.name}
                      className="flex items-center justify-between text-[11px] px-2 py-1 bg-slate-50 rounded-lg"
                    >
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{ backgroundColor: cat.color }}
                        />
                        <span className="truncate text-slate-700 font-medium">{cat.name}</span>
                      </div>
                      <span className="font-mono text-slate-500 shrink-0 font-semibold">
                        {cat.value}%
                      </span>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span
                className={`w-2 h-2 rounded-full ${
                  apiError ? 'bg-rose-500' : 'bg-emerald-500 animate-ping'
                }`}
              />
              <span className="text-[11px] text-slate-600 font-medium">
                {apiError ? 'Backend Disconnected' : 'FastAPI Sync Active'}
              </span>
            </div>
            <button
              onClick={() => void refreshAllData(false)}
              disabled={isRefreshing}
              className="text-[11px] text-emerald-700 font-bold hover:underline disabled:opacity-50"
            >
              {isRefreshing ? 'Refreshing...' : 'Refresh Now'}
            </button>
          </div>
        </div>
      </div>

      {/* Risk Action Grid: Low-Stock Alarms & Expiry Risks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Low-Stock List */}
        <div className="bg-white rounded-2xl p-5 border border-slate-200/80 shadow-xs">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-rose-50 text-rose-600 flex items-center justify-center">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Low-Stock Medicines ({lowStockMedicines.length})
                </h3>
                <p className="text-[11px] text-slate-500">
                  SKUs where available non-expired stock is at or below reorder level
                </p>
              </div>
            </div>
            <button
              onClick={() => setCurrentPage('inventory')}
              className="text-xs font-semibold text-emerald-700 hover:text-emerald-800 flex items-center gap-1"
            >
              Inventory
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {lowStockMedicines.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-400">
              {medicines.length === 0
                ? 'No medicines registered in database.'
                : 'All medicines are currently above reorder threshold.'}
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {lowStockMedicines.slice(0, 4).map((item) => (
                <div key={item.medicineId} className="py-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-900 truncate">
                        {item.medicineName}
                        {item.brandName ? ` (${item.brandName})` : ''}
                      </span>
                      <Badge
                        variant={item.availableStock === 0 ? 'critical' : 'high'}
                        size="sm"
                      >
                        {item.availableStock === 0 ? 'Out of Stock' : 'Low Stock'}
                      </Badge>
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5 flex items-center gap-2">
                      <span>
                        Available: <strong className="text-slate-800">{item.availableStock}</strong> {item.unit}
                      </span>
                      <span>•</span>
                      <span>Reorder Level: {item.reorderLevel}</span>
                    </div>
                  </div>

                  <button
                    onClick={() => setCurrentPage('purchase-imports')}
                    className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 transition-colors shrink-0"
                  >
                    Import Stock
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="mt-3 pt-3 border-t border-slate-100 text-center">
            <button
              onClick={() => setCurrentPage('risk-center')}
              className="text-xs font-semibold text-slate-600 hover:text-emerald-700 flex items-center justify-center gap-1 w-full"
            >
              Inspect low-stock &amp; expiry details in Risk Center
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Expiry Risk List */}
        <div className="bg-white rounded-2xl p-5 border border-slate-200/80 shadow-xs">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-amber-50 text-amber-600 flex items-center justify-center">
                <Clock className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Near-Expiry &amp; Expired Batches ({expiryRiskBatches.length})
                </h3>
                <p className="text-[11px] text-slate-500">
                  Active-stock batches within {pharmacyProfile.nearExpiryThresholdDays}-day expiry horizon
                </p>
              </div>
            </div>
            <button
              onClick={() => setCurrentPage('risk-center')}
              className="text-xs font-semibold text-amber-700 hover:text-amber-800 flex items-center gap-1"
            >
              Inspect all
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {expiryRiskBatches.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-400">
              {batches.length === 0
                ? 'No batches registered in database.'
                : 'No active batches are near expiry.'}
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {expiryRiskBatches.slice(0, 4).map((b) => {
                const valueAtRisk = Math.round(b.current_stock * Number(b.purchase_price || 0))
                return (
                  <div key={b.id} className="py-3 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-bold text-slate-900 truncate">
                          {b.medicine_name || `Medicine #${b.medicine_id}`}
                        </span>
                        <Badge
                          variant={
                            b.is_expired ? 'critical' : b.days_until_expiry <= 30 ? 'high' : 'warning'
                          }
                          size="sm"
                        >
                          {b.is_expired ? 'Expired' : `${b.days_until_expiry}d left`}
                        </Badge>
                      </div>
                      <div className="text-[11px] text-slate-500 mt-0.5 flex items-center gap-2 font-mono">
                        <span>Batch: {b.batch_number}</span>
                        <span>•</span>
                        <span>Qty: {b.current_stock}</span>
                        <span>•</span>
                        <span>Exp: {b.expiry_date}</span>
                      </div>
                    </div>

                    <div className="text-right shrink-0">
                      <div className="text-xs font-bold font-mono text-slate-900">
                        ₹{valueAtRisk.toLocaleString('en-IN')}
                      </div>
                      <div className="text-[10px] text-slate-500">
                        {b.supplier_name || 'No supplier'}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          <div className="mt-3 pt-3 border-t border-slate-100 text-center">
            <button
              onClick={() => setCurrentPage('risk-center')}
              className="text-xs font-semibold text-slate-600 hover:text-emerald-700 flex items-center justify-center gap-1 w-full"
            >
              Manage expiry write-offs in Risk Center
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Recent Import & Transaction Activity */}
      <div className="bg-white rounded-2xl p-5 border border-slate-200/80 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-slate-100 text-slate-700 flex items-center justify-center">
              <Truck className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Recent Purchase &amp; Sales Ingestion Activity
              </h3>
              <p className="text-[11px] text-slate-500">
                Latest purchase invoices, POS sales imports, and inventory ledger movements
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setCurrentPage('purchase-imports')}
              className="text-xs font-semibold text-slate-700 hover:text-emerald-700 px-3 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50"
            >
              Purchase Bills ({purchaseInvoices.length})
            </button>
            <button
              onClick={() => setCurrentPage('sales-imports')}
              className="text-xs font-semibold text-slate-700 hover:text-emerald-700 px-3 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50"
            >
              Sales Invoices ({salesInvoices.length})
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="p-4 rounded-xl bg-slate-50/80 border border-slate-200/70">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <Truck className="w-3 h-3" />
                Latest Purchase Invoice
              </span>
              {latestPurchase && (
                <Badge variant="success" size="sm">
                  {latestPurchase.import_status}
                </Badge>
              )}
            </div>
            {latestPurchase ? (
              <div className="flex items-baseline justify-between">
                <div>
                  <p className="text-xs font-bold text-slate-900">{latestPurchase.supplier_name}</p>
                  <p className="text-[11px] text-slate-500 font-mono">
                    {latestPurchase.supplier_invoice_number} • {latestPurchase.lines.length} lines
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm font-bold font-mono text-slate-900">
                    ₹{Number(latestPurchase.total_invoice_amount).toLocaleString('en-IN')}
                  </p>
                  <p className="text-[10px] text-slate-400">{latestPurchase.invoice_date}</p>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-400">No purchase invoices imported yet.</p>
            )}
          </div>

          <div className="p-4 rounded-xl bg-slate-50/80 border border-slate-200/70">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <Receipt className="w-3 h-3" />
                Latest POS Sales Invoice
              </span>
              {latestSale && (
                <Badge
                  variant={latestSale.import_status === 'CANCELLED' ? 'critical' : 'success'}
                  size="sm"
                  dot
                >
                  {latestSale.import_status}
                </Badge>
              )}
            </div>
            {latestSale ? (
              <div className="flex items-baseline justify-between">
                <div>
                  <p className="text-xs font-bold text-slate-900 font-mono">
                    {latestSale.invoice_number}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {latestSale.import_source} • {latestSale.lines.length} lines
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm font-bold font-mono text-emerald-700">
                    ₹{Number(latestSale.total_amount).toLocaleString('en-IN')}
                  </p>
                  <p className="text-[10px] text-slate-400">
                    {latestSale.invoice_datetime.slice(0, 16).replace('T', ' ')}
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-400">No sales invoices imported yet.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
