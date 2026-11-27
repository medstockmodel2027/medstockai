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
  max_stock_level?: number | null
  pack_size?: number
  supplier_lead_time_days?: number | null
  preferred_supplier?: string | null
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
  max_stock_level?: number | null
  pack_size?: number
  supplier_lead_time_days?: number | null
  preferred_supplier?: string | null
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

export type ForecastMethod =
  | 'AUTO'
  | 'MOVING_AVERAGE'
  | 'WEIGHTED_MOVING_AVERAGE'
  | 'EXPONENTIAL_SMOOTHING'
  | 'INSUFFICIENT_DATA'

export type ForecastReliability = 'HIGH' | 'MEDIUM' | 'LOW' | 'INSUFFICIENT'

export type DemandTrend = 'RISING' | 'STABLE' | 'DECLINING' | 'INSUFFICIENT_DATA'

export interface HistoricalDailySalePoint {
  date: string
  quantity_sold: number
  is_missing_day: boolean
  is_spike: boolean
}

export interface ForecastDailyPoint {
  date: string
  predicted_quantity: number
}

export interface AbnormalSpikeDetail {
  date: string
  quantity_sold: number
  winsorized_quantity: number
  ratio_to_baseline: number
}

export interface DataCoverageMetrics {
  lookback_days: number
  observed_days: number
  active_sale_days: number
  zero_sale_days: number
  missing_days: number
  coverage_percent: number
  first_activity_date: string | null
  last_sale_date: string | null
  is_intermittent: boolean
}

export interface MedicineForecastResponse {
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  generic_name: string | null
  category: string | null
  unit: string
  current_available_stock: number
  reorder_level: number
  forecast_period_days: number
  forecast_available: boolean
  forecasted_quantity: number | null
  expected_7d_demand: number | null
  expected_15d_demand: number | null
  expected_30d_demand: number | null
  historical_avg_daily_sales: number | null
  raw_avg_daily_sales: number | null
  total_units_sold_in_window: number
  forecasting_method: ForecastMethod
  method_estimates_daily: Record<string, number | null>
  data_coverage: DataCoverageMetrics
  reliability: ForecastReliability
  reliability_reason: string
  demand_trend: DemandTrend
  trend_change_percent: number | null
  weekly_pattern_note: string | null
  abnormal_spikes: AbnormalSpikeDetail[]
  explanation: string
  historical_series: HistoricalDailySalePoint[]
  forecast_series: ForecastDailyPoint[]
  generated_at: string
}

export interface ForecastListResponse {
  items: MedicineForecastResponse[]
  total: number
  skip: number
  limit: number
  forecast_period_days: number
  lookback_days: number
  backtesting_performed: boolean
  backtesting_note: string
  generated_at: string
}

export interface ForecastSummaryResponse {
  total_medicines_evaluated: number
  forecastable_medicines: number
  insufficient_data_count: number
  total_expected_7d_demand: number
  total_expected_15d_demand: number
  total_expected_30d_demand: number
  forecast_period_days: number
  total_expected_period_demand: number
  by_reliability: Record<string, number>
  by_trend: Record<string, number>
  intermittent_medicines_count: number
  spike_affected_medicines_count: number
  medicines_with_stock_deficit: number
  backtesting_performed: boolean
  backtesting_note: string
  generated_at: string
}

export type RecommendationUrgency =
  | 'URGENT'
  | 'PURCHASE_SOON'
  | 'NORMAL'
  | 'NO_PURCHASE_REQUIRED'
  | 'REVIEW_DATA'

export interface PurchaseRecommendationItem {
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  generic_name: string | null
  category: string | null
  unit: string
  current_usable_stock: number
  expired_stock: number
  near_expiry_stock: number
  incoming_stock: number
  likely_to_expire_units: number
  effective_available_stock: number
  reorder_level: number
  max_stock_level: number | null
  pack_size: number
  planning_horizon_days: number
  average_daily_demand: number | null
  expected_demand: number | null
  expected_7d_demand: number | null
  expected_15d_demand: number | null
  expected_30d_demand: number | null
  forecast_reliability: string
  forecasting_method: string
  supplier_name: string | null
  supplier_source: string
  supplier_lead_time_days: number
  lead_time_is_default: boolean
  lead_time_source: string
  safety_stock: number
  lead_time_demand: number
  reorder_point: number
  target_stock: number
  raw_recommended_quantity: number
  suggested_purchase_quantity: number
  unit_cost: string | null
  estimated_purchase_cost: string | null
  cost_available: boolean
  urgency: RecommendationUrgency
  risk_level: string
  recommended_timing: string
  is_dead_stock: boolean
  is_overstock: boolean
  manual_rule_applied: boolean
  missing_data_flags: string[]
  warnings: string[]
  explanation: string
  generated_at: string
}

