import React, { useCallback, useEffect, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type {
  RiskCategory,
  RiskItemResponse,
  RiskListResponse,
  RiskSeverity,
  RiskSummaryResponse,
} from '../../types/api'
import { formatApiError, medstockApi } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import {
  ShieldAlert,
  AlertTriangle,
  Clock,
  Activity,
  Archive,
  Upload,
  Eye,
  Info,
} from 'lucide-react'

const CATEGORY_LABELS: Record<RiskCategory, string> = {
  EXPIRY: 'Expiry Risk',
  LOW_STOCK: 'Low Stock',
  STOCKOUT: 'Stockout Risk',
  DEAD_STOCK: 'Dead Stock',
  ABNORMAL_MOVEMENT: 'Abnormal Movement',
}

function severityVariant(sev: RiskSeverity): 'critical' | 'high' | 'warning' | 'info' {
  if (sev === 'CRITICAL') return 'critical'
  if (sev === 'HIGH') return 'high'
  if (sev === 'MEDIUM') return 'warning'
  return 'info'
}

export const RiskCenterPage: React.FC = () => {
  const {
    medicines,
    setCurrentPage,
    recordLedgerTransaction,
    addToast,
    pharmacyProfile,
    refreshAllData,
    apiError: globalApiError,
  } = useApp()

  const [categoryFilter, setCategoryFilter] = useState<'ALL' | RiskCategory>('ALL')
  const [severityFilter, setSeverityFilter] = useState<'ALL' | RiskSeverity>('ALL')
  const [medicineFilter, setMedicineFilter] = useState<string>('ALL')
  const [startDate, setStartDate] = useState<string>('')
  const [endDate, setEndDate] = useState<string>('')

  const [riskList, setRiskList] = useState<RiskListResponse | null>(null)
  const [riskSummary, setRiskSummary] = useState<RiskSummaryResponse | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [riskError, setRiskError] = useState<string | null>(null)

  const [selectedRisk, setSelectedRisk] = useState<RiskItemResponse | null>(null)
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false)

  // Write-off modal for EXPIRY risks
  const [writeOffRisk, setWriteOffRisk] = useState<RiskItemResponse | null>(null)
  const [writeOffQty, setWriteOffQty] = useState<number>(0)
  const [writeOffReason, setWriteOffReason] = useState('Expired / near-expiry write-off')
  const [writeOffError, setWriteOffError] = useState<string | null>(null)
  const [isWritingOff, setIsWritingOff] = useState(false)

  const loadRisks = useCallback(async () => {
    setIsLoading(true)
    setRiskError(null)
    const params = {
      category: categoryFilter === 'ALL' ? undefined : categoryFilter,
      severity: severityFilter === 'ALL' ? undefined : severityFilter,
      medicine_id: medicineFilter === 'ALL' ? undefined : Number(medicineFilter),
      start_date: startDate || undefined,
      end_date: endDate || undefined,
      expiry_days: pharmacyProfile.nearExpiryThresholdDays,
      limit: 200,
    }
    try {
      const [listRes, summaryRes] = await Promise.all([
        medstockApi.listRisks(params),
        medstockApi.getRiskSummary(params),
      ])
      setRiskList(listRes)
      setRiskSummary(summaryRes)
    } catch (err) {
      setRiskError(formatApiError(err))
      setRiskList(null)
      setRiskSummary(null)
    } finally {
      setIsLoading(false)
    }
  }, [
    categoryFilter,
    severityFilter,
    medicineFilter,
    startDate,
    endDate,
    pharmacyProfile.nearExpiryThresholdDays,
  ])

  useEffect(() => {
    void loadRisks()
  }, [loadRisks])

  const handleInspectRisk = async (risk: RiskItemResponse) => {
    setSelectedRisk(risk)
    setIsLoadingDetail(true)
    try {
      const fresh = await medstockApi.getRiskById(risk.risk_id)
      setSelectedRisk(fresh)
    } catch {
      // Keep list item details if detail fetch fails
    } finally {
      setIsLoadingDetail(false)
    }
  }

  const openWriteOffModal = (risk: RiskItemResponse) => {
    setWriteOffRisk(risk)
    setWriteOffQty(risk.current_quantity)
    setWriteOffReason(`Expiry write-off (${risk.batch_number || 'Batch'})`)
    setWriteOffError(null)
  }

  const handleConfirmWriteOff = async () => {
    if (!writeOffRisk || !writeOffRisk.batch_id) return
    setIsWritingOff(true)
    setWriteOffError(null)
    try {
      const tx = await recordLedgerTransaction({
        medicine_id: writeOffRisk.medicine_id,
        batch_id: writeOffRisk.batch_id,
        transaction_type: 'EXPIRY',
        quantity: writeOffQty,
        reference_type: 'RISK_CENTER_EXPIRY',
        reference_id: writeOffRisk.risk_id,
        notes: writeOffReason.trim() || undefined,
      })
      setWriteOffRisk(null)
      addToast(
        'Expiry Write-Off Recorded',
        `Deducted ${writeOffQty} units from ${writeOffRisk.batch_number} (remaining: ${tx.stock_after}).`,
        'success'
      )
      await loadRisks()
    } catch (err) {
      setWriteOffError(formatApiError(err))
    } finally {
      setIsWritingOff(false)
    }
  }

  const items = riskList?.items || []
  const insufficientItems = riskList?.insufficient_data_items || []
  const effectiveError = riskError || globalApiError

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Pharmacy Risk Center &amp; Capital Protection
            </h2>
            <span className="text-xs font-semibold bg-rose-50 text-rose-800 border border-rose-200 px-2.5 py-0.5 rounded-full flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
              {riskSummary ? `${riskSummary.total_active_risks} Active Risks` : 'Risk Engine'}
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Deterministic risk scoring across Expiry, Low Stock, Stockout, Dead Stock, and Abnormal Movements from <code className="font-mono">/api/risks</code>.
          </p>
        </div>

        <button
          onClick={() => setCurrentPage('purchase-imports')}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors self-start sm:self-auto"
        >
          <Upload className="w-3.5 h-3.5" />
          Import Replenishment CSV
        </button>
      </div>

      <ApiStateBanner
        isLoading={isLoading}
        error={effectiveError}
        loadingText="Evaluating real-time pharmacy risks from FastAPI..."
        onRetry={() => {
          void refreshAllData(true)
          void loadRisks()
        }}
      />

      {/* 5 Executive Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/90 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
              Total Active Risks
            </span>
            <div className="p-2 rounded-xl bg-slate-100 text-slate-700">
              <ShieldAlert className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {riskSummary?.total_active_risks ?? 0}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Across 5 deterministic rules
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-rose-200/90 shadow-xs ring-1 ring-rose-50">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-rose-800 uppercase tracking-wider">
              Critical &amp; High
            </span>
            <div className="p-2 rounded-xl bg-rose-50 text-rose-600">
              <AlertTriangle className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-rose-700 mt-2">
            {riskSummary?.critical_and_high_count ?? 0}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {riskSummary?.by_severity?.CRITICAL ?? 0} critical • {riskSummary?.by_severity?.HIGH ?? 0} high
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-amber-200/90 shadow-xs ring-1 ring-amber-50">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-amber-800 uppercase tracking-wider">
              Expiry Exposure
            </span>
            <div className="p-2 rounded-xl bg-amber-50 text-amber-600">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-amber-700 mt-2">
            ₹{Math.round(Number(riskSummary?.expiry_exposure_amount ?? 0)).toLocaleString('en-IN')}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {riskSummary?.expiry_count ?? 0} batch alert(s)
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-indigo-200/90 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-indigo-800 uppercase tracking-wider">
              Low Stock Alerts
            </span>
            <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600">
              <Activity className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-indigo-700 mt-2">
            {riskSummary?.low_stock_count ?? 0}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {riskSummary?.stockout_count ?? 0} velocity stockout alerts
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/90 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-slate-600 uppercase tracking-wider">
              Dead Stock Alerts
            </span>
            <div className="p-2 rounded-xl bg-slate-100 text-slate-600">
              <Archive className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {riskSummary?.dead_stock_count ?? 0}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            ₹{Math.round(Number(riskSummary?.dead_stock_exposure_amount ?? 0)).toLocaleString('en-IN')} tied
          </span>
        </div>
      </div>

      {/* Filters Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value as 'ALL' | RiskCategory)}
          className="py-2 px-3 rounded-xl border border-slate-200 bg-slate-50/50 font-medium text-slate-700"
        >
          <option value="ALL">All Categories</option>
          <option value="EXPIRY">Expiry Risk</option>
          <option value="LOW_STOCK">Low Stock Risk</option>
          <option value="STOCKOUT">Stockout Risk</option>
          <option value="DEAD_STOCK">Dead Stock Risk</option>
          <option value="ABNORMAL_MOVEMENT">Abnormal Movement</option>
        </select>

        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value as 'ALL' | RiskSeverity)}
          className="py-2 px-3 rounded-xl border border-slate-200 bg-slate-50/50 font-medium text-slate-700"
        >
          <option value="ALL">All Severities</option>
          <option value="CRITICAL">CRITICAL (85–100)</option>
          <option value="HIGH">HIGH (65–84)</option>
          <option value="MEDIUM">MEDIUM (40–64)</option>
          <option value="LOW">LOW (1–39)</option>
        </select>

        <select
          value={medicineFilter}
          onChange={(e) => setMedicineFilter(e.target.value)}
          className="py-2 px-3 rounded-xl border border-slate-200 bg-slate-50/50 font-medium text-slate-700"
        >
          <option value="ALL">All Medicines ({medicines.length})</option>
          {medicines.map((m) => (
            <option key={m.id} value={String(m.id)}>
              {m.medicine_name} {m.brand_name ? `(${m.brand_name})` : ''}
            </option>
          ))}
        </select>

        <input
          type="date"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
          title="Start date"
          className="py-2 px-3 rounded-xl border border-slate-200 bg-slate-50/50 font-mono text-slate-700"
        />

        <div className="flex items-center gap-2">
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            title="End date"
            className="flex-1 py-2 px-3 rounded-xl border border-slate-200 bg-slate-50/50 font-mono text-slate-700"
          />
          {(categoryFilter !== 'ALL' ||
            severityFilter !== 'ALL' ||
            medicineFilter !== 'ALL' ||
            startDate ||
            endDate) && (
            <button
              onClick={() => {
                setCategoryFilter('ALL')
                setSeverityFilter('ALL')
                setMedicineFilter('ALL')
                setStartDate('')
                setEndDate('')
              }}
              className="text-xs text-rose-600 hover:underline font-semibold shrink-0"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {/* Risks Table */}
      {!isLoading && items.length === 0 ? (
        <EmptyState
          title={effectiveError ? 'Unable to evaluate risks' : 'No active risks detected'}
          description={
            effectiveError
              ? 'Resolve the backend connection issue above and retry.'
              : 'No inventory items match the selected risk filters or trigger thresholds.'
          }
        />
      ) : (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200">
                <tr>
                  <th className="py-3 px-4">Score &amp; Severity</th>
                  <th className="py-3 px-3">Category</th>
                  <th className="py-3 px-3">Medicine &amp; Batch</th>
                  <th className="py-3 px-3">Qty</th>
                  <th className="py-3 px-3">Est. Financial Impact</th>
                  <th className="py-3 px-3">Explanation &amp; Recommended Action</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((risk) => (
                  <tr
                    key={risk.risk_id}
                    className="hover:bg-slate-50/70 cursor-pointer"
                    onClick={() => void handleInspectRisk(risk)}
                  >
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-sm text-slate-900">
                          {risk.risk_score}
                        </span>
                        <Badge variant={severityVariant(risk.severity)} size="sm" dot>
                          {risk.severity}
                        </Badge>
                      </div>
                    </td>

                    <td className="py-3 px-3">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-semibold text-[11px]">
                        {CATEGORY_LABELS[risk.category]}
                      </span>
                    </td>

                    <td className="py-3 px-3">
                      <div className="font-bold text-slate-900">
                        {risk.medicine_name}
                        {risk.brand_name ? ` (${risk.brand_name})` : ''}
                      </div>
                      {risk.batch_number && (
                        <div className="text-[10px] font-mono text-slate-500">
                          Batch: {risk.batch_number}
                        </div>
                      )}
                    </td>

                    <td className="py-3 px-3 font-mono font-bold text-slate-800">
                      {risk.current_quantity}
                    </td>

                    <td className="py-3 px-3 font-mono font-bold text-amber-700">
                      {risk.estimated_financial_impact !== null
                        ? `₹${Number(risk.estimated_financial_impact).toLocaleString('en-IN', {
                            minimumFractionDigits: 2,
                          })}`
                        : 'N/A'}
                    </td>

                    <td className="py-3 px-3 max-w-md">
                      <p className="text-slate-800 leading-snug">{risk.explanation}</p>
                      <p className="text-[11px] text-emerald-700 font-medium mt-1">
                        Action: {risk.recommended_action}
                      </p>
                    </td>

                    <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          onClick={() => void handleInspectRisk(risk)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
                          title="Inspect Risk Details"
                        >
                          <Eye className="w-4 h-4" />
                        </button>
                        {risk.category === 'EXPIRY' && risk.batch_id && (
                          <button
                            onClick={() => openWriteOffModal(risk)}
                            className="px-2.5 py-1 text-xs font-semibold rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200"
                          >
                            Write Off
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Insufficient Sales History Notice */}
      {insufficientItems.length > 0 && (
        <div className="bg-slate-50 border border-slate-200 rounded-2xl p-4 text-xs space-y-2">
          <div className="flex items-center gap-2 font-bold text-slate-800">
            <Info className="w-4 h-4 text-sky-600" />
            <span>
              Insufficient Sales History ({insufficientItems.length} medicine(s) excluded from Stockout velocity prediction)
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {insufficientItems.slice(0, 6).map((item) => (
              <div
                key={item.medicine_id}
                className="p-2.5 bg-white rounded-xl border border-slate-200/70 flex items-center justify-between gap-2"
              >
                <div>
                  <span className="font-semibold text-slate-900">{item.medicine_name}</span>
                  <span className="block text-[11px] text-slate-500">{item.reason}</span>
                </div>
                <span className="font-mono text-[11px] text-slate-600 shrink-0">
                  Stock: {item.available_stock}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Risk Detail Modal */}
      {selectedRisk && (
        <Modal
          isOpen={!!selectedRisk}
          onClose={() => setSelectedRisk(null)}
          title={`${CATEGORY_LABELS[selectedRisk.category]}: ${selectedRisk.medicine_name}`}
          subtitle={`Risk ID: ${selectedRisk.risk_id}${isLoadingDetail ? ' (refreshing...)' : ''}`}
          maxWidth="lg"
          footer={
            <div className="flex justify-end gap-2 w-full text-xs">
              {selectedRisk.category === 'EXPIRY' && selectedRisk.batch_id && (
                <button
                  onClick={() => {
                    const target = selectedRisk
                    setSelectedRisk(null)
                    openWriteOffModal(target)
                  }}
                  className="px-3.5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold"
                >
                  Record EXPIRY Write-Off
                </button>
              )}
              <button
                onClick={() => setSelectedRisk(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-semibold"
              >
                Close
              </button>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-3 gap-3 bg-slate-50 p-3 rounded-xl border border-slate-100">
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-bold">Risk Score</span>
                <p className="text-lg font-bold font-mono text-slate-900 mt-0.5">
                  {selectedRisk.risk_score} / 100
                </p>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-bold">Severity</span>
                <div className="mt-1">
                  <Badge variant={severityVariant(selectedRisk.severity)} size="sm" dot>
                    {selectedRisk.severity}
                  </Badge>
                </div>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-bold">
                  Financial Impact
                </span>
                <p className="text-base font-bold font-mono text-amber-700 mt-0.5">
                  {selectedRisk.estimated_financial_impact !== null
                    ? `₹${Number(selectedRisk.estimated_financial_impact).toLocaleString('en-IN')}`
                    : 'Not calculable'}
                </p>
              </div>
            </div>

            <div>
              <span className="font-bold text-slate-700 block mb-1">Explanation</span>
              <p className="p-3 bg-slate-50 rounded-xl border border-slate-200 text-slate-800 leading-relaxed">
                {selectedRisk.explanation}
              </p>
            </div>

            <div>
              <span className="font-bold text-slate-700 block mb-1">Recommended Action</span>
              <p className="p-3 bg-emerald-50 rounded-xl border border-emerald-200 text-emerald-900 leading-relaxed">
                {selectedRisk.recommended_action}
              </p>
            </div>
          </div>
        </Modal>
      )}

      {/* Write-off Ledger Modal */}
      {writeOffRisk && (
        <Modal
          isOpen={!!writeOffRisk}
          onClose={() => setWriteOffRisk(null)}
          title={`Record EXPIRY Write-Off: ${writeOffRisk.batch_number}`}
          subtitle={`${writeOffRisk.medicine_name} • Current stock: ${writeOffRisk.current_quantity}`}
          maxWidth="md"
          footer={
            <div className="flex items-center justify-end gap-2 w-full text-xs">
              <button
                onClick={() => setWriteOffRisk(null)}
                className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                Cancel
              </button>
              <button
                onClick={() => void handleConfirmWriteOff()}
                disabled={isWritingOff}
                className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold shadow-xs disabled:opacity-50"
              >
                {isWritingOff ? 'Recording...' : 'Confirm EXPIRY Transaction'}
              </button>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            {writeOffError && (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800">
                {writeOffError}
              </div>
            )}
            <div>
              <label className="block text-slate-600 font-semibold mb-1">
                Quantity to Write Off (Max {writeOffRisk.current_quantity})
              </label>
              <input
                type="number"
                min={1}
                max={writeOffRisk.current_quantity}
                value={writeOffQty}
                onChange={(e) => setWriteOffQty(parseInt(e.target.value, 10) || 0)}
                className="w-full px-3 py-2 text-sm font-mono font-bold rounded-xl border border-slate-200"
              />
            </div>
            <div>
              <label className="block text-slate-600 font-semibold mb-1">Audit Notes</label>
              <input
                type="text"
                value={writeOffReason}
                onChange={(e) => setWriteOffReason(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-xl border border-slate-200"
              />
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
