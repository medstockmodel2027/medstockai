import React, { useState } from 'react'
import { useApp } from '../../context/AppContext'
import type {
  BackendPurchaseInvoice,
  PurchaseImportPreviewResponse,
} from '../../types/api'
import { formatApiError, medstockApi } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import {
  Truck,
  Upload,
  FileText,
  Search,
  IndianRupee,
  Eye,
  Download,
  FileSpreadsheet,
  AlertTriangle,
  CheckCircle2,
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

export const PurchaseImportsPage: React.FC = () => {
  const {
    purchaseInvoices,
    previewPurchaseCsv,
    confirmPurchaseImport,
    addToast,
    isLoadingData,
    apiError,
    refreshAllData,
  } = useApp()

  const [searchQuery, setSearchQuery] = useState('')
  const [selectedInvoice, setSelectedInvoice] = useState<BackendPurchaseInvoice | null>(null)

  // Two-stage CSV Import modal state
  const [isImportModalOpen, setIsImportModalOpen] = useState(false)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewData, setPreviewData] = useState<PurchaseImportPreviewResponse | null>(null)
  const [isPreviewing, setIsPreviewing] = useState(false)
  const [isConfirming, setIsConfirming] = useState(false)
  const [importError, setImportError] = useState<string | null>(null)

  const filteredInvoices = purchaseInvoices.filter((inv) => {
    const q = searchQuery.toLowerCase().trim()
    if (!q) return true
    return (
      inv.supplier_invoice_number.toLowerCase().includes(q) ||
      inv.supplier_name.toLowerCase().includes(q)
    )
  })

  const totalProcurementValue = purchaseInvoices.reduce(
    (sum, inv) => sum + Number(inv.total_invoice_amount || 0),
    0
  )

  const uniqueSuppliersCount = new Set(
    purchaseInvoices.map((inv) => inv.supplier_name.trim().toLowerCase())
  ).size

  const handleDownloadTemplate = async () => {
    try {
      const { filename, content } = await medstockApi.downloadPurchaseTemplate()
      triggerBrowserDownload(filename, content)
      addToast('Template Downloaded', `Downloaded ${filename} from FastAPI backend.`, 'info')
    } catch (err) {
      addToast('Download Failed', formatApiError(err), 'error')
    }
  }

  const handleDownloadSample = async () => {
    try {
      const { filename, content } = await medstockApi.downloadPurchaseSample()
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
      const preview = await previewPurchaseCsv(file)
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
      const saved = await confirmPurchaseImport(previewData.confirm_payload)
      setIsImportModalOpen(false)
      setSelectedFile(null)
      setPreviewData(null)
      addToast(
        'Purchase Invoice Imported',
        `Imported ${saved.supplier_invoice_number} (${saved.lines.length} lines, ₹${Number(
          saved.total_invoice_amount
        ).toLocaleString('en-IN')}) and updated stock ledger.`,
        'success'
      )
    } catch (err) {
      setImportError(formatApiError(err))
    } finally {
      setIsConfirming(false)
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
              Purchase Bill Ingestion &amp; Distributor Invoices
            </h2>
            <span className="text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 px-2.5 py-0.5 rounded-full">
              CSV Two-Stage Import
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Upload UTF-8 purchase invoice CSVs, preview Medicine Master matches &amp; totals, and commit atomically through the ledger.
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
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            Import Purchase CSV
          </button>
        </div>
      </div>

      <ApiStateBanner
        isLoading={isLoadingData}
        error={apiError}
        onRetry={() => void refreshAllData(false)}
      />

      {/* Overview Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Imported Purchase Bills
            </span>
            <div className="p-2 rounded-xl bg-blue-50 text-blue-600">
              <FileText className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            {purchaseInvoices.length} Bills
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Across {uniqueSuppliersCount} distributor(s)
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Total Imported Value
            </span>
            <div className="p-2 rounded-xl bg-emerald-50 text-emerald-600">
              <IndianRupee className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-2">
            ₹{totalProcurementValue.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </div>
          <span className="text-[11px] text-emerald-700 font-semibold mt-0.5 block">
            Decimal precision (with GST)
          </span>
        </div>

        <div className="bg-white p-4.5 rounded-2xl border border-slate-200/80 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Import Pipeline
            </span>
            <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600">
              <Truck className="w-4 h-4" />
            </div>
          </div>
          <div className="text-base font-bold text-slate-900 mt-2 flex items-center gap-2">
            <span>FastAPI CSV Ledger</span>
            <Badge variant={apiError ? 'critical' : 'success'} size="sm" dot>
              {apiError ? 'Offline' : 'Ready'}
            </Badge>
          </div>
          <span className="text-[11px] text-slate-500 mt-0.5 block">
            Atomic preview → confirm with duplicate checks
          </span>
        </div>
      </div>

      {/* Invoices List or Empty State */}
      {!isLoadingData && purchaseInvoices.length === 0 ? (
        <EmptyState
          title={apiError ? 'Unable to load purchase invoices' : 'No purchase invoices imported yet'}
          description={
            apiError
              ? 'Check backend connectivity and click Retry.'
              : 'Upload a distributor purchase CSV (or download the Sample CSV) to preview and import stock into your dispensary.'
          }
          actionLabel={apiError ? 'Retry' : 'Import Purchase CSV'}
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
            <div className="relative max-w-sm w-full">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search by invoice #, supplier name..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-slate-50/50"
              />
            </div>
            <div className="text-xs text-slate-500">
              Showing <strong>{filteredInvoices.length}</strong> purchase bills
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200/80">
                <tr>
                  <th className="py-3 px-4">Invoice # &amp; Date</th>
                  <th className="py-3 px-3">Supplier</th>
                  <th className="py-3 px-3">Source File</th>
                  <th className="py-3 px-3">Lines</th>
                  <th className="py-3 px-3">Total Amount</th>
                  <th className="py-3 px-3">Status</th>
                  <th className="py-3 px-4 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredInvoices.map((inv) => (
                  <tr
                    key={inv.id}
                    className="hover:bg-slate-50/70 transition-colors cursor-pointer group"
                    onClick={() => setSelectedInvoice(inv)}
                  >
                    <td className="py-3 px-4">
                      <div className="font-bold font-mono text-slate-900 group-hover:text-emerald-700 transition-colors">
                        {inv.supplier_invoice_number}
                      </div>
                      <div className="text-[11px] text-slate-500">Date: {inv.invoice_date}</div>
                    </td>
                    <td className="py-3 px-3 font-semibold text-slate-900">{inv.supplier_name}</td>
                    <td className="py-3 px-3 text-slate-500 font-mono text-[11px]">
                      {inv.source_filename || 'API JSON'}
                    </td>
                    <td className="py-3 px-3 font-mono font-semibold text-slate-800">
                      {inv.lines.length} lines
                    </td>
                    <td className="py-3 px-3 font-mono font-bold text-slate-900">
                      ₹{Number(inv.total_invoice_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </td>
                    <td className="py-3 px-3">
                      <Badge variant="success" size="sm">
                        {inv.import_status}
                      </Badge>
                    </td>
                    <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <button
                        onClick={() => setSelectedInvoice(inv)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                        title="View Bill Details"
                      >
                        <Eye className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Invoice Detail Modal */}
      {selectedInvoice && (
        <Modal
          isOpen={!!selectedInvoice}
          onClose={() => setSelectedInvoice(null)}
          title={`Purchase Invoice: ${selectedInvoice.supplier_invoice_number}`}
          subtitle={`Supplier: ${selectedInvoice.supplier_name} • Date: ${selectedInvoice.invoice_date}`}
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <span className="text-slate-500 font-mono">
                ID #{selectedInvoice.id} • Status: {selectedInvoice.import_status}
              </span>
              <button
                onClick={() => setSelectedInvoice(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-semibold"
              >
                Close
              </button>
            </div>
          }
        >
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-3 bg-slate-50 p-3.5 rounded-xl border border-slate-100 text-xs">
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Total Invoice Amount</span>
                <p className="text-base font-bold font-mono text-slate-900 mt-0.5">
                  ₹{Number(selectedInvoice.total_invoice_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </p>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Lines Imported</span>
                <p className="text-base font-bold font-mono text-slate-900 mt-0.5">
                  {selectedInvoice.lines.length}
                </p>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Source File</span>
                <p className="text-xs font-mono text-slate-700 mt-1 truncate">
                  {selectedInvoice.source_filename || 'Direct API Confirm'}
                </p>
              </div>
            </div>

            <div className="border border-slate-200 rounded-xl overflow-hidden text-xs">
              <table className="w-full text-left">
                <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                  <tr>
                    <th className="py-2.5 px-3">Medicine</th>
                    <th className="py-2.5 px-3">Batch #</th>
                    <th className="py-2.5 px-3">Expiry</th>
                    <th className="py-2.5 px-3">Paid + Free</th>
                    <th className="py-2.5 px-3">Cost / MRP</th>
                    <th className="py-2.5 px-3">GST %</th>
                    <th className="py-2.5 px-3">Line Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {selectedInvoice.lines.map((ln) => (
                    <tr key={ln.id} className="hover:bg-slate-50/50">
                      <td className="py-2.5 px-3 font-sans font-bold text-slate-900">
                        {ln.medicine_name || `Medicine #${ln.medicine_id}`}
                        {ln.brand_name ? ` (${ln.brand_name})` : ''}
                      </td>
                      <td className="py-2.5 px-3 font-bold text-slate-700">{ln.batch_number}</td>
                      <td className="py-2.5 px-3">{ln.expiry_date}</td>
                      <td className="py-2.5 px-3">
                        {ln.quantity_purchased}
                        {ln.free_quantity > 0 ? (
                          <span className="text-emerald-700 font-semibold"> +{ln.free_quantity}</span>
                        ) : null}
                      </td>
                      <td className="py-2.5 px-3">
                        ₹{ln.purchase_price} / ₹{ln.mrp}
                      </td>
                      <td className="py-2.5 px-3">{ln.gst_percent}%</td>
                      <td className="py-2.5 px-3 font-bold text-slate-900">₹{ln.line_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </Modal>
      )}

      {/* Two-Stage CSV Upload Modal */}
      {isImportModalOpen && (
        <Modal
          isOpen={isImportModalOpen}
          onClose={resetModal}
          title="Import Purchase Invoice CSV"
          subtitle="Stage A: Preview & validate against Medicine Master → Stage B: Atomic ledger import"
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full text-xs">
              <span className="text-slate-500">
                {previewData
                  ? previewData.can_import
                    ? `Ready: ${previewData.valid_rows} valid lines (₹${previewData.total_invoice_amount})`
                    : `${previewData.error_rows} error row(s) / ${previewData.errors.length} invoice error(s)`
                  : 'Select a UTF-8 .csv file to preview'}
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
                  {isConfirming ? 'Importing...' : 'Confirm & Import Invoice'}
                </button>
              </div>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            <div className="p-4 border-2 border-dashed border-slate-200 rounded-xl bg-slate-50/70">
              <label className="block font-semibold text-slate-700 mb-2">
                Upload Purchase Invoice CSV (UTF-8, max 2 MB)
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
                Validating CSV against Medicine Master and existing batches...
              </div>
            )}

            {importError && (
              <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-xl text-rose-900 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                <div>
                  <p className="font-bold">Import Error</p>
                  <p className="mt-0.5">{importError}</p>
                </div>
              </div>
            )}

            {previewData && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50 p-3 rounded-xl border border-slate-200">
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Supplier</span>
                    <p className="font-bold text-slate-900 mt-0.5">
                      {previewData.supplier_name || '—'}
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Invoice #</span>
                    <p className="font-bold font-mono text-slate-900 mt-0.5">
                      {previewData.invoice_number || '—'}
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Units to Add</span>
                    <p className="font-bold font-mono text-emerald-700 mt-0.5">
                      {previewData.total_units_to_add} ({previewData.total_quantity} +{' '}
                      {previewData.total_free_quantity} free)
                    </p>
                  </div>
                  <div>
                    <span className="text-[10px] text-slate-400 uppercase font-bold">Total Amount</span>
                    <p className="font-bold font-mono text-slate-900 mt-0.5">
                      ₹{previewData.total_invoice_amount}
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

                {previewData.can_import && (
                  <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-emerald-900 flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>
                      Preview validated with 0 errors. Click <strong>Confirm &amp; Import Invoice</strong> to commit atomically.
                    </span>
                  </div>
                )}

                <div className="border border-slate-200 rounded-xl overflow-x-auto max-h-64">
                  <table className="w-full text-left text-[11px]">
                    <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                      <tr>
                        <th className="py-2 px-2.5">Row</th>
                        <th className="py-2 px-2.5">Medicine</th>
                        <th className="py-2 px-2.5">Match</th>
                        <th className="py-2 px-2.5">Batch</th>
                        <th className="py-2 px-2.5">Qty + Free</th>
                        <th className="py-2 px-2.5">Amount</th>
                        <th className="py-2 px-2.5">Validation</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {previewData.rows.map((row) => (
                        <tr
                          key={row.row_number}
                          className={row.errors.length > 0 ? 'bg-rose-50/40' : ''}
                        >
                          <td className="py-2 px-2.5 font-mono">{row.row_number}</td>
                          <td className="py-2 px-2.5 font-semibold text-slate-900">
                            {row.medicine_name}
                            {row.brand_name ? ` (${row.brand_name})` : ''}
                          </td>
                          <td className="py-2 px-2.5">
                            <Badge
                              variant={row.match_status === 'matched' ? 'success' : 'critical'}
                              size="sm"
                            >
                              {row.match_status}
                            </Badge>
                          </td>
                          <td className="py-2 px-2.5 font-mono">
                            {row.batch_number}
                            {row.batch_action && (
                              <span className="block text-[10px] text-slate-400">
                                {row.batch_action}
                              </span>
                            )}
                          </td>
                          <td className="py-2 px-2.5 font-mono">
                            {row.quantity ?? '—'} + {row.free_quantity}
                          </td>
                          <td className="py-2 px-2.5 font-mono font-semibold">
                            {row.line_amount ? `₹${row.line_amount}` : '—'}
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
