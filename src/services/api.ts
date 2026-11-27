import type {
  ApiHealthResponse,
  BackendBatch,
  BackendMedicine,
  BackendPurchaseInvoice,
  BackendSalesInvoice,
  BackendTransaction,
  BatchCreatePayload,
  DatabaseHealthResponse,
  ForecastListResponse,
  ForecastSummaryResponse,
  MedicineCreatePayload,
  MedicineForecastResponse,
  MedicineStockResponse,
  PaginatedResponse,
  PurchaseImportConfirmRequest,
  PurchaseImportPreviewResponse,
  PurchaseRecommendationItem,
  PurchaseRecommendationListResponse,
  PurchaseRecommendationSummaryResponse,
  OnboardingPreviewResponse,
  OnboardingConfirmResponse,
  ReconciliationReportResponse,
  PhysicalCompareResponse,
  ReconciliationAdjustResponse,
  RiskItemResponse,
  RiskListResponse,
  RiskSummaryResponse,
  SalesCancelResponse,
  SalesImportConfirmRequest,
  SalesImportConfirmResponse,
  SalesImportPreviewResponse,
  SalesReturnResponse,
  TransactionCreatePayload,
} from '../types/api'

const rawConfiguredUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()

export const API_BASE_URL = rawConfiguredUrl
  ? rawConfiguredUrl.replace(/\/+$/, '')
  : import.meta.env.DEV
    ? 'http://localhost:8000'
    : ''

export const IS_API_URL_CONFIGURED = Boolean(rawConfiguredUrl)

export class ApiError extends Error {
  status: number
  detail: string
  isNetworkError: boolean

  constructor(status: number, detail: string, isNetworkError = false) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.isNetworkError = isNetworkError
  }
}

function buildUrl(path: string, params?: Record<string, string | number | boolean | undefined>): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const base = API_BASE_URL
  const urlStr = `${base}${normalizedPath}`

  if (!params) return urlStr
  const searchParams = new URLSearchParams()
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== '') {
      searchParams.set(key, String(val))
    }
  })
  const query = searchParams.toString()
  return query ? `${urlStr}?${query}` : urlStr
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const contentType = response.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      const payload = await response.json()
      if (typeof payload?.detail === 'string') {
        return payload.detail
      }
      if (Array.isArray(payload?.detail)) {
        return payload.detail
          .map((item: { loc?: unknown[]; msg?: string }) => {
            const loc = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : ''
            return loc ? `${loc}: ${item.msg}` : item.msg || 'Validation error'
          })
          .join('; ')
      }
    }
    const text = await response.text()
    if (text) return text
  } catch {
    // Fall through to status text
  }
  return `Request failed with HTTP ${response.status} (${response.statusText || 'Error'})`
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  params?: Record<string, string | number | boolean | undefined>
): Promise<T> {
  const url = buildUrl(path, params)
  const headers = new Headers(options.headers)

  if (!(options.body instanceof FormData) && !headers.has('Content-Type') && options.body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(url, {
      ...options,
      headers,
    })
  } catch {
    const target = API_BASE_URL || 'same-origin API'
    throw new ApiError(
      0,
      `Network error: unable to reach backend API at ${target}. Ensure FastAPI is running and CORS is enabled.`,
      true
    )
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response)
    throw new ApiError(response.status, detail, false)
  }

  return (await response.json()) as T
}

async function downloadTextFile(path: string, fallbackFilename: string): Promise<{ filename: string; content: string }> {
  const url = buildUrl(path)
  let response: Response
  try {
    response = await fetch(url)
  } catch {
    throw new ApiError(
      0,
      `Network error: unable to download file from ${API_BASE_URL || 'backend API'}.`,
      true
    )
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response)
    throw new ApiError(response.status, detail, false)
  }

  const disposition = response.headers.get('content-disposition') || ''
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const filename = match ? match[1] : fallbackFilename
  const content = await response.text()
  return { filename, content }
}

export async function fetchAllPages<T>(
  fetchPage: (skip: number, limit: number) => Promise<PaginatedResponse<T>>
): Promise<T[]> {
  const pageSize = 100
  let skip = 0
  const collected: T[] = []

  while (true) {
    const page = await fetchPage(skip, pageSize)
    collected.push(...page.items)
    if (collected.length >= page.total || page.items.length < pageSize) {
      break
    }
    skip += pageSize
  }

  return collected
}

