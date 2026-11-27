import React from 'react'
import { Database, RefreshCw, AlertTriangle } from 'lucide-react'
import { useApp } from '../../context/AppContext'

export const DemoDisclaimer: React.FC = () => {
  const { apiHealth, dbHealth, apiError, isRefreshing, refreshAllData, lastSyncedAt } = useApp()

  const isConnected = Boolean(apiHealth && dbHealth?.connected && !apiError)

  return (
    <div className="bg-gradient-to-r from-emerald-950 via-slate-900 to-slate-950 text-slate-200 px-4 py-2.5 border-b border-emerald-900/40 text-xs">
      <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-center sm:text-left">
          <span
            className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full font-bold text-[10px] uppercase tracking-wider border shrink-0 ${
              isConnected
                ? 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30'
                : 'bg-rose-500/20 text-rose-300 border-rose-500/30'
            }`}
          >
            {isConnected ? (
              <Database className="w-3 h-3" />
            ) : (
              <AlertTriangle className="w-3 h-3" />
            )}
            {isConnected ? 'FastAPI + MySQL Live' : 'Backend Attention'}
          </span>
          <span className="text-slate-300">
            {isConnected ? (
              <>
                Connected to <strong>{apiHealth?.project}</strong> ({dbHealth?.database} •{' '}
                {lastSyncedAt ? `synced ${lastSyncedAt}` : 'live'}). Forecasting &amp; Purchase Recs remain Phase 1 previews.
              </>
            ) : (
              <span className="text-rose-200">
                {apiError || 'Connecting to FastAPI backend...'}
              </span>
            )}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={() => void refreshAllData(false)}
            disabled={isRefreshing}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-600/30 hover:bg-emerald-600/50 text-emerald-300 border border-emerald-500/30 transition-all font-medium text-[11px] disabled:opacity-50"
          >
            <RefreshCw className={`w-3 h-3 ${isRefreshing ? 'animate-spin' : ''}`} />
            {isRefreshing ? 'Refreshing...' : 'Refresh Backend'}
          </button>
        </div>
      </div>
    </div>
  )
}
