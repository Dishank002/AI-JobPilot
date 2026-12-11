import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  CheckSquare,
  Globe,
  Lock,
  LogIn,
  Play,
  Square,
  Terminal,
  Trash2,
  XCircle,
} from 'lucide-react'
import { api } from '../api'

const LEVEL_STYLES = {
  INFO: 'text-slate-600 bg-slate-100 border-slate-200',
  SUCCESS: 'text-emerald-700 bg-emerald-50 border-emerald-200',
  WARNING: 'text-amber-700 bg-amber-50 border-amber-200',
  ERROR: 'text-rose-700 bg-rose-50 border-rose-200',
}

export default function AutopilotControl({ status, onRefreshStatus }) {
  const [loginPortal, setLoginPortal] = useState('both')
  const [portals, setPortals] = useState({ linkedin: true, naukri: true })
  const [dailyCap, setDailyCap] = useState(status.daily_cap || 20)
  const [logs, setLogs] = useState([])
  const [autoScroll, setAutoScroll] = useState(true)
  const [feedback, setFeedback] = useState(null)
  const [busy, setBusy] = useState(false)

  const logsEndRef = useRef(null)

  useEffect(() => {
    if (status.daily_cap && !status.is_running) {
      setDailyCap(status.daily_cap)
    }
  }, [status.daily_cap, status.is_running])

  const fetchLogs = useCallback(async () => {
    try {
      const data = await api.getLogs()
      setLogs(data.logs || [])
    } catch {
      // ignore transient poll errors
    }
  }, [])

  useEffect(() => {
    fetchLogs()
    const interval = setInterval(fetchLogs, 2000)
    return () => clearInterval(interval)
  }, [fetchLogs])

  useEffect(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [logs, autoScroll])

  const showBanner = (type, text) => {
    setFeedback({ type, text })
    setTimeout(() => setFeedback(null), 5000)
  }

  const handleOpenLogin = async () => {
    setBusy(true)
    try {
      const res = await api.openLogin(loginPortal)
      showBanner('success', res.message)
      onRefreshStatus()
      fetchLogs()
    } catch (err) {
      showBanner('error', err.message)
      onRefreshStatus()
    } finally {
      setBusy(false)
    }
  }

  const handleCloseLogin = async () => {
    setBusy(true)
    try {
      const res = await api.closeLogin()
      showBanner('info', res.message)
      onRefreshStatus()
      fetchLogs()
    } catch (err) {
      showBanner('error', err.message)
      onRefreshStatus()
    } finally {
      setBusy(false)
    }
  }

  const handleResetLock = async () => {
    setBusy(true)
    try {
      const res = await api.resetLock()
      showBanner('info', res.message)
      onRefreshStatus()
      fetchLogs()
    } catch (err) {
      showBanner('error', err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleStart = async () => {
    const selected = Object.entries(portals)
      .filter(([, enabled]) => enabled)
      .map(([name]) => name)
    if (selected.length === 0) {
      showBanner('error', 'Select at least one job portal (LinkedIn or Naukri).')
      return
    }
    setBusy(true)
    try {
      const res = await api.startAgent(selected, Number(dailyCap) || 20)
      showBanner('success', res.message)
      onRefreshStatus()
      fetchLogs()
    } catch (err) {
      showBanner('error', err.message)
      onRefreshStatus()
    } finally {
      setBusy(false)
    }
  }

  const handleStop = async () => {
    setBusy(true)
    try {
      const res = await api.stopAgent()
      showBanner('info', res.message)
      onRefreshStatus()
      fetchLogs()
    } catch (err) {
      showBanner('error', err.message)
      onRefreshStatus()
    } finally {
      setBusy(false)
    }
  }

  const handleClearLogs = async () => {
    try {
      await api.clearLogs()
      setLogs([])
    } catch (err) {
      showBanner('error', err.message)
    }
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-5">
      {feedback && (
        <div
          className={`shrink-0 px-4 py-3 rounded-xl border text-sm font-medium ${
            feedback.type === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-800'
              : feedback.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : 'bg-blue-50 border-blue-200 text-blue-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Control Cards */}
      <div className="shrink-0 grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Card 1: Persistent Chrome Session & Manual Login */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 flex flex-col justify-between">
          <div>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <LogIn className="w-4 h-4 text-indigo-600" />
                  1. Persistent Account Login
                </h2>
                <p className="text-sm text-slate-500 mt-1">
                  Sign in to LinkedIn, Naukri, or either account — your session is saved automatically. Clicking again opens new tabs in the same Chrome session.
                </p>
              </div>
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200 shrink-0">
                <Lock className="w-3 h-3" />
                Single-Lock
              </span>
            </div>

            <div className="mt-5">
              <label className="block text-xs font-medium uppercase tracking-wider text-slate-500 mb-2">
                Portal Tabs to Open
              </label>
              <div className="grid grid-cols-3 gap-2">
                {[
                  { id: 'both', label: 'Both Portals' },
                  { id: 'linkedin', label: 'LinkedIn Only' },
                  { id: 'naukri', label: 'Naukri Only' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={status.is_running}
                    onClick={() => setLoginPortal(opt.id)}
                    className={`px-3 py-2 rounded-lg text-xs font-medium border transition-colors ${
                      loginPortal === opt.id
                        ? 'bg-indigo-50 border-indigo-300 text-indigo-700'
                        : 'bg-white border-slate-200 text-slate-700 hover:bg-slate-50'
                    } disabled:opacity-50`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy || status.is_running}
              onClick={handleOpenLogin}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-sm font-medium shadow-sm disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              <Globe className="w-4 h-4" />
              {status.manual_login_active ? 'Open New Login Tab' : 'Open Login Browser'}
            </button>
            {status.manual_login_active && (
              <button
                type="button"
                disabled={busy}
                onClick={handleCloseLogin}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-sm font-medium shadow-sm disabled:opacity-50 transition-colors"
              >
                <XCircle className="w-4 h-4" />
                Close Login Browser
              </button>
            )}
            {(status.browser_locked || status.manual_login_active) && !status.is_running && (
              <button
                type="button"
                disabled={busy}
                onClick={handleResetLock}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium disabled:opacity-50 transition-colors"
              >
                Reset Lock
              </button>
            )}
            <span className="text-xs text-slate-500">
              Session saved to <code className="bg-slate-100 px-1.5 py-0.5 rounded">storage/chrome_profile</code>
            </span>
          </div>
        </div>

        {/* Card 2: Autopilot Worker Controls */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 flex flex-col justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
              <CheckSquare className="w-4 h-4 text-indigo-600" />
              2. Autopilot Execution &amp; Safety Cap
            </h2>
            <p className="text-sm text-slate-500 mt-1">
              Tailors your LaTeX resume per job, auto-submits Easy/Direct Apply, routes External portals to your queue, and watches for CAPTCHAs or loops.
            </p>

            <div className="mt-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium uppercase tracking-wider text-slate-500 mb-2">
                  Active Portals
                </label>
                <div className="space-y-2">
                  <label className="flex items-center gap-2.5 p-2.5 rounded-lg border border-slate-200 bg-slate-50/70 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={portals.linkedin}
                      disabled={status.is_running}
                      onChange={(e) => setPortals((p) => ({ ...p, linkedin: e.target.checked }))}
                      className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                    />
                    <span className="text-sm font-medium text-slate-800">LinkedIn (Easy Apply + Ext)</span>
                  </label>
                  <label className="flex items-center gap-2.5 p-2.5 rounded-lg border border-slate-200 bg-slate-50/70 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={portals.naukri}
                      disabled={status.is_running}
                      onChange={(e) => setPortals((p) => ({ ...p, naukri: e.target.checked }))}
                      className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                    />
                    <span className="text-sm font-medium text-slate-800">Naukri (Direct + Chatbot)</span>
                  </label>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium uppercase tracking-wider text-slate-500 mb-2">
                  Daily Application Cap
                </label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  disabled={status.is_running}
                  value={dailyCap}
                  onChange={(e) => setDailyCap(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-medium text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-slate-100"
                />
                <p className="text-xs text-slate-500 mt-2">
                  Today: <strong>{status.today_applied}</strong> submitted. Enforced persistently in SQLite with 8–20s human delays.
                </p>
              </div>
            </div>
          </div>

          <div className="mt-6 flex items-center gap-3">
            {!status.is_running ? (
              <button
                type="button"
                disabled={busy || status.manual_login_active}
                onClick={handleStart}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold shadow-sm disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                <Play className="w-4 h-4" />
                Start Autopilot
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={handleStop}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-sm font-semibold shadow-sm disabled:opacity-50 transition-colors"
              >
                <Square className="w-4 h-4" />
                Stop Autopilot
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Live Agent Logs */}
      <div className="flex-1 min-h-[220px] bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col overflow-hidden">
        <div className="shrink-0 px-5 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 bg-slate-50/70">
          <div className="flex items-center gap-2">
            <Terminal className="w-4 h-4 text-indigo-600" />
            <h3 className="text-sm font-semibold text-slate-900">Live Agent Execution Logs</h3>
            <span className="text-xs text-slate-500">({logs.length} events)</span>
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={autoScroll}
                onChange={(e) => setAutoScroll(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600"
              />
              Auto-scroll
            </label>
            <button
              type="button"
              onClick={handleClearLogs}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-slate-600 hover:text-rose-700 hover:bg-rose-50 border border-slate-200 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Clear
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-2 font-mono text-xs bg-white">
          {logs.length === 0 ? (
            <div className="h-full flex items-center justify-center text-slate-400">
              No execution logs yet. Open Login Browser or Start Autopilot to begin.
            </div>
          ) : (
            logs.map((log) => (
              <div
                key={log.id}
                className="flex items-start gap-2.5 py-1.5 px-2.5 rounded-lg hover:bg-slate-50 border border-transparent hover:border-slate-100"
              >
                <span className="text-slate-400 shrink-0">
                  {log.created_at ? new Date(log.created_at).toLocaleTimeString() : '--:--:--'}
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold uppercase shrink-0 ${
                    LEVEL_STYLES[log.level] || LEVEL_STYLES.INFO
                  }`}
                >
                  {log.level}
                </span>
                {log.portal && (
                  <span className="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-100 text-[10px] font-semibold uppercase shrink-0">
                    {log.portal}
                  </span>
                )}
                <span className="text-slate-800 break-words leading-relaxed">{log.message}</span>
              </div>
            ))
          )}
          <div ref={logsEndRef} />
        </div>
      </div>
    </div>
  )
}
