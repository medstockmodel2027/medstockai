import React from 'react'
import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react'

interface ApiStateBannerProps {
  isLoading?: boolean
  error?: string | null
  onRetry?: () => void
  loadingText?: string
}

export const ApiStateBanner: React.FC<ApiStateBannerProps> = ({
  isLoading,
  error,
  onRetry,
  loadingText = 'Loading live inventory data from FastAPI backend...',
}) => {
  if (isLoading) {
    return (
      <div className="bg-white border border-slate-200/80 rounded-2xl p-6 flex items-center justify-center gap-3 text-xs text-slate-600 shadow-xs">
        <Loader2 className="w-4 h-4 text-emerald-600 animate-spin" />
        <span className="font-medium">{loadingText}</span>
      </div>
    )
  }

  if (error) {
    return (
      <div className="bg-rose-50 border border-rose-200 rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-rose-900">
        <div className="flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold text-rose-900">Backend API Request Failed</p>
            <p className="text-rose-800 mt-0.5">{error}</p>
          </div>
        </div>
        {onRetry && (
          <button
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-rose-200 text-rose-800 hover:bg-rose-100 font-semibold shrink-0 self-start sm:self-auto"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Retry
          </button>
        )}
      </div>
    )
  }

  return null
}
