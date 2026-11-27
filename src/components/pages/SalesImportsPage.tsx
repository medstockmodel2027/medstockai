import React, { useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type {
  BackendSalesInvoice,
  SalesImportPreviewResponse,
} from '../../types/api'
import { formatApiError, medstockApi } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import {
  Receipt,
  Upload,
  Search,
  CheckCircle2,
  AlertTriangle,
  Download,
  FileSpreadsheet,
  RotateCcw,
  XCircle,
} from 'lucide-react'

function triggerBrowserDownload(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export const SalesImportsPage: React.FC = () => {
  const {
    salesInvoices,
    previewSalesCsv,
    confirmSalesImport,
    cancelSalesInvoice,
    recordSalesReturn,
    addToast,
    isLoadingData,
    apiError,
    refreshAllData,
  } = useApp()

  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'COMPLETED' | 'CANCELLED'>('ALL')
  const [selectedInvoice, setSelectedInvoice] = useState<BackendSalesInvoice | null>(null)

  // Two-stage CSV Import modal state
  const [isImportModalOpen, setIsImportModalOpen] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewData, setPreviewData] = useState<SalesImportPreviewResponse | null>(null)
  const [isPreviewing, setIsPreviewing] = useState(false)
  const [isConfirming, setIsConfirming] = useState(false)
  const [importError, setImportError] = useState<string | null>(null)

  // Cancellation & Customer Return state
  const [cancelReason, setCancelReason] = useState('Cancelled at billing counter')
  const [isCancelling, setIsCancelling] = useState(false)
  const [returnMedId, setReturnMedId] = useState<number>(0)
  const [returnBatchId, setReturnBatchId] = useState<number | undefined>(undefined)
  const [returnQty, setReturnQty] = useState<number>(1)
  const [returnNotes, setReturnNotes] = useState('Customer return')
  const [isReturning, setIsReturning] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const filteredInvoices = useMemo(() => {
    return salesInvoices.filter((inv) => {
      if (statusFilter !== 'ALL' && inv.import_status !== statusFilter) return false
      const q = searchQuery.toLowerCase().trim()
      if (!q) return true
      return (
        inv.invoice_number.toLowerCase().includes(q) ||
        inv.import_source.toLowerCase().includes(q) ||
        (inv.customer_reference || '').toLowerCase().includes(q)
      )
    })
  }, [salesInvoices, statusFilter, searchQuery])

  const completedInvoices = useMemo(
    () => salesInvoices.filter((inv) => inv.import_status === 'COMPLETED'),
    [salesInvoices]
  )

  const totalCompletedSales = completedInvoices.reduce(
    (sum, inv) => sum + Number(inv.total_amount || 0),
    0
  )
  const totalTaxCollected = completedInvoices.reduce(
    (sum, inv) => sum + Number(inv.tax_amount || 0),
    0
  )
  const totalUnitsSold = completedInvoices.reduce(
    (sum, inv) => sum + inv.lines.reduce((lSum, ln) => lSum + ln.quantity_sold, 0),
    0
  )

  const handleDownloadTemplate = async () => {
    try {
      const { filename, content } = await medstockApi.downloadSalesTemplate()
      triggerBrowserDownload(filename, content)
      addToast('Template Downloaded', `Downloaded ${filename} from FastAPI backend.`, 'info')
    } catch (err) {
      addToast('Download Failed', formatApiError(err), 'error')
    }
  }

  const handleDownloadSample = async () => {
    try {
      const { filename, content } = await medstockApi.downloadSalesSample()
      triggerBrowserDownload(filename, content)
      addToast('Sample CSV Downloaded', `Downloaded ${filename} from FastAPI backend.`, 'info')
    } catch (err) {
      addToast('Download Failed', formatApiError(err), 'error')
    }
  }

  const handleFileSelected = async (file: File | null) => {
    setSelectedFile(file)
    setPreviewData(null)
    setImportError(null)
    if (!file) return

    setIsPreviewing(true)
    try {
      const preview = await previewSalesCsv(file)
      setPreviewData(preview)
    } catch (err) {
      setImportError(formatApiError(err))
    } finally {
      setIsPreviewing(false)
    }
  }

  const handleConfirmImport = async () => {
    if (!previewData?.confirm_payload) return
    setIsConfirming(true)
    setImportError(null)
    try {
      const res = await confirmSalesImport(previewData.confirm_payload)
      setIsImportModalOpen(false)
      setSelectedFile(null)
      setPreviewData(null)
      addToast(
        'Sales Import Complete',
        `Imported ${res.imported_count} sales invoice(s) using FEFO batch allocation.`,
        'success'
      )
    } catch (err) {
      setImportError(formatApiError(err))
    } finally {
      setIsConfirming(false)
    }
  }

  const openInvoiceDetail = (inv: BackendSalesInvoice) => {
    setSelectedInvoice(inv)
    const firstLine = inv.lines[0]
    setReturnMedId(firstLine?.medicine_id ?? 0)
    setReturnBatchId(firstLine?.batch_allocations[0]?.batch_id)
    setReturnQty(1)
    setActionError(null)
  }

  const handleCancelInvoice = async () => {
    if (!selectedInvoice) return
    setIsCancelling(true)
    setActionError(null)
    try {
      const res = await cancelSalesInvoice(selectedInvoice.id, cancelReason)
      setSelectedInvoice(res.invoice)
      addToast(
        'Sale Cancelled & Reversed',
        `Invoice ${res.invoice.invoice_number} cancelled; posted ${res.reversal_transactions.length} compensating reversal(s).`,
        'success'
      )
    } catch (err) {
      setActionError(formatApiError(err))
    } finally {
      setIsCancelling(false)
    }
  }

  const handleRecordReturn = async () => {
    if (!selectedInvoice || !returnMedId) return
    setIsReturning(true)
    setActionError(null)
    try {
      const res = await recordSalesReturn(selectedInvoice.id, {
        medicine_id: returnMedId,
        batch_id: returnBatchId,
        quantity: returnQty,
        notes: returnNotes.trim() || undefined,
      })
      addToast(
        'Customer Return Recorded',
        `Returned ${returnQty} unit(s) against ${res.invoice_number} (Ledger TX #${res.transaction.id}).`,
        'success'
      )
    } catch (err) {
      setActionError(formatApiError(err))
    } finally {
      setIsReturning(false)
    }
  }

  const resetModal = () => {
    setIsImportModalOpen(false)
    setSelectedFile(null)
    setPreviewData(null)
    setImportError(null)
  }

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Retail Sales Bills &amp; POS CSV Ingestion
            </h2>
            <span className="text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-0.5 rounded-full">
              FEFO Ledger Deducted
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Upload daily POS CSV exports, inspect FEFO batch allocations &amp; expired exclusions, and confirm atomically.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => void handleDownloadTemplate()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs"
          >
            <Download className="w-3.5 h-3.5" />
            CSV Template
          </button>
          <button
            onClick={() => void handleDownloadSample()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" />
            Sample CSV
          </button>
          <button
            onClick={() => {
              resetModal()
              setIsImportModalOpen(true)
            }}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            Import Sales CSV
          </button>
        </div>
      </div>

      <ApiStateBanner
        isLoading={isLoadingData}
        error={apiError}
        onRetry={() => void refreshAllData(false)}
      />

      {/* Sales Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Imported Sales Bills
          </span>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {salesInvoices.length}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            {completedInvoices.length} completed •{' '}
            {salesInvoices.length - completedInvoices.length} cancelled
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Units Dispensed
          </span>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {totalUnitsSold} Units
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Allocated across non-expired FEFO batches
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Completed Sales Revenue
          </span>
          <div className="text-2xl font-bold font-mono text-emerald-700 mt-2">
            ₹{totalCompletedSales.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            GST collected: ₹{totalTaxCollected.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider block">
            Allocation Policy
          </span>
          <div className="text-base font-bold text-slate-900 mt-2 flex items-center gap-2">
            <span>FEFO Enforced</span>
            <Badge variant="success" size="sm" dot>
              Active
            </Badge>
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Expired batches excluded automatically
          </span>
        </div>
      </div>

      {/* Invoices Table or Empty State */}
      {!isLoadingData && salesInvoices.length === 0 ? (
        <EmptyState
          title={apiError ? 'Unable to load sales invoices' : 'No sales invoices imported yet'}
          description={
            apiError
              ? 'Resolve the backend connection error above and retry.'
              : 'Upload a daily POS sales CSV to preview FEFO batch allocations and deduct inventory via the ledger.'
          }
          actionLabel={apiError ? 'Retry' : 'Import Sales CSV'}
          onAction={() => {
            if (apiError) {
              void refreshAllData(false)
            } else {
              resetModal()
              setIsImportModalOpen(true)
            }
          }}
        />
      ) : (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative w-64">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search invoice #, source, customer..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-slate-50/50"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
                className="py-2 px-3 text-xs rounded-xl border border-slate-200 bg-slate-50/50 font-medium text-slate-700"
              >
                <option value="ALL">All Statuses</option>
                <option value="COMPLETED">COMPLETED</option>
                <option value="CANCELLED">CANCELLED</option>
              </select>
            </div>
            <div className="text-xs text-slate-500">
              Showing <strong>{filteredInvoices.length}</strong> sales invoices
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200/80">
                <tr>
                  <th className="py-3 px-4">Invoice # &amp; Timestamp</th>
                  <th className="py-3 px-3">Import Source</th>
                  <th className="py-3 px-3">Lines / Units</th>
                  <th className="py-3 px-3">Discount</th>
                  <th className="py-3 px-3">GST Tax</th>
                  <th className="py-3 px-3">Total Amount</th>
                  <th className="py-3 px-3">Status</th>
                  <th className="py-3 px-4 text-right">Audit / Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredInvoices.map((inv) => {
                  const units = inv.lines.reduce((s, ln) => s + ln.quantity_sold, 0)
                  const isCancelled = inv.import_status === 'CANCELLED'
                  return (
                    <tr
                      key={inv.id}
                      className={`hover:bg-slate-50/70 transition-colors cursor-pointer ${
                        isCancelled ? 'bg-rose-50/20' : ''
                      }`}
                      onClick={() => openInvoiceDetail(inv)}
                    >
                      <td className="py-3 px-4">
                        <div className="font-bold font-mono text-slate-900 flex items-center gap-1.5">
                          <Receipt className="w-3.5 h-3.5 text-slate-400" />
                          {inv.invoice_number}
                        </div>
                        <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                          {inv.invoice_datetime.slice(0, 19).replace('T', ' ')}
                        </div>
                      </td>
                      <td className="py-3 px-3">
                        <span className="inline-block px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-medium text-[11px]">
                          {inv.import_source}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono font-semibold text-slate-800">
                        {inv.lines.length} lines ({units} units)
                      </td>
                      <td className="py-3 px-3 font-mono text-slate-600">₹{inv.discount_amount}</td>
                      <td className="py-3 px-3 font-mono text-slate-600">₹{inv.tax_amount}</td>
                      <td className="py-3 px-3 font-mono font-bold text-slate-900">
                        ₹{Number(inv.total_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-3 px-3">
                        <Badge variant={isCancelled ? 'critical' : 'success'} size="sm" dot>
                          {inv.import_status}
                        </Badge>
                      </td>
                      <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => openInvoiceDetail(inv)}
                          className="px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-700 hover:text-emerald-800 hover:bg-slate-100"
                        >
                          Inspect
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

      {/* Sales Invoice Detail, Cancellation & Return Modal */}
      {selectedInvoice && (
        <Modal
          isOpen={!!selectedInvoice}
          onClose={() => setSelectedInvoice(null)}
          title={`Sales Invoice: ${selectedInvoice.invoice_number}`}
          subtitle={`Source: ${selectedInvoice.import_source} • Status: ${selectedInvoice.import_status}`}
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <span className="text-slate-500 font-mono">Invoice ID #{selectedInvoice.id}</span>
              <button
                onClick={() => setSelectedInvoice(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-semibold"
              >
                Close
              </button>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            {actionError && (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800">
                {actionError}
              </div>
            )}

            <div className="grid grid-cols-3 gap-3 bg-slate-50 p-3 rounded-xl border border-slate-100 font-mono">
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-sans font-bold">Total</span>
                <p className="text-base font-bold text-emerald-700 mt-0.5">
                  ₹{selectedInvoice.total_amount}
                </p>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-sans font-bold">GST Tax</span>
                <p className="text-base font-bold text-slate-900 mt-0.5">
                  ₹{selectedInvoice.tax_amount}
                </p>
              </div>
              <div>
                <span className="text-[10px] text-slate-400 uppercase font-sans font-bold">Discount</span>
                <p className="text-base font-bold text-slate-900 mt-0.5">
                  ₹{selectedInvoice.discount_amount}
                </p>
              </div>
            </div>

            <div className="border border-slate-200 rounded-xl overflow-hidden">
              <table className="w-full text-left">
                <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                  <tr>
                    <th className="py-2 px-3">Medicine</th>
                    <th className="py-2 px-3">Qty</th>
                    <th className="py-2 px-3">Price</th>
                    <th className="py-2 px-3">FEFO Batch Allocations</th>
                    <th className="py-2 px-3">Line Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {selectedInvoice.lines.map((ln) => (
                    <tr key={ln.id}>
                      <td className="py-2 px-3 font-bold text-slate-900">
                        {ln.medicine_name || `Medicine #${ln.medicine_id}`}
                      </td>
                      <td className="py-2 px-3 font-mono">{ln.quantity_sold}</td>
                      <td className="py-2 px-3 font-mono">₹{ln.unit_selling_price}</td>
                      <td className="py-2 px-3 font-mono text-[11px]">
                        {ln.batch_allocations.map((a) => (
                          <div key={a.id}>
                            {a.batch_number || `Batch #${a.batch_id}`}: {a.quantity_allocated} units
                            (TX #{a.inventory_transaction_id})
                          </div>
                        ))}
                      </td>
                      <td className="py-2 px-3 font-mono font-bold">₹{ln.total_line_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {selectedInvoice.import_status === 'CANCELLED' ? (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-900">
                <strong>Cancelled Invoice:</strong> {selectedInvoice.cancellation_reason || 'Reversed'} (
                {selectedInvoice.cancelled_at?.slice(0, 19).replace('T', ' ')})
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-100">
                <div className="p-3 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
                  <div className="font-bold text-slate-800 flex items-center gap-1.5">
                    <XCircle className="w-4 h-4 text-rose-600" />
                    Cancel &amp; Reverse Sale
                  </div>
                  <input
                    type="text"
                    value={cancelReason}
                    onChange={(e) => setCancelReason(e.target.value)}
                    placeholder="Cancellation reason"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white"
                  />
                  <button
                    onClick={() => void handleCancelInvoice()}
                    disabled={isCancelling}
                    className="w-full py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold disabled:opacity-50"
                  >
                    {isCancelling ? 'Reversing...' : 'Cancel Invoice & Reverse Stock'}
                  </button>
                </div>

                <div className="p-3 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
                  <div className="font-bold text-slate-800 flex items-center gap-1.5">
                    <RotateCcw className="w-4 h-4 text-emerald-600" />
                    Record Customer Return
                  </div>
                  <div className="flex gap-2">
                    <select
                      value={returnMedId}
                      onChange={(e) => {
                        const medId = Number(e.target.value)
                        setReturnMedId(medId)
                        const matched = selectedInvoice.lines.find((ln) => ln.medicine_id === medId)
                        setReturnBatchId(matched?.batch_allocations[0]?.batch_id)
                      }}
                      className="flex-1 px-2 py-1.5 rounded-lg border border-slate-200 bg-white"
                    >
                      {selectedInvoice.lines.map((ln) => (
                        <option key={ln.id} value={ln.medicine_id}>
                          {ln.medicine_name || `#${ln.medicine_id}`} (Sold: {ln.quantity_sold})
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min={1}
                      value={returnQty}
                      onChange={(e) => setReturnQty(parseInt(e.target.value, 10) || 1)}
                      className="w-16 px-2 py-1.5 rounded-lg border border-slate-200 bg-white font-mono"
                    />
                  </div>
                  {(() => {
                    const activeLine = selectedInvoice.lines.find(
                      (ln) => ln.medicine_id === returnMedId
                    )
                    if (!activeLine || activeLine.batch_allocations.length <= 1) return null
                    return (
                      <select
                        value={returnBatchId ?? ''}
                        onChange={(e) => setReturnBatchId(Number(e.target.value))}
                        aria-label="Select batch for return"
                        className="w-full px-2 py-1.5 rounded-lg border border-slate-200 bg-white font-mono text-[11px]"
                      >
                        {activeLine.batch_allocations.map((alloc) => (
                          <option key={alloc.id} value={alloc.batch_id}>
                            Batch {alloc.batch_number || `#${alloc.batch_id}`} (Allocated:{' '}
                            {alloc.quantity_allocated})
                          </option>
                        ))}
                      </select>
                    )
                  })()}
                  <input
                    type="text"
                    value={returnNotes}
                    onChange={(e) => setReturnNotes(e.target.value)}
                    placeholder="Return notes"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white"
                  />
                  <button
                    onClick={() => void handleRecordReturn()}
                    disabled={isReturning}
                    className="w-full py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold disabled:opacity-50"
                  >
                    {isReturning ? 'Recording Return...' : 'Post RETURN Transaction'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </Modal>
      )}

      {/* Two-Stage Sales CSV Upload Modal */}
      {isImportModalOpen && (
        <Modal
          isOpen={isImportModalOpen}
          onClose={resetModal}
          title="Import Sales / POS CSV"
          subtitle="Stage A: Validate & simulate FEFO allocation → Stage B: Atomic deduction via ledger"
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <span className="text-slate-500">
                {previewData
                  ? previewData.can_import
                    ? `Ready: ${previewData.importable_invoices} invoice(s) • ₹${previewData.total_amount}`
                    : `${previewData.error_rows} error row(s)`
                  : 'Select a UTF-8 POS .csv file to preview'}
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={resetModal}
                  className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
                >
                  Cancel
                </button>
                <button
                  onClick={() => void handleConfirmImport()}
                  disabled={!previewData?.can_import || isConfirming || isPreviewing}
                  className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold shadow-xs disabled:opacity-50"
                >
                  {isConfirming ? 'Importing...' : 'Confirm & Deduct Stock'}
                </button>
              </div>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            <div className="p-4 border-2 border-dashed border-slate-200 rounded-xl bg-slate-50/70">
              <label className="block font-semibold text-slate-700 mb-2">
                Upload Daily POS Sales CSV (UTF-8, max 2 MB)
              </label>
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => void handleFileSelected(e.target.files?.[0] || null)}
                className="block w-full text-xs text-slate-600 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-emerald-600 file:text-white file:font-semibold hover:file:bg-emerald-700"
              />
              {selectedFile && (
                <p className="text-[11px] text-slate-500 mt-1.5 font-mono">
                  Selected: {selectedFile.name} ({Math.ceil(selectedFile.size / 1024)} KB)
                </p>
              )}
            </div>

            {isPreviewing && (
              <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl text-slate-600 font-medium">
                Validating POS CSV and simulating FEFO batch allocations...
              </div>
            )}

            {importError && (
              <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-xl text-rose-900 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                <div>
                  <p className="font-bold">Sales Import Error</p>
                  <p className="mt-0.5">{importError}</p>
                </div>
              </div>
            )}

            {previewData && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50 p-3 rounded-xl border border-slate-200">
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Invoices</span>
                    <p className="font-bold font-mono text-slate-900 mt-0.5">
                      {previewData.importable_invoices} / {previewData.total_invoices} importable
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Units Sold</span>
                    <p className="font-bold font-mono text-slate-900 mt-0.5">
                      {previewData.total_quantity}
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Total Sales</span>
                    <p className="font-bold font-mono text-emerald-700 mt-0.5">
                      ₹{previewData.total_amount}
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Cancelled Bills</span>
                    <p className="font-bold font-mono text-amber-700 mt-0.5">
                      {previewData.cancelled_invoices.length} skipped
                    </p>
                  </div>
                </div>

                {previewData.errors.length > 0 && (
                  <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-900 space-y-1">
                    {previewData.errors.map((err, i) => (
                      <p key={i}>• {err}</p>
                    ))}
                  </div>
                )}

                {previewData.duplicate_invoices.length > 0 && (
                  <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-900">
                    Duplicate invoices already imported: {previewData.duplicate_invoices.join(', ')}
                  </div>
                )}

                {previewData.warnings.length > 0 && (
                  <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-amber-900 space-y-1">
                    {previewData.warnings.map((w, i) => (
                      <p key={i}>• {w}</p>
                    ))}
                  </div>
                )}

                {previewData.can_import && (
                  <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-emerald-900 flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>
                      FEFO allocations verified against non-expired stock. Click{' '}
                      <strong>Confirm &amp; Deduct Stock</strong> to import.
                    </span>
                  </div>
                )}

                <div className="border border-slate-200 rounded-xl overflow-x-auto max-h-64">
                  <table className="w-full text-left text-[11px]">
                    <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                      <tr>
                        <th className="py-2 px-2.5">Invoice</th>
                        <th className="py-2 px-2.5">Medicine</th>
                        <th className="py-2 px-2.5">Status</th>
                        <th className="py-2 px-2.5">Qty</th>
                        <th className="py-2 px-2.5">Proposed FEFO Batches</th>
                        <th className="py-2 px-2.5">Line Total</th>
                        <th className="py-2 px-2.5">Validation</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {previewData.rows.map((row) => (
                        <tr
                          key={row.row_number}
                          className={row.errors.length > 0 ? 'bg-rose-50/40' : ''}
                        >
                          <td className="py-2 px-2.5 font-mono">{row.invoice_number}</td>
                          <td className="py-2 px-2.5 font-semibold text-slate-900">
                            {row.medicine_name}
                          </td>
                          <td className="py-2 px-2.5">
                            <Badge
                              variant={
                                row.match_status === 'matched'
                                  ? 'success'
                                  : row.match_status === 'cancelled'
                                    ? 'warning'
                                    : 'critical'
                              }
                              size="sm"
                            >
                              {row.match_status}
                            </Badge>
                          </td>
                          <td className="py-2 px-2.5 font-mono">{row.quantity ?? '—'}</td>
                          <td className="py-2 px-2.5 font-mono">
                            {row.proposed_allocations.length > 0
                              ? row.proposed_allocations
                                  .map((a) => `${a.batch_number} (${a.quantity_allocated})`)
                                  .join(', ')
                              : '—'}
                          </td>
                          <td className="py-2 px-2.5 font-mono font-semibold">
                            {row.total_line_amount ? `₹${row.total_line_amount}` : '—'}
                          </td>
                          <td className="py-2 px-2.5">
                            {row.errors.length > 0 ? (
                              <span className="text-rose-700 font-medium">
                                {row.errors.join(' ')}
                              </span>
                            ) : row.warnings.length > 0 ? (
                              <span className="text-amber-700">{row.warnings.join(' ')}</span>
                            ) : (
                              <span className="text-emerald-700 font-semibold">Valid</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </Modal>
      )}
    </div>
  )
}
