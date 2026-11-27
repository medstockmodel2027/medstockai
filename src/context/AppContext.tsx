import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type {
  NavigationPage,
  NotificationItem,
  PharmacyProfile,
  PurchaseRecommendation,
} from '../types'
import type {
  ApiHealthResponse,
  BackendBatch,
  BackendMedicine,
  BackendPurchaseInvoice,
  BackendSalesInvoice,
  BackendTransaction,
  BatchCreatePayload,
  DatabaseHealthResponse,
  MedicineCreatePayload,
  MedicineStockResponse,
  PurchaseImportConfirmRequest,
  PurchaseImportPreviewResponse,
  RiskItemResponse,
  RiskSummaryResponse,
  SalesCancelResponse,
  SalesImportConfirmRequest,
  SalesImportConfirmResponse,
  SalesImportPreviewResponse,
  SalesReturnResponse,
  TransactionCreatePayload,
} from '../types/api'
import { fetchAllPages, formatApiError, medstockApi } from '../services/api'
import { INITIAL_PHARMACY_PROFILE, INITIAL_PURCHASE_RECOMMENDATIONS } from '../data/mockData'

const PROFILE_STORAGE_KEY = 'medstock_ai_pharmacy_profile_v1'

function loadStoredProfile(): PharmacyProfile {
  try {
    const raw = localStorage.getItem(PROFILE_STORAGE_KEY)
    if (raw) {
      return { ...INITIAL_PHARMACY_PROFILE, ...JSON.parse(raw) }
    }
  } catch {
    // Ignore storage parse error
  }
  return INITIAL_PHARMACY_PROFILE
}

export interface ToastMessage {
  id: string
  title: string
  message: string
  type: 'success' | 'error' | 'info' | 'warning'
}

interface AppContextType {
  currentPage: NavigationPage
  setCurrentPage: (page: NavigationPage) => void
  sidebarCollapsed: boolean
  setSidebarCollapsed: React.Dispatch<React.SetStateAction<boolean>>

  // Real Backend State
  medicines: BackendMedicine[]
  medicineStocks: Record<number, MedicineStockResponse>
  batches: BackendBatch[]
  transactions: BackendTransaction[]
  purchaseInvoices: BackendPurchaseInvoice[]
  salesInvoices: BackendSalesInvoice[]
  risks: RiskItemResponse[]
  riskSummary: RiskSummaryResponse | null
  apiHealth: ApiHealthResponse | null
  dbHealth: DatabaseHealthResponse | null
  isLoadingData: boolean
  isRefreshing: boolean
  apiError: string | null
  lastSyncedAt: string | null

  // Local / Non-connected Phase 1 modules
  recommendations: PurchaseRecommendation[]
  pharmacyProfile: PharmacyProfile
  notifications: NotificationItem[]
  searchQuery: string
  setSearchQuery: (query: string) => void
  isGlobalSearchOpen: boolean
  setIsGlobalSearchOpen: (open: boolean) => void
  toasts: ToastMessage[]
  addToast: (
    title: string,
    message: string,
    type?: 'success' | 'error' | 'info' | 'warning'
  ) => void
  removeToast: (id: string) => void

  // Backend Actions
  refreshAllData: (silent?: boolean) => Promise<void>
  createMedicine: (payload: MedicineCreatePayload) => Promise<BackendMedicine>
  createBatch: (payload: BatchCreatePayload) => Promise<BackendBatch>
  recordLedgerTransaction: (payload: TransactionCreatePayload) => Promise<BackendTransaction>
  previewPurchaseCsv: (file: File) => Promise<PurchaseImportPreviewResponse>
  confirmPurchaseImport: (payload: PurchaseImportConfirmRequest) => Promise<BackendPurchaseInvoice>
  previewSalesCsv: (file: File) => Promise<SalesImportPreviewResponse>
  confirmSalesImport: (payload: SalesImportConfirmRequest) => Promise<SalesImportConfirmResponse>
  cancelSalesInvoice: (invoiceId: number, reason?: string) => Promise<SalesCancelResponse>
  recordSalesReturn: (
    invoiceId: number,
    payload: { medicine_id: number; batch_id?: number; quantity: number; notes?: string }
  ) => Promise<SalesReturnResponse>

  // Phase 1 Recommendations / Profile Actions
  toggleRecommendationSelection: (id: string) => void
  toggleAllRecommendations: (select: boolean) => void
  updateRecommendationQty: (id: string, qty: number) => void
  approvePurchaseOrders: (ids: string[]) => void
  dismissRecommendation: (id: string) => void
  markNotificationRead: (id: string) => void
  markAllNotificationsRead: () => void
  updatePharmacyProfile: (profile: Partial<PharmacyProfile>) => void

