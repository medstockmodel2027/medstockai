import React, { useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type { BackendBatch } from '../../types/api'
import { formatApiError } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import {
  ShieldAlert,
  AlertTriangle,
  Clock,
  RotateCcw,
  Upload,
} from 'lucide-react'

export const RiskCenterPage: React.FC = () => {
  const {
    medicines,
    medicineStocks,
    batches,
    setCurrentPage,
    recordLedgerTransaction,
    addToast,
    pharmacyProfile,
    isLoadingData,
    apiError,
    refreshAllData,
  } = useApp()

  const [activeTab, setActiveTab] = useState<'all' | 'stockout' | 'expiry'>('all')
  const [writeOffBatch, setWriteOffBatch] = useState<BackendBatch | null>(null)
  const [writeOffQty, setWriteOffQty] = useState<number>(0)
  const [writeOffReason, setWriteOffReason] = useState('Expired / near-expiry write-off')
  const [writeOffError, setWriteOffError] = useState<string | null>(null)
  const [isWritingOff, setIsWritingOff] = useState(false)

  const lowStockRisks = useMemo(() => {
    return medicines
      .filter((m) => medicineStocks[m.id]?.is_low_stock)
      .map((m) => {
        const stock = medicineStocks[m.id]
        const available = stock?.available_stock ?? 0
        const total = stock?.total_stock ?? 0
        const expired = stock?.expired_stock ?? 0
        const deficit = Math.max(0, m.reorder_level - available)
        return {
          medicineId: m.id,
          medicineName: m.medicine_name,
          brandName: m.brand_name,
          category: m.category || 'Uncategorized',
          availableStock: available,
          totalStock: total,
          expiredStock: expired,
          reorderLevel: m.reorder_level,
          unit: m.unit,
          deficit,
          urgency: available === 0 ? 'CRITICAL' : 'HIGH',
        }
      })
      .sort((a, b) => a.availableStock - b.availableStock)
  }, [medicines, medicineStocks])

  const expiryRisks = useMemo(() => {
    return batches
      .filter(
        (b) =>
          b.current_stock > 0 &&
          (b.is_expired || b.days_until_expiry <= pharmacyProfile.nearExpiryThresholdDays)
      )
      .map((b) => ({
        batch: b,
        capitalAtRisk: Math.round(b.current_stock * Number(b.purchase_price || 0)),
      }))
      .sort((a, b) => a.batch.days_until_expiry - b.batch.days_until_expiry)
  }, [batches, pharmacyProfile.nearExpiryThresholdDays])

  const totalCapitalAtExpiryRisk = expiryRisks.reduce((sum, r) => sum + r.capitalAtRisk, 0)
  const expiredBatchCount = expiryRisks.filter((r) => r.batch.is_expired).length

  const openWriteOffModal = (batch: BackendBatch) => {
    setWriteOffBatch(batch)
    setWriteOffQty(batch.current_stock)
    setWriteOffReason(
      batch.is_expired ? 'Expired stock write-off' : 'Near-expiry stock write-off'
    )
    setWriteOffError(null)
  }

  const handleConfirmWriteOff = async () => {
    if (!writeOffBatch) return
    setIsWritingOff(true)
    setWriteOffError(null)
    try {
      const tx = await recordLedgerTransaction({
        medicine_id: writeOffBatch.medicine_id,
        batch_id: writeOffBatch.id,
        transaction_type: 'EXPIRY',
        quantity: writeOffQty,
        reference_type: 'RISK_CENTER_EXPIRY',
        notes: writeOffReason.trim() || undefined,
      })
      setWriteOffBatch(null)
      addToast(
        'Expiry Write-Off Recorded',
        `Deducted ${writeOffQty} units from Batch ${writeOffBatch.batch_number} (remaining: ${tx.stock_after}).`,
        'success'
      )
    } catch (err) {
      setWriteOffError(formatApiError(err))
    } finally {
      setIsWritingOff(false)
    }
  }

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Risk Center &amp; Capital Loss Prevention
            </h2>
            <span className="text-xs font-semibold bg-rose-50 text-rose-800 border border-rose-200 px-2.5 py-0.5 rounded-full flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
              {lowStockRisks.length + expiryRisks.length} Live Alerts
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Real low-stock medicines and near-expiry/expired batches derived directly from FastAPI inventory &amp; batch APIs.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setCurrentPage('purchase-imports')}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            Import Replenishment CSV
          </button>
        </div>
      </div>

      <ApiStateBanner
        isLoading={isLoadingData}
        error={apiError}
        onRetry={() => void refreshAllData(false)}
      />

      {/* 3 Executive Risk Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white p-4.5 rounded-2xl border border-rose-200/90 shadow-xs ring-1 ring-rose-50">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-rose-800 uppercase tracking-wider">
              Low-Stock / Out-of-Stock SKUs
            </span>
            <div className="p-2 rounded-xl bg-rose-50 text-rose-600">
              <AlertTriangle className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-rose-700 mt-2">
            {lowStockRisks.length} Medicines
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {lowStockRisks.filter((r) => r.availableStock === 0).length} currently at 0 usable stock
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-amber-200/90 shadow-xs ring-1 ring-amber-50">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-amber-800 uppercase tracking-wider">
              Capital at Expiry Risk
            </span>
            <div className="p-2 rounded-xl bg-amber-50 text-amber-600">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-amber-700 mt-2">
            ₹{totalCapitalAtExpiryRisk.toLocaleString('en-IN')}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {expiryRisks.length} batches within {pharmacyProfile.nearExpiryThresholdDays} days
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-emerald-200/90 shadow-xs ring-1 ring-emerald-50">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-emerald-800 uppercase tracking-wider">
              Expired Batches With Stock
            </span>
            <div className="p-2 rounded-xl bg-emerald-50 text-emerald-600">
              <RotateCcw className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {expiredBatchCount} Batches
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Automatically blocked from POS FEFO sales
          </span>
        </div>
      </div>

      {/* Tab Filter */}
      <div className="flex items-center gap-2 bg-slate-100 p-1 rounded-xl max-w-md">
        <button
          onClick={() => setActiveTab('all')}
          className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-all ${
            activeTab === 'all'
              ? 'bg-white text-slate-900 shadow-2xs'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          All Risks ({lowStockRisks.length + expiryRisks.length})
        </button>
        <button
          onClick={() => setActiveTab('stockout')}
          className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-all ${
            activeTab === 'stockout'
              ? 'bg-white text-slate-900 shadow-2xs'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          Low Stock ({lowStockRisks.length})
        </button>
        <button
          onClick={() => setActiveTab('expiry')}
          className={`flex-1 py-1.5 text-xs font-semibold rounded-lg transition-all ${
            activeTab === 'expiry'
              ? 'bg-white text-slate-900 shadow-2xs'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          Expiries ({expiryRisks.length})
        </button>
      </div>

      {/* Low Stock Section */}
      {(activeTab === 'all' || activeTab === 'stockout') && (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-rose-50 text-rose-600 flex items-center justify-center">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Low-Stock &amp; Reorder Deficit List
                </h3>
                <p className="text-[11px] text-slate-500">
                  Non-expired usable stock compared against configured reorder levels
                </p>
              </div>
            </div>
            <span className="text-xs text-rose-600 font-bold bg-rose-50 px-2.5 py-1 rounded-lg">
              {lowStockRisks.filter((r) => r.urgency === 'CRITICAL').length} Out of Stock
            </span>
          </div>

          {lowStockRisks.length === 0 ? (
            <EmptyState
              title="No low-stock medicines"
              description={
                medicines.length === 0
                  ? 'Add medicines or import purchase invoices to begin monitoring stock thresholds.'
                  : 'All registered medicines are currently above their reorder levels.'
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200">
                  <tr>
                    <th className="py-3 px-4">Medicine Name</th>
                    <th className="py-3 px-3">Category</th>
                    <th className="py-3 px-3">Usable Stock</th>
                    <th className="py-3 px-3">Expired Stock</th>
                    <th className="py-3 px-3">Reorder Level</th>
                    <th className="py-3 px-3">Shortfall</th>
                    <th className="py-3 px-3">Urgency</th>
                    <th className="py-3 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {lowStockRisks.map((risk) => (
                    <tr key={risk.medicineId} className="hover:bg-slate-50/70">
                      <td className="py-3 px-4 font-bold text-slate-900">
                        {risk.medicineName}
                        {risk.brandName ? ` (${risk.brandName})` : ''}
                      </td>
                      <td className="py-3 px-3">
                        <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 text-[11px]">
                          {risk.category}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono font-bold">
                        <span
                          className={
                            risk.availableStock === 0 ? 'text-rose-600' : 'text-slate-800'
                          }
                        >
                          {risk.availableStock} {risk.unit}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono text-slate-500">
                        {risk.expiredStock}
                      </td>
                      <td className="py-3 px-3 font-mono text-slate-700">{risk.reorderLevel}</td>
                      <td className="py-3 px-3 font-mono text-rose-700 font-semibold">
                        {risk.deficit} {risk.unit}
                      </td>
                      <td className="py-3 px-3">
                        <Badge
                          variant={risk.urgency === 'CRITICAL' ? 'critical' : 'high'}
                          size="sm"
                          dot
                        >
                          {risk.urgency}
                        </Badge>
                      </td>
                      <td className="py-3 px-4 text-right">
                        <button
                          onClick={() => setCurrentPage('purchase-imports')}
                          className="px-3 py-1 text-xs font-semibold rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white shadow-2xs transition-colors"
                        >
                          Import Stock
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Expiry Risk Section */}
      {(activeTab === 'all' || activeTab === 'expiry') && (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-amber-50 text-amber-600 flex items-center justify-center">
                <Clock className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Batch Expiry Horizon &amp; Stock Write-Offs
                </h3>
                <p className="text-[11px] text-slate-500">
                  Batches within {pharmacyProfile.nearExpiryThresholdDays} days or already expired
                </p>
              </div>
            </div>
            <span className="text-xs text-amber-800 font-bold bg-amber-50 px-2.5 py-1 rounded-lg">
              ₹{totalCapitalAtExpiryRisk.toLocaleString('en-IN')} Capital At Risk
            </span>
          </div>

          {expiryRisks.length === 0 ? (
            <EmptyState
              title="No expiry risks detected"
              description={
                batches.length === 0
                  ? 'No batches registered yet.'
                  : `No active-stock batches are expired or within ${pharmacyProfile.nearExpiryThresholdDays} days of expiry.`
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200">
                  <tr>
                    <th className="py-3 px-4">Medicine &amp; Batch</th>
                    <th className="py-3 px-3">Expiry Date</th>
                    <th className="py-3 px-3">Days Remaining</th>
                    <th className="py-3 px-3">Current Stock</th>
                    <th className="py-3 px-3">Capital Value</th>
                    <th className="py-3 px-3">Supplier</th>
                    <th className="py-3 px-4 text-right">Ledger Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {expiryRisks.map(({ batch, capitalAtRisk }) => (
                    <tr key={batch.id} className="hover:bg-slate-50/70">
                      <td className="py-3 px-4">
                        <div className="font-bold text-slate-900">
                          {batch.medicine_name || `Medicine #${batch.medicine_id}`}
                        </div>
                        <div className="text-[10px] font-mono text-slate-500">
                          Batch: {batch.batch_number}
                        </div>
                      </td>
                      <td className="py-3 px-3 font-mono font-semibold text-slate-900">
                        {batch.expiry_date}
                      </td>
                      <td className="py-3 px-3 font-mono">
                        <span
                          className={`font-bold ${
                            batch.is_expired
                              ? 'text-rose-600'
                              : batch.days_until_expiry <= 30
                                ? 'text-amber-600'
                                : 'text-slate-700'
                          }`}
                        >
                          {batch.is_expired ? 'EXPIRED' : `${batch.days_until_expiry} days`}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono font-bold text-slate-800">
                        {batch.current_stock} units
                      </td>
                      <td className="py-3 px-3 font-mono font-bold text-amber-700">
                        ₹{capitalAtRisk.toLocaleString('en-IN')}
                      </td>
                      <td className="py-3 px-3 text-slate-600 font-medium">
                        {batch.supplier_name || '—'}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <button
                          onClick={() => openWriteOffModal(batch)}
                          className="px-2.5 py-1 text-xs font-semibold rounded-lg bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200 transition-colors"
                        >
                          Record Expiry Write-Off
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Write-off Ledger Modal */}
      {writeOffBatch && (
        <Modal
          isOpen={!!writeOffBatch}
          onClose={() => setWriteOffBatch(null)}
          title={`Record EXPIRY Write-Off: Batch ${writeOffBatch.batch_number}`}
          subtitle={`${writeOffBatch.medicine_name || ''} • Current stock: ${writeOffBatch.current_stock}`}
          maxWidth="md"
          footer={
            <div className="flex items-center justify-end gap-2 w-full text-xs">
              <button
                onClick={() => setWriteOffBatch(null)}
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
                Quantity to Write Off (Max {writeOffBatch.current_stock})
              </label>
              <input
                type="number"
                min={1}
                max={writeOffBatch.current_stock}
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
