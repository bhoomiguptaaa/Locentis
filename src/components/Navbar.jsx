import {
  Bookmark,
  Compass,
  FlaskConical,
  FolderKanban,
  GitCompareArrows,
  Hexagon,
  Loader2,
  LogIn,
  LogOut,
  MapPin,
  Search,
  UserCheck,
  X,
} from 'lucide-react'

/**
 * Top executive navigation bar containing Locentis branding, India-scoped city
 * search form, comparison trigger, and 1-click quick-pick Indian hubs.
 *
 * @param {object} props
 * @param {string} props.searchQuery - Controlled input value for the city search box.
 * @param {(value: string) => void} props.onSearchQueryChange - Updates controlled input state.
 * @param {(city: string) => void} props.onSearchSubmit - Resolves and persists searched city data.
 * @param {string[]} props.suggestedCities - List of curated quick-pick Indian hub names.
 * @param {object | null} props.selectedCityData - Active city intelligence object, if any.
 * @param {(city: string) => void} props.onSelectSuggestedCity - Selects a curated hub in one click.
 * @param {() => void} props.onClearCity - Clears the active city selection and search input.
 * @param {() => void} props.onOpenCompare - Opens the side-by-side City Comparison modal.
 * @param {() => void} props.onOpenShortlist - Opens the Saved Sites Shortlist modal.
 * @param {() => void} props.onOpenValidation - Opens the Model Validation scorecard modal.
 * @param {number} [props.shortlistCount=0] - Number of saved candidate sites.
 * @param {boolean} [props.isSearching=false] - True while live Mapbox geocoding is running.
 */
