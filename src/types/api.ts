export interface ApiHealthResponse {
  status: string
  project: string
  version: string
  environment: string
  timestamp: string
  message: string
  db_check_url: string
}

export interface DatabaseHealthResponse {
  status: 'ok' | 'degraded' | string
  connected: boolean
  dialect: string
  driver: string
  host: string
  port: number
  database: string
  message: string
  error_detail: string | null
  timestamp: string
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  skip: number
  limit: number
}

export interface BackendMedicine {
  id: number
  medicine_name: string
  brand_name: string | null
  generic_name: string | null
  category: string | null
  unit: string
  reorder_level: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface MedicineCreatePayload {
  medicine_name: string
  brand_name?: string | null
  generic_name?: string | null
  category?: string | null
  unit: string
  reorder_level: number
  is_active?: boolean
}

export interface BatchStockSummary {
  batch_id: number
  batch_number: string
  expiry_date: string
  days_until_expiry: number
  is_expired: boolean
  expiry_status: 'expired' | 'near_expiry' | 'normal' | string
  quantity_received: number
  current_stock: number
  storage_location: string | null
}

export interface MedicineStockResponse {
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  unit: string
  reorder_level: number
  is_active: boolean
  total_stock: number
  available_stock: number
  expired_stock: number
  is_low_stock: boolean
  batch_count: number
  batches: BatchStockSummary[]
}

export interface BackendBatch {
  id: number
  medicine_id: number
  medicine_name: string | null
  brand_name: string | null
  batch_number: string
  manufacturing_date: string | null
  expiry_date: string
  received_date: string
  quantity_received: number
  current_stock: number
  purchase_price: string
  mrp: string
  supplier_name: string | null
  storage_location: string | null
  days_until_expiry: number
  is_expired: boolean
  expiry_status: 'expired' | 'near_expiry' | 'normal' | string
  created_at: string
  updated_at: string
}

export interface BatchCreatePayload {
  medicine_id: number
  batch_number: string
  manufacturing_date?: string | null
  expiry_date: string
  received_date?: string | null
  quantity_received: number
  purchase_price: string
  mrp: string
  supplier_name?: string | null
  storage_location?: string | null
}

export type TransactionType = 'PURCHASE' | 'SALE' | 'ADJUSTMENT' | 'RETURN' | 'EXPIRY'

export interface BackendTransaction {
  id: number
  medicine_id: number
  medicine_name: string | null
  brand_name: string | null
  batch_id: number
  batch_number: string | null
  transaction_type: TransactionType
  quantity: number
  stock_delta: number
  stock_before: number
  stock_after: number
  reference_type: string | null
  reference_id: string | null
  notes: string | null
  idempotency_key: string | null
  created_at: string
}

export interface TransactionCreatePayload {
  medicine_id?: number
  batch_id: number
  transaction_type: TransactionType
  quantity: number
  reference_type?: string
  reference_id?: string
  notes?: string
  idempotency_key?: string
}

export interface PurchaseImportLineInput {
  line_number?: number | null
  medicine_id?: number | null
  medicine_name?: string | null
  brand_name?: string | null
  batch_number: string
  expiry_date: string
  quantity: number
  free_quantity: number
  purchase_price: string
  mrp: string
  gst_percent: string
}

export interface PurchaseImportConfirmRequest {
  supplier_name: string
  invoice_number: string
  invoice_date: string
  idempotency_key?: string | null
  file_checksum?: string | null
  source_filename?: string | null
  notes?: string | null
  lines: PurchaseImportLineInput[]
}

export interface PurchaseImportRowPreview {
  row_number: number
  supplier_name: string | null
  invoice_number: string | null
  invoice_date: string | null
  medicine_name: string | null
  brand_name: string | null
  matched_medicine_id: number | null
  matched_medicine_name: string | null
  matched_brand_name: string | null
  match_status: string
  batch_number: string | null
  batch_action: string | null
  existing_batch_id: number | null
  existing_batch_stock: number | null
  expiry_date: string | null
  quantity: number | null
  free_quantity: number
  total_units_to_add: number | null
  purchase_price: string | null
  mrp: string | null
  gst_percent: string
  line_amount: string | null
  errors: string[]
  warnings: string[]
}

export interface PurchaseImportPreviewResponse {
  can_import: boolean
  supplier_name: string | null
  invoice_number: string | null
  invoice_date: string | null
  source_filename: string | null
  file_checksum: string
  suggested_idempotency_key: string | null
  is_duplicate_invoice: boolean
  is_duplicate_file: boolean
  total_rows: number
  valid_rows: number
  error_rows: number
  total_quantity: number
  total_free_quantity: number
  total_units_to_add: number
  total_invoice_amount: string
  errors: string[]
  warnings: string[]
  unmatched_medicines: {
    row_number: number
    medicine_name: string
    brand_name: string | null
    reason: string
  }[]
  rows: PurchaseImportRowPreview[]
  confirm_payload: PurchaseImportConfirmRequest | null
}

export interface BackendPurchaseInvoiceLine {
  id: number
  line_number: number
  medicine_id: number
  medicine_name: string | null
  brand_name: string | null
  batch_id: number | null
  batch_number: string
  expiry_date: string
  quantity_purchased: number
  free_quantity: number
  total_units_received: number
  purchase_price: string
  mrp: string
  gst_percent: string
  line_amount: string
  created_at: string
}

export interface BackendPurchaseInvoice {
  id: number
  supplier_name: string
  supplier_invoice_number: string
  invoice_date: string
  import_status: string
  total_invoice_amount: string
  idempotency_key: string
  file_checksum: string | null
  source_filename: string | null
  notes: string | null
  created_at: string
  lines: BackendPurchaseInvoiceLine[]
}

export interface SalesImportConfirmRequest {
  invoices: {
    invoice_number: string
    invoice_datetime: string
    customer_reference?: string | null
    import_source: string
    status: string
    idempotency_key?: string | null
    file_checksum?: string | null
    source_filename?: string | null
    lines: {
      line_number?: number | null
      medicine_id?: number | null
      medicine_name?: string | null
      brand_name?: string | null
      quantity: number
      selling_price: string
      discount: string
      gst_percent: string
    }[]
  }[]
  idempotency_key?: string | null
  continue_on_error?: boolean
}

export interface SalesImportRowPreview {
  row_number: number
  invoice_number: string | null
  invoice_datetime: string | null
  medicine_name: string | null
  brand_name: string | null
  matched_medicine_id: number | null
  matched_medicine_name: string | null
  matched_brand_name: string | null
  match_status: string
  quantity: number | null
  selling_price: string | null
  discount: string
  gst_percent: string
  tax_amount: string | null
  total_line_amount: string | null
  available_non_expired_stock: number | null
  expired_stock: number | null
  proposed_allocations: {
    batch_id: number
    batch_number: string
    expiry_date: string
    quantity_allocated: number
  }[]
  is_cancelled_bill: boolean
  errors: string[]
  warnings: string[]
}

export interface SalesImportPreviewResponse {
  can_import: boolean
  source_filename: string | null
  file_checksum: string
  is_previously_imported_file: boolean
  total_rows: number
  valid_rows: number
  error_rows: number
  total_invoices: number
  importable_invoices: number
  cancelled_invoices: string[]
  duplicate_invoices: string[]
  total_quantity: number
  total_amount: string
  total_tax_amount: string
  total_discount_amount: string
  errors: string[]
  warnings: string[]
  unmatched_medicines: {
    row_number: number
    invoice_number: string | null
    medicine_name: string
    brand_name: string | null
    reason: string
  }[]
  invoices: {
    invoice_number: string
    invoice_datetime: string | null
    customer_reference: string | null
    import_source: string
    is_cancelled_bill: boolean
    is_duplicate_invoice: boolean
    can_import: boolean
    line_count: number
    total_amount: string
    tax_amount: string
    discount_amount: string
    errors: string[]
    warnings: string[]
  }[]
  rows: SalesImportRowPreview[]
  confirm_payload: SalesImportConfirmRequest | null
}

export interface SalesBatchAllocation {
  id: number
  batch_id: number
  batch_number: string | null
  expiry_date: string | null
  quantity_allocated: number
  inventory_transaction_id: number | null
}

export interface BackendSalesInvoiceLine {
  id: number
  line_number: number
  medicine_id: number
  medicine_name: string | null
  brand_name: string | null
  quantity_sold: number
  unit_selling_price: string
  discount: string
  gst_percent: string
  tax_amount: string
  total_line_amount: string
  batch_allocations: SalesBatchAllocation[]
}

export interface BackendSalesInvoice {
  id: number
  invoice_number: string
  invoice_datetime: string
  customer_reference: string | null
  total_amount: string
  tax_amount: string
  discount_amount: string
  import_source: string
  import_status: 'COMPLETED' | 'CANCELLED' | string
  idempotency_key: string
  file_checksum: string | null
  source_filename: string | null
  cancelled_at: string | null
  cancellation_reason: string | null
  created_at: string
  lines: BackendSalesInvoiceLine[]
}

export interface SalesImportConfirmResponse {
  imported_count: number
  failed_count: number
  invoices: BackendSalesInvoice[]
  failed_invoices: { invoice_number: string; error: string }[]
}

export interface SalesCancelResponse {
  invoice: BackendSalesInvoice
  reversal_transactions: BackendTransaction[]
}

export interface SalesReturnResponse {
  sales_invoice_id: number
  invoice_number: string
  transaction: BackendTransaction
}

export type RiskCategory =
  | 'EXPIRY'
  | 'LOW_STOCK'
  | 'STOCKOUT'
  | 'DEAD_STOCK'
  | 'ABNORMAL_MOVEMENT'

export type RiskSeverity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export interface RiskItemResponse {
  risk_id: string
  category: RiskCategory
  severity: RiskSeverity
  risk_score: number
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  batch_id: number | null
  batch_number: string | null
  current_quantity: number
  estimated_financial_impact: string | null
  explanation: string
  recommended_action: string
  detected_at: string
  metadata: Record<string, unknown>
}

export interface InsufficientDataNotice {
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  available_stock: number
  sale_transactions_in_window: number
  lookback_days: number
  reason: string
}

export interface RiskListResponse {
  items: RiskItemResponse[]
  total: number
  skip: number
  limit: number
  insufficient_data_items: InsufficientDataNotice[]
  generated_at: string
}

export interface RiskSummaryResponse {
  total_active_risks: number
  critical_and_high_count: number
  by_severity: Record<string, number>
  by_category: Record<string, number>
  total_financial_exposure: string
  expiry_exposure_amount: string
  dead_stock_exposure_amount: string
  expiry_count: number
  low_stock_count: number
  stockout_count: number
  dead_stock_count: number
  abnormal_movement_count: number
  insufficient_data_count: number
  insufficient_data_items: InsufficientDataNotice[]
  generated_at: string
}