export const medstockApi = {
  // Health & Diagnostics
  getApiHealth: () => request<ApiHealthResponse>('/api/health'),
  getDbHealth: () => request<DatabaseHealthResponse>('/api/health/db'),

  // Medicine Master
  listMedicines: (params?: {
    skip?: number
    limit?: number
    search?: string
    category?: string
    is_active?: boolean
  }) => request<PaginatedResponse<BackendMedicine>>('/api/medicines', {}, params),

  createMedicine: (payload: MedicineCreatePayload) =>
    request<BackendMedicine>('/api/medicines', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getMedicineStock: (medicineId: number) =>
    request<MedicineStockResponse>(`/api/medicines/${medicineId}/stock`),

  listMedicineStocks: () =>
    request<MedicineStockResponse[]>('/api/medicines/stocks'),

  // Batch & Expiry
  listBatches: (params?: {
    skip?: number
    limit?: number
    medicine_id?: number
    search?: string
    expired?: boolean
    expiring_days?: number
  }) => request<PaginatedResponse<BackendBatch>>('/api/batches', {}, params),

  createBatch: (payload: BatchCreatePayload) =>
    request<BackendBatch>('/api/batches', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Inventory Transaction Ledger
  listTransactions: (params?: {
    skip?: number
    limit?: number
    medicine_id?: number
    batch_id?: number
    transaction_type?: string
    start_date?: string
    end_date?: string
  }) => request<PaginatedResponse<BackendTransaction>>('/api/transactions', {}, params),

  createTransaction: (payload: TransactionCreatePayload) =>
    request<BackendTransaction>('/api/transactions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Purchase Invoice CSV Import
  downloadPurchaseTemplate: () =>
    downloadTextFile('/api/purchases/import/template', 'purchase_invoice_template.csv'),

  downloadPurchaseSample: () =>
    downloadTextFile('/api/purchases/import/sample', 'purchase_invoice_sample.csv'),

  previewPurchaseCsv: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<PurchaseImportPreviewResponse>('/api/purchases/import/preview', {
      method: 'POST',
      body: formData,
    })
  },

  confirmPurchaseImport: (payload: PurchaseImportConfirmRequest) =>
    request<BackendPurchaseInvoice>('/api/purchases/import/confirm', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listPurchases: (params?: { skip?: number; limit?: number; supplier_name?: string }) =>
    request<PaginatedResponse<BackendPurchaseInvoice>>('/api/purchases', {}, params),

  // Sales / POS CSV Import
  downloadSalesTemplate: () =>
    downloadTextFile('/api/sales/import/template', 'sales_invoice_template.csv'),

  downloadSalesSample: () =>
    downloadTextFile('/api/sales/import/sample', 'sales_invoice_sample.csv'),

  previewSalesCsv: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<SalesImportPreviewResponse>('/api/sales/import/preview', {
      method: 'POST',
      body: formData,
    })
  },

  confirmSalesImport: (payload: SalesImportConfirmRequest) =>
    request<SalesImportConfirmResponse>('/api/sales/import/confirm', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listSales: (params?: {
    skip?: number
    limit?: number
    import_status?: string
    start_date?: string
    end_date?: string
  }) => request<PaginatedResponse<BackendSalesInvoice>>('/api/sales', {}, params),

  cancelSalesInvoice: (invoiceId: number, payload?: { reason?: string; idempotency_key?: string }) =>
    request<SalesCancelResponse>(`/api/sales/${invoiceId}/cancel`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    }),

  recordSalesReturn: (
    invoiceId: number,
    payload: {
      medicine_id: number
      batch_id?: number
      quantity: number
      notes?: string
      idempotency_key?: string
    }
  ) =>
    request<SalesReturnResponse>(`/api/sales/${invoiceId}/return`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Pharmacy Risk Detection Engine
  listRisks: (params?: {
    category?: string
    severity?: string
    medicine_id?: number
    start_date?: string
    end_date?: string
    expiry_days?: number
    dead_stock_days?: number
    sales_lookback_days?: number
    stockout_horizon_days?: number
    skip?: number
    limit?: number
  }) => request<RiskListResponse>('/api/risks', {}, params),

  getRiskSummary: (params?: {
    category?: string
    severity?: string
    medicine_id?: number
    start_date?: string
    end_date?: string
    expiry_days?: number
    dead_stock_days?: number
    sales_lookback_days?: number
    stockout_horizon_days?: number
  }) => request<RiskSummaryResponse>('/api/risks/summary', {}, params),

  getRiskById: (riskId: string) =>
    request<RiskItemResponse>(`/api/risks/${encodeURIComponent(riskId)}`),

  // Medicine Demand Forecasting Engine
  listForecasts: (params?: {
    forecast_period?: number
    lookback_days?: number
    search?: string
    reliability?: string
    method?: string
    sort_by?: string
    skip?: number
    limit?: number
  }) => request<ForecastListResponse>('/api/forecasts', {}, params),

  getForecastSummary: (params?: {
    forecast_period?: number
    lookback_days?: number
    search?: string
    reliability?: string
    method?: string
  }) => request<ForecastSummaryResponse>('/api/forecasts/summary', {}, params),

  getForecastByMedicine: (
    medicineId: number,
    params?: {
      forecast_period?: number
      lookback_days?: number
      method?: string
    }
  ) => request<MedicineForecastResponse>(`/api/forecasts/${medicineId}`, {}, params),

  // Intelligent Purchase Recommendation Engine
  listPurchaseRecommendations: (params?: {
    planning_horizon_days?: number
    default_lead_time_days?: number
    safety_stock_days?: number
    near_expiry_days?: number
    lookback_days?: number
    urgency?: string
    medicine_id?: number
    supplier?: string
    min_estimated_value?: number
    max_estimated_value?: number
    skip?: number
    limit?: number
  }) =>
    request<PurchaseRecommendationListResponse>(
      '/api/purchase-recommendations',
      {},
      params
    ),

  getPurchaseRecommendationSummary: (params?: {
    planning_horizon_days?: number
    default_lead_time_days?: number
    safety_stock_days?: number
    near_expiry_days?: number
    lookback_days?: number
    urgency?: string
    medicine_id?: number
    supplier?: string
    min_estimated_value?: number
    max_estimated_value?: number
  }) =>
    request<PurchaseRecommendationSummaryResponse>(
      '/api/purchase-recommendations/summary',
      {},
      params
    ),

  getPurchaseRecommendationForMedicine: (
    medicineId: number,
    params?: {
      planning_horizon_days?: number
      default_lead_time_days?: number
      safety_stock_days?: number
      near_expiry_days?: number
      lookback_days?: number
    }
  ) =>
    request<PurchaseRecommendationItem>(
      `/api/purchase-recommendations/${medicineId}`,
      {},
      params
    ),

  // Pilot Onboarding & Inventory Reconciliation
  downloadOnboardingTemplate: () =>
    downloadTextFile('/api/onboarding/template', 'pilot_onboarding_template.csv'),

  previewOnboardingFile: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<OnboardingPreviewResponse>('/api/onboarding/preview', {
      method: 'POST',
      body: formData,
    })
  },

  confirmOnboarding: (payload: Record<string, unknown>) =>
    request<OnboardingConfirmResponse>('/api/onboarding/confirm', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getReconciliationReport: (medicineId?: number) =>
    request<ReconciliationReportResponse>(
      '/api/reconciliation',
      {},
      medicineId ? { medicine_id: medicineId } : undefined
    ),

  comparePhysicalCounts: (counts: { batch_id: number; physical_count: number; notes?: string }[]) =>
    request<PhysicalCompareResponse>('/api/reconciliation/physical-compare', {
      method: 'POST',
      body: JSON.stringify({ counts }),
    }),

  applyReconciliationAdjustment: (payload: {
    batch_id: number
    physical_count: number
    reason: string
    idempotency_key?: string
  }) =>
    request<ReconciliationAdjustResponse>('/api/reconciliation/adjust', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}

export function formatApiError(err: unknown): string {
  if (err instanceof ApiError) {
    return err.detail
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'An unexpected error occurred communicating with the backend API.'
}