export default function Navbar({
  searchQuery,
  onSearchQueryChange,
  onSearchSubmit,
  suggestedCities,
  selectedCityData,
  onSelectSuggestedCity,
  onClearCity,
  onOpenCompare,
  onOpenShortlist,
  onOpenValidation,
  shortlistCount = 0,
  isSearching = false,
  workspaceMode = 'pin',
  onWorkspaceModeChange,
  discoveryCity = 'lucknow',
  onGoHome,
  currentUser = null,
  activeProject = null,
  onOpenAuth,
  onOpenProjects,
  onLogout,
}) {
  const handleSubmit = (event) => {
    event.preventDefault()
    const trimmed = searchQuery.trim()
    if (!trimmed || isSearching) return
    onSearchSubmit(trimmed)
  }

  return (
    <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur-md">
      <div className="mx-auto max-w-[1600px] px-4 py-3 sm:px-6">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between lg:gap-6">
          <div className="flex items-center justify-between gap-4">
            <button
              type="button"
              onClick={() => onGoHome?.()}
              title="Back to Locentis Home"
              className="group flex cursor-pointer items-center gap-3 rounded-xl text-left transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none"
            >
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/20 to-teal-500/10 text-emerald-400 shadow-sm shadow-emerald-950/50 transition group-hover:border-emerald-400/60">
                <Compass className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h1 className="text-lg font-semibold tracking-tight text-slate-50 transition group-hover:text-emerald-300">
                    Locentis
                  </h1>
                  <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-emerald-300">
                    INTELLIGENCE
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Your Business Consultant Agent
                </p>
              </div>
            </button>

            {selectedCityData && (
              <div className="flex items-center gap-1.5 rounded-full border border-teal-500/30 bg-teal-500/10 px-3 py-1 text-xs font-medium text-teal-300 lg:hidden">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="max-w-[130px] truncate">{selectedCityData.name}</span>
              </div>
            )}
          </div>

          <div className="flex w-full flex-col gap-2 sm:flex-row sm:items-center lg:max-w-2xl lg:justify-end">
            <form
              onSubmit={handleSubmit}
              className="flex flex-1 items-center gap-2"
              role="search"
              aria-label="City location search"
            >
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(event) => onSearchQueryChange(event.target.value)}
                  placeholder="Search any Indian city (e.g., Bengaluru, Pune, Lucknow)..."
                  aria-label="City name"
                  className="w-full rounded-xl border border-slate-800 bg-slate-900/90 py-2.5 pr-9 pl-10 text-sm text-slate-100 placeholder-slate-500 transition focus:border-emerald-500/70 focus:ring-2 focus:ring-emerald-500/20 focus:outline-none"
                />
                {(searchQuery || selectedCityData) && (
                  <button
                    type="button"
                    onClick={onClearCity}
                    aria-label="Clear city search"
                    className="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer rounded-md p-1 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                )}
              </div>

              <button
                type="submit"
                disabled={!searchQuery.trim() || isSearching}
                className="inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2.5 text-sm font-semibold text-slate-950 shadow-sm shadow-emerald-950/50 transition hover:from-emerald-400 hover:to-teal-400 focus:ring-2 focus:ring-emerald-400/50 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isSearching ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    <span>Locating...</span>
                  </>
                ) : (
                  <>
                    <Search className="h-4 w-4" aria-hidden="true" />
                    <span>Search</span>
                  </>
                )}
              </button>
            </form>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onOpenCompare}
                className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/90 px-3 py-2.5 text-xs font-medium text-slate-200 transition hover:border-emerald-500/40 hover:bg-slate-800/80 hover:text-emerald-200 focus:ring-2 focus:ring-emerald-500/40 focus:outline-none"
              >
                <GitCompareArrows className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                <span>Compare Cities</span>
              </button>

              <button
                type="button"
                onClick={onOpenShortlist}
                className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/90 px-3 py-2.5 text-xs font-medium text-slate-200 transition hover:border-teal-500/40 hover:bg-slate-800/80 hover:text-teal-200 focus:ring-2 focus:ring-teal-500/40 focus:outline-none"
              >
                <Bookmark className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
                <span>Shortlist</span>
                <span className="rounded-full bg-teal-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-teal-300">
                  {shortlistCount}
                </span>
              </button>

              <button
                type="button"
                onClick={onOpenValidation}
                className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/90 px-3 py-2.5 text-xs font-medium text-slate-200 transition hover:border-amber-500/40 hover:bg-slate-800/80 hover:text-amber-200 focus:ring-2 focus:ring-amber-500/40 focus:outline-none"
              >
                <FlaskConical className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
                <span>Validation</span>
              </button>
            </div>
          </div>
        </div>

        {/* Mode switcher + quick-pick Indian hubs + Account / Project Workspace */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/60 pt-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Workspace mode"
              className="inline-flex items-center rounded-xl border border-slate-800 bg-slate-900/90 p-0.5"
            >
              <button
                type="button"
                onClick={() => onWorkspaceModeChange?.('pin')}
                aria-pressed={workspaceMode === 'pin'}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                  workspaceMode === 'pin'
                    ? 'bg-slate-800 text-emerald-300 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Explore Pin</span>
              </button>

              <button
                type="button"
                onClick={() => onWorkspaceModeChange?.('discover')}
                aria-pressed={workspaceMode === 'discover'}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                  workspaceMode === 'discover'
                    ? 'bg-gradient-to-r from-emerald-500/25 to-teal-500/20 text-emerald-200 ring-1 ring-emerald-500/40'
                    : 'text-slate-300 hover:text-emerald-200'
                }`}
              >
                <Hexagon className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                <span>Discover Top 10</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 rounded-full border border-teal-500/30 bg-teal-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-teal-300">
                India Market
              </span>
              <span className="mr-1 hidden text-[11px] font-medium uppercase tracking-wider text-slate-500 xl:inline">
                Quick Hubs:
              </span>
              {suggestedCities.map((city) => {
                const lower = city.toLowerCase()
                const isActive =
                  workspaceMode === 'discover'
                    ? discoveryCity === lower
                    : selectedCityData?.name.toLowerCase() === lower
                return (
                  <button
                    key={city}
                    type="button"
                    onClick={() => onSelectSuggestedCity(city)}
                    aria-pressed={isActive}
                    className={`cursor-pointer rounded-full border px-2.5 py-0.5 text-xs font-medium transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                      isActive
                        ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                        : 'border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700 hover:bg-slate-800/80 hover:text-slate-100'
                    }`}
                  >
                    {city}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Account & Saved Projects Controls */}
          <div className="flex flex-wrap items-center gap-2">
            {currentUser ? (
              <>
                <button
                  type="button"
                  onClick={() => onOpenProjects?.()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
                >
                  <FolderKanban className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                  <span className="max-w-[140px] truncate">
                    {activeProject?.name || 'Projects'}
                  </span>
                  {activeProject && (
                    <span className="rounded-full bg-slate-950/80 px-1.5 py-0.5 font-mono text-[10px] text-teal-300">
                      {activeProject.site_count}
                    </span>
                  )}
                </button>

                <span className="hidden items-center gap-1 rounded-full border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 sm:inline-flex">
                  <UserCheck className="h-3 w-3 text-teal-400" aria-hidden="true" />
                  <span className="max-w-[110px] truncate">{currentUser.name}</span>
                </span>

                <button
                  type="button"
                  onClick={() => onLogout?.()}
                  title="Sign out"
                  className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:border-rose-500/40 hover:text-rose-200"
                >
                  <LogOut className="h-3 w-3" aria-hidden="true" />
                  <span>Sign Out</span>
                </button>
              </>
            ) : (
              <>
                <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
                  Demo Mode
                </span>
                <button
                  type="button"
                  onClick={() => onOpenAuth?.()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
                >
                  <LogIn className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                  <span>Sign In</span>
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </header>
  )
}
