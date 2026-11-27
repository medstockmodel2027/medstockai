import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type {
  PurchaseRecommendationItem,
  PurchaseRecommendationListResponse,
  PurchaseRecommendationSummaryResponse,
  RecommendationUrgency,
} from '../../types/api'
import { formatApiError, medstockApi } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import {
  AlertTriangle,
  Archive,
  Check,
  Download,
  Eye,
  FileText,
  Info,
  PackageCheck,
  Printer,
  RefreshCw,
  ShoppingCart,
} from 'lucide-react'

function urgencyBadgeVariant(
  urg: RecommendationUrgency
): 'critical' | 'high' | 'warning' | 'success' | 'neutral' {
  switch (urg) {
    case 'URGENT':
      return 'critical'
    case 'PURCHASE_SOON':
      return 'high'
    case 'NORMAL':
      return 'warning'
    case 'NO_PURCHASE_REQUIRED':
      return 'success'
    default:
      return 'neutral'
  }
}

function formatUrgencyLabel(urg: RecommendationUrgency): string {
  switch (urg) {
    case 'PURCHASE_SOON':
      return 'PURCHASE SOON'
    case 'NO_PURCHASE_REQUIRED':
      return 'NO PURCHASE REQUIRED'
    case 'REVIEW_DATA':
      return 'REVIEW DATA'
    default:
      return urg
  }
}

