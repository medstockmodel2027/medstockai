import React, { useEffect, useState } from 'react'
import { useApp } from '../../context/AppContext'
import { formatApiError, medstockApi } from '../../services/api'
import type {
  OnboardingConfirmResponse,
  OnboardingPreviewResponse,
  PhysicalCompareResponse,
  ReconciliationReportResponse,
} from '../../types/api'
import { Modal } from '../common/Modal'
import { Badge } from '../common/Badge'
import { Check, ClipboardCheck, Download, Upload } from 'lucide-react'

interface OnboardingModalProps {
  isOpen: boolean
  onClose: () => void
}

export const PilotOnboardingModal: React.FC<OnboardingModalProps> = ({ isOpen, onClose }) => {
  const { refreshAllData, addToast } = useApp()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<OnboardingPreviewResponse | null>(null)
  const [confirmed, setConfirmed] = useState<OnboardingConfirmResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isBusy, setIsBusy] = useState(false)

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] || null
    setFile(selected)
    setPreview(null)
    setConfirmed(null)
    setError(null)
    if (!selected) return

    setIsBusy(true)
    try {
      const res = await medstockApi.previewOnboardingFile(selected)
      setPreview(res)
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setIsBusy(false)
    }
  }

  const handleConfirm = async () => {
    if (!preview?.confirm_payload) return
    setIsBusy(true)
    setError(null)
    try {
      const res = await medstockApi.confirmOnboarding(preview.confirm_payload)
      setConfirmed(res)
      await refreshAllData(true)
      addToast(
        'Pilot Onboarding Complete',
        `Imported ${res.summary.successfully_imported_records} record(s), ${res.batches_created} batch(es), ${res.opening_stock_units_recorded} opening unit(s).`,
        'success'
      )
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setIsBusy(false)
    }
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Pilot Onboarding Import (CSV / Excel XLSX)"
      subtitle="Import Medicine Master, opening stock, batch numbers, expiry dates, and supplier details"
      maxWidth="4xl"
      footer={
        <div className="flex items-center justify-between w-full text-xs">
          <button
            onClick={() => void medstockApi.downloadOnboardingTemplate()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-semibold"
          >
            <Download className="w-3.5 h-3.5" />
            Download Template CSV
          </button>
          <div className="flex items-center gap-2">
            <button
              onClick={onClose}
              className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
            >
              Close
            </button>
            {preview?.can_confirm_valid_rows && !confirmed && (
              <button
                onClick={() => void handleConfirm()}
                disabled={isBusy}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold disabled:opacity-50"
              >
                <Check className="w-4 h-4" />
                Confirm Valid Rows ({preview.summary.successfully_imported_records})
              </button>
            )}
          </div>
        </div>
      }
    >
      <div className="space-y-4 text-xs">
        <label className="block border-2 border-dashed border-slate-200 rounded-2xl p-6 text-center hover:border-emerald-400 cursor-pointer bg-slate-50/60">
          <Upload className="w-6 h-6 text-emerald-600 mx-auto mb-2" />
          <p className="font-semibold text-slate-800">
            {file ? file.name : 'Select UTF-8 CSV or .xlsx workbook'}
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            Validates duplicates, negative stock, missing batch/expiry, and incomplete metadata before saving
          </p>
          <input
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => void handleFileChange(e)}
            className="hidden"
          />
        </label>

        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800">
            {error}
          </div>
        )}

        {preview && (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="text-[10px] font-bold text-slate-400 uppercase block">Total Rows</span>
                <span className="text-lg font-bold font-mono">{preview.summary.total_records}</span>
              </div>
              <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200">
                <span className="text-[10px] font-bold text-emerald-700 uppercase block">Ready</span>
                <span className="text-lg font-bold font-mono text-emerald-800">
                  {preview.summary.successfully_imported_records}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200">
                <span className="text-[10px] font-bold text-rose-700 uppercase block">Rejected</span>
                <span className="text-lg font-bold font-mono text-rose-800">
                  {preview.summary.rejected_records}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-amber-50 border border-amber-200">
                <span className="text-[10px] font-bold text-amber-700 uppercase block">Duplicates</span>
                <span className="text-lg font-bold font-mono text-amber-800">
                  {preview.summary.duplicate_records}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-sky-50 border border-sky-200">
                <span className="text-[10px] font-bold text-sky-700 uppercase block">Missing Meta</span>
                <span className="text-lg font-bold font-mono text-sky-800">
                  {preview.summary.missing_information_records}
                </span>
              </div>
            </div>

            <div className="max-h-60 overflow-y-auto border border-slate-200 rounded-xl">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200 sticky top-0">
                  <tr>
                    <th className="py-2 px-3">Row</th>
                    <th className="py-2 px-3">Medicine</th>
                    <th className="py-2 px-3">Batch / Expiry</th>
                    <th className="py-2 px-3">Opening</th>
                    <th className="py-2 px-3">Status</th>
                    <th className="py-2 px-3">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {preview.rows.map((r) => (
                    <tr key={r.row_number}>
                      <td className="py-2 px-3 font-mono text-slate-500">#{r.row_number}</td>
                      <td className="py-2 px-3 font-semibold text-slate-900">{r.medicine_name}</td>
                      <td className="py-2 px-3 font-mono text-slate-600">
                        {r.batch_number || '—'} / {r.expiry_date || '—'}
                      </td>
                      <td className="py-2 px-3 font-mono">{r.opening_stock}</td>
                      <td className="py-2 px-3">
                        <Badge
                          variant={
                            r.status === 'READY'
                              ? 'success'
                              : r.status === 'DUPLICATE'
                                ? 'warning'
                                : 'critical'
                          }
                          size="sm"
                        >
                          {r.status}
                        </Badge>
                      </td>
                      <td className="py-2 px-3 text-slate-600">
                        {r.errors[0] ||
                          (r.missing_fields.length
                            ? `Missing optional: ${r.missing_fields.join(', ')}`
                            : 'Valid')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {confirmed && (
          <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900">
            <p className="font-bold">
              Onboarding Import Saved ({confirmed.summary.successfully_imported_records} imported,{' '}
              {confirmed.summary.rejected_records} rejected, {confirmed.summary.duplicate_records} duplicates)
            </p>
            <p className="mt-0.5 text-[11px]">
              Medicines created: {confirmed.medicines_created} • Batches created:{' '}
              {confirmed.batches_created} • Opening stock posted to ledger:{' '}
              {confirmed.opening_stock_units_recorded} units
            </p>
          </div>
        )}
      </div>
    </Modal>
  )
}

interface ReconciliationModalProps {
  isOpen: boolean
  onClose: () => void
}

export const ReconciliationModal: React.FC<ReconciliationModalProps> = ({ isOpen, onClose }) => {
  const { refreshAllData, addToast } = useApp()
  const [report, setReport] = useState<ReconciliationReportResponse | null>(null)
  const [physicalMap, setPhysicalMap] = useState<Record<number, string>>({})
  const [comparison, setComparison] = useState<PhysicalCompareResponse | null>(null)
  const [adjustReason, setAdjustReason] = useState('Physical shelf count reconciliation')
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  const loadReport = async () => {
    setIsLoading(true)
    setError(null)
    try {
      const res = await medstockApi.getReconciliationReport()
      setReport(res)
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    if (isOpen) {
      void loadReport()
    }
  }, [isOpen])

  const handleComparePhysical = async () => {
    if (!report) return
    const counts = report.batches
      .filter((b) => physicalMap[b.batch_id] !== undefined && physicalMap[b.batch_id] !== '')
      .map((b) => ({
        batch_id: b.batch_id,
        physical_count: Math.max(0, parseInt(physicalMap[b.batch_id], 10) || 0),
      }))
    if (!counts.length) {
      setError('Enter at least one physical shelf count before running comparison.')
      return
    }
    setError(null)
    try {
      const res = await medstockApi.comparePhysicalCounts(counts)
      setComparison(res)
    } catch (err) {
      setError(formatApiError(err))
    }
  }

  const handleRecordAuditAdjustment = async (batchId: number, physicalCount: number) => {
    if (adjustReason.trim().length < 5) {
      setError('Enter an audit reason of at least 5 characters.')
      return
    }
    setError(null)
    try {
      const res = await medstockApi.applyReconciliationAdjustment({
        batch_id: batchId,
        physical_count: physicalCount,
        reason: adjustReason.trim(),
      })
      addToast('Audit Adjustment Recorded', res.message, 'success')
      await loadReport()
      await refreshAllData(true)
      setComparison(null)
    } catch (err) {
      setError(formatApiError(err))
    }
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Inventory Reconciliation & Physical Count Audit"
      subtitle="Compare Opening Stock + Purchases + Returns - Sales - Expiry + Adjustments vs Batch Stock"
      maxWidth="4xl"
      footer={
        <div className="flex items-center justify-between w-full text-xs">
          <span className="text-slate-500">
            Discrepancies are never auto-adjusted silently; corrections post via the immutable ledger.
          </span>
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-slate-900 text-white font-semibold"
          >
            Close
          </button>
        </div>
      }
    >
      <div className="space-y-4 text-xs">
        {error && (
          <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800">
            {error}
          </div>
        )}

        {isLoading && !report ? (
          <div className="p-8 text-center text-slate-500">Computing reconciliation report...</div>
        ) : report ? (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 font-mono">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="font-sans text-[10px] font-bold text-slate-400 uppercase block">
                  Opening + Purch
                </span>
                <span className="text-base font-bold text-slate-900">
                  {report.total_opening_stock} + {report.total_purchased_stock}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="font-sans text-[10px] font-bold text-slate-400 uppercase block">
                  Sales / Exp WO
                </span>
                <span className="text-base font-bold text-slate-900">
                  -{report.total_sold_stock} / -{report.total_expired_writeoff_stock}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <span className="font-sans text-[10px] font-bold text-slate-400 uppercase block">
                  Net Adjustments
                </span>
                <span className="text-base font-bold text-slate-900">
                  {report.total_adjustment_net >= 0
                    ? `+${report.total_adjustment_net}`
                    : report.total_adjustment_net}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200">
                <span className="font-sans text-[10px] font-bold text-emerald-700 uppercase block">
                  System vs Ledger
                </span>
                <span className="text-base font-bold text-emerald-800">
                  {report.total_current_system_stock} / {report.total_expected_ledger_stock}
                </span>
              </div>
              <div
                className={`p-3 rounded-xl border ${
                  report.net_discrepancy === 0
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                    : 'bg-rose-50 border-rose-200 text-rose-800'
                }`}
              >
                <span className="font-sans text-[10px] font-bold uppercase block">
                  Discrepancy Batches
                </span>
                <span className="text-base font-bold">{report.discrepancy_batches}</span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <input
                type="text"
                value={adjustReason}
                onChange={(e) => setAdjustReason(e.target.value)}
                placeholder="Mandatory audit adjustment reason..."
                className="flex-1 min-w-[220px] px-3 py-1.5 rounded-xl border border-slate-200"
              />
              <button
                onClick={() => void handleComparePhysical()}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-slate-900 text-white font-semibold"
              >
                <ClipboardCheck className="w-3.5 h-3.5" />
                Compare Entered Physical Counts
              </button>
            </div>

            {comparison && (
              <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-950 space-y-2">
                <div className="font-bold">
                  Physical Count Comparison (Read-Only): {comparison.matched_count} matched •{' '}
                  {comparison.shortage_count} shortage • {comparison.surplus_count} surplus (Variance:{' '}
                  {comparison.total_variance_units})
                </div>
                <div className="space-y-1">
                  {comparison.items
                    .filter((i) => i.variance !== 0)
                    .map((i) => (
                      <div key={i.batch_id} className="flex items-center justify-between gap-2 text-[11px]">
                        <span>
                          {i.medicine_name} ({i.batch_number}): System {i.system_stock} vs Physical{' '}
                          {i.physical_count} ({i.variance > 0 ? `+${i.variance}` : i.variance})
                        </span>
                        <button
                          onClick={() => void handleRecordAuditAdjustment(i.batch_id, i.physical_count)}
                          className="px-2.5 py-1 rounded-lg bg-amber-900 text-white font-semibold"
                        >
                          Record Auditable ADJUSTMENT
                        </button>
                      </div>
                    ))}
                </div>
              </div>
            )}

            <div className="max-h-64 overflow-y-auto border border-slate-200 rounded-xl">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200 sticky top-0">
                  <tr>
                    <th className="py-2 px-3">Medicine & Batch</th>
                    <th className="py-2 px-2">Open</th>
                    <th className="py-2 px-2">Purch</th>
                    <th className="py-2 px-2">Sold</th>
                    <th className="py-2 px-2">Adj</th>
                    <th className="py-2 px-2">Ledger Exp</th>
                    <th className="py-2 px-2">System</th>
                    <th className="py-2 px-2">Status</th>
                    <th className="py-2 px-3">Physical Count</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {report.batches.map((b) => (
                    <tr key={b.batch_id}>
                      <td className="py-2 px-3 font-sans">
                        <div className="font-bold text-slate-900">{b.medicine_name}</div>
                        <div className="text-[10px] text-slate-500 font-mono">{b.batch_number}</div>
                      </td>
                      <td className="py-2 px-2">{b.opening_stock}</td>
                      <td className="py-2 px-2">+{b.purchased_stock}</td>
                      <td className="py-2 px-2">-{b.sold_stock}</td>
                      <td className="py-2 px-2">{b.adjustment_net}</td>
                      <td className="py-2 px-2 font-bold">{b.expected_ledger_stock}</td>
                      <td className="py-2 px-2 font-bold">{b.current_system_stock}</td>
                      <td className="py-2 px-2 font-sans">
                        <Badge variant={b.discrepancy === 0 ? 'success' : 'critical'} size="sm">
                          {b.status}
                        </Badge>
                      </td>
                      <td className="py-2 px-3">
                        <input
                          type="number"
                          min={0}
                          placeholder={String(b.current_system_stock)}
                          value={physicalMap[b.batch_id] ?? ''}
                          onChange={(e) =>
                            setPhysicalMap((prev) => ({
                              ...prev,
                              [b.batch_id]: e.target.value,
                            }))
                          }
                          className="w-20 px-2 py-1 rounded-lg border border-slate-200 text-slate-900"
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  )
}