  // Computed KPIs derived strictly from backend records
  totalMedicines: number
  totalStockUnits: number
  lowStockCount: number
  nearExpiryBatchesCount: number
  inventoryValuation: number
}

const AppContext = createContext<AppContextType | undefined>(undefined)

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [currentPage, setCurrentPage] = useState<NavigationPage>('dashboard')
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false)

  // Real Backend State (empty until loaded; never substituted with mock data on failure)
  const [medicines, setMedicines] = useState<BackendMedicine[]>([])
  const [medicineStocks, setMedicineStocks] = useState<Record<number, MedicineStockResponse>>({})
  const [batches, setBatches] = useState<BackendBatch[]>([])
  const [transactions, setTransactions] = useState<BackendTransaction[]>([])
  const [purchaseInvoices, setPurchaseInvoices] = useState<BackendPurchaseInvoice[]>([])
  const [salesInvoices, setSalesInvoices] = useState<BackendSalesInvoice[]>([])
  const [risks, setRisks] = useState<RiskItemResponse[]>([])
  const [riskSummary, setRiskSummary] = useState<RiskSummaryResponse | null>(null)
  const [apiHealth, setApiHealth] = useState<ApiHealthResponse | null>(null)
  const [dbHealth, setDbHealth] = useState<DatabaseHealthResponse | null>(null)
  const [isLoadingData, setIsLoadingData] = useState<boolean>(true)
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null)

  // Unconnected Phase 1 modules & local preferences
  const [recommendations, setRecommendations] = useState<PurchaseRecommendation[]>(
    INITIAL_PURCHASE_RECOMMENDATIONS
  )
  const [pharmacyProfile, setPharmacyProfile] = useState<PharmacyProfile>(loadStoredProfile)
  const [readNotificationIds, setReadNotificationIds] = useState<Set<string>>(new Set())
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [isGlobalSearchOpen, setIsGlobalSearchOpen] = useState<boolean>(false)
  const [toasts, setToasts] = useState<ToastMessage[]>([])

  const addToast = useCallback(
    (
      title: string,
      message: string,
      type: 'success' | 'error' | 'info' | 'warning' = 'info'
    ) => {
      const id = `toast-${Date.now()}-${Math.random().toString(36).substring(2, 6)}`
      setToasts((prev) => [...prev, { id, title, message, type }])
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id))
      }, 4500)
    },
    []
  )

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const refreshAllData = useCallback(async (silent = true) => {
    setIsRefreshing(true)
    setApiError(null)

    try {
      const [apiStatus, dbStatus] = await Promise.all([
        medstockApi.getApiHealth(),
        medstockApi.getDbHealth(),
      ])
      setApiHealth(apiStatus)
      setDbHealth(dbStatus)

      if (!dbStatus.connected) {
        setApiError(
          `Database unavailable (${dbStatus.message}${dbStatus.error_detail ? `: ${dbStatus.error_detail}` : ''})`
        )
        setMedicines([])
        setMedicineStocks({})
        setBatches([])
        setTransactions([])
        setPurchaseInvoices([])
        setSalesInvoices([])
        setRisks([])
        setRiskSummary(null)
        return
      }

      const [medList, batchList, txList, purchaseList, salesList, riskListRes, riskSummaryRes] =
        await Promise.all([
          fetchAllPages((skip, limit) => medstockApi.listMedicines({ skip, limit })),
          fetchAllPages((skip, limit) => medstockApi.listBatches({ skip, limit })),
          fetchAllPages((skip, limit) => medstockApi.listTransactions({ skip, limit })),
          fetchAllPages((skip, limit) => medstockApi.listPurchases({ skip, limit })),
          fetchAllPages((skip, limit) => medstockApi.listSales({ skip, limit })),
          medstockApi.listRisks({
            expiry_days: pharmacyProfile.nearExpiryThresholdDays,
            limit: 200,
          }),
          medstockApi.getRiskSummary({
            expiry_days: pharmacyProfile.nearExpiryThresholdDays,
          }),
        ])

      const stockResponses = await Promise.all(
        medList.map((med) => medstockApi.getMedicineStock(med.id))
      )
      const stockMap: Record<number, MedicineStockResponse> = {}
      stockResponses.forEach((s) => {
        stockMap[s.medicine_id] = s
      })

      setMedicines(medList)
      setMedicineStocks(stockMap)
      setBatches(batchList)
      setTransactions(txList)
      setPurchaseInvoices(purchaseList)
      setSalesInvoices(salesList)
      setRisks(riskListRes.items)
      setRiskSummary(riskSummaryRes)
      setLastSyncedAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }))

      if (!silent) {
        addToast(
          'Backend Data Refreshed',
          `Loaded ${medList.length} medicines, ${batchList.length} batches, and ${txList.length} ledger transactions.`,
          'success'
        )
      }
    } catch (err) {
      const msg = formatApiError(err)
      setApiError(msg)
      setApiHealth(null)
      setDbHealth(null)
      setMedicines([])
      setMedicineStocks({})
      setBatches([])
      setTransactions([])
      setPurchaseInvoices([])
      setSalesInvoices([])
      setRisks([])
      setRiskSummary(null)
      if (!silent) {
        addToast('Backend Sync Failed', msg, 'error')
      }
    } finally {
      setIsLoadingData(false)
      setIsRefreshing(false)
    }
  }, [addToast, pharmacyProfile.nearExpiryThresholdDays])

  useEffect(() => {
    void refreshAllData(true)
  }, [refreshAllData])

  // Real Backend Mutations (always refresh from backend afterward)
  const createMedicine = useCallback(
    async (payload: MedicineCreatePayload) => {
      const created = await medstockApi.createMedicine(payload)
      await refreshAllData(true)
      return created
    },
    [refreshAllData]
  )

  const createBatch = useCallback(
    async (payload: BatchCreatePayload) => {
      const created = await medstockApi.createBatch(payload)
      await refreshAllData(true)
      return created
    },
    [refreshAllData]
  )

  const recordLedgerTransaction = useCallback(
    async (payload: TransactionCreatePayload) => {
      const tx = await medstockApi.createTransaction(payload)
      await refreshAllData(true)
      return tx
    },
    [refreshAllData]
  )

  const previewPurchaseCsv = useCallback((file: File) => {
    return medstockApi.previewPurchaseCsv(file)
  }, [])

  const confirmPurchaseImport = useCallback(
    async (payload: PurchaseImportConfirmRequest) => {
      const invoice = await medstockApi.confirmPurchaseImport(payload)
      await refreshAllData(true)
      return invoice
    },
    [refreshAllData]
  )

  const previewSalesCsv = useCallback((file: File) => {
    return medstockApi.previewSalesCsv(file)
  }, [])

  const confirmSalesImport = useCallback(
    async (payload: SalesImportConfirmRequest) => {
      const result = await medstockApi.confirmSalesImport(payload)
      await refreshAllData(true)
      return result
    },
    [refreshAllData]
  )

  const cancelSalesInvoice = useCallback(
    async (invoiceId: number, reason?: string) => {
      const result = await medstockApi.cancelSalesInvoice(invoiceId, { reason })
      await refreshAllData(true)
      return result
    },
    [refreshAllData]
  )

  const recordSalesReturn = useCallback(
    async (
      invoiceId: number,
      payload: { medicine_id: number; batch_id?: number; quantity: number; notes?: string }
    ) => {
      const result = await medstockApi.recordSalesReturn(invoiceId, payload)
      await refreshAllData(true)
      return result
    },
    [refreshAllData]
  )

  // KPIs strictly derived from backend records
  const totalMedicines = medicines.length

  const totalStockUnits = useMemo(() => {
    return medicines.reduce((sum, m) => sum + (medicineStocks[m.id]?.total_stock ?? 0), 0)
  }, [medicines, medicineStocks])

  const lowStockCount = useMemo(() => {
    return medicines.filter((m) => Boolean(medicineStocks[m.id]?.is_low_stock)).length
  }, [medicines, medicineStocks])

  const nearExpiryBatchesCount = useMemo(() => {
    return batches.filter(
      (b) =>
        b.current_stock > 0 &&
        (b.is_expired || b.days_until_expiry <= pharmacyProfile.nearExpiryThresholdDays)
    ).length
  }, [batches, pharmacyProfile.nearExpiryThresholdDays])

  const inventoryValuation = useMemo(() => {
    return batches.reduce(
      (sum, b) => sum + b.current_stock * Number(b.purchase_price || 0),
      0
    )
  }, [batches])

  const notifications = useMemo<NotificationItem[]>(() => {
    const items: NotificationItem[] = []
    if (apiError) {
      items.push({
        id: 'notif-api-error',
        title: 'Backend Connection Issue',
        message: apiError,
        timestamp: 'Now',
        type: 'critical',
        read: readNotificationIds.has('notif-api-error'),
        actionPage: 'settings',
      })
    }
    if (lowStockCount > 0) {
      items.push({
        id: 'notif-low-stock',
        title: `${lowStockCount} Low-Stock Medicines`,
        message: `${lowStockCount} active SKU(s) are at or below reorder threshold.`,
        timestamp: lastSyncedAt || 'Live',
        type: 'warning',
        read: readNotificationIds.has('notif-low-stock'),
        actionPage: 'risk-center',
      })
    }
    if (nearExpiryBatchesCount > 0) {
      items.push({
        id: 'notif-near-expiry',
        title: `${nearExpiryBatchesCount} Expiry Risk Batches`,
        message: `${nearExpiryBatchesCount} batch(es) with stock are expired or within ${pharmacyProfile.nearExpiryThresholdDays} days of expiry.`,
        timestamp: lastSyncedAt || 'Live',
        type: 'warning',
        read: readNotificationIds.has('notif-near-expiry'),
        actionPage: 'risk-center',
      })
    }
    return items
  }, [
    apiError,
    lowStockCount,
    nearExpiryBatchesCount,
    pharmacyProfile.nearExpiryThresholdDays,
    lastSyncedAt,
    readNotificationIds,
  ])

  const markNotificationRead = useCallback((id: string) => {
    setReadNotificationIds((prev) => new Set(prev).add(id))
  }, [])

  const markAllNotificationsRead = useCallback(() => {
    setReadNotificationIds(new Set(notifications.map((n) => n.id)))
  }, [notifications])

  // Unconnected Phase 1 Recommendation & Profile Helpers
  const toggleRecommendationSelection = useCallback((id: string) => {
    setRecommendations((prev) =>
      prev.map((rec) => (rec.id === id ? { ...rec, selected: !rec.selected } : rec))
    )
  }, [])

  const toggleAllRecommendations = useCallback((select: boolean) => {
    setRecommendations((prev) => prev.map((rec) => ({ ...rec, selected: select })))
  }, [])

  const updateRecommendationQty = useCallback((id: string, qty: number) => {
    setRecommendations((prev) =>
      prev.map((rec) =>
        rec.id === id
          ? {
              ...rec,
              suggestedQty: qty,
              totalCost: Math.round(qty * rec.unitCost),
            }
          : rec
      )
    )
  }, [])

  const approvePurchaseOrders = useCallback(
    (ids: string[]) => {
      setRecommendations((prev) =>
        prev.map((rec) =>
          ids.includes(rec.id) ? { ...rec, status: 'ORDERED', selected: false } : rec
        )
      )
      addToast(
        'Purchase Order Drafted (Preview)',
        `Drafted preview PO for ${ids.length} selected item(s).`,
        'info'
      )
    },
    [addToast]
  )

  const dismissRecommendation = useCallback(
    (id: string) => {
      setRecommendations((prev) =>
        prev.map((rec) =>
          rec.id === id ? { ...rec, status: 'DISMISSED', selected: false } : rec
        )
      )
      addToast('Recommendation Dismissed', 'Item removed from preview queue.', 'info')
    },
    [addToast]
  )

  const updatePharmacyProfile = useCallback((profile: Partial<PharmacyProfile>) => {
    setPharmacyProfile((prev) => {
      const next = { ...prev, ...profile }
      try {
        localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(next))
      } catch {
        // Ignore storage error
      }
      return next
    })
  }, [])

  return (
    <AppContext.Provider
      value={{
        currentPage,
        setCurrentPage,
        sidebarCollapsed,
        setSidebarCollapsed,
        medicines,
        medicineStocks,
        batches,
        transactions,
        purchaseInvoices,
        salesInvoices,
        risks,
        riskSummary,
        apiHealth,
        dbHealth,
        isLoadingData,
        isRefreshing,
        apiError,
        lastSyncedAt,
        recommendations,
        pharmacyProfile,
        notifications,
        searchQuery,
        setSearchQuery,
        isGlobalSearchOpen,
        setIsGlobalSearchOpen,
        toasts,
        addToast,
        removeToast,
        refreshAllData,
        createMedicine,
        createBatch,
        recordLedgerTransaction,
        previewPurchaseCsv,
        confirmPurchaseImport,
        previewSalesCsv,
        confirmSalesImport,
        cancelSalesInvoice,
        recordSalesReturn,
        toggleRecommendationSelection,
        toggleAllRecommendations,
        updateRecommendationQty,
        approvePurchaseOrders,
        dismissRecommendation,
        markNotificationRead,
        markAllNotificationsRead,
        updatePharmacyProfile,
        totalMedicines,
        totalStockUnits,
        lowStockCount,
        nearExpiryBatchesCount,
        inventoryValuation,
      }}
    >
      {children}
    </AppContext.Provider>
  )
}

export const useApp = () => {
  const context = useContext(AppContext)
  if (!context) {
    throw new Error('useApp must be used within an AppProvider')
  }
  return context
}