export interface PurchaseRecommendationListResponse {
  items: PurchaseRecommendationItem[]
  total: number
  skip: number
  limit: number
  planning_horizon_days: number
  default_lead_time_days: number
  safety_stock_days: number
  near_expiry_days: number
  automatic_ordering_enabled: boolean
  advisory_note: string
  generated_at: string
}

export interface PurchaseRecommendationSummaryResponse {
  total_medicines_evaluated: number
  medicines_requiring_purchase: number
  urgent_count: number
  purchase_soon_count: number
  normal_count: number
  no_purchase_required_count: number
  review_data_count: number
  dead_stock_count: number
  overstock_count: number
  total_suggested_units: number
  total_estimated_purchase_value: string
  items_missing_cost_count: number
  items_using_default_lead_time: number
  by_urgency: Record<string, number>
  planning_horizon_days: number
  default_lead_time_days: number
  safety_stock_days: number
  near_expiry_days: number
  automatic_ordering_enabled: boolean
  generated_at: string
}

export interface OnboardingImportSummary {
  total_records: number
  successfully_imported_records: number
  rejected_records: number
  duplicate_records: number
  missing_information_records: number
}

export interface OnboardingRowPreview {
  row_number: number
  status: 'READY' | 'DUPLICATE' | 'REJECTED' | string
  medicine_name: string
  brand_name: string | null
  generic_name: string | null
  category: string | null
  unit: string
  reorder_level: number
  batch_number: string | null
  expiry_date: string | null
  opening_stock: number
  supplier_name: string | null
  errors: string[]
  missing_fields: string[]
  warnings: string[]
}

export interface OnboardingPreviewResponse {
  filename: string
  file_format: string
  can_confirm_valid_rows: boolean
  summary: OnboardingImportSummary
  rows: OnboardingRowPreview[]
  confirm_payload: Record<string, unknown> | null
}

export interface OnboardingConfirmResponse {
  medicines_created: number
  medicines_reused: number
  batches_created: number
  opening_stock_units_recorded: number
  rejected_count: number
  duplicate_count: number
  summary: OnboardingImportSummary
  rejected_details: string[]
  imported_at: string
}

export interface BatchReconciliationItem {
  batch_id: number
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  batch_number: string
  unit: string
  opening_stock: number
  purchased_stock: number
  returned_stock: number
  sold_stock: number
  expired_writeoff_stock: number
  adjustment_net: number
  expected_ledger_stock: number
  current_system_stock: number
  discrepancy: number
  status: 'MATCHED' | 'DISCREPANCY' | string
}

export interface MedicineReconciliationItem {
  medicine_id: number
  medicine_name: string
  brand_name: string | null
  unit: string
  opening_stock: number
  purchased_stock: number
  returned_stock: number
  sold_stock: number
  expired_writeoff_stock: number
  adjustment_net: number
  expected_ledger_stock: number
  current_system_stock: number
  discrepancy: number
  batch_count: number
  status: 'MATCHED' | 'DISCREPANCY' | string
}

export interface ReconciliationReportResponse {
  total_medicines: number
  total_batches: number
  matched_batches: number
  discrepancy_batches: number
  total_opening_stock: number
  total_purchased_stock: number
  total_returned_stock: number
  total_sold_stock: number
  total_expired_writeoff_stock: number
  total_adjustment_net: number
  total_expected_ledger_stock: number
  total_current_system_stock: number
  net_discrepancy: number
  batches: BatchReconciliationItem[]
  medicines: MedicineReconciliationItem[]
  generated_at: string
}

export interface PhysicalDiscrepancyItem {
  batch_id: number
  medicine_id: number
  medicine_name: string
  batch_number: string
  unit: string
  system_stock: number
  physical_count: number
  variance: number
  status: 'MATCHED' | 'SURPLUS' | 'SHORTAGE' | string
  notes: string | null
}

export interface PhysicalCompareResponse {
  total_counted: number
  matched_count: number
  shortage_count: number
  surplus_count: number
  total_variance_units: number
  stock_modified: boolean
  items: PhysicalDiscrepancyItem[]
  generated_at: string
}

export interface ReconciliationAdjustResponse {
  batch_id: number
  medicine_id: number
  medicine_name: string
  batch_number: string
  stock_before: number
  stock_after: number
  adjustment_quantity: number
  transaction_id: number | null
  reason: string
  message: string
}
