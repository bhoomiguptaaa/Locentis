import {
  ArrowRight,
  CheckCircle2,
  Compass,
  ExternalLink,
  FileDown,
  FlaskConical,
  Hexagon,
  Layers,
  LogIn,
  MapPin,
  Navigation,
  Route,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from 'lucide-react'

const TRUST_METRICS = [
  { label: '450 H3 Hexes Precomputed', sub: '215 Lucknow • 235 Jaipur (Res-8)' },
  { label: '72-Outlet Leave-One-Out Validation', sub: 'Zero-Leakage 3-Rule Audit' },
  { label: '30/30 Grounded Claim Eval (0% Hallucinations)', sub: '10/10 Stress Traps Blocked' },
  { label: 'Instant PDF Briefs', sub: 'Server-Side ReportLab + ODbL' },
]

const DEMO_PRESETS = [
  {
    id: 'lucknow-discovery',
    badge: 'Zero-Pin H3 Discovery',
    badgeCls: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
    title: 'Lucknow Cloud Kitchen (₹50k/mo Cap)',
    description:
      'Skip manual pin-hunting. Rank all 215 H3 hexagons by 15-min two-wheeler delivery isochrone demand, WorldPop density, and lease affordability.',
    meta: 'Lucknow • Delivery Mode • Top-10 Choropleth',
    cta: 'Launch Discovery Demo',
    icon: Hexagon,
  },
  {
    id: 'hazratganj-pin',
    badge: 'Walk-In vs. Delivery Pin',
    badgeCls: 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300',
    title: 'Hazratganj High-Street Pin Analysis',
    description:
      'Inspect street-level competitors, demand anchors, directional quadrant gaps (NE/NW/SE/SW), INR unit economics, and grounded AI citations.',
    meta: 'Lucknow • Hazratganj • Full Spatial & AI Memo',
    cta: 'Inspect Hazratganj Pin',
    icon: MapPin,
  },
  {
    id: 'jaipur-discovery',
    badge: 'Tier-2 Growth Hub',
    badgeCls: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
    title: 'Jaipur C-Scheme & Heritage Cafes',
    description:
      'Explore 235 Jaipur hexagons comparing C-Scheme, MI Road, and Malviya Nagar with local JDA / heritage zoning digests and break-even metrics.',
    meta: 'Jaipur • Cafes & F&B • 235 Precomputed Hexes',
    cta: 'Explore Jaipur Top 10',
    icon: Compass,
  },
]

const CAPABILITIES = [
  {
    title: 'H3 Site Discovery',
    description:
      'Tessellates entire cities into Resolution-8 hexagons, computes budget fit, and explains every Top-10 rank with concrete drivers & risks.',
    icon: Hexagon,
    accent: 'text-emerald-400 border-emerald-500/30 bg-emerald-500/10',
  },
  {
    title: 'Travel-Time Isochrones + WorldPop Density',
    description:
      'Differentiates walk-in frontage from 15-minute road-network delivery catchments using PostGIS ST_Covers and 1km² WorldPop grids.',
    icon: Route,
    accent: 'text-cyan-400 border-cyan-500/30 bg-cyan-500/10',
  },
  {
    title: 'Click-Sentence-to-Map Verified AI',
    description:
      'Every number and local zoning citation in Gemini or deterministic memos is verified against compiled GeoFacts and links directly to Mapbox.',
    icon: Sparkles,
    accent: 'text-amber-400 border-amber-500/30 bg-amber-500/10',
  },
  {
    title: 'Executive PDF Reports',
    description:
      'Export board-ready A4 site briefs and multi-site project shortlists with INR break-even math, grounded risks, and ODbL attribution.',
    icon: FileDown,
    accent: 'text-teal-400 border-teal-500/30 bg-teal-500/10',
  },
]

/**
 * Executive landing page featuring instant No-Signup Live Demo presets,
 * core platform capabilities, Sign In / Project access, and ODbL attribution.
 */
export default function LandingPage({
  currentUser = null,
  onLaunchDemo,
  onOpenAuth,
  onEnterWorkspace,
}) {
  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-emerald-500/30 bg-gradient-to-br from-emerald-500/20 to-teal-500/10 text-emerald-400 shadow-sm shadow-emerald-950/50">
              <Compass className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-lg font-semibold tracking-tight text-slate-50">
                  Locentis
                </span>
                <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-emerald-300">
                  INDIA INTELLIGENCE
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Geospatial Site-Selection &amp; Lease ROI Agent
              </p>
            </div>
          </div>

          <nav
            aria-label="Landing sections"
            className="hidden items-center gap-6 text-xs font-medium text-slate-300 md:flex"
          >
            <a href="#how-it-works" className="transition hover:text-emerald-300">
              How It Works
            </a>
            <a href="#live-demo" className="transition hover:text-emerald-300">
              Live Demo
            </a>
            <a href="#data-attribution" className="transition hover:text-emerald-300">
              Data &amp; Attribution
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            {currentUser ? (
              <button
                type="button"
                onClick={() => onEnterWorkspace?.()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
              >
                <UserCheck className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                <span>{currentUser.name} • Open Workspace</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => onOpenAuth?.()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-semibold text-slate-200 transition hover:border-emerald-500/40 hover:text-emerald-200"
              >
                <LogIn className="h-3.5 w-3.5 text-teal-400" aria-hidden="true" />
                <span>Sign In</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => onLaunchDemo?.('explore-pin')}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2 text-xs font-semibold text-slate-950 shadow-sm shadow-emerald-950/50 transition hover:from-emerald-400 hover:to-teal-400"
            >
              <span>Launch Demo (No Signup)</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="relative overflow-hidden border-b border-slate-800/80">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(16,185,129,0.14),transparent_55%)]"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_bottom_left,rgba(20,184,166,0.10),transparent_50%)]"
          />

          <div className="relative mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:py-20">
            <div className="max-w-3xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Built for Indian Retail, QSR, Cloud Kitchens &amp; Wellness</span>
              </div>

              <h1 className="mt-5 text-3xl font-bold tracking-tight text-slate-50 sm:text-5xl sm:leading-[1.12]">
                Choose profitable store locations in India with{' '}
                <span className="bg-gradient-to-r from-emerald-400 via-teal-300 to-cyan-300 bg-clip-text text-transparent">
                  verified geospatial math &amp; lease ROI
                </span>
                .
              </h1>

              <p className="mt-4 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
                Score any Indian pin or scan precomputed H3 city grids across{' '}
                <strong className="text-slate-100">Lucknow</strong> and{' '}
                <strong className="text-slate-100">Jaipur</strong>. Combine live
                OpenStreetMap POIs, road-network delivery isochrones, WorldPop
                population density, INR unit-economics stress testing, and
                claim-verified AI memos.
              </p>

              <div className="mt-7 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => onLaunchDemo?.('explore-pin')}
                  className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 px-5 py-3 text-sm font-semibold text-slate-950 shadow-lg shadow-emerald-950/50 transition hover:from-emerald-400 hover:to-teal-400"
                >
                  <Navigation className="h-4 w-4" aria-hidden="true" />
                  <span>Try Live Demo — No Signup Required</span>
                </button>

                <button
                  type="button"
                  onClick={() => onLaunchDemo?.('lucknow-discovery')}
                  className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-emerald-500/45 bg-emerald-500/15 px-4 py-3 text-sm font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
                >
                  <Hexagon className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                  <span>Discover Top 10 Areas (Zero Pin)</span>
                </button>

                <button
                  type="button"
                  onClick={() =>
                    currentUser ? onEnterWorkspace?.() : onOpenAuth?.()
                  }
                  className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/90 px-4 py-3 text-sm font-semibold text-slate-200 transition hover:border-teal-500/40 hover:text-teal-200"
                >
                  <LogIn className="h-4 w-4 text-teal-400" aria-hidden="true" />
                  <span>
                    {currentUser ? 'Open Saved Projects' : 'Sign In / Save Projects'}
                  </span>
                </button>
              </div>
            </div>

            {/* Trust Metric Strip */}
            <div className="mt-10 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {TRUST_METRICS.map((item) => (
                <div
                  key={item.label}
                  className="rounded-xl border border-slate-800/90 bg-slate-900/75 px-4 py-3 shadow-sm"
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-400">{item.sub}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Interactive No-Signup Demo Presets */}
        <section id="live-demo" className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
                Instant Interactive Sandbox
              </span>
              <h2 className="mt-1 text-xl font-bold text-slate-50 sm:text-2xl">
                Jump straight into a live scenario — no account needed
              </h2>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900 px-3 py-1 text-xs text-slate-300">
              <FlaskConical className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
              <span>Real PostGIS / OSM / WorldPop / ReportLab Backend</span>
            </span>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
            {DEMO_PRESETS.map((preset) => {
              const Icon = preset.icon
              return (
                <div
                  key={preset.id}
                  className="flex flex-col justify-between rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 shadow-lg transition hover:border-emerald-500/45 hover:bg-slate-900"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${preset.badgeCls}`}
                      >
                        {preset.badge}
                      </span>
                      <Icon className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    </div>
                    <h3 className="mt-3 text-base font-semibold text-slate-100">
                      {preset.title}
                    </h3>
                    <p className="mt-2 text-xs leading-relaxed text-slate-400">
                      {preset.description}
                    </p>
                  </div>

                  <div className="mt-5 border-t border-slate-800/80 pt-3.5">
                    <p className="mb-3 font-mono text-[10.5px] text-teal-300">
                      {preset.meta}
                    </p>
                    <button
                      type="button"
                      onClick={() => onLaunchDemo?.(preset.id)}
                      className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500 hover:text-slate-950"
                    >
                      <span>{preset.cta}</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        </section>

        {/* Core Capabilities Grid */}
        <section
          id="how-it-works"
          className="border-t border-slate-800/80 bg-slate-900/35 py-12"
        >
          <div className="mx-auto max-w-7xl px-4 sm:px-6">
            <div className="max-w-2xl">
              <span className="text-xs font-semibold uppercase tracking-wider text-teal-400">
                Full-Stack Spatial Architecture
              </span>
              <h2 className="mt-1 text-xl font-bold text-slate-50 sm:text-2xl">
                Built for transparent commercial real-estate decisions
              </h2>
            </div>

            <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {CAPABILITIES.map((cap) => {
                const CapIcon = cap.icon
                return (
                  <div
                    key={cap.title}
                    className="rounded-2xl border border-slate-800 bg-slate-950/80 p-5"
                  >
                    <div
                      className={`inline-flex h-10 w-10 items-center justify-center rounded-xl border ${cap.accent}`}
                    >
                      <CapIcon className="h-5 w-5" aria-hidden="true" />
                    </div>
                    <h3 className="mt-3.5 text-sm font-semibold text-slate-100">
                      {cap.title}
                    </h3>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                      {cap.description}
                    </p>
                  </div>
                )
              })}
            </div>
          </div>
        </section>
      </main>

      {/* OpenStreetMap & Open Data Attribution Footer */}
      <footer
        id="data-attribution"
        className="border-t border-slate-800 bg-slate-950 py-7 text-xs text-slate-400"
      >
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 sm:px-6 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 font-medium text-slate-200">
              <Layers className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
              <span>Map &amp; POI Data © OpenStreetMap contributors</span>
              <a
                href="https://www.openstreetmap.org/copyright"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-300 transition hover:bg-emerald-500/20"
              >
                <span>ODbL 1.0 License</span>
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
            </div>
            <p className="text-[11px] text-slate-400">
              Additional open datasets &amp; services: WorldPop (1km² population
              density grids), Mapbox (vector map rendering), and Valhalla /
              OpenRouteService (travel-time delivery isochrones).
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-3 text-[11px] text-slate-500">
            <span>Locentis Geospatial Intelligence • India Market</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
