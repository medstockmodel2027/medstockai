import React, { useMemo, useState } from 'react'
import { useApp } from '../../context/AppContext'
import type { BackendMedicine, TransactionType } from '../../types/api'
import { formatApiError } from '../../services/api'
import { Badge } from '../common/Badge'
import { Modal } from '../common/Modal'
import { EmptyState } from '../common/EmptyState'
import { ApiStateBanner } from '../common/ApiStateBanner'
import { PilotOnboardingModal, ReconciliationModal } from '../inventory/PilotToolsModal'
import {
  Search,
  Filter,
  ArrowUpDown,
  Boxes,
  Eye,
  SlidersHorizontal,
  MapPin,
  Download,
  Plus,
  History,
  Upload,
  ClipboardCheck,
} from 'lucide-react'

export const InventoryPage: React.FC = () => {
  const {
    medicines,
    medicineStocks,
    batches,
    transactions,
    searchQuery,
    setSearchQuery,
    pharmacyProfile,
    addToast,
    isLoadingData,
    apiError,
    refreshAllData,
    createMedicine,
    createBatch,
    recordLedgerTransaction,
  } = useApp()

  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [stockStatusFilter, setStockStatusFilter] = useState<string>('all')
  const [expiryStatusFilter, setExpiryStatusFilter] = useState<string>('all')
  const [sortBy, setSortBy] = useState<'name' | 'stock-asc' | 'stock-desc' | 'valuation'>('stock-asc')

  const [selectedMedicine, setSelectedMedicine] = useState<BackendMedicine | null>(null)
  const [isAdjustModalOpen, setIsAdjustModalOpen] = useState(false)
  const [adjustBatchId, setAdjustBatchId] = useState<number>(0)
  const [adjustType, setAdjustType] = useState<TransactionType>('ADJUSTMENT')
  const [adjustQty, setAdjustQty] = useState<number>(1)
  const [adjustNotes, setAdjustNotes] = useState<string>('Physical audit reconciliation')
  const [isSubmittingTx, setIsSubmittingTx] = useState(false)
  const [modalError, setModalError] = useState<string | null>(null)

  // Add Medicine Modal
  const [isAddMedOpen, setIsAddMedOpen] = useState(false)
  const [newMedName, setNewMedName] = useState('')
  const [newBrandName, setNewBrandName] = useState('')
  const [newGenericName, setNewGenericName] = useState('')
  const [newCategory, setNewCategory] = useState('Analgesics')
  const [newUnit, setNewUnit] = useState('strip')
  const [newReorderLevel, setNewReorderLevel] = useState(10)
  const [isCreatingMed, setIsCreatingMed] = useState(false)

  // Add Batch Modal
  const [isAddBatchOpen, setIsAddBatchOpen] = useState(false)
  const [batchMedId, setBatchMedId] = useState<number>(0)
  const [batchNumber, setBatchNumber] = useState('')
  const [batchExpiry, setBatchExpiry] = useState('')
  const [batchQty, setBatchQty] = useState(50)
  const [batchCost, setBatchCost] = useState('20.00')
  const [batchMrp, setBatchMrp] = useState('30.00')
  const [batchSupplier, setBatchSupplier] = useState('')
  const [batchRack, setBatchRack] = useState('')
  const [isCreatingBatch, setIsCreatingBatch] = useState(false)
  const [isOnboardingOpen, setIsOnboardingOpen] = useState(false)
  const [isReconciliationOpen, setIsReconciliationOpen] = useState(false)

  const categories = useMemo(() => {
    const set = new Set<string>()
    medicines.forEach((m) => {
      if (m.category) set.add(m.category)
    })
    return ['all', ...Array.from(set).sort()]
  }, [medicines])

  const getMedicineBatches = (medId: number) => batches.filter((b) => b.medicine_id === medId)

  const getMedicineValuation = (medId: number) =>
    getMedicineBatches(medId).reduce(
      (sum, b) => sum + b.current_stock * Number(b.purchase_price || 0),
      0
    )

  const filteredMedicines = useMemo(() => {
    return medicines
      .filter((med) => {
        const medBatches = batches.filter((b) => b.medicine_id === med.id)
        const stock = medicineStocks[med.id]
        const availableStock = stock?.available_stock ?? 0
        const totalStock = stock?.total_stock ?? 0
        const isLow = Boolean(stock?.is_low_stock)
        const q = searchQuery.toLowerCase().trim()

        const matchesSearch =
          !q ||
          med.medicine_name.toLowerCase().includes(q) ||
          (med.brand_name || '').toLowerCase().includes(q) ||
          (med.generic_name || '').toLowerCase().includes(q) ||
          (med.category || '').toLowerCase().includes(q) ||
          medBatches.some((b) => b.batch_number.toLowerCase().includes(q))

        const matchesCategory =
          categoryFilter === 'all' || (med.category || '') === categoryFilter

        const matchesStock =
          stockStatusFilter === 'all'
            ? true
            : stockStatusFilter === 'low_stock'
              ? isLow && availableStock > 0
              : stockStatusFilter === 'out_of_stock'
                ? totalStock === 0
                : !isLow && availableStock > 0

        const matchesExpiry =
          expiryStatusFilter === 'all'
            ? true
            : expiryStatusFilter === 'near_expiry'
              ? medBatches.some(
                  (b) =>
                    b.current_stock > 0 &&
                    (b.is_expired || b.days_until_expiry <= pharmacyProfile.nearExpiryThresholdDays)
                )
              : !medBatches.some(
                  (b) =>
                    b.current_stock > 0 &&
                    (b.is_expired || b.days_until_expiry <= pharmacyProfile.nearExpiryThresholdDays)
                )

        return matchesSearch && matchesCategory && matchesStock && matchesExpiry
      })
      .sort((a, b) => {
        const stockA = medicineStocks[a.id]?.total_stock ?? 0
        const stockB = medicineStocks[b.id]?.total_stock ?? 0
        if (sortBy === 'name') return a.medicine_name.localeCompare(b.medicine_name)
        if (sortBy === 'stock-asc') return stockA - stockB
        if (sortBy === 'stock-desc') return stockB - stockA
        if (sortBy === 'valuation') return getMedicineValuation(b.id) - getMedicineValuation(a.id)
        return 0
      })
  }, [
    medicines,
    batches,
    medicineStocks,
    searchQuery,
    categoryFilter,
    stockStatusFilter,
    expiryStatusFilter,
    sortBy,
    pharmacyProfile.nearExpiryThresholdDays,
  ])

  const handleOpenAdjust = (med: BackendMedicine) => {
    const medBatches = getMedicineBatches(med.id)
    setSelectedMedicine(med)
    setAdjustBatchId(medBatches[0]?.id ?? 0)
    setAdjustType('ADJUSTMENT')
    setAdjustQty(1)
    setAdjustNotes('Physical audit reconciliation')
    setModalError(null)
    setIsAdjustModalOpen(true)
  }

  const handleSaveLedgerMovement = async () => {
    if (!selectedMedicine || !adjustBatchId) {
      setModalError('Select a batch before posting a ledger movement.')
      return
    }
    setIsSubmittingTx(true)
    setModalError(null)
    try {
      const tx = await recordLedgerTransaction({
        medicine_id: selectedMedicine.id,
        batch_id: adjustBatchId,
        transaction_type: adjustType,
        quantity: adjustQty,
        reference_type: 'UI_MANUAL_LEDGER',
        notes: adjustNotes.trim() || undefined,
      })
      setIsAdjustModalOpen(false)
      addToast(
        'Ledger Entry Recorded',
        `${tx.transaction_type} updated batch stock from ${tx.stock_before} to ${tx.stock_after}.`,
        'success'
      )
    } catch (err) {
      setModalError(formatApiError(err))
    } finally {
      setIsSubmittingTx(false)
    }
  }

  const handleCreateMedicine = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsCreatingMed(true)
    setModalError(null)
    try {
      const created = await createMedicine({
        medicine_name: newMedName.trim(),
        brand_name: newBrandName.trim() || null,
        generic_name: newGenericName.trim() || null,
        category: newCategory.trim() || null,
        unit: newUnit.trim() || 'strip',
        reorder_level: newReorderLevel,
      })
      setIsAddMedOpen(false)
      setNewMedName('')
      setNewBrandName('')
      setNewGenericName('')
      addToast('Medicine Added', `${created.medicine_name} registered in Medicine Master.`, 'success')
    } catch (err) {
      setModalError(formatApiError(err))
    } finally {
      setIsCreatingMed(false)
    }
  }

  const handleCreateBatch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!batchMedId) {
      setModalError('Please select a medicine.')
      return
    }
    setIsCreatingBatch(true)
    setModalError(null)
    try {
      const created = await createBatch({
        medicine_id: batchMedId,
        batch_number: batchNumber.trim(),
        expiry_date: batchExpiry,
        quantity_received: batchQty,
        purchase_price: batchCost,
        mrp: batchMrp,
        supplier_name: batchSupplier.trim() || null,
        storage_location: batchRack.trim() || null,
      })
      setIsAddBatchOpen(false)
      setBatchNumber('')
      addToast(
        'Batch Registered',
        `Batch ${created.batch_number} created with opening stock ${created.current_stock}.`,
        'success'
      )
    } catch (err) {
      setModalError(formatApiError(err))
    } finally {
      setIsCreatingBatch(false)
    }
  }

  const handleExportCsv = () => {
    const header = [
      'id',
      'medicine_name',
      'brand_name',
      'generic_name',
      'category',
      'unit',
      'total_stock',
      'available_stock',
      'expired_stock',
      'reorder_level',
    ].join(',')
    const lines = filteredMedicines.map((m) => {
      const s = medicineStocks[m.id]
      return [
        m.id,
        JSON.stringify(m.medicine_name),
        JSON.stringify(m.brand_name || ''),
        JSON.stringify(m.generic_name || ''),
        JSON.stringify(m.category || ''),
        JSON.stringify(m.unit),
        s?.total_stock ?? 0,
        s?.available_stock ?? 0,
        s?.expired_stock ?? 0,
        m.reorder_level,
      ].join(',')
    })
    const blob = new Blob([[header, ...lines].join('\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `medstock_inventory_${new Date().toISOString().slice(0, 10)}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    addToast('Inventory CSV Exported', `Exported ${filteredMedicines.length} medicines.`, 'info')
  }

  const selectedMedBatches = selectedMedicine ? getMedicineBatches(selectedMedicine.id) : []
  const selectedMedTxs = selectedMedicine
    ? transactions.filter((t) => t.medicine_id === selectedMedicine.id).slice(0, 10)
    : []

  return (
    <div className="space-y-6">
      {/* Page Title & Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Master Medicine &amp; Batch Inventory
            </h2>
            <span className="text-xs font-semibold bg-slate-100 text-slate-700 px-2.5 py-0.5 rounded-full border border-slate-200">
              {filteredMedicines.length} of {medicines.length} SKUs
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Live stock totals, FEFO batches, expiry analytics, and ledger-backed stock movements.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setIsOnboardingOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs"
          >
            <Upload className="w-3.5 h-3.5" />
            Pilot Import (CSV/XLSX)
          </button>
          <button
            onClick={() => setIsReconciliationOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs"
          >
            <ClipboardCheck className="w-3.5 h-3.5" />
            Reconcile Stock
          </button>
          <button
            onClick={handleExportCsv}
            disabled={filteredMedicines.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>
          <button
            onClick={() => {
              setModalError(null)
              setBatchMedId(medicines[0]?.id ?? 0)
              setIsAddBatchOpen(true)
            }}
            disabled={medicines.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 transition-colors shadow-2xs disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" />
            Register Batch
          </button>
          <button
            onClick={() => {
              setModalError(null)
              setIsAddMedOpen(true)
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Medicine
          </button>
        </div>
      </div>

      <ApiStateBanner
        isLoading={isLoadingData}
        error={apiError}
        onRetry={() => void refreshAllData(false)}
      />

      {/* Filter Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Filter by name, brand, generic, batch..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-600 bg-slate-50/50"
            />
          </div>

          <div className="flex items-center gap-2">
            <Filter className="w-4 h-4 text-slate-400 shrink-0 hidden sm:block" />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-slate-50/50 font-medium text-slate-700"
            >
              <option value="all">All Categories ({medicines.length})</option>
              {categories
                .filter((c) => c !== 'all')
                .map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
            </select>
          </div>

          <div>
            <select
              value={stockStatusFilter}
              onChange={(e) => setStockStatusFilter(e.target.value)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-slate-50/50 font-medium text-slate-700"
            >
              <option value="all">All Stock Statuses</option>
              <option value="low_stock">Low Stock (Under Reorder)</option>
              <option value="in_stock">Healthy Stock</option>
              <option value="out_of_stock">Out of Stock (0 Units)</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <ArrowUpDown className="w-4 h-4 text-slate-400 shrink-0 hidden sm:block" />
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-slate-50/50 font-medium text-slate-700"
            >
              <option value="stock-asc">Stock: Low to High</option>
              <option value="stock-desc">Stock: High to Low</option>
              <option value="valuation">Valuation: High to Low</option>
              <option value="name">Medicine Name: A to Z</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 text-xs">
          <span className="text-slate-400 text-[11px] font-semibold">Quick Filters:</span>
          <button
            onClick={() => {
              setStockStatusFilter(stockStatusFilter === 'low_stock' ? 'all' : 'low_stock')
            }}
            className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors ${
              stockStatusFilter === 'low_stock'
                ? 'bg-rose-50 text-rose-800 border-rose-300'
                : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
            }`}
          >
            Low Stock Only
          </button>
          <button
            onClick={() =>
              setExpiryStatusFilter(expiryStatusFilter === 'near_expiry' ? 'all' : 'near_expiry')
            }
            className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors ${
              expiryStatusFilter === 'near_expiry'
                ? 'bg-amber-50 text-amber-800 border-amber-300'
                : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'
            }`}
          >
            Near-Expiry / Expired Batches
          </button>
          {(categoryFilter !== 'all' ||
            stockStatusFilter !== 'all' ||
            expiryStatusFilter !== 'all' ||
            searchQuery) && (
            <button
              onClick={() => {
                setCategoryFilter('all')
                setStockStatusFilter('all')
                setExpiryStatusFilter('all')
                setSearchQuery('')
              }}
              className="text-xs text-rose-600 hover:underline font-semibold ml-auto"
            >
              Reset Filters
            </button>
          )}
        </div>
      </div>

      {/* Empty or Table */}
      {!isLoadingData && medicines.length === 0 ? (
        <EmptyState
          title={apiError ? 'Unable to load medicines' : 'No medicines in database yet'}
          description={
            apiError
              ? 'Resolve the backend connection error above and click Retry.'
              : 'Add your first medicine to Medicine Master or import a purchase CSV after registering medicines.'
          }
          actionLabel={apiError ? 'Retry Connection' : 'Add First Medicine'}
          onAction={() => {
            if (apiError) {
              void refreshAllData(false)
            } else {
              setModalError(null)
              setIsAddMedOpen(true)
            }
          }}
        />
      ) : filteredMedicines.length === 0 ? (
        <EmptyState
          title="No medicines match your filters"
          description="Try broadening your search term or resetting category and stock status filters."
          actionLabel="Reset All Filters"
          onAction={() => {
            setCategoryFilter('all')
            setStockStatusFilter('all')
            setExpiryStatusFilter('all')
            setSearchQuery('')
          }}
        />
      ) : (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider border-b border-slate-200/80">
                <tr>
                  <th className="py-3 px-4">Medicine &amp; Brand</th>
                  <th className="py-3 px-3">Category</th>
                  <th className="py-3 px-3">Total Stock</th>
                  <th className="py-3 px-3">Available / Expired</th>
                  <th className="py-3 px-3">Reorder Level</th>
                  <th className="py-3 px-3">Earliest Batch (FEFO)</th>
                  <th className="py-3 px-3">Latest Cost / MRP</th>
                  <th className="py-3 px-3">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredMedicines.map((med) => {
                  const medBatches = getMedicineBatches(med.id)
                  const stock = medicineStocks[med.id]
                  const totalStock = stock?.total_stock ?? 0
                  const availStock = stock?.available_stock ?? 0
                  const expStock = stock?.expired_stock ?? 0
                  const isLow = Boolean(stock?.is_low_stock)
                  const nearestBatch = medBatches[0]

                  return (
                    <tr
                      key={med.id}
                      className="hover:bg-slate-50/80 transition-colors group cursor-pointer"
                      onClick={() => setSelectedMedicine(med)}
                    >
                      <td className="py-3 px-4">
                        <div className="font-bold text-slate-900 group-hover:text-emerald-700 transition-colors">
                          {med.medicine_name}
                          {med.brand_name ? (
                            <span className="text-slate-500 font-medium"> ({med.brand_name})</span>
                          ) : null}
                        </div>
                        <div className="text-[11px] text-slate-500 font-medium line-clamp-1">
                          {med.generic_name || 'No generic salt specified'}
                        </div>
                        <div className="text-[10px] text-slate-400 mt-0.5">
                          Unit: {med.unit} • ID #{med.id}
                        </div>
                      </td>

                      <td className="py-3 px-3">
                        <span className="inline-block px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-medium text-[11px]">
                          {med.category || 'Uncategorized'}
                        </span>
                      </td>

                      <td className="py-3 px-3 font-mono">
                        <div
                          className={`text-sm font-bold ${
                            availStock === 0
                              ? 'text-rose-600'
                              : isLow
                                ? 'text-amber-600'
                                : 'text-slate-900'
                          }`}
                        >
                          {totalStock}
                        </div>
                        <div className="text-[10px] text-slate-400">{medBatches.length} batches</div>
                      </td>

                      <td className="py-3 px-3 font-mono">
                        <div className="font-semibold text-emerald-700">{availStock} usable</div>
                        {expStock > 0 && (
                          <div className="text-[10px] text-rose-600 font-semibold">
                            {expStock} expired
                          </div>
                        )}
                      </td>

                      <td className="py-3 px-3 font-mono text-slate-700">
                        {med.reorder_level} {med.unit}
                      </td>

                      <td className="py-3 px-3">
                        {nearestBatch ? (
                          <div>
                            <div className="flex items-center gap-1 font-mono text-[11px] text-slate-800">
                              <span>{nearestBatch.batch_number}</span>
                              {nearestBatch.expiry_status !== 'normal' && (
                                <span
                                  className={`w-2 h-2 rounded-full ${
                                    nearestBatch.is_expired ? 'bg-rose-500' : 'bg-amber-500'
                                  }`}
                                />
                              )}
                            </div>
                            <div className="text-[10px] text-slate-500">
                              Exp: {nearestBatch.expiry_date} (
                              {nearestBatch.is_expired
                                ? 'Expired'
                                : `${nearestBatch.days_until_expiry}d`}
                              )
                            </div>
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">No batches</span>
                        )}
                      </td>

                      <td className="py-3 px-3 font-mono">
                        {nearestBatch ? (
                          <>
                            <div className="font-semibold text-slate-900">
                              ₹{Number(nearestBatch.purchase_price).toFixed(2)}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              MRP: ₹{Number(nearestBatch.mrp).toFixed(2)}
                            </div>
                          </>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>

                      <td className="py-3 px-3">
                        {availStock === 0 ? (
                          <Badge variant="critical" size="sm" dot>
                            Out of Stock
                          </Badge>
                        ) : isLow ? (
                          <Badge variant="warning" size="sm" dot>
                            Low Stock
                          </Badge>
                        ) : (
                          <Badge variant="success" size="sm" dot>
                            In Stock
                          </Badge>
                        )}
                      </td>

                      <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            onClick={() => setSelectedMedicine(med)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                            title="Inspect Batches & Ledger"
                          >
                            <Eye className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => handleOpenAdjust(med)}
                            disabled={medBatches.length === 0}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-emerald-700 hover:bg-emerald-50 transition-colors disabled:opacity-40"
                            title="Record Ledger Movement"
                          >
                            <SlidersHorizontal className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Batch & Ledger Inspection Modal */}
      {selectedMedicine && !isAdjustModalOpen && (
        <Modal
          isOpen={!!selectedMedicine}
          onClose={() => setSelectedMedicine(null)}
          title={`${selectedMedicine.medicine_name}${
            selectedMedicine.brand_name ? ` (${selectedMedicine.brand_name})` : ''
          }`}
          subtitle={`Generic: ${selectedMedicine.generic_name || 'N/A'} • Category: ${
            selectedMedicine.category || 'Uncategorized'
          }`}
          maxWidth="2xl"
          footer={
            <div className="flex items-center justify-between w-full">
              <span className="text-xs text-slate-500">
                Medicine ID #{selectedMedicine.id} • Unit: {selectedMedicine.unit}
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => handleOpenAdjust(selectedMedicine)}
                  disabled={selectedMedBatches.length === 0}
                  className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white transition-colors disabled:opacity-50"
                >
                  Post Ledger Movement
                </button>
                <button
                  onClick={() => setSelectedMedicine(null)}
                  className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 transition-colors"
                >
                  Close
                </button>
              </div>
            </div>
          }
        >
          <div className="space-y-4">
            <div className="grid grid-cols-4 gap-3 bg-slate-50 p-3.5 rounded-xl border border-slate-100 text-xs">
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Total Stock</span>
                <p className="text-base font-bold font-mono text-slate-900 mt-0.5">
                  {medicineStocks[selectedMedicine.id]?.total_stock ?? 0} {selectedMedicine.unit}
                </p>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Available</span>
                <p className="text-base font-bold font-mono text-emerald-700 mt-0.5">
                  {medicineStocks[selectedMedicine.id]?.available_stock ?? 0}
                </p>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Expired Stock</span>
                <p className="text-base font-bold font-mono text-rose-600 mt-0.5">
                  {medicineStocks[selectedMedicine.id]?.expired_stock ?? 0}
                </p>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold">Reorder Level</span>
                <p className="text-base font-bold font-mono text-slate-900 mt-0.5">
                  {selectedMedicine.reorder_level}
                </p>
              </div>
            </div>

            <div>
              <h4 className="text-xs font-bold text-slate-900 mb-2 flex items-center gap-1.5">
                <Boxes className="w-4 h-4 text-emerald-600" />
                Batches (FEFO Order • {selectedMedBatches.length})
              </h4>

              {selectedMedBatches.length === 0 ? (
                <div className="p-5 text-center text-xs text-slate-500 bg-slate-50 rounded-xl border border-slate-100">
                  No batches recorded yet. Register a batch or import a purchase CSV.
                </div>
              ) : (
                <div className="border border-slate-200 rounded-xl overflow-hidden text-xs">
                  <table className="w-full text-left">
                    <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                      <tr>
                        <th className="py-2.5 px-3">Batch #</th>
                        <th className="py-2.5 px-3">Rack</th>
                        <th className="py-2.5 px-3">Stock / Recv</th>
                        <th className="py-2.5 px-3">Expiry</th>
                        <th className="py-2.5 px-3">Status</th>
                        <th className="py-2.5 px-3">Cost / MRP</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {selectedMedBatches.map((batch) => (
                        <tr key={batch.id} className="hover:bg-slate-50/50">
                          <td className="py-2.5 px-3 font-mono font-bold text-slate-900">
                            {batch.batch_number}
                          </td>
                          <td className="py-2.5 px-3 text-slate-600">
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="w-3 h-3 text-slate-400" />
                              {batch.storage_location || '—'}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 font-mono font-semibold text-slate-900">
                            {batch.current_stock} / {batch.quantity_received}
                          </td>
                          <td className="py-2.5 px-3 font-mono">
                            <div>{batch.expiry_date}</div>
                            <span className="text-[10px] text-slate-400">
                              {batch.is_expired ? 'Expired' : `${batch.days_until_expiry}d left`}
                            </span>
                          </td>
                          <td className="py-2.5 px-3">
                            <Badge
                              variant={
                                batch.expiry_status === 'expired'
                                  ? 'critical'
                                  : batch.expiry_status === 'near_expiry'
                                    ? 'warning'
                                    : 'success'
                              }
                              size="sm"
                            >
                              {batch.expiry_status}
                            </Badge>
                          </td>
                          <td className="py-2.5 px-3 font-mono">
                            ₹{Number(batch.purchase_price).toFixed(2)} / ₹
                            {Number(batch.mrp).toFixed(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div>
              <h4 className="text-xs font-bold text-slate-900 mb-2 flex items-center gap-1.5">
                <History className="w-4 h-4 text-indigo-600" />
                Recent Ledger Transactions ({selectedMedTxs.length})
              </h4>
              {selectedMedTxs.length === 0 ? (
                <p className="text-xs text-slate-400">No ledger movements recorded yet.</p>
              ) : (
                <div className="border border-slate-200 rounded-xl overflow-hidden text-xs">
                  <table className="w-full text-left">
                    <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
                      <tr>
                        <th className="py-2 px-3">Type</th>
                        <th className="py-2 px-3">Batch</th>
                        <th className="py-2 px-3">Delta</th>
                        <th className="py-2 px-3">Before → After</th>
                        <th className="py-2 px-3">Reference</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 font-mono">
                      {selectedMedTxs.map((tx) => (
                        <tr key={tx.id}>
                          <td className="py-2 px-3 font-sans font-bold">{tx.transaction_type}</td>
                          <td className="py-2 px-3">{tx.batch_number || `#${tx.batch_id}`}</td>
                          <td
                            className={`py-2 px-3 font-bold ${
                              tx.stock_delta >= 0 ? 'text-emerald-700' : 'text-rose-600'
                            }`}
                          >
                            {tx.stock_delta >= 0 ? `+${tx.stock_delta}` : tx.stock_delta}
                          </td>
                          <td className="py-2 px-3">
                            {tx.stock_before} → {tx.stock_after}
                          </td>
                          <td className="py-2 px-3 font-sans text-slate-500">
                            {tx.reference_type ? `${tx.reference_type} #${tx.reference_id || ''}` : tx.notes || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </Modal>
      )}

      {/* Post Ledger Movement Modal */}
      {selectedMedicine && isAdjustModalOpen && (
        <Modal
          isOpen={isAdjustModalOpen}
          onClose={() => setIsAdjustModalOpen(false)}
          title={`Record Ledger Movement: ${selectedMedicine.medicine_name}`}
          subtitle="Updates batch stock atomically via POST /api/transactions"
          maxWidth="md"
          footer={
            <div className="flex items-center justify-end gap-2 w-full">
              <button
                onClick={() => setIsAdjustModalOpen(false)}
                className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                Cancel
              </button>
              <button
                onClick={() => void handleSaveLedgerMovement()}
                disabled={isSubmittingTx}
                className="px-4 py-2 text-xs font-semibold rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-50"
              >
                {isSubmittingTx ? 'Posting...' : 'Submit Ledger Entry'}
              </button>
            </div>
          }
        >
          <div className="space-y-4 text-xs">
            {modalError && (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800">
                {modalError}
              </div>
            )}

            <div>
              <label className="block text-slate-600 font-semibold mb-1">Target Batch</label>
              <select
                value={adjustBatchId}
                onChange={(e) => setAdjustBatchId(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-white font-mono"
              >
                {selectedMedBatches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.batch_number} (Stock: {b.current_stock}, Exp: {b.expiry_date})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-slate-600 font-semibold mb-1">Transaction Type</label>
              <select
                value={adjustType}
                onChange={(e) => setAdjustType(e.target.value as TransactionType)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-white font-semibold"
              >
                <option value="ADJUSTMENT">ADJUSTMENT (Signed +N or -N)</option>
                <option value="PURCHASE">PURCHASE (+N stock in)</option>
                <option value="EXPIRY">EXPIRY (-N expired write-off)</option>
                <option value="RETURN">RETURN (+N customer restock)</option>
              </select>
            </div>

            <div>
              <label className="block text-slate-600 font-semibold mb-1">
                Quantity {adjustType === 'ADJUSTMENT' ? '(Signed non-zero)' : '(Positive integer > 0)'}
              </label>
              <input
                type="number"
                value={adjustQty}
                onChange={(e) => setAdjustQty(parseInt(e.target.value, 10) || 0)}
                className="w-full px-3 py-2 text-sm font-mono font-bold rounded-xl border border-slate-200"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-semibold mb-1">Notes / Audit Reason</label>
              <input
                type="text"
                value={adjustNotes}
                onChange={(e) => setAdjustNotes(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200"
              />
            </div>
          </div>
        </Modal>
      )}

      {/* Add Medicine Modal */}
      {isAddMedOpen && (
        <Modal
          isOpen={isAddMedOpen}
          onClose={() => setIsAddMedOpen(false)}
          title="Add Medicine to Master Catalog"
          subtitle="Creates a Medicine record via POST /api/medicines"
          maxWidth="md"
          footer={
            <div className="flex justify-end gap-2 w-full">
              <button
                type="button"
                onClick={() => setIsAddMedOpen(false)}
                className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="add-medicine-form"
                disabled={isCreatingMed}
                className="px-4 py-2 text-xs font-semibold rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-50"
              >
                {isCreatingMed ? 'Saving...' : 'Create Medicine'}
              </button>
            </div>
          }
        >
          <form id="add-medicine-form" onSubmit={handleCreateMedicine} className="space-y-3 text-xs">
            {modalError && (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800">
                {modalError}
              </div>
            )}
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Medicine Name *</label>
              <input
                required
                value={newMedName}
                onChange={(e) => setNewMedName(e.target.value)}
                placeholder="e.g. Paracetamol 650mg"
                className="w-full px-3 py-2 rounded-xl border border-slate-200"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Brand Name</label>
                <input
                  value={newBrandName}
                  onChange={(e) => setNewBrandName(e.target.value)}
                  placeholder="e.g. Dolo 650"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Generic Salt</label>
                <input
                  value={newGenericName}
                  onChange={(e) => setNewGenericName(e.target.value)}
                  placeholder="e.g. Paracetamol"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Category</label>
                <input
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Unit *</label>
                <input
                  required
                  value={newUnit}
                  onChange={(e) => setNewUnit(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Reorder Level</label>
                <input
                  type="number"
                  min={0}
                  value={newReorderLevel}
                  onChange={(e) => setNewReorderLevel(parseInt(e.target.value, 10) || 0)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
            </div>
          </form>
        </Modal>
      )}

      {/* Register Batch Modal */}
      {isAddBatchOpen && (
        <Modal
          isOpen={isAddBatchOpen}
          onClose={() => setIsAddBatchOpen(false)}
          title="Register New Inventory Batch"
          subtitle="Creates batch and opening PURCHASE ledger entry via POST /api/batches"
          maxWidth="md"
          footer={
            <div className="flex justify-end gap-2 w-full">
              <button
                type="button"
                onClick={() => setIsAddBatchOpen(false)}
                className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="add-batch-form"
                disabled={isCreatingBatch}
                className="px-4 py-2 text-xs font-semibold rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-50"
              >
                {isCreatingBatch ? 'Registering...' : 'Register Batch'}
              </button>
            </div>
          }
        >
          <form id="add-batch-form" onSubmit={handleCreateBatch} className="space-y-3 text-xs">
            {modalError && (
              <div className="p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800">
                {modalError}
              </div>
            )}
            <div>
              <label className="block font-semibold text-slate-600 mb-1">Medicine *</label>
              <select
                value={batchMedId}
                onChange={(e) => setBatchMedId(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-white"
              >
                {medicines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.medicine_name} {m.brand_name ? `(${m.brand_name})` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Batch Number *</label>
                <input
                  required
                  value={batchNumber}
                  onChange={(e) => setBatchNumber(e.target.value)}
                  placeholder="e.g. DOLO-2026-01"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Expiry Date *</label>
                <input
                  required
                  type="date"
                  value={batchExpiry}
                  onChange={(e) => setBatchExpiry(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Quantity *</label>
                <input
                  required
                  type="number"
                  min={0}
                  value={batchQty}
                  onChange={(e) => setBatchQty(parseInt(e.target.value, 10) || 0)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Purchase Price *</label>
                <input
                  required
                  value={batchCost}
                  onChange={(e) => setBatchCost(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">MRP *</label>
                <input
                  required
                  value={batchMrp}
                  onChange={(e) => setBatchMrp(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 font-mono"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Supplier</label>
                <input
                  value={batchSupplier}
                  onChange={(e) => setBatchSupplier(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Rack Location</label>
                <input
                  value={batchRack}
                  onChange={(e) => setBatchRack(e.target.value)}
                  placeholder="Rack A-01"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200"
                />
              </div>
            </div>
          </form>
        </Modal>
      )}

      <PilotOnboardingModal
        isOpen={isOnboardingOpen}
        onClose={() => setIsOnboardingOpen(false)}
      />
      <ReconciliationModal
        isOpen={isReconciliationOpen}
        onClose={() => setIsReconciliationOpen(false)}
      />
    </div>
  )
}
