import React, { useState } from 'react'
import { useApp } from '../../context/AppContext'
import { API_BASE_URL, IS_API_URL_CONFIGURED } from '../../services/api'
import { Badge } from '../common/Badge'
import {
  Building2,
  SlidersHorizontal,
  Database,
  RefreshCw,
  Download,
  Check,
  Server,
  AlertTriangle,
} from 'lucide-react'

export const SettingsPage: React.FC = () => {
  const {
    pharmacyProfile,
    updatePharmacyProfile,
    addToast,
    medicines,
    batches,
    transactions,
    purchaseInvoices,
    salesInvoices,
    apiHealth,
    dbHealth,
    apiError,
    isRefreshing,
    refreshAllData,
    lastSyncedAt,
  } = useApp()

  const [formData, setFormData] = useState({ ...pharmacyProfile })
  const [isSaved, setIsSaved] = useState(false)

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault()
    updatePharmacyProfile(formData)
    setIsSaved(true)
    setTimeout(() => setIsSaved(false), 2500)
    addToast('Settings Saved', 'Pharmacy profile and expiry alert horizon updated.', 'success')
  }

  const handleExportStateJson = () => {
    const fullState = {
      profile: pharmacyProfile,
      exportedAt: new Date().toISOString(),
      backendApiUrl: API_BASE_URL || '(same-origin)',
      apiHealth,
      dbHealth,
      counts: {
        medicines: medicines.length,
        batches: batches.length,
        transactions: transactions.length,
        purchaseInvoices: purchaseInvoices.length,
        salesInvoices: salesInvoices.length,
      },
      medicines,
      batches,
      transactions,
      purchaseInvoices,
      salesInvoices,
    }

    const blob = new Blob([JSON.stringify(fullState, null, 2)], {
      type: 'application/json;charset=utf-8;',
    })
    const url = URL.createObjectURL(blob)
    const downloadAnchor = document.createElement('a')
    downloadAnchor.setAttribute('href', url)
    downloadAnchor.setAttribute('download', `medstock_ai_snapshot_${Date.now()}.json`)
    document.body.appendChild(downloadAnchor)
    downloadAnchor.click()
    downloadAnchor.remove()
    URL.revokeObjectURL(url)

    addToast('Snapshot Exported', 'Downloaded live backend state snapshot as JSON.', 'info')
  }

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">
              Pharmacy Configuration &amp; Backend Status
            </h2>
            <span className="text-xs font-semibold bg-slate-100 text-slate-700 px-2.5 py-0.5 rounded-full border border-slate-200">
              Retail Type C
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Inspect FastAPI &amp; MySQL connectivity, environment configuration, and expiry warning thresholds.
          </p>
        </div>

        <button
          onClick={handleExportStateJson}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 shadow-2xs transition-colors self-start sm:self-auto"
        >
          <Download className="w-3.5 h-3.5" />
          Export Live JSON
        </button>
      </div>

      {/* Live FastAPI + MySQL Integration Diagnostics */}
      <div className="bg-white rounded-2xl p-6 border border-slate-200/80 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-indigo-50 text-indigo-700 flex items-center justify-center">
              <Server className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                FastAPI &amp; MySQL Backend Connection
              </h3>
              <p className="text-[11px] text-slate-500">
                Live probes via <code className="font-mono">GET /api/health</code> and{' '}
                <code className="font-mono">GET /api/health/db</code>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void refreshAllData(false)}
            disabled={isRefreshing}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs disabled:opacity-50 self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
            {isRefreshing ? 'Checking...' : 'Test Connection'}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70 space-y-1">
            <span className="text-[10px] font-bold uppercase text-slate-400">API Base URL</span>
            <p className="font-mono font-bold text-slate-900 break-all">
              {API_BASE_URL || '(Same-origin / relative /api)'}
            </p>
            <p className="text-[11px] text-slate-500">
              Source:{' '}
              {IS_API_URL_CONFIGURED
                ? 'VITE_API_BASE_URL environment variable'
                : 'Development default (http://localhost:8000)'}
            </p>
          </div>

          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70 space-y-1">
            <span className="text-[10px] font-bold uppercase text-slate-400">FastAPI Service</span>
            <div className="flex items-center gap-2">
              <Badge variant={apiHealth ? 'success' : 'critical'} size="sm" dot>
                {apiHealth ? apiHealth.status.toUpperCase() : 'UNREACHABLE'}
              </Badge>
              {apiHealth && (
                <span className="font-mono text-[11px] text-slate-600">
                  v{apiHealth.version} ({apiHealth.environment})
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-500">
              {lastSyncedAt ? `Last synced at ${lastSyncedAt}` : 'Not synced yet'}
            </p>
          </div>

          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70 space-y-1">
            <span className="text-[10px] font-bold uppercase text-slate-400">MySQL Database</span>
            <div className="flex items-center gap-2">
              <Badge variant={dbHealth?.connected ? 'success' : 'critical'} size="sm" dot>
                {dbHealth?.connected ? 'CONNECTED' : dbHealth ? 'DEGRADED' : 'UNKNOWN'}
              </Badge>
              {dbHealth && (
                <span className="font-mono text-[11px] text-slate-600">
                  {dbHealth.host}:{dbHealth.port}/{dbHealth.database}
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-500">
              {dbHealth ? `${dbHealth.dialect}+${dbHealth.driver}` : 'Awaiting health check'}
            </p>
          </div>
        </div>

        {(apiError || (dbHealth && !dbHealth.connected)) && (
          <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-900 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Connection Diagnostic</p>
              <p className="mt-0.5">{apiError || dbHealth?.error_detail || dbHealth?.message}</p>
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-2 text-center text-xs font-mono">
          <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-100">
            <div className="text-slate-400 text-[10px] font-sans uppercase">Medicines</div>
            <div className="font-bold text-slate-900 mt-0.5">{medicines.length}</div>
          </div>
          <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-100">
            <div className="text-slate-400 text-[10px] font-sans uppercase">Batches</div>
            <div className="font-bold text-slate-900 mt-0.5">{batches.length}</div>
          </div>
          <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-100">
            <div className="text-slate-400 text-[10px] font-sans uppercase">Ledger TXs</div>
            <div className="font-bold text-slate-900 mt-0.5">{transactions.length}</div>
          </div>
          <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-100">
            <div className="text-slate-400 text-[10px] font-sans uppercase">Purchase Bills</div>
            <div className="font-bold text-slate-900 mt-0.5">{purchaseInvoices.length}</div>
          </div>
          <div className="p-2.5 bg-slate-50 rounded-xl border border-slate-100">
            <div className="text-slate-400 text-[10px] font-sans uppercase">Sales Invoices</div>
            <div className="font-bold text-slate-900 mt-0.5">{salesInvoices.length}</div>
          </div>
        </div>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Pharmacy Profile Card */}
        <div className="bg-white rounded-2xl p-6 border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <Building2 className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Dispensary &amp; Drug License Preferences
              </h3>
              <p className="text-[11px] text-slate-500">
                Stored locally in browser preferences for display &amp; PO print headers
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-slate-700 font-semibold mb-1">
                Pharmacy / Chemist Name
              </label>
              <input
                type="text"
                value={formData.pharmacyName}
                onChange={(e) => setFormData({ ...formData, pharmacyName: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-white"
                required
              />
            </div>

            <div>
              <label className="block text-slate-700 font-semibold mb-1">Branch Identifier</label>
              <input
                type="text"
                value={formData.branchName}
                onChange={(e) => setFormData({ ...formData, branchName: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-white"
              />
            </div>

            <div>
              <label className="block text-slate-700 font-semibold mb-1">
                Drug License Number (DL-20B / 21B)
              </label>
              <input
                type="text"
                value={formData.drugLicenseNo}
                onChange={(e) => setFormData({ ...formData, drugLicenseNo: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-white font-mono"
                required
              />
            </div>

            <div>
              <label className="block text-slate-700 font-semibold mb-1">
                GSTIN / Tax Identification
              </label>
              <input
                type="text"
                value={formData.gstin}
                onChange={(e) => setFormData({ ...formData, gstin: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 focus:outline-hidden focus:border-emerald-600 bg-white font-mono"
                required
              />
            </div>
          </div>
        </div>

        {/* Alert Thresholds Card */}
        <div className="bg-white rounded-2xl p-6 border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
            <div className="w-8 h-8 rounded-lg bg-amber-50 text-amber-700 flex items-center justify-center">
              <SlidersHorizontal className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">Expiry Alert Horizon</h3>
              <p className="text-[11px] text-slate-500">
                Configures near-expiry highlighting across Dashboard, Inventory, and Risk Center
              </p>
            </div>
          </div>

          <div className="text-xs">
            <label className="block text-slate-700 font-semibold mb-1">
              Near-Expiry Alert Horizon
            </label>
            <select
              value={formData.nearExpiryThresholdDays}
              onChange={(e) =>
                setFormData({
                  ...formData,
                  nearExpiryThresholdDays: parseInt(e.target.value, 10) || 90,
                })
              }
              className="w-64 px-3 py-2 rounded-xl border border-slate-200 bg-white font-medium"
            >
              <option value={30}>30 Days (Urgent Only)</option>
              <option value={60}>60 Days (Recommended)</option>
              <option value={90}>90 Days (Matches Backend Standard)</option>
            </select>
          </div>
        </div>

        <div className="flex items-center justify-between pt-2">
          <button
            type="submit"
            className="px-6 py-2.5 rounded-xl text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs transition-colors flex items-center gap-1.5"
          >
            {isSaved ? <Check className="w-4 h-4" /> : <Database className="w-4 h-4" />}
            {isSaved ? 'Settings Saved!' : 'Save Local Preferences'}
          </button>
        </div>
      </form>
    </div>
  )
}
