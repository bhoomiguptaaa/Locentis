import { useEffect, useState } from 'react'
import {
  Check,
  FileDown,
  FolderKanban,
  Loader2,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import { BUSINESS_CATEGORIES, CATEGORY_LABELS } from '../constants/categories.js'
import { downloadProjectPdfReport } from '../services/spatialApi.js'

/**
 * Saved Expansion Projects Workspace Modal for authenticated users.
 */
export default function ProjectsModal({
  isOpen,
  onClose,
  projects = [],
  activeProjectId = null,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
}) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [citySlug, setCitySlug] = useState('lucknow')
  const [defaultCategory, setDefaultCategory] = useState('cafe_fnb')
  const [targetMonthlyRentInr, setTargetMonthlyRentInr] = useState('')
  const [isCreating, setIsCreating] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [exportingId, setExportingId] = useState(null)
  const [errorMsg, setErrorMsg] = useState('')

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const handleCreate = async (event) => {
    event.preventDefault()
    setErrorMsg('')
    if (name.trim().length < 2) {
      setErrorMsg('Project name must be at least 2 characters.')
      return
    }
    const parsedRent = Number(targetMonthlyRentInr)
    const rentBudget =
      Number.isFinite(parsedRent) && parsedRent > 0 ? parsedRent : null

    setIsCreating(true)
    try {
      await onCreateProject?.({
        name: name.trim(),
        description: description.trim(),
        citySlug: citySlug || null,
        defaultCategory: defaultCategory || null,
        targetMonthlyRentInr: rentBudget,
      })
      setName('')
      setDescription('')
      setTargetMonthlyRentInr('')
    } catch (error) {
      setErrorMsg(error?.message || 'Unable to create project.')
    } finally {
      setIsCreating(false)
    }
  }

  const handleExportPdf = async (project) => {
    setErrorMsg('')
    setExportingId(project.id)
    try {
      await downloadProjectPdfReport({
        projectId: project.id,
        title: project.name,
      })
    } catch (error) {
      setErrorMsg(
        error?.message ||
          'Add at least 1 saved site to this project before exporting a PDF.',
      )
    } finally {
      setExportingId(null)
    }
  }

  const handleDelete = async (projectId) => {
    setErrorMsg('')
    setDeletingId(projectId)
    try {
      await onDeleteProject?.(projectId)
      setConfirmDeleteId(null)
    } catch (error) {
      setErrorMsg(error?.message || 'Unable to delete project.')
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="projects-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose?.()
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-3 backdrop-blur-sm sm:p-6"
    >
      <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl shadow-black/75">
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-5 py-4 backdrop-blur-md">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/15 text-emerald-400">
              <FolderKanban className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h2
                id="projects-modal-title"
                className="text-base font-semibold text-slate-100"
              >
                Saved Expansion Projects ({projects.length})
              </h2>
              <p className="text-xs text-slate-400">
                Switch active workspace to scope saved shortlists and export project PDFs
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => onClose?.()}
            aria-label="Close projects modal"
            className="cursor-pointer rounded-xl border border-slate-800 bg-slate-950/70 p-2 text-slate-400 transition hover:border-slate-700 hover:text-slate-100"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-5 p-5">
          {errorMsg && (
            <div
              role="alert"
              className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
            >
              {errorMsg}
            </div>
          )}

          {/* Create New Project Form */}
          <form
            onSubmit={handleCreate}
            className="rounded-xl border border-slate-800 bg-slate-950/75 p-4"
          >
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Create New Expansion Project</span>
            </h3>

            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="sm:col-span-2">
                <label
                  htmlFor="project-name"
                  className="mb-1 block text-[11px] font-medium text-slate-400"
                >
                  Project Name
                </label>
                <input
                  id="project-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., Lucknow Cloud Kitchens Q2"
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="project-city"
                  className="mb-1 block text-[11px] font-medium text-slate-400"
                >
                  Default Hub
                </label>
                <select
                  id="project-city"
                  value={citySlug}
                  onChange={(e) => setCitySlug(e.target.value)}
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                >
                  <option value="lucknow">Lucknow</option>
                  <option value="jaipur">Jaipur</option>
                  <option value="">Any Indian Hub</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="project-category"
                  className="mb-1 block text-[11px] font-medium text-slate-400"
                >
                  Category
                </label>
                <select
                  id="project-category"
                  value={defaultCategory}
                  onChange={(e) => setDefaultCategory(e.target.value)}
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-emerald-500/60 focus:outline-none"
                >
                  {BUSINESS_CATEGORIES.map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="sm:col-span-2">
                <label
                  htmlFor="project-desc"
                  className="mb-1 block text-[11px] font-medium text-slate-400"
                >
                  Notes / Brief
                </label>
                <input
                  id="project-desc"
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Optional mandate or target corridors..."
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="project-rent"
                  className="mb-1 block text-[11px] font-medium text-slate-400"
                >
                  Rent Budget (₹/mo)
                </label>
                <input
                  id="project-rent"
                  type="number"
                  min="5000"
                  step="5000"
                  value={targetMonthlyRentInr}
                  onChange={(e) => setTargetMonthlyRentInr(e.target.value)}
                  placeholder="e.g., 50000"
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500/60 focus:outline-none"
                />
              </div>

              <div className="flex items-end">
                <button
                  type="submit"
                  disabled={isCreating}
                  className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-500 to-teal-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:from-emerald-400 hover:to-teal-400 disabled:opacity-60"
                >
                  {isCreating ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  <span>Create Project</span>
                </button>
              </div>
            </div>
          </form>

          {/* Projects List */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {projects.map((proj) => {
              const isActive = proj.id === activeProjectId
              const isExporting = exportingId === proj.id
              const isDeleting = deletingId === proj.id
              const isConfirming = confirmDeleteId === proj.id
              const catLabel =
                CATEGORY_LABELS[proj.default_category] || proj.default_category

              return (
                <div
                  key={proj.id}
                  className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                    isActive
                      ? 'border-emerald-500/60 bg-emerald-500/10 ring-1 ring-emerald-500/30'
                      : 'border-slate-800 bg-slate-950/70'
                  }`}
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h4 className="text-sm font-semibold text-slate-100">
                          {proj.name}
                        </h4>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
                          {proj.city_slug && (
                            <span className="rounded bg-slate-900 px-1.5 py-0.5 capitalize text-teal-300">
                              {proj.city_slug}
                            </span>
                          )}
                          {catLabel && (
                            <span className="rounded bg-slate-900 px-1.5 py-0.5 text-slate-300">
                              {catLabel}
                            </span>
                          )}
                          {proj.target_monthly_rent_inr != null && (
                            <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-amber-300">
                              Cap ₹{Math.round(proj.target_monthly_rent_inr).toLocaleString('en-IN')}/mo
                            </span>
                          )}
                        </div>
                      </div>

                      <span className="shrink-0 rounded-full border border-teal-500/35 bg-teal-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-teal-300">
                        {proj.site_count} {proj.site_count === 1 ? 'site' : 'sites'}
                      </span>
                    </div>

                    {proj.description && (
                      <p className="mt-2 text-xs text-slate-400">
                        {proj.description}
                      </p>
                    )}
                  </div>

                  <div className="mt-3.5 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-3">
                    <button
                      type="button"
                      onClick={() => {
                        onSelectProject?.(proj)
                        onClose?.()
                      }}
                      className={`inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                        isActive
                          ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200'
                          : 'border-slate-700 bg-slate-900 text-slate-200 hover:border-emerald-500/50 hover:text-emerald-200'
                      }`}
                    >
                      {isActive && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                      <span>{isActive ? 'Active Project' : 'Set Active'}</span>
                    </button>

                    <button
                      type="button"
                      disabled={isExporting || proj.site_count === 0}
                      onClick={() => handleExportPdf(proj)}
                      title={
                        proj.site_count === 0
                          ? 'Save at least 1 site to export PDF'
                          : 'Export Project PDF Report'
                      }
                      className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-teal-500/50 hover:text-teal-200 disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      {isExporting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <FileDown className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
                      )}
                      <span>PDF</span>
                    </button>

                    {isConfirming ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={isDeleting}
                          onClick={() => handleDelete(proj.id)}
                          className="cursor-pointer rounded-lg border border-rose-500/50 bg-rose-500/20 px-2 py-1 text-[11px] font-semibold text-rose-200 hover:bg-rose-500/30"
                        >
                          {isDeleting ? '...' : 'Confirm'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="cursor-pointer rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(proj.id)}
                        aria-label={`Delete ${proj.name}`}
                        className="cursor-pointer rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-400 transition hover:border-rose-500/40 hover:text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}
