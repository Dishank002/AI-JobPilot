import React, { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  Bot,
  Briefcase,
  CheckCircle2,
  FileText,
  ShieldCheck,
  UserCog,
  AlertTriangle,
} from 'lucide-react'
import { api } from './api'
import AutopilotControl from './components/AutopilotControl'
import ApplicationsBoard from './components/ApplicationsBoard'
import ProfileEditor from './components/ProfileEditor'

const TABS = [
  { id: 'autopilot', label: 'Autopilot Control', icon: Bot },
  { id: 'applications', label: 'Applications Board', icon: Briefcase },
  { id: 'profile', label: 'Profile & Resume', icon: UserCog },
]

export default function App() {
  const [activeTab, setActiveTab] = useState('autopilot')
  const [status, setStatus] = useState({
    is_running: false,
    manual_login_active: false,
    browser_locked: false,
    active_portal: null,
    current_task: 'Idle',
    daily_cap: 20,
    today_applied: 0,
    pdflatex_available: false,
    gemini_configured: false,
    counts: { ALL: 0, APPLIED: 0, EXTERNAL_READY: 0, NEEDS_ATTENTION: 0, SKIPPED: 0 },
  })
  const [backendOffline, setBackendOffline] = useState(false)

  const refreshStatus = useCallback(async () => {
    try {
      const data = await api.getStatus()
      setStatus(data)
      setBackendOffline(false)
    } catch {
      setBackendOffline(true)
    }
  }, [])

  useEffect(() => {
    refreshStatus()
    const timer = setInterval(refreshStatus, 2500)
    return () => clearInterval(timer)
  }, [refreshStatus])

  const attentionCount = status.counts?.NEEDS_ATTENTION || 0
  const externalCount = status.counts?.EXTERNAL_READY || 0
  const capPct = Math.min(100, Math.round(((status.today_applied || 0) / Math.max(1, status.daily_cap || 20)) * 100))

  return (
    <div className="h-screen bg-slate-50 text-slate-900 flex flex-col overflow-hidden">
      {/* Top Status Header Bar */}
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-4 py-3.5">
            {/* Brand + Live Status */}
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm">
                <Bot className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center gap-2.5">
                  <h1 className="text-base sm:text-lg font-bold tracking-tight text-slate-900">
                    JobPilot AI
                  </h1>
                  {backendOffline ? (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200">
                      <span className="w-2 h-2 rounded-full bg-rose-500" />
                      Backend Offline
                    </span>
                  ) : status.is_running ? (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
                      <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                      Autopilot Running
                    </span>
                  ) : status.manual_login_active ? (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
                      <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
                      Manual Login Open
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200">
                      <span className="w-2 h-2 rounded-full bg-slate-400" />
                      Idle
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-500 truncate max-w-md">
                  {status.current_task || 'Ready to launch'}
                </p>
              </div>
            </div>

            {/* Right Metrics & Environment Readiness */}
            <div className="flex flex-wrap items-center gap-3">
              {/* Daily Cap Progress */}
              <div className="flex items-center gap-2.5 px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-200">
                <Activity className="w-4 h-4 text-indigo-600" />
                <div className="text-xs">
                  <div className="font-semibold text-slate-800">
                    {status.today_applied} / {status.daily_cap}{' '}
                    <span className="font-normal text-slate-500">Applied Today</span>
                  </div>
                  <div className="w-28 h-1.5 bg-slate-200 rounded-full mt-1 overflow-hidden">
                    <div
                      className="h-full bg-indigo-600 rounded-full transition-all duration-300"
                      style={{ width: `${capPct}%` }}
                    />
                  </div>
                </div>
              </div>

              {/* Readiness Pills */}
              <div className="hidden md:flex items-center gap-2">
                <span
                  title="Google Gemini API Status"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium border ${
                    status.gemini_configured
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-amber-50 text-amber-700 border-amber-200'
                  }`}
                >
                  {status.gemini_configured ? (
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  ) : (
                    <AlertTriangle className="w-3.5 h-3.5" />
                  )}
                  Gemini {status.gemini_configured ? 'Ready' : 'No API Key'}
                </span>

                <span
                  title="Local pdflatex compiler status"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium border ${
                    status.pdflatex_available
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-slate-100 text-slate-600 border-slate-200'
                  }`}
                >
                  <FileText className="w-3.5 h-3.5" />
                  {status.pdflatex_available ? 'pdflatex Ready' : 'Fallback PDF'}
                </span>

                <span
                  title="Single-Lock Chrome Profile Protection"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-50 text-indigo-700 border border-indigo-200"
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  {status.browser_locked ? 'Profile Locked' : 'Profile Free'}
                </span>
              </div>
            </div>
          </div>

          {/* 3-Tab Navigation */}
          <nav className="flex gap-1 -mb-px overflow-x-auto">
            {TABS.map((tab) => {
              const Icon = tab.icon
              const isActive = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition-colors whitespace-nowrap ${
                    isActive
                      ? 'border-indigo-600 text-indigo-600'
                      : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  {tab.label}
                  {tab.id === 'applications' && (externalCount > 0 || attentionCount > 0) && (
                    <span className="ml-1 inline-flex items-center gap-1">
                      {externalCount > 0 && (
                        <span className="px-1.5 py-0.5 text-[11px] font-semibold rounded-full bg-blue-100 text-blue-700">
                          {externalCount}
                        </span>
                      )}
                      {attentionCount > 0 && (
                        <span className="px-1.5 py-0.5 text-[11px] font-semibold rounded-full bg-amber-100 text-amber-800">
                          {attentionCount}
                        </span>
                      )}
                    </span>
                  )}
                </button>
              )
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 min-h-0 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-5 overflow-y-auto flex flex-col">
        {activeTab === 'autopilot' && (
          <AutopilotControl status={status} onRefreshStatus={refreshStatus} />
        )}
        {activeTab === 'applications' && (
          <ApplicationsBoard onRefreshStatus={refreshStatus} />
        )}
        {activeTab === 'profile' && (
          <ProfileEditor onRefreshStatus={refreshStatus} />
        )}
      </main>
    </div>
  )
}
