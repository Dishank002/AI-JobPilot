import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Code2,
  ExternalLink,
  Hammer,
  MapPin,
  Plus,
  Save,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { api } from '../api'

// Ordered with Tier-1 metros & major Indian tech hubs first, followed by Tier-2/3 cities across India
const INDIA_CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi NCR',
  'Hyderabad',
  'Pune',
  'Chennai',
  'Gurugram',
  'Noida',
  'Kolkata',
  'Ahmedabad',
  'New Delhi',
  'Navi Mumbai',
  'Thane',
  'Faridabad',
  'Ghaziabad',
  'Greater Noida',
  'Jaipur',
  'Chandigarh',
  'Kochi',
  'Indore',
  'Coimbatore',
  'Surat',
  'Nagpur',
  'Vadodara',
  'Thiruvananthapuram',
  'Visakhapatnam',
  'Bhubaneswar',
  'Lucknow',
  'Bhopal',
  'Mohali',
  'Panchkula',
  'Nashik',
  'Mysuru',
  'Mangaluru',
  'Rajkot',
  'Madurai',
  'Tiruchirappalli',
  'Vijayawada',
  'Patna',
  'Ranchi',
  'Dehradun',
  'Guwahati',
  'Raipur',
  'Jodhpur',
  'Udaipur',
  'Kanpur',
  'Agra',
  'Varanasi',
  'Prayagraj',
  'Meerut',
  'Amritsar',
  'Ludhiana',
  'Jalandhar',
  'Guntur',
  'Warangal',
  'Tirupati',
  'Kakinada',
  'Hubballi',
  'Belagavi',
  'Aurangabad',
  'Kolhapur',
  'Solapur',
  'Shirpur',
  'Jalgaon',
  'Salem',
  'Erode',
  'Vellore',
  'Cuttack',
  'Rourkela',
  'Jamshedpur',
  'Dhanbad',
  'Siliguri',
  'Durgapur',
  'Howrah',
  'Panaji',
  'Shimla',
  'Jammu',
  'Srinagar',
  'Kota',
  'Ajmer',
  'Bikaner',
  'Jabalpur',
  'Gwalior',
  'Ujjain',
  'Kozhikode',
  'Thrissur',
  'Kollam',
  'Bilaspur',
  'Durg',
  'Bhilai',
  'Imphal',
  'Shillong',
  'Agartala',
  'Aizawl',
  'Kohima',
  'Itanagar',
  'Gangtok',
  'Puducherry',
  'Remote',
]

const SKILL_OPTIONS = [
  'Python',
  'JavaScript (ES6+)',
  'TypeScript',
  'Java',
  'C#',
  'C++',
  'Go',
  'SQL',
  'React.js',
  'Next.js',
  'Node.js',
  'Flask',
  'FastAPI',
  'Django',
  'ASP.NET Core MVC',
  'Entity Framework Core',
  'Spring Boot',
  'Machine Learning',
  'Deep Learning',
  'Generative AI',
  'Retrieval-Augmented Generation (RAG)',
  'NLP',
  'Computer Vision',
  'Object Detection',
  'Instance Segmentation',
  'Prompt Engineering',
  'LLM Integration',
  'Vector Databases',
  'Embeddings',
  'Semantic Search',
  'PyTorch',
  'TensorFlow',
  'OpenCV',
  'Scikit-Learn',
  'Pandas',
  'NumPy',
  'LangChain',
  'PostgreSQL',
  'MySQL',
  'SQL Server',
  'MongoDB',
  'Redis',
  'SQLite',
  'Docker',
  'Kubernetes',
  'AWS',
  'Google Cloud Platform (GCP)',
  'Azure',
  'Git',
  'REST APIs',
  'GraphQL',
  'Playwright',
  'CI/CD',
  'Tailwind CSS',
  'HTML5',
  'CSS3',
  'Agile/Scrum',
]

const WORK_MODE_OPTIONS = [
  { id: 'remote', label: 'Remote Only' },
  { id: 'hybrid', label: 'Hybrid' },
  { id: 'onsite', label: 'On-site' },
]

