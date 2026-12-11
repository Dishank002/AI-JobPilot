import React, { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  RefreshCw,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { api } from '../api'

const STATUS_TABS = [
  { id: 'ALL', label: 'All' },
  { id: 'APPLIED', label: 'Applied' },
  { id: 'EXTERNAL_READY', label: 'External Ready' },
  { id: 'NEEDS_ATTENTION', label: 'Needs Attention' },
  { id: 'SKIPPED', label: 'Skipped' },
]

const STATUS_BADGE = {
  APPLIED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  EXTERNAL_READY: 'bg-blue-50 text-blue-700 border-blue-200',
  NEEDS_ATTENTION: 'bg-amber-50 text-amber-800 border-amber-200',
  SKIPPED: 'bg-slate-100 text-slate-600 border-slate-200',
}

export default function ApplicationsBoard({ onRefreshStatus }) {
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [portalFilter, setPortalFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [jobs, setJobs] = useState([])
  const [counts, setCounts] = useState({
    ALL: 0,
    APPLIED: 0,
    EXTERNAL_READY: 0,
    NEEDS_ATTENTION: 0,
    SKIPPED: 0,
  })
  const [loading, setLoading] = useState(true)
  const [pdfModal, setPdfModal] = useState(null)
  const [shotModal, setShotModal] = useState(null)

  const loadJobs = useCallback(async () => {
    try {
      const data = await api.getJobs({
        status: statusFilter,
        portal: portalFilter,
        search,
      })
      setJobs(data.jobs || [])
      if (data.counts) setCounts(data.counts)
    } catch {
      // ignore transient error
    } finally {
      setLoading(false)
    }
  }, [statusFilter, portalFilter, search])

  useEffect(() => {
    loadJobs()
    const timer = setInterval(loadJobs, 4000)
    return () => clearInterval(timer)
  }, [loadJobs])

  const handleMarkApplied = async (job) => {
    try {
      await api.updateJob(job.id, {
        status: 'APPLIED',
        notes: `${job.notes ? job.notes + ' | ' : ''}Marked applied manually.`,
      })
      await loadJobs()
      onRefreshStatus()
    } catch {
      // ignore
    }
  }

  const handleDelete = async (job) => {
    try {
      await api.deleteJob(job.id)
      await loadJobs()
      onRefreshStatus()
    } catch {
      // ignore
    }
  }

  return (
    <div className="space-y-5">
      {/* Filters Header */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {STATUS_TABS.map((tab) => {
              const active = statusFilter === tab.id
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStatusFilter(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                    active
                      ? 'bg-indigo-600 text-white border-indigo-600'
                      : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                  }`}
                >
                  {tab.label}
                  <span
                    className={`px-1.5 py-0.2 rounded-full text-[11px] ${
                      active ? 'bg-indigo-500 text-white' : 'bg-white text-slate-600 border border-slate-200'
                    }`}
                  >
                    {counts[tab.id] ?? 0}
                  </span>
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search company, role, city..."
                className="pl-9 pr-3 py-1.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 w-56"
              />
            </div>

            <select
              value={portalFilter}
              onChange={(e) => setPortalFilter(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-slate-300 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              <option value="all">All Portals</option>
              <option value="linkedin">LinkedIn</option>
              <option value="naukri">Naukri</option>
            </select>

            <button
              type="button"
              onClick={loadJobs}
              className="p-2 rounded-lg border border-slate-200 hover:bg-slate-50 text-slate-600"
              title="Refresh table"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Applications Table */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Role &amp; Company</th>
                <th className="px-4 py-3.5">Portal</th>
                <th className="px-4 py-3.5">Status</th>
                <th className="px-4 py-3.5">Tailoring / Watchdog Notes</th>
                <th className="px-4 py-3.5">Time</th>
                <th className="px-5 py-3.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center text-slate-400">
                    Loading applications...
                  </td>
                </tr>
              ) : jobs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-12 text-center text-slate-400">
                    No applications match the selected filters yet.
                  </td>
                </tr>
              ) : (
                jobs.map((job) => (
                  <tr key={job.id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-5 py-4 align-top">
                      <div className="font-semibold text-slate-900">{job.title}</div>
                      <div className="text-xs text-slate-600 mt-0.5">
                        {job.company}
                        {job.location ? ` · ${job.location}` : ''}
                      </div>
                      <a
                        href={job.job_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-indigo-600 hover:underline mt-1"
                      >
                        Listing <ExternalLink className="w-3 h-3" />
                      </a>
                    </td>

                    <td className="px-4 py-4 align-top">
                      <span className="inline-flex px-2 py-0.5 rounded-md text-xs font-medium capitalize bg-slate-100 text-slate-700 border border-slate-200">
                        {job.portal}
                      </span>
                    </td>

                    <td className="px-4 py-4 align-top">
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${
                          STATUS_BADGE[job.status] || STATUS_BADGE.SKIPPED
                        }`}
                      >
                        {job.status.replace('_', ' ')}
                      </span>
                    </td>

                    <td className="px-4 py-4 align-top max-w-sm">
                      {job.match_summary && (
                        <p className="text-xs text-slate-700 leading-relaxed">{job.match_summary}</p>
                      )}
                      {job.notes && (
                        <p className="text-xs text-slate-500 mt-1 leading-relaxed">{job.notes}</p>
                      )}
                    </td>

                    <td className="px-4 py-4 align-top text-xs text-slate-500 whitespace-nowrap">
                      {job.created_at ? new Date(job.created_at).toLocaleString() : '—'}
                    </td>

                    <td className="px-5 py-4 align-top text-right">
                      <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                        {job.pdf_url && (
                          <button
                            type="button"
                            onClick={() => setPdfModal(job)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-indigo-50 text-indigo-700 hover:bg-indigo-100 border border-indigo-200"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            PDF
                          </button>
                        )}

                        {job.status === 'EXTERNAL_READY' && (job.external_url || job.job_url) && (
                          <>
                            <a
                              href={job.external_url || job.job_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-blue-600 text-white hover:bg-blue-700"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                              Apply
                            </a>
                            <button
                              type="button"
                              onClick={() => handleMarkApplied(job)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200"
                              title="Mark as Applied after submitting externally"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              Done
                            </button>
                          </>
                        )}

                        {job.screenshot_url && (
                          <button
                            type="button"
                            onClick={() => setShotModal(job)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-amber-50 text-amber-800 hover:bg-amber-100 border border-amber-200"
                          >
                            <ImageIcon className="w-3.5 h-3.5" />
                            Shot
                          </button>
                        )}

                        <button
                          type="button"
                          onClick={() => handleDelete(job)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                          title="Delete record (allows retry)"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Tailored PDF Preview Modal */}
      {pdfModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-xl border border-slate-200 w-full max-w-4xl h-[85vh] flex flex-col overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Tailored Resume — {pdfModal.title} ({pdfModal.company})
                </h3>
                <p className="text-xs text-slate-500">{pdfModal.pdf_filename || 'base_resume.pdf'}</p>
              </div>
              <div className="flex items-center gap-2">
                {pdfModal.tex_url && (
                  <a
                    href={pdfModal.tex_url}
                    target="_blank"
                    rel="noreferrer"
                    className="px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-200 hover:bg-slate-50 text-slate-700"
                  >
                    View .tex
                  </a>
                )}
                <a
                  href={pdfModal.pdf_url}
                  download
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 text-white hover:bg-indigo-700"
                >
                  Download PDF
                </a>
                <button
                  type="button"
                  onClick={() => setPdfModal(null)}
                  className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <iframe
              title="Tailored Resume PDF"
              src={pdfModal.pdf_url}
              className="flex-1 w-full bg-slate-100"
            />
          </div>
        </div>
      )}

      {/* Screenshot Review Modal */}
      {shotModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-xl border border-slate-200 w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Capture — {shotModal.title} ({shotModal.company})
                </h3>
                <p className="text-xs text-slate-500">{shotModal.notes}</p>
              </div>
              <button
                type="button"
                onClick={() => setShotModal(null)}
                className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4 overflow-auto bg-slate-100 flex items-center justify-center">
              <img
                src={shotModal.screenshot_url}
                alt="Application capture"
                className="max-w-full rounded-lg border border-slate-200 shadow"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