export const PurchaseRecommendationsPage: React.FC = () => {
  const { pharmacyProfile, medicines, addToast, setCurrentPage, apiError: globalApiError } =
    useApp()

  const [planningHorizon, setPlanningHorizon] = useState<7 | 15 | 30>(15)
  const [defaultLeadTimeDays, setDefaultLeadTimeDays] = useState<number>(3)
  const [safetyStockDays, setSafetyStockDays] = useState<number>(3)
  const [urgencyFilter, setUrgencyFilter] = useState<'ALL' | RecommendationUrgency>('ALL')
  const [medicineFilter, setMedicineFilter] = useState<string>('ALL')
  const [supplierFilter, setSupplierFilter] = useState<string>('')
  const [minSpendFilter, setMinSpendFilter] = useState<string>('')

  const [recList, setRecList] = useState<PurchaseRecommendationListResponse | null>(null)
  const [summary, setSummary] = useState<PurchaseRecommendationSummaryResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [recError, setRecError] = useState<string | null>(null)

  // Local pharmacist review state (never modifies backend stock or places auto-orders)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [adjustedQtyMap, setAdjustedQtyMap] = useState<Record<number, number>>({})
  const [detailItem, setDetailItem] = useState<PurchaseRecommendationItem | null>(null)
  const [isPoModalOpen, setIsPoModalOpen] = useState(false)

  const loadRecommendations = useCallback(async () => {
    setIsLoading(true)
    setRecError(null)
    const parsedMin = minSpendFilter.trim() ? Number(minSpendFilter) : undefined
    const params = {
      planning_horizon_days: planningHorizon,
      default_lead_time_days: defaultLeadTimeDays,
      safety_stock_days: safetyStockDays,
      near_expiry_days: pharmacyProfile.nearExpiryThresholdDays,
      urgency: urgencyFilter === 'ALL' ? undefined : urgencyFilter,
      medicine_id: medicineFilter === 'ALL' ? undefined : Number(medicineFilter),
      supplier: supplierFilter.trim() || undefined,
      min_estimated_value:
        parsedMin !== undefined && !Number.isNaN(parsedMin) && parsedMin >= 0
          ? parsedMin
          : undefined,
      limit: 200,
    }
    try {
      const [listRes, summaryRes] = await Promise.all([
        medstockApi.listPurchaseRecommendations(params),
        medstockApi.getPurchaseRecommendationSummary(params),
      ])
      setRecList(listRes)
      setSummary(summaryRes)
      setSelectedIds((prev) => {
        const next = new Set<number>()
        for (const item of listRes.items) {
          if (prev.has(item.medicine_id) && item.suggested_purchase_quantity > 0) {
            next.add(item.medicine_id)
          }
        }
        return next
      })
    } catch (err) {
      setRecError(formatApiError(err))
      setRecList(null)
      setSummary(null)
    } finally {
      setIsLoading(false)
    }
  }, [
    defaultLeadTimeDays,
    medicineFilter,
    minSpendFilter,
    pharmacyProfile.nearExpiryThresholdDays,
    planningHorizon,
    safetyStockDays,
    supplierFilter,
    urgencyFilter,
  ])

  useEffect(() => {
    void loadRecommendations()
  }, [loadRecommendations])

  const items = recList?.items ?? []

  const getEffectiveOrderQty = useCallback(
    (item: PurchaseRecommendationItem): number => {
      if (item.medicine_id in adjustedQtyMap) {
        return adjustedQtyMap[item.medicine_id]
      }
      return item.suggested_purchase_quantity
    },
    [adjustedQtyMap]
  )

  const orderableItems = useMemo(
    () => items.filter((i) => getEffectiveOrderQty(i) > 0),
    [getEffectiveOrderQty, items]
  )

  const selectedItems = useMemo(
    () => items.filter((i) => selectedIds.has(i.medicine_id) && getEffectiveOrderQty(i) > 0),
    [getEffectiveOrderQty, items, selectedIds]
  )

  const totalSelectedSpend = useMemo(() => {
    return selectedItems.reduce((sum, item) => {
      if (!item.cost_available || item.unit_cost === null) return sum
      return sum + Number(item.unit_cost) * getEffectiveOrderQty(item)
    }, 0)
  }, [getEffectiveOrderQty, selectedItems])

  const allOrderableSelected =
    orderableItems.length > 0 && orderableItems.every((i) => selectedIds.has(i.medicine_id))

  const toggleItemSelection = (medicineId: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(medicineId)) {
        next.delete(medicineId)
      } else {
        next.add(medicineId)
      }
      return next
    })
  }

  const toggleAllVisible = (checked: boolean) => {
    if (!checked) {
      setSelectedIds(new Set())
      return
    }
    setSelectedIds(new Set(orderableItems.map((i) => i.medicine_id)))
  }

  const handleQtyChange = (medicineId: number, value: number) => {
    const clean = Math.max(0, Math.floor(value || 0))
    setAdjustedQtyMap((prev) => ({ ...prev, [medicineId]: clean }))
  }

  const handleOpenDetail = async (item: PurchaseRecommendationItem) => {
    setDetailItem(item)
    try {
      const fresh = await medstockApi.getPurchaseRecommendationForMedicine(item.medicine_id, {
        planning_horizon_days: planningHorizon,
        default_lead_time_days: defaultLeadTimeDays,
        safety_stock_days: safetyStockDays,
        near_expiry_days: pharmacyProfile.nearExpiryThresholdDays,
      })
      setDetailItem(fresh)
    } catch {
      // Keep list row snapshot if single fetch fails
    }
  }

  const handleExportCsvDraft = () => {
    if (selectedItems.length === 0) return
    const headers = [
      'medicine_id',
      'medicine_name',
      'brand_name',
      'supplier_name',
      'order_quantity',
      'pack_size',
      'unit_cost',
      'estimated_total',
      'urgency',
    ]
    const rows = selectedItems.map((item) => {
      const qty = getEffectiveOrderQty(item)
      const unitCost = item.unit_cost ?? ''
      const total =
        item.unit_cost !== null ? (Number(item.unit_cost) * qty).toFixed(2) : ''
      return [
        item.medicine_id,
        `"${item.medicine_name.replace(/"/g, '""')}"`,
        `"${(item.brand_name || '').replace(/"/g, '""')}"`,
        `"${(item.supplier_name || 'Unassigned').replace(/"/g, '""')}"`,
        qty,
        item.pack_size,
        unitCost,
        total,
        item.urgency,
      ].join(',')
    })
    const csv = [headers.join(','), ...rows].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `medstock_po_draft_${planningHorizon}d.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    addToast(
      'PO Draft Exported',
      `${selectedItems.length} item(s) exported to CSV for distributor review. No order was auto-submitted.`,
      'success'
    )
    setIsPoModalOpen(false)
  }

  const handlePrintPo = () => {
    window.print()
    addToast(
      'Print PO Draft',
      'Advisory purchase order draft sent to print dialog.',
      'info'
    )
  }

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Purchase Recommendations & Smart Reorder Queue
            </h2>
            <span className="text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-0.5 rounded-full flex items-center gap-1.5">
              <PackageCheck className="w-3.5 h-3.5 text-emerald-600" />
              {summary?.medicines_requiring_purchase ?? 0} Suggested Reorders
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Advisory replenishment proposals combining usable stock, pending POs, near-expiry constraints, demand forecasts, and safety stock.
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-0.5 shadow-xs">
            {([7, 15, 30] as const).map((days) => (
              <button
                key={days}
                onClick={() => setPlanningHorizon(days)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                  planningHorizon === days
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                {days}d Plan
              </button>
            ))}
          </div>

          {selectedItems.length > 0 && (
            <button
              onClick={() => setIsPoModalOpen(true)}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
            >
              <FileText className="w-3.5 h-3.5" />
              Review PO Draft ({selectedItems.length} • ₹{totalSelectedSpend.toLocaleString('en-IN')})
            </button>
          )}
        </div>
      </div>

      {/* API Error Banner */}
      {(recError || globalApiError) && (
        <ApiStateBanner
          error={recError || globalApiError}
          onRetry={() => void loadRecommendations()}
        />
      )}

      {/* Advisory Disclaimer */}
      <div className="p-4 bg-slate-50 border border-slate-200/80 rounded-2xl flex items-start gap-3">
        <Info className="w-5 h-5 text-slate-600 shrink-0 mt-0.5" />
        <div className="text-xs text-slate-700">
          <p className="font-bold text-slate-900">
            Pharmacist Review Required — Advisory Engine Only
          </p>
          <p className="mt-0.5 leading-relaxed">
            {recList?.advisory_note ||
              'Adjust suggested quantities as needed and export a draft PO for manual distributor ordering. No orders are placed automatically and inventory balances are never modified.'}
          </p>
        </div>
      </div>

      {/* Summary KPI Cards */}
      {summary && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Medicines To Reorder
            </span>
            <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
              {summary.medicines_requiring_purchase}
            </p>
            <span className="text-[11px] text-slate-500">
              of {summary.total_medicines_evaluated} active medicines
            </span>
          </div>

          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Urgent & Purchase Soon
            </span>
            <p className="text-2xl font-bold font-mono text-rose-600 mt-1">
              {summary.urgent_count + summary.purchase_soon_count}
            </p>
            <span className="text-[11px] text-slate-500">
              {summary.urgent_count} urgent • {summary.purchase_soon_count} soon
            </span>
          </div>

          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Total Suggested Units
            </span>
            <p className="text-2xl font-bold font-mono text-emerald-700 mt-1">
              {summary.total_suggested_units}
            </p>
            <span className="text-[11px] text-slate-500">
              Rounded to valid supplier packs
            </span>
          </div>

          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Est. Procurement Spend
            </span>
            <p className="text-2xl font-bold font-mono text-slate-900 mt-1">
              ₹{Number(summary.total_estimated_purchase_value).toLocaleString('en-IN')}
            </p>
            <span className="text-[11px] text-slate-500">
              {summary.items_missing_cost_count > 0
                ? `${summary.items_missing_cost_count} item(s) missing cost`
                : 'All queued items priced'}
            </span>
          </div>

          <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Hold / Data Review
            </span>
            <p className="text-2xl font-bold font-mono text-amber-700 mt-1">
              {summary.dead_stock_count + summary.overstock_count}
            </p>
            <span className="text-[11px] text-slate-500">
              {summary.dead_stock_count} dead stock • {summary.overstock_count} overstock
            </span>
          </div>
        </div>
      )}

      {/* Filter & Lead-Time/Safety Config Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-wrap">
            <label className="flex items-center gap-2 cursor-pointer text-xs font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={allOrderableSelected}
                onChange={(e) => toggleAllVisible(e.target.checked)}
                className="w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500 cursor-pointer"
              />
              <span>Select Orderable ({orderableItems.length})</span>
            </label>

            <span className="text-slate-300">|</span>

            <div className="flex items-center gap-1 flex-wrap">
              {(
                [
                  'ALL',
                  'URGENT',
                  'PURCHASE_SOON',
                  'NORMAL',
                  'NO_PURCHASE_REQUIRED',
                  'REVIEW_DATA',
                ] as const
              ).map((urg) => (
                <button
                  key={urg}
                  onClick={() => setUrgencyFilter(urg)}
                  className={`px-2.5 py-1 text-xs font-medium rounded-lg transition-colors ${
                    urgencyFilter === urg
                      ? 'bg-slate-900 text-white'
                      : 'text-slate-600 hover:bg-slate-100'
                  }`}
                >
                  {urg === 'ALL' ? 'All Statuses' : formatUrgencyLabel(urg)}
                </button>
              ))}
            </div>
          </div>

          <div className="text-xs text-slate-500 flex items-center gap-2">
            <span>
              Selected: <strong className="text-slate-900">{selectedItems.length}</strong>
            </span>
            <span>•</span>
            <span>
              Draft Spend:{' '}
              <strong className="text-emerald-700 font-mono">
                ₹{totalSelectedSpend.toLocaleString('en-IN')}
              </strong>
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-slate-100 text-xs">
          <select
            value={medicineFilter}
            onChange={(e) => setMedicineFilter(e.target.value)}
            aria-label="Filter by medicine"
            className="px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-slate-700"
          >
            <option value="ALL">All Medicines</option>
            {medicines.map((m) => (
              <option key={m.id} value={String(m.id)}>
                {m.medicine_name}
              </option>
            ))}
          </select>

          <input
            type="text"
            value={supplierFilter}
            onChange={(e) => setSupplierFilter(e.target.value)}
            placeholder="Filter by supplier name..."
            className="px-3 py-1.5 rounded-xl border border-slate-200 text-slate-700 w-48"
          />

          <input
            type="number"
            min="0"
            value={minSpendFilter}
            onChange={(e) => setMinSpendFilter(e.target.value)}
            placeholder="Min value (₹)"
            className="px-3 py-1.5 rounded-xl border border-slate-200 text-slate-700 w-32"
          />

          <label className="flex items-center gap-1.5 text-slate-600 font-medium">
            <span>Default Lead Time:</span>
            <input
              type="number"
              min={0}
              max={60}
              value={defaultLeadTimeDays}
              onChange={(e) => setDefaultLeadTimeDays(Math.max(0, Math.min(60, Number(e.target.value) || 0)))}
              className="w-16 px-2 py-1 rounded-lg border border-slate-200 font-mono text-slate-900"
            />
            <span>d</span>
          </label>

          <label className="flex items-center gap-1.5 text-slate-600 font-medium">
            <span>Safety Cover:</span>
            <input
              type="number"
              min={0}
              max={30}
              value={safetyStockDays}
              onChange={(e) => setSafetyStockDays(Math.max(0, Math.min(30, Number(e.target.value) || 0)))}
              className="w-16 px-2 py-1 rounded-lg border border-slate-200 font-mono text-slate-900"
            />
            <span>d</span>
          </label>

          <button
            onClick={() => void loadRecommendations()}
            disabled={isLoading}
            className="ml-auto inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl font-semibold border border-slate-200 text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            Recalculate
          </button>
        </div>
      </div>

      {/* Loading / Empty */}
      {isLoading && !recList ? (
        <div className="bg-white rounded-2xl p-10 border border-slate-200/80 text-center text-xs text-slate-500">
          Calculating replenishment proposals across live stock, forecasts, and risk alerts...
        </div>
      ) : !recError && items.length === 0 ? (
        <EmptyState
          title="No medicines match these recommendation filters"
          description="Try resetting urgency/supplier filters or add medicines and sales data to begin planning."
          actionLabel="View All Statuses"
          onAction={() => {
            setUrgencyFilter('ALL')
            setMedicineFilter('ALL')
            setSupplierFilter('')
            setMinSpendFilter('')
          }}
        />
      ) : (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200">
                <tr>
                  <th className="py-3 px-3 w-10 text-center">
                    <span className="sr-only">Select</span>
                  </th>
                  <th className="py-3 px-3">Medicine & Explanation</th>
                  <th className="py-3 px-3">Supplier & Lead Time</th>
                  <th className="py-3 px-3">Usable / Incoming</th>
                  <th className="py-3 px-3">Demand / ROP / Safety</th>
                  <th className="py-3 px-3">Suggested Order Qty</th>
                  <th className="py-3 px-3">Est. Purchase Cost</th>
                  <th className="py-3 px-3">Urgency & Timing</th>
                  <th className="py-3 px-4 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => {
                  const effQty = getEffectiveOrderQty(item)
                  const isSelected = selectedIds.has(item.medicine_id)
                  const estCost =
                    item.cost_available && item.unit_cost !== null
                      ? Number(item.unit_cost) * effQty
                      : null

                  return (
                    <tr
                      key={item.medicine_id}
                      className={`hover:bg-slate-50/80 transition-colors ${
                        isSelected ? 'bg-emerald-50/25' : ''
                      }`}
                    >
                      <td className="py-3 px-3 text-center">
                        <input
                          type="checkbox"
                          disabled={effQty <= 0}
                          checked={isSelected}
                          onChange={() => toggleItemSelection(item.medicine_id)}
                          className="w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500 cursor-pointer disabled:opacity-30"
                        />
                      </td>

                      <td className="py-3 px-3 max-w-xs">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-bold text-slate-900">{item.medicine_name}</span>
                          {item.is_dead_stock && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                              <Archive className="w-3 h-3" />
                              Dead Stock
                            </span>
                          )}
                          {item.is_overstock && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200">
                              <AlertTriangle className="w-3 h-3" />
                              Overstock
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-slate-600 mt-0.5 line-clamp-2">
                          {item.explanation}
                        </p>
                        {item.warnings.length > 0 && (
                          <p className="text-[10px] text-amber-700 mt-0.5 line-clamp-1">
                            {item.warnings[0]}
                          </p>
                        )}
                      </td>

                      <td className="py-3 px-3">
                        <div className="font-medium text-slate-800">
                          {item.supplier_name || 'Unassigned'}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          Lead: {item.supplier_lead_time_days}d{' '}
                          {item.lead_time_is_default ? '(Default)' : '(Configured)'}
                        </div>
                      </td>

                      <td className="py-3 px-3 font-mono">
                        <div className="font-bold text-slate-900">
                          {item.current_usable_stock} {item.unit}
                        </div>
                        {item.near_expiry_stock > 0 && (
                          <div className="text-[10px] text-amber-700">
                            Near expiry: {item.near_expiry_stock}
                          </div>
                        )}
                        {item.incoming_stock > 0 && (
                          <div className="text-[10px] text-sky-700">
                            +{item.incoming_stock} incoming PO
                          </div>
                        )}
                        {item.expired_stock > 0 && (
                          <div className="text-[10px] text-rose-600">
                            {item.expired_stock} expired excl.
                          </div>
                        )}
                      </td>

                      <td className="py-3 px-3 font-mono text-[11px] text-slate-700">
                        <div>
                          Avg:{' '}
                          {item.average_daily_demand !== null
                            ? `${item.average_daily_demand}/d`
                            : '—'}
                        </div>
                        <div>
                          Exp {item.planning_horizon_days}d:{' '}
                          {item.expected_demand !== null ? item.expected_demand : '—'}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          ROP: {item.reorder_point} • Safe: {item.safety_stock}
                        </div>
                      </td>

                      <td className="py-3 px-3">
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            min={0}
                            step={Math.max(1, item.pack_size)}
                            value={effQty}
                            onChange={(e) =>
                              handleQtyChange(item.medicine_id, parseInt(e.target.value, 10))
                            }
                            aria-label={`Adjusted quantity for ${item.medicine_name}`}
                            className="w-20 px-2 py-1 text-xs font-mono font-bold text-slate-900 border border-slate-200 rounded-lg focus:outline-hidden focus:border-emerald-600 bg-white"
                          />
                          <span className="text-[10px] text-slate-400">
                            {item.pack_size > 1 ? `pk/${item.pack_size}` : item.unit}
                          </span>
                        </div>
                      </td>

                      <td className="py-3 px-3 font-mono">
                        {estCost !== null ? (
                          <div>
                            <div className="font-bold text-emerald-700">
                              ₹{estCost.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                            </div>
                            <div className="text-[10px] text-slate-500">
                              @ ₹{item.unit_cost}/{item.unit}
                            </div>
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400">Cost unavailable</span>
                        )}
                      </td>

                      <td className="py-3 px-3">
                        <Badge variant={urgencyBadgeVariant(item.urgency)} size="sm" dot>
                          {formatUrgencyLabel(item.urgency)}
                        </Badge>
                        <div className="text-[10px] text-slate-500 mt-1">
                          {item.recommended_timing}
                        </div>
                      </td>

                      <td className="py-3 px-4 text-right">
                        <button
                          onClick={() => void handleOpenDetail(item)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 transition-colors"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          Details
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Sticky Bottom Draft PO Bar */}
      {selectedItems.length > 0 && (
        <div className="sticky bottom-4 z-20 bg-slate-900 text-white p-4 rounded-2xl shadow-2xl flex flex-col sm:flex-row sm:items-center justify-between gap-3 border border-slate-800">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center border border-emerald-500/30">
              <ShoppingCart className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-bold flex items-center gap-2">
                <span>{selectedItems.length} Medicine(s) Selected for PO Draft</span>
                <span className="text-[10px] bg-emerald-500 text-slate-950 font-bold px-1.5 py-0.5 rounded">
                  MANUAL REVIEW
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Pharmacist-reviewed quantities — export CSV or print without modifying stock
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3 self-end sm:self-auto">
            <div className="text-right mr-2">
              <span className="text-xs text-slate-400 font-mono block">Estimated Spend</span>
              <span className="text-lg font-bold font-mono text-emerald-400">
                ₹{totalSelectedSpend.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
              </span>
            </div>
            <button
              onClick={() => setIsPoModalOpen(true)}
              className="px-4 py-2 text-xs font-bold rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 transition-colors shadow-sm"
            >
              Review PO Draft
            </button>
          </div>
        </div>
      )}

      {/* Calculation Breakdown Modal */}
      {detailItem && (
        <Modal
          isOpen={Boolean(detailItem)}
          onClose={() => setDetailItem(null)}
          title={detailItem.medicine_name}
          subtitle={`Replenishment Calculation Breakdown • ${planningHorizon}-Day Horizon`}
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <button
                onClick={() => {
                  setDetailItem(null)
                  setCurrentPage('demand-forecast')
                }}
                className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
              >
                Open Demand Forecast
              </button>
              <button
                onClick={() => setDetailItem(null)}
                className="px-4 py-2 rounded-xl bg-slate-900 text-white font-semibold"
              >
                Close
              </button>
            </div>
          }
        >
          <div className="space-y-4 text-xs text-slate-700">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge variant={urgencyBadgeVariant(detailItem.urgency)} size="sm" dot>
                {formatUrgencyLabel(detailItem.urgency)}
              </Badge>
              <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-semibold">
                Risk Level: {detailItem.risk_level}
              </span>
              <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-semibold">
                Forecast: {detailItem.forecast_reliability}
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 font-mono">
              <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                <span className="text-[10px] font-sans uppercase font-bold text-slate-400 block">
                  Effective Stock
                </span>
                <span className="text-base font-bold text-slate-900">
                  {detailItem.effective_available_stock} {detailItem.unit}
                </span>
              </div>
              <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                <span className="text-[10px] font-sans uppercase font-bold text-slate-400 block">
                  Reorder Point (ROP)
                </span>
                <span className="text-base font-bold text-slate-900">{detailItem.reorder_point}</span>
              </div>
              <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                <span className="text-[10px] font-sans uppercase font-bold text-slate-400 block">
                  Target Stock
                </span>
                <span className="text-base font-bold text-emerald-700">{detailItem.target_stock}</span>
              </div>
            </div>

            <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-1">
              <p className="font-bold text-slate-900">Calculation Explanation</p>
              <p>{detailItem.explanation}</p>
              <p className="text-[11px] text-slate-500 pt-1">
                Lead Time: {detailItem.supplier_lead_time_days} day(s) ({detailItem.lead_time_source}) •
                Safety Stock: {detailItem.safety_stock} • Pack Size: {detailItem.pack_size} • Max Cap:{' '}
                {detailItem.max_stock_level ?? 'Unset'}
              </p>
            </div>

            {detailItem.warnings.length > 0 && (
              <div className="p-3.5 bg-amber-50 rounded-xl border border-amber-200 text-amber-900 space-y-1">
                <p className="font-bold">Inventory & Data Warnings</p>
                <ul className="list-disc pl-4 space-y-0.5">
                  {detailItem.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Modal>
      )}

      {/* PO Draft Preview Modal */}
      {isPoModalOpen && (
        <Modal
          isOpen={isPoModalOpen}
          onClose={() => setIsPoModalOpen(false)}
          title="Advisory Purchase Order Draft"
          subtitle={`Dispensary: ${pharmacyProfile.pharmacyName} • Manual Pharmacist Review`}
          maxWidth="4xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <button
                onClick={handlePrintPo}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 font-semibold"
              >
                <Printer className="w-3.5 h-3.5" />
                Print Draft
              </button>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setIsPoModalOpen(false)}
                  className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
                >
                  Back to Review
                </button>
                <button
                  onClick={handleExportCsvDraft}
                  className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold shadow-xs flex items-center gap-1.5"
                >
                  <Download className="w-4 h-4" />
                  Export PO Draft CSV
                </button>
              </div>
            </div>
          }
        >
          <div className="space-y-4 text-xs text-slate-800">
            <div className="p-3 bg-amber-50 rounded-xl border border-amber-200 text-amber-900 flex items-center gap-2">
              <Check className="w-4 h-4 text-amber-700 shrink-0" />
              <span>
                Exporting or printing this draft does <strong>not</strong> place an automated order or modify stock. Post received deliveries through Purchase Imports when invoices arrive.
              </span>
            </div>

            <div className="border border-slate-200 rounded-xl overflow-hidden">
              <table className="w-full text-left">
                <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                  <tr>
                    <th className="py-2.5 px-3">#</th>
                    <th className="py-2.5 px-3">Medicine</th>
                    <th className="py-2.5 px-3">Supplier</th>
                    <th className="py-2.5 px-3">Order Qty</th>
                    <th className="py-2.5 px-3">Unit Cost</th>
                    <th className="py-2.5 px-3 text-right">Est. Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {selectedItems.map((item, idx) => {
                    const qty = getEffectiveOrderQty(item)
                    const total =
                      item.cost_available && item.unit_cost !== null
                        ? (Number(item.unit_cost) * qty).toFixed(2)
                        : null
                    return (
                      <tr key={item.medicine_id}>
                        <td className="py-2 px-3 text-slate-400">{idx + 1}</td>
                        <td className="py-2 px-3 font-sans font-bold text-slate-900">
                          {item.medicine_name}
                        </td>
                        <td className="py-2 px-3 font-sans text-slate-700">
                          {item.supplier_name || 'Unassigned'}
                        </td>
                        <td className="py-2 px-3 font-bold text-slate-900">
                          {qty} {item.unit}
                        </td>
                        <td className="py-2 px-3">
                          {item.unit_cost !== null ? `₹${item.unit_cost}` : '—'}
                        </td>
                        <td className="py-2 px-3 text-right font-bold text-slate-900">
                          {total !== null ? `₹${Number(total).toLocaleString('en-IN')}` : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="text-right font-mono text-sm font-bold text-slate-900">
              Total Estimated Spend: ₹
              {totalSelectedSpend.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