const SAFETY_FIELDS = [
  {
    label: 'Daily Cap',
    key: 'daily_cap',
    hint: 'Max total job applications submitted per calendar day across portals.',
  },
  {
    label: 'Max Modal Steps',
    key: 'max_modal_steps',
    hint: 'Watchdog stops after this many Easy Apply / chatbot steps and flags Needs Attention.',
  },
  {
    label: 'Min App Delay (s)',
    key: 'min_delay_between_apps_sec',
    hint: 'Minimum random cooldown wait after submitting one application.',
  },
  {
    label: 'Max App Delay (s)',
    key: 'max_delay_between_apps_sec',
    hint: 'Maximum random cooldown wait between applications for account safety.',
  },
  {
    label: 'Min Click Delay (s)',
    key: 'min_click_delay_sec',
    hint: 'Minimum human-like pause between form inputs and button clicks.',
  },
  {
    label: 'Max Click Delay (s)',
    key: 'max_click_delay_sec',
    hint: 'Maximum human-like pause between form inputs and button clicks.',
  },
]

const SAMPLE_PLACEHOLDERS = new Set([
  'alex rivera',
  'alex',
  'rivera',
  'alex.rivera.dev@example.com',
  '+91 9876543210',
  'senior full stack software engineer',
  'full stack software engineer',
  'https://www.linkedin.com/in/alex-rivera-dev',
  'https://github.com/alexrivera-dev',
  'https://alexrivera.dev',
  'b.tech in computer science',
  'national institute of technology',
])

function isEmptyOrSample(val) {
  if (val === null || val === undefined) return true
  if (Array.isArray(val)) return val.length === 0
  const s = String(val).trim().toLowerCase()
  return !s || SAMPLE_PLACEHOLDERS.has(s)
}

function mergeExtractedIntoProfile(prevProfile, extracted, { overwrite = false } = {}) {
  const prevCand = prevProfile.candidate || {}
  const prevFilters = prevProfile.search_filters || {}
  const nextCand = { ...prevCand }
  let updatedCount = 0

  const candKeys = [
    'full_name',
    'first_name',
    'last_name',
    'email',
    'phone',
    'phone_country_code',
    'city',
    'country',
    'current_title',
    'years_of_experience',
    'linkedin_url',
    'github_url',
    'portfolio_url',
    'highest_education',
    'university',
    'graduation_year',
    'skills',
    'summary',
  ]

  for (const key of candKeys) {
    const val = extracted[key]
    if (val === null || val === undefined || val === '' || (Array.isArray(val) && val.length === 0)) {
      continue
    }
    const isSampleProfile = prevCand.full_name?.toLowerCase() === 'alex rivera'
    const shouldReplace =
      overwrite ||
      isEmptyOrSample(prevCand[key]) ||
      (isSampleProfile && ['years_of_experience', 'graduation_year', 'skills', 'summary'].includes(key))

    if (shouldReplace) {
      nextCand[key] = val
      updatedCount += 1
    }
  }

  const nextFilters = { ...prevFilters }
  if (extracted.current_title && (overwrite || isEmptyOrSample(prevFilters.keywords))) {
    nextFilters.keywords = extracted.current_title.split('|')[0].trim()
  }

  return {
    profile: {
      ...prevProfile,
      candidate: nextCand,
      search_filters: nextFilters,
    },
    updatedCount,
  }
}

export default function ProfileEditor({ onRefreshStatus }) {
  const [profile, setProfile] = useState(null)
  const [tex, setTex] = useState('')
  const [compileInfo, setCompileInfo] = useState(null)
  const [feedback, setFeedback] = useState(null)
  const [saving, setSaving] = useState(false)
  const [parsing, setParsing] = useState(false)

  // Target Locations autocomplete state
  const [cityQuery, setCityQuery] = useState('')
  const [cityMenuOpen, setCityMenuOpen] = useState(false)
  const cityBoxRef = useRef(null)

  // Core Skills dropdown state
  const [skillDropdownVal, setSkillDropdownVal] = useState('')
  const [customSkill, setCustomSkill] = useState('')

  const notify = useCallback((type, text) => {
    setFeedback({ type, text })
    setTimeout(() => setFeedback(null), 5000)
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([api.getProfile(), api.getResume()])
      .then(async ([prof, res]) => {
        if (!active) return
        const loadedTex = res.tex || ''
        setTex(loadedTex)

        if (loadedTex.trim()) {
          try {
            const parsed = await api.parseResume(loadedTex, false)
            if (!active) return
            const { profile: merged, updatedCount } = mergeExtractedIntoProfile(
              prof,
              parsed.extracted || {},
              { overwrite: false }
            )
            setProfile(merged)
            if (updatedCount > 0) {
              notify(
                'success',
                `Autofilled ${updatedCount} profile field(s) from base_resume.tex — click Save Profile to persist.`
              )
            }
            return
          } catch {
            // fall back to stored profile
          }
        }
        setProfile(prof)
      })
      .catch((err) => notify('error', err.message))
    return () => {
      active = false
    }
  }, [notify])

  useEffect(() => {
    const handleOutside = (e) => {
      if (cityBoxRef.current && !cityBoxRef.current.contains(e.target)) {
        setCityMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  const updateCandidate = (field, value) => {
    setProfile((prev) => ({
      ...prev,
      candidate: { ...(prev.candidate || {}), [field]: value },
    }))
  }

  const updateFilters = (field, value) => {
    setProfile((prev) => ({
      ...prev,
      search_filters: { ...(prev.search_filters || {}), [field]: value },
    }))
  }

  const updateLimits = (field, value) => {
    setProfile((prev) => ({
      ...prev,
      safety_limits: { ...(prev.safety_limits || {}), [field]: value },
    }))
  }

  const selectedLocations = (profile?.search_filters?.locations || []).slice(0, 4)
  const selectedSkills = profile?.candidate?.skills || []

  // Prioritize big cities first (INDIA_CITIES order), with startsWith ranked ahead of contains
  const citySuggestions = useMemo(() => {
    const q = cityQuery.trim().toLowerCase()
    const chosenLower = new Set(selectedLocations.map((c) => c.toLowerCase()))
    const available = INDIA_CITIES.filter((c) => !chosenLower.has(c.toLowerCase()))
    if (!q) return available.slice(0, 12)
    const starts = available.filter((c) => c.toLowerCase().startsWith(q))
    const contains = available.filter(
      (c) => !c.toLowerCase().startsWith(q) && c.toLowerCase().includes(q)
    )
    return [...starts, ...contains].slice(0, 14)
  }, [cityQuery, selectedLocations])

  const availableSkillDropdown = useMemo(() => {
    const chosen = new Set(selectedSkills.map((s) => s.toLowerCase()))
    const merged = [...SKILL_OPTIONS]
    return merged.filter((s) => !chosen.has(s.toLowerCase()))
  }, [selectedSkills])

  const addCity = (cityName) => {
    const clean = cityName.trim()
    if (!clean) return
    if (selectedLocations.length >= 4) {
      notify('error', 'You can select up to 4 cities only.')
      return
    }
    if (selectedLocations.some((c) => c.toLowerCase() === clean.toLowerCase())) {
      setCityQuery('')
      return
    }
    updateFilters('locations', [...selectedLocations, clean])
    setCityQuery('')
  }

  const removeCity = (cityName) => {
    updateFilters(
      'locations',
      selectedLocations.filter((c) => c !== cityName)
    )
  }

  const addSkill = (skillName) => {
    const clean = skillName.trim()
    if (!clean) return
    if (selectedSkills.some((s) => s.toLowerCase() === clean.toLowerCase())) return
    updateCandidate('skills', [...selectedSkills, clean])
  }

  const removeSkill = (skillName) => {
    updateCandidate(
      'skills',
      selectedSkills.filter((s) => s !== skillName)
    )
  }

  const toggleWorkMode = (modeId) => {
    const current = profile?.search_filters?.work_modes || []
    const next = current.includes(modeId)
      ? current.filter((m) => m !== modeId)
      : [...current, modeId]
    setProfile((prev) => ({
      ...prev,
      search_filters: {
        ...(prev.search_filters || {}),
        work_modes: next,
        remote_only: next.length === 1 && next[0] === 'remote',
      },
    }))
  }

  const handleAutofillFromLatex = async (texSource = tex, useAi = true) => {
    if (!texSource.trim()) {
      notify('error', 'LaTeX editor is empty.')
      return
    }
    setParsing(true)
    try {
      const res = await api.parseResume(texSource, useAi)
      setProfile((prev) => {
        const { profile: merged, updatedCount } = mergeExtractedIntoProfile(
          prev,
          res.extracted || {},
          { overwrite: true }
        )
        notify(
          'success',
          `Autofilled ${updatedCount} field(s) from your LaTeX resume. Click Save Profile to store.`
        )
        return merged
      })
    } catch (err) {
      notify('error', err.message)
    } finally {
      setParsing(false)
    }
  }

  const handleSaveProfile = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      await api.saveProfile(profile)
      notify('success', 'Saved profile.json successfully.')
      onRefreshStatus()
    } catch (err) {
      notify('error', err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleSaveResume = async () => {
    setSaving(true)
    try {
      await api.saveResume(tex)
      const res = await api.parseResume(tex, false)
      setProfile((prev) => mergeExtractedIntoProfile(prev, res.extracted || {}, { overwrite: true }).profile)
      notify('success', 'Saved base_resume.tex and synced profile fields from LaTeX.')
    } catch (err) {
      notify('error', err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleCompileResume = async () => {
    setSaving(true)
    setCompileInfo(null)
    try {
      await api.saveResume(tex)
      const res = await api.compileResume()
      setCompileInfo({ ok: res.ok, log: res.log, pdfUrl: res.pdf_url })
      notify('success', 'Compiled base_resume.pdf cleanly!')
      onRefreshStatus()
    } catch (err) {
      setCompileInfo({ ok: false, log: err.data?.log || err.message })
      notify('error', err.message)
    } finally {
      setSaving(false)
    }
  }

  if (!profile) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200 p-8 text-center text-slate-500 text-sm">
        Loading candidate profile and LaTeX resume...
      </div>
    )
  }

  const cand = profile.candidate || {}
  const filters = profile.search_filters || {}
  const limits = profile.safety_limits || {}
  const hrQa = profile.hr_qa || []
  const workModes = filters.work_modes || (filters.remote_only ? ['remote'] : [])

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-3">
      {feedback && (
        <div
          className={`shrink-0 px-4 py-2.5 rounded-xl border text-sm font-medium ${
            feedback.type === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-800'
              : 'bg-emerald-50 border-emerald-200 text-emerald-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Horizontal Split Layout: Left = Open LaTeX Code, Right = Autofilled Profile Fields */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-5 overflow-y-auto lg:overflow-hidden">
        {/* LEFT PANE: Always-open Base LaTeX Resume Editor */}
        <section className="lg:col-span-6 min-h-[500px] lg:min-h-0 bg-white rounded-2xl border border-slate-200 shadow-sm flex flex-col overflow-hidden">
          <div className="shrink-0 px-5 py-3.5 border-b border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Code2 className="w-4 h-4 text-indigo-600" />
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  LaTeX Resume Code (<code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">base_resume.tex</code>)
                </h2>
                <p className="text-[11px] text-slate-500">
                  Optional: wrap AI-editable blocks in <code>% === AI_EDIT_START ===</code> / <code>% === AI_EDIT_END ===</code>
                </p>
              </div>
            </div>
            <a
              href="/api/files/base_resume.pdf"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline"
            >
              Preview PDF <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </div>

          <div className="flex-1 min-h-0 p-4 flex flex-col gap-3">
            <textarea
              value={tex}
              onChange={(e) => setTex(e.target.value)}
              spellCheck={false}
              className="flex-1 min-h-[300px] w-full font-mono text-xs leading-relaxed p-3.5 rounded-xl border border-slate-300 bg-slate-50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
            />

            <div className="shrink-0 flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={handleSaveResume}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                Save LaTeX
              </button>
              <button
                type="button"
                disabled={parsing}
                onClick={() => handleAutofillFromLatex(tex, true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {parsing ? 'Extracting...' : 'Autofill Fields from LaTeX'}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={handleCompileResume}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium disabled:opacity-50"
              >
                <Hammer className="w-3.5 h-3.5" />
                Test Compile PDF
              </button>
            </div>

            {compileInfo && (
              <div
                className={`shrink-0 max-h-28 overflow-y-auto p-3 rounded-xl border text-xs font-mono whitespace-pre-wrap ${
                  compileInfo.ok
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                    : 'bg-rose-50 border-rose-200 text-rose-800'
                }`}
              >
                {compileInfo.log || (compileInfo.ok ? 'Compiled cleanly.' : 'Compilation failed.')}
              </div>
            )}
          </div>
        </section>

        {/* RIGHT PANE: Scrollable Profile, Search Filters, Safety Limits & HR Q&A */}
        <form
          onSubmit={handleSaveProfile}
          className="lg:col-span-6 lg:min-h-0 lg:overflow-y-auto pr-1 space-y-5"
        >
          {/* Candidate Details */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Candidate Profile</h2>
                <p className="text-xs text-slate-500">
                  Autofilled from LaTeX where available; used for forms &amp; AI tailoring.
                </p>
              </div>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-sm disabled:opacity-50"
              >
                <Save className="w-3.5 h-3.5" />
                Save Profile
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              {[
                { label: 'Full Name', key: 'full_name', type: 'text' },
                { label: 'Email', key: 'email', type: 'email' },
                { label: 'Phone', key: 'phone', type: 'text' },
                { label: 'Current Title', key: 'current_title', type: 'text' },
                { label: 'City', key: 'city', type: 'text' },
                { label: 'Country', key: 'country', type: 'text' },
                { label: 'Years of Experience', key: 'years_of_experience', type: 'number', step: '0.1' },
                { label: 'Current CTC (LPA)', key: 'current_ctc_lpa', type: 'number' },
                { label: 'Expected CTC (LPA)', key: 'expected_ctc_lpa', type: 'number' },
                { label: 'Notice Period (Days)', key: 'notice_period_days', type: 'number' },
                { label: 'Highest Education', key: 'highest_education', type: 'text' },
                { label: 'University', key: 'university', type: 'text' },
                { label: 'Graduation Year', key: 'graduation_year', type: 'number' },
                { label: 'Work Authorization', key: 'work_authorization', type: 'text' },
                { label: 'LinkedIn URL', key: 'linkedin_url', type: 'url' },
                { label: 'GitHub URL', key: 'github_url', type: 'url' },
                { label: 'Portfolio URL', key: 'portfolio_url', type: 'url' },
              ].map((field) => (
                <div key={field.key}>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    {field.label}
                  </label>
                  <input
                    type={field.type}
                    step={field.step}
                    value={cand[field.key] ?? ''}
                    onChange={(e) =>
                      updateCandidate(
                        field.key,
                        field.type === 'number' ? Number(e.target.value) : e.target.value
                      )
                    }
                    className="w-full px-3 py-1.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              ))}
            </div>

            <div className="mt-3.5 space-y-3.5">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Professional Summary
                </label>
                <textarea
                  rows={3}
                  value={cand.summary ?? ''}
                  onChange={(e) => updateCandidate('summary', e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>

              {/* Core Skills with Dropdown + Tag Chips */}
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1.5">
                  Core Skills
                </label>
                <div className="flex flex-wrap gap-2 mb-2">
                  <select
                    value={skillDropdownVal}
                    onChange={(e) => {
                      if (e.target.value) {
                        addSkill(e.target.value)
                        setSkillDropdownVal('')
                      }
                    }}
                    className="flex-1 min-w-[200px] px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  >
                    <option value="">Select a skill from dropdown to add...</option>
                    {availableSkillDropdown.map((skill) => (
                      <option key={skill} value={skill}>
                        {skill}
                      </option>
                    ))}
                  </select>
                  <div className="flex gap-1.5">
                    <input
                      type="text"
                      value={customSkill}
                      onChange={(e) => setCustomSkill(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault()
                          addSkill(customSkill)
                          setCustomSkill('')
                        }
                      }}
                      placeholder="Custom skill..."
                      className="w-36 px-2.5 py-1.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        addSkill(customSkill)
                        setCustomSkill('')
                      }}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-medium"
                    >
                      Add
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5 p-2.5 rounded-xl border border-slate-200 bg-slate-50/70 min-h-[42px]">
                  {selectedSkills.length === 0 ? (
                    <span className="text-xs text-slate-400">No skills selected yet.</span>
                  ) : (
                    selectedSkills.map((skill) => (
                      <span
                        key={skill}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-indigo-50 text-indigo-700 border border-indigo-200"
                      >
                        {skill}
                        <button
                          type="button"
                          onClick={() => removeSkill(skill)}
                          className="hover:text-rose-600"
                          aria-label={`Remove ${skill}`}
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))
                  )}
                </div>
              </div>

              <label className="inline-flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(cand.willing_to_relocate)}
                  onChange={(e) => updateCandidate('willing_to_relocate', e.target.checked)}
                  className="rounded border-slate-300 text-indigo-600"
                />
                Willing to relocate
              </label>
            </div>
          </section>

          {/* Job Search Filters */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
            <h3 className="text-sm font-semibold text-slate-900">Job Search Filters</h3>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">
                Search Keywords
              </label>
              <input
                type="text"
                value={filters.keywords || ''}
                onChange={(e) => updateFilters('keywords', e.target.value)}
                className="w-full px-3 py-1.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            {/* Target Locations (Inline tags inside search box + India City Autocomplete, max 4) */}
            <div ref={cityBoxRef} className="relative">
              <div className="flex items-center justify-between mb-1">
                <label className="block text-xs font-medium text-slate-600">
                  Target Locations (India cities, max 4)
                </label>
                <span className="text-[11px] text-slate-500">
                  {selectedLocations.length} / 4 selected
                </span>
              </div>
              <div
                onClick={() => setCityMenuOpen(true)}
                className="min-h-[42px] w-full px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white focus-within:ring-2 focus-within:ring-indigo-500 flex flex-wrap items-center gap-1.5 cursor-text"
              >
                {selectedLocations.map((city) => (
                  <span
                    key={city}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium bg-indigo-50 text-indigo-700 border border-indigo-200"
                  >
                    <MapPin className="w-3 h-3" />
                    {city}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        removeCity(city)
                      }}
                      className="hover:text-rose-600"
                      aria-label={`Remove ${city}`}
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                ))}
                <input
                  type="text"
                  value={cityQuery}
                  disabled={selectedLocations.length >= 4}
                  onFocus={() => setCityMenuOpen(true)}
                  onChange={(e) => {
                    setCityQuery(e.target.value)
                    setCityMenuOpen(true)
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Backspace' && !cityQuery && selectedLocations.length > 0) {
                      removeCity(selectedLocations[selectedLocations.length - 1])
                    } else if (e.key === 'Enter') {
                      e.preventDefault()
                      if (citySuggestions.length > 0) {
                        addCity(citySuggestions[0])
                      } else if (cityQuery.trim()) {
                        addCity(cityQuery)
                      }
                    }
                  }}
                  placeholder={
                    selectedLocations.length >= 4
                      ? 'Max 4 cities selected'
                      : 'Type Indian city (e.g. Bengaluru, Mumbai)...'
                  }
                  className="flex-1 min-w-[160px] text-sm bg-transparent outline-none py-0.5 disabled:cursor-not-allowed"
                />
              </div>

              {cityMenuOpen && selectedLocations.length < 4 && (
                <div className="absolute z-20 mt-1 w-full max-h-52 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-lg py-1">
                  {citySuggestions.length === 0 ? (
                    <button
                      type="button"
                      onClick={() => addCity(cityQuery)}
                      className="w-full px-3 py-2 text-left text-xs text-indigo-600 hover:bg-indigo-50"
                    >
                      Add &ldquo;{cityQuery.trim()}&rdquo;
                    </button>
                  ) : (
                    citySuggestions.map((city) => (
                      <button
                        key={city}
                        type="button"
                        onClick={() => addCity(city)}
                        className="w-full px-3 py-1.5 text-left text-sm text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 flex items-center gap-2"
                      >
                        <MapPin className="w-3.5 h-3.5 text-slate-400" />
                        {city}
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>

            {/* Work Modes (Remote Only, Hybrid, On-site; none = All) */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-medium text-slate-600">
                  Work Mode Preference
                </label>
                <span className="text-[11px] text-slate-500">
                  {workModes.length === 0 ? 'All modes included' : `${workModes.length} selected`}
                </span>
              </div>
              <div className="flex flex-wrap gap-2.5">
                {WORK_MODE_OPTIONS.map((mode) => {
                  const checked = workModes.includes(mode.id)
                  return (
                    <label
                      key={mode.id}
                      className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm cursor-pointer transition-colors ${
                        checked
                          ? 'bg-indigo-50 border-indigo-300 text-indigo-700 font-medium'
                          : 'bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleWorkMode(mode.id)}
                        className="rounded border-slate-300 text-indigo-600"
                      />
                      {mode.label}
                    </label>
                  )
                })}
                <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-sm text-slate-700 cursor-pointer hover:bg-slate-100">
                  <input
                    type="checkbox"
                    checked={Boolean(filters.easy_apply_only)}
                    onChange={(e) => updateFilters('easy_apply_only', e.target.checked)}
                    className="rounded border-slate-300 text-indigo-600"
                  />
                  LinkedIn Easy Apply Only
                </label>
              </div>
              <p className="text-[11px] text-slate-500 mt-1.5">
                Leave Remote Only, Hybrid, and On-site unselected to search all work modes.
              </p>
            </div>
          </section>

          {/* Safety & Rate Limits */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-3.5">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Safety &amp; Rate Limits</h3>
              <p className="text-xs text-slate-500">
                Guardrails to protect your LinkedIn &amp; Naukri accounts and prevent infinite form loops.
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              {SAFETY_FIELDS.map((item) => (
                <div key={item.key}>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    {item.label}
                  </label>
                  <input
                    type="number"
                    min={1}
                    value={limits[item.key] ?? 1}
                    onChange={(e) => updateLimits(item.key, Number(e.target.value))}
                    className="w-full px-3 py-1.5 rounded-lg border border-slate-300 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                  <p className="text-[11px] text-slate-500 mt-1 leading-snug">{item.hint}</p>
                </div>
              ))}
            </div>
          </section>

          {/* HR Q&A Bank */}
          <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">HR Screening Q&amp;A Bank</h3>
                <p className="text-xs text-slate-500">
                  Matched deterministically before invoking Gemini.
                </p>
              </div>
              <button
                type="button"
                onClick={() =>
                  setProfile((prev) => ({
                    ...prev,
                    hr_qa: [...(prev.hr_qa || []), { question: '', answer: '' }],
                  }))
                }
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-800"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Q&amp;A
              </button>
            </div>

            <div className="space-y-2">
              {hrQa.map((row, idx) => (
                <div key={idx} className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                  <input
                    type="text"
                    placeholder="Recruiter question..."
                    value={row.question}
                    onChange={(e) => {
                      const next = [...hrQa]
                      next[idx] = { ...next[idx], question: e.target.value }
                      setProfile((prev) => ({ ...prev, hr_qa: next }))
                    }}
                    className="sm:col-span-7 px-3 py-1.5 rounded-lg border border-slate-300 text-sm"
                  />
                  <input
                    type="text"
                    placeholder="Preferred answer..."
                    value={row.answer}
                    onChange={(e) => {
                      const next = [...hrQa]
                      next[idx] = { ...next[idx], answer: e.target.value }
                      setProfile((prev) => ({ ...prev, hr_qa: next }))
                    }}
                    className="sm:col-span-4 px-3 py-1.5 rounded-lg border border-slate-300 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setProfile((prev) => ({
                        ...prev,
                        hr_qa: hrQa.filter((_, i) => i !== idx),
                      }))
                    }
                    className="sm:col-span-1 p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 justify-self-end"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </section>
        </form>
      </div>
    </div>
  )
}
