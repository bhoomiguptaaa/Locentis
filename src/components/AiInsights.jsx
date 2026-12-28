import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Compass,
  Cpu,
  FileText,
  ListChecks,
  Loader2,
  MapPin,
  MessageSquare,
  MousePointerClick,
  RefreshCw,
  SendHorizontal,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
} from 'lucide-react'
import {
  chatWithSpatialAnalyst,
  fetchAiStatus,
  generateInvestmentMemo,
} from '../services/aiService.js'
import { CATEGORY_LABELS } from '../constants/categories.js'

const STARTER_CHIPS = [
  'Which nearby competitors pose the biggest threat?',
  'Why is the recommended quadrant strongest?',
  'Is the estimated rent justified by footfall?',
]

function buildEvidencePayload(claim, ledger) {
  const factIds = Array.isArray(claim?.fact_ids) ? claim.fact_ids : []
  const facts = (ledger?.facts || []).filter((f) => factIds.includes(f.fact_id))
  const documents = (ledger?.retrieved_documents || []).filter((d) =>
    factIds.includes(d.doc_id),
  )

  return {
    claimId: claim.claim_id,
    section: claim.section,
    text: claim.text,
    factIds,
    anchors: Array.isArray(claim?.evidence) ? claim.evidence : [],
    facts,
    documents,
  }
}

function ClaimBlock({ claim, ledger, activeEvidence, onToggleClaim, inline = false }) {
  const isSelected = activeEvidence?.claimId === claim.claim_id
  const hasEvidence =
    (claim.fact_ids?.length || 0) > 0 || (claim.evidence?.length || 0) > 0

  return (
    <button
      type="button"
      onClick={() => onToggleClaim?.(claim, ledger)}
      aria-pressed={isSelected}
      title="Click to highlight exact map evidence for this claim"
      className={`${
        inline ? 'inline-block w-full text-left' : 'block w-full text-left'
      } cursor-pointer rounded-lg transition focus:ring-2 focus:ring-amber-400/50 focus:outline-none ${
        isSelected
          ? 'border border-amber-400/55 bg-amber-500/12 px-2 py-1.5 text-slate-50 shadow-sm shadow-amber-950/30'
          : 'border border-transparent px-1 py-0.5 hover:border-slate-700/70 hover:bg-slate-900/60'
      }`}
    >
      <span
        className={
          hasEvidence
            ? 'underline decoration-slate-600/80 decoration-dotted underline-offset-4'
            : ''
        }
      >
        {claim.text}
      </span>

      {claim.fact_ids?.length > 0 && (
        <span className="mt-1 flex flex-wrap gap-1">
          {claim.fact_ids.map((fid) => {
            const isDoc = fid.startsWith('DOC-')
            return (
              <span
                key={fid}
                className={`rounded border px-1.5 py-0.5 font-mono text-[9.5px] font-medium ${
                  isSelected
                    ? 'border-amber-400/55 bg-amber-500/20 text-amber-200'
                    : isDoc
                      ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                      : 'border-slate-700/80 bg-slate-900/90 text-teal-300'
                }`}
              >
                {fid}
              </span>
            )
          })}
        </span>
      )}
    </button>
  )
}

/**
 * Grounded AI Spatial Analyst UI consuming FastAPI /api/v1/ai/investment-memo
 * and /api/v1/ai/chat with claim-level verification and Mapbox evidence linking.
 *
 * @param {object} props
 * @param {object | null} props.siteAnalysis - Live spatial analysis payload from FastAPI.
 * @param {boolean} [props.isAnalyzingSite=false] - True while spatial scan is running.
 * @param {object | null} [props.activeEvidence=null] - Currently selected map evidence claim.
 * @param {(evidence: object | null) => void} [props.onSelectEvidence] - Updates map highlight.
 * @param {(memo: object) => void} [props.onBriefLoaded] - Notifies InsightsPanel for report export.
 */
export default function AiInsights({
  siteAnalysis,
  isAnalyzingSite = false,
  activeEvidence = null,
  onSelectEvidence,
  onBriefLoaded,
}) {
  const [regenerateNonce, setRegenerateNonce] = useState(0)
  const [memoResult, setMemoResult] = useState(null)
  const [aiStatus, setAiStatus] = useState(null)
  const [rateLimitNotice, setRateLimitNotice] = useState(null)
  const [isGroundingOpen, setIsGroundingOpen] = useState(false)

  const [chatMessages, setChatMessages] = useState([])
  const [chatInput, setChatInput] = useState('')
  const [isAskingChat, setIsAskingChat] = useState(false)

  const chatContainerRef = useRef(null)
  const chatAbortRef = useRef(null)
  const chatRequestIdRef = useRef(0)
  const onBriefLoadedRef = useRef(onBriefLoaded)

  useEffect(() => {
    onBriefLoadedRef.current = onBriefLoaded
  }, [onBriefLoaded])

  const rentMeta = siteAnalysis?.scoring?.estimated_rent_inr_sqft
  const requestKey = siteAnalysis
    ? `${siteAnalysis.location.lat}|${siteAnalysis.location.lng}|${siteAnalysis.radius_m}|${siteAnalysis.business_category}|${siteAnalysis.catchment?.mode || 'walk_in'}|${siteAnalysis.catchment?.travel_time_min || 0}|${siteAnalysis.scoring.viability_score}|${rentMeta?.effective_rent_inr_sqft ?? ''}|${rentMeta?.source ?? ''}|${regenerateNonce}`
    : ''

  const isLoadingMemo =
    Boolean(siteAnalysis) && memoResult?.requestKey !== requestKey
  const memo = isLoadingMemo ? null : memoResult?.data || null

  // Abort any in-flight chat request on unmount and check /api/v1/ai/status.
  useEffect(() => {
    const statusController = new AbortController()
    fetchAiStatus({ signal: statusController.signal })
      .then((status) => {
        if (!statusController.signal.aborted && status) {
          setAiStatus(status)
        }
      })
      .catch(() => {})

    return () => {
      statusController.abort()
      if (chatAbortRef.current) {
        chatAbortRef.current.abort()
        chatAbortRef.current = null
      }
    }
  }, [])

  // Auto-scroll chat log to newest message.
  useEffect(() => {
    const container = chatContainerRef.current
    if (!container) return
    container.scrollTop = container.scrollHeight
  }, [chatMessages, isAskingChat])

  // Fetch grounded Investment-Grade Site Memo whenever scanned siteAnalysis updates.
  useEffect(() => {
    if (!siteAnalysis) return undefined

    const controller = new AbortController()

    generateInvestmentMemo(siteAnalysis, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted || !data) return
        setRateLimitNotice(null)
        setMemoResult({ requestKey, data, error: null })
        onBriefLoadedRef.current?.(data)
      })
      .catch((error) => {
        if (controller.signal.aborted) return
        if (error?.status === 429 || error?.name === 'AiRateLimitError') {
          setRateLimitNotice({
            retryAfterSeconds: error.retryAfterSeconds || 60,
            message: error.message,
          })
        }
        setMemoResult((prev) => ({
          requestKey,
          data: prev?.data || null,
          error,
        }))
      })

    return () => {
      controller.abort()
    }
  }, [siteAnalysis, requestKey])

  if (!siteAnalysis) {
    return (
      <div className="flex flex-1 flex-col justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/60 p-5 text-center">
        <div className="mx-auto mb-3.5 flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
          {isAnalyzingSite ? (
            <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          ) : (
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          )}
        </div>
        <h3 className="text-base font-semibold text-slate-100">
          {isAnalyzingSite
            ? 'Scanning Live POIs for AI Analyst...'
            : 'Scan a Site for Grounded AI Insights'}
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-slate-400 sm:text-sm">
          {isAnalyzingSite
            ? 'Fetching nearby OpenStreetMap competitors, transit anchors, and LVI scores to generate your investment-grade site memo.'
            : 'Pick an Indian Quick Hub or click anywhere on the map to scan real OpenStreetMap POIs and generate a site-specific memo.'}
        </p>
      </div>
    )
  }

  const handleToggleClaim = (claim, ledger) => {
    if (!onSelectEvidence || !claim) return
    if (activeEvidence?.claimId === claim.claim_id) {
      onSelectEvidence(null)
      return
    }
    onSelectEvidence(buildEvidencePayload(claim, ledger))
  }

  const sendQuestion = async (rawQuestion) => {
    const trimmed = rawQuestion.trim()
    if (!trimmed || isAskingChat || !siteAnalysis) return

    chatRequestIdRef.current += 1
    const requestId = chatRequestIdRef.current

    if (chatAbortRef.current) {
      chatAbortRef.current.abort()
    }
    const controller = new AbortController()
    chatAbortRef.current = controller

    const userMessage = {
      id: `user-${requestId}-${Date.now()}`,
      role: 'user',
      content: trimmed,
    }

    setChatMessages((prev) => [...prev, userMessage])
    setChatInput('')
    setIsAskingChat(true)

    try {
      const response = await chatWithSpatialAnalyst(
        siteAnalysis,
        trimmed,
        chatMessages,
        { signal: controller.signal },
      )

      if (
        controller.signal.aborted ||
        requestId !== chatRequestIdRef.current ||
        !response
      ) {
        return
      }

      setRateLimitNotice(null)
      setChatMessages((prev) => [
        ...prev,
        {
          id: `assistant-${requestId}-${Date.now()}`,
          role: 'assistant',
          content: response.reply,
          citations: response.citations || [],
          verified_claims: response.verified_claims || [],
          fact_ledger: response.fact_ledger || null,
          grounding_audit: response.grounding_audit || null,
          source: response.source,
          model: response.model,
        },
      ])
    } catch (error) {
      if (
        controller.signal.aborted ||
        requestId !== chatRequestIdRef.current
      ) {
        return
      }
      if (error?.status === 429 || error?.name === 'AiRateLimitError') {
        setRateLimitNotice({
          retryAfterSeconds: error.retryAfterSeconds || 60,
          message: error.message,
        })
        setChatMessages((prev) => prev.filter((msg) => msg.id !== userMessage.id))
        setChatInput(trimmed)
      }
    } finally {
      if (requestId === chatRequestIdRef.current) {
        chatAbortRef.current = null
        setIsAskingChat(false)
      }
    }
  }

  const handleChatSubmit = (event) => {
    event.preventDefault()
    sendQuestion(chatInput)
  }

  const isLiveGemini = memo
    ? memo.source === 'live-gemini'
    : Boolean(aiStatus?.configured)
  const activeModelLabel = memo?.model || aiStatus?.model || 'deterministic-spatial-v1'
  const categoryLabel =
    CATEGORY_LABELS[siteAnalysis.business_category] ||
    siteAnalysis.business_category
  const { location, scoring, radius_m: radiusM } = siteAnalysis

  // Group verified claims by memo section when present
  const verifiedClaims = memo?.verified_claims || []
  const claimsBySection = {}
  for (const claim of verifiedClaims) {
    if (!claimsBySection[claim.section]) {
      claimsBySection[claim.section] = []
    }
    claimsBySection[claim.section].push(claim)
  }

  const audit = memo?.grounding_audit
  const ledger = memo?.fact_ledger
  const retrievedDocs = ledger?.retrieved_documents || []
  const rejectedClaims = audit?.rejected_claims || []
  const verifiedCount = audit?.verified_claims_count ?? verifiedClaims.length
  const totalCheckedCount = audit?.total_claims_checked ?? verifiedClaims.length
  const rejectedCount = audit?.rejected_claims_count ?? rejectedClaims.length

  return (
    <div className="flex flex-col gap-3.5">
      {/* Status & Active Pin Context Header */}
      <div className="space-y-2.5 rounded-xl border border-slate-800/90 bg-slate-950/80 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
              isLiveGemini
                ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                : 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
            }`}
          >
            {isLiveGemini ? (
              <>
                <Sparkles className="h-3 w-3" aria-hidden="true" />
                <span>Live Gemini AI • {activeModelLabel}</span>
              </>
            ) : (
              <>
                <Cpu className="h-3 w-3" aria-hidden="true" />
                <span>Deterministic Analyst</span>
              </>
            )}
          </span>

          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
            <Target className="h-3 w-3" aria-hidden="true" />
            LVI {scoring.viability_score.toFixed(1)} ({scoring.grade})
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1 font-mono text-slate-300">
            <MapPin className="h-3 w-3 text-teal-400" aria-hidden="true" />
            {location.lat.toFixed(4)}°, {location.lng.toFixed(4)}°
          </span>
          <span aria-hidden="true" className="text-slate-700">
            •
          </span>
          <span>{categoryLabel}</span>
          <span aria-hidden="true" className="text-slate-700">
            •
          </span>
          <span>{radiusM}m</span>
        </div>
      </div>

      {/* Inline HTTP 429 Cooldown Banner */}
      {rateLimitNotice && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-950/30 px-3 py-2.5 text-xs text-amber-200"
        >
          <div className="flex items-center gap-2">
            <Clock
              className="h-3.5 w-3.5 shrink-0 text-amber-300"
              aria-hidden="true"
            />
            <span>
              Rate limit reached — retry in {rateLimitNotice.retryAfterSeconds}s
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              setRateLimitNotice(null)
              if (!memo) {
                setRegenerateNonce((count) => count + 1)
              }
            }}
            className="shrink-0 cursor-pointer rounded-md border border-amber-500/35 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200 transition hover:bg-amber-500/25"
          >
            {memo ? 'Dismiss' : 'Retry'}
          </button>
        </div>
      )}

      {/* Investment-Grade Site Memo */}
      {isLoadingMemo ? (
        <MemoSkeleton />
      ) : !memo ? (
        <div className="rounded-xl border border-amber-500/30 bg-slate-950/80 p-4 text-xs text-slate-300">
          <p className="font-medium text-amber-200">
            Investment memo temporarily throttled by API rate limits.
          </p>
          <button
            type="button"
            onClick={() => {
              setRateLimitNotice(null)
              setRegenerateNonce((count) => count + 1)
            }}
            className="mt-2.5 inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-200 transition hover:bg-amber-500/25"
          >
            <RefreshCw className="h-3 w-3" aria-hidden="true" />
            <span>Retry Memo</span>
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {/* Grounding Audit Strip + Collapsible Zoning Drawer */}
          {(audit || retrievedDocs.length > 0 || verifiedClaims.length > 0) && (
            <section
              aria-label="Grounding audit telemetry"
              className="rounded-xl border border-slate-800/90 bg-slate-950/85 p-3"
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/12 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                  Verified Claims: {verifiedCount} / {totalCheckedCount}
                </span>

                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                    rejectedCount > 0
                      ? 'border-rose-500/40 bg-rose-500/15 text-rose-300'
                      : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  }`}
                >
                  {rejectedCount > 0 && (
                    <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                  )}
                  {rejectedCount === 0
                    ? '0 Rejected'
                    : `Rejected: ${rejectedCount}`}
                </span>

                <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/35 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
                  <FileText className="h-3 w-3" aria-hidden="true" />
                  Local Zoning Docs: {retrievedDocs.length}
                </span>
              </div>

              <p className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-400">
                <MousePointerClick
                  className="h-3 w-3 shrink-0 text-amber-400"
                  aria-hidden="true"
                />
                <span>
                  Click any sentence below to highlight its exact evidence on the map
                </span>
              </p>

              <button
                type="button"
                onClick={() => setIsGroundingOpen((prev) => !prev)}
                aria-expanded={isGroundingOpen}
                className="mt-2 flex w-full cursor-pointer items-center justify-between rounded-lg border border-slate-800 bg-slate-900/80 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 transition hover:border-slate-700 hover:text-amber-200"
              >
                <span>Inspect Grounding &amp; Local Zoning Docs</span>
                {isGroundingOpen ? (
                  <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                )}
              </button>

              {isGroundingOpen && (
                <div className="mt-2.5 space-y-2.5 border-t border-slate-800/80 pt-2.5">
                  {retrievedDocs.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        Retrieved City &amp; India Regulatory Digests
                      </p>
                      {retrievedDocs.map((doc) => (
                        <div
                          key={doc.doc_id}
                          className="rounded-lg border border-slate-800 bg-slate-900/70 p-2 text-[11px]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1">
                            <span className="font-mono text-[10px] font-semibold text-amber-300">
                              {doc.doc_id}
                            </span>
                            {doc.locality && (
                              <span className="text-[10px] text-slate-400">
                                {doc.locality}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 font-medium text-slate-100">
                            {doc.title}
                          </p>
                          <p className="mt-0.5 text-[10px] text-teal-300">
                            {doc.authority}
                          </p>
                          {doc.key_rules?.length > 0 && (
                            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] leading-relaxed text-slate-300">
                              {doc.key_rules.map((rule) => (
                                <li key={rule}>{rule}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {rejectedClaims.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-rose-300">
                        Blocked Ungrounded Claims ({rejectedClaims.length})
                      </p>
                      {rejectedClaims.map((rej, idx) => (
                        <div
                          key={`${rej.section}-${idx}`}
                          className="rounded-lg border border-rose-500/30 bg-rose-950/20 p-2 text-[11px] text-rose-200"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1 font-mono text-[10px]">
                            <span>{rej.reason}</span>
                            {rej.unmatched_numbers?.length > 0 && (
                              <span>
                                unmatched: {rej.unmatched_numbers.join(', ')}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 text-slate-300">{rej.text}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>
          )}

          {/* Executive Verdict */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <Sparkles
                  className="h-3.5 w-3.5 text-emerald-400"
                  aria-hidden="true"
                />
                <h3 className="text-xs font-semibold text-slate-100">
                  Executive Verdict
                </h3>
              </div>

              <button
                type="button"
                onClick={() => setRegenerateNonce((count) => count + 1)}
                aria-label="Regenerate investment memo"
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/80 px-2 py-1 text-[11px] font-medium text-slate-300 transition hover:border-slate-700 hover:text-emerald-300 focus:ring-2 focus:ring-emerald-500/40 focus:outline-none"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                <span>Regenerate</span>
              </button>
            </div>

            {claimsBySection.executive_verdict?.length > 0 ? (
              <div className="space-y-2 text-xs leading-relaxed text-slate-200">
                {claimsBySection.executive_verdict.map((claim) => (
                  <ClaimBlock
                    key={claim.claim_id}
                    claim={claim}
                    ledger={ledger}
                    activeEvidence={activeEvidence}
                    onToggleClaim={handleToggleClaim}
                  />
                ))}
              </div>
            ) : (
              <p className="text-xs leading-relaxed text-slate-200">
                {memo.executive_verdict}
              </p>
            )}
          </section>

          {/* Micro-Location Thesis */}
          <section className="rounded-xl border border-teal-500/20 bg-teal-950/15 p-3.5">
            <h4 className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-teal-300">
              <Compass className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Micro-Location Thesis</span>
            </h4>
            {claimsBySection.micro_location_thesis?.length > 0 ? (
              <div className="space-y-2 text-xs leading-relaxed text-slate-300">
                {claimsBySection.micro_location_thesis.map((claim) => (
                  <ClaimBlock
                    key={claim.claim_id}
                    claim={claim}
                    ledger={ledger}
                    activeEvidence={activeEvidence}
                    onToggleClaim={handleToggleClaim}
                  />
                ))}
              </div>
            ) : (
              <p className="text-xs leading-relaxed text-slate-300">
                {memo.micro_location_thesis}
              </p>
            )}
          </section>

          {/* Strengths & Risks */}
          <div className="grid grid-cols-1 gap-2.5">
            <section className="rounded-xl border border-emerald-500/20 bg-emerald-950/15 p-3.5">
              <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Key Strengths</span>
              </h4>
              {claimsBySection.strengths?.length > 0 ? (
                <ul className="space-y-1.5">
                  {claimsBySection.strengths.map((claim) => (
                    <li
                      key={claim.claim_id}
                      className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                    >
                      <span
                        aria-hidden="true"
                        className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400"
                      />
                      <ClaimBlock
                        claim={claim}
                        ledger={ledger}
                        activeEvidence={activeEvidence}
                        onToggleClaim={handleToggleClaim}
                        inline
                      />
                    </li>
                  ))}
                </ul>
              ) : (
                <ul className="space-y-1.5">
                  {memo.strengths.map((point) => (
                    <li
                      key={point}
                      className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                    >
                      <span
                        aria-hidden="true"
                        className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400"
                      />
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-xl border border-amber-500/20 bg-amber-950/15 p-3.5">
              <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Key Risks</span>
              </h4>
              {claimsBySection.risks?.length > 0 ? (
                <ul className="space-y-1.5">
                  {claimsBySection.risks.map((claim) => (
                    <li
                      key={claim.claim_id}
                      className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                    >
                      <span
                        aria-hidden="true"
                        className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400"
                      />
                      <ClaimBlock
                        claim={claim}
                        ledger={ledger}
                        activeEvidence={activeEvidence}
                        onToggleClaim={handleToggleClaim}
                        inline
                      />
                    </li>
                  ))}
                </ul>
              ) : (
                <ul className="space-y-1.5">
                  {memo.risks.map((point) => (
                    <li
                      key={point}
                      className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                    >
                      <span
                        aria-hidden="true"
                        className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400"
                      />
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          {/* Mitigation Strategies */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-cyan-300">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Mitigation Strategies</span>
            </h4>
            {claimsBySection.mitigation_strategies?.length > 0 ? (
              <ul className="space-y-1.5">
                {claimsBySection.mitigation_strategies.map((claim) => (
                  <li
                    key={claim.claim_id}
                    className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                  >
                    <span
                      aria-hidden="true"
                      className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400"
                    />
                    <ClaimBlock
                      claim={claim}
                      ledger={ledger}
                      activeEvidence={activeEvidence}
                      onToggleClaim={handleToggleClaim}
                      inline
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <ul className="space-y-1.5">
                {memo.mitigation_strategies.map((item) => (
                  <li
                    key={item}
                    className="flex items-start gap-2 text-xs leading-relaxed text-slate-300"
                  >
                    <span
                      aria-hidden="true"
                      className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400"
                    />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Recommended Concepts */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <h4 className="mb-2.5 text-xs font-semibold text-slate-100">
              Recommended Concepts
            </h4>
            <div className="space-y-2">
              {memo.recommended_concepts.map((concept) => (
                <div
                  key={concept.title}
                  className="rounded-lg border border-slate-800/80 bg-slate-900/70 p-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <p className="text-xs font-semibold text-emerald-300">
                      {concept.title}
                    </p>
                    <span className="rounded bg-slate-950/80 px-1.5 py-0.5 text-[10px] text-teal-300">
                      {concept.target_audience}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                    {concept.positioning_why}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* 90-Day Launch Roadmap */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <h4 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-slate-100">
              <ListChecks
                className="h-3.5 w-3.5 text-teal-400"
                aria-hidden="true"
              />
              <span>90-Day Launch Roadmap</span>
            </h4>
            <div className="space-y-2">
              {memo.launch_roadmap_90d.map((block) => (
                <div
                  key={block.phase}
                  className="rounded-lg border border-slate-800/80 bg-slate-900/60 p-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <p className="text-xs font-semibold text-teal-300">
                      {block.phase}
                    </p>
                    <span className="text-[10px] text-slate-400">
                      {block.focus}
                    </span>
                  </div>
                  <ul className="mt-1.5 space-y-1">
                    {block.actions.map((action) => (
                      <li
                        key={action}
                        className="flex items-start gap-2 text-[11px] leading-relaxed text-slate-300"
                      >
                        <span
                          aria-hidden="true"
                          className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-emerald-400"
                        />
                        <span>{action}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* Interactive Analyst Chat */}
      <section
        aria-label="Ask Locentis Analyst"
        className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <MessageSquare
              className="h-3.5 w-3.5 text-emerald-400"
              aria-hidden="true"
            />
            <h4 className="text-xs font-semibold text-slate-100">
              Ask Locentis Analyst
            </h4>
          </div>
          <span className="text-[10px] text-slate-500">{categoryLabel}</span>
        </div>

        {/* Starter chips */}
        <div className="mb-2.5 flex flex-wrap gap-1.5">
          {STARTER_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={isAskingChat}
              onClick={() => sendQuestion(chip)}
              className="cursor-pointer rounded-full border border-slate-800 bg-slate-900/85 px-2.5 py-1 text-left text-[11px] text-slate-300 transition hover:border-emerald-500/40 hover:bg-emerald-500/10 hover:text-emerald-200 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {chip}
            </button>
          ))}
        </div>

        {/* Scrollable message list */}
        {(chatMessages.length > 0 || isAskingChat) && (
          <div
            ref={chatContainerRef}
            className="mb-3 max-h-72 space-y-2 overflow-y-auto rounded-lg border border-slate-800/70 bg-slate-900/50 p-2.5"
          >
            {chatMessages.map((msg) => {
              const msgClaims = msg.verified_claims || []
              const msgLedger = msg.fact_ledger || ledger
              return (
                <div
                  key={msg.id}
                  className={`flex ${
                    msg.role === 'user' ? 'justify-end' : 'justify-start'
                  }`}
                >
                  <div
                    className={`max-w-[94%] rounded-xl px-3 py-2 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'border border-emerald-500/35 bg-emerald-500/15 text-emerald-100'
                        : 'border border-slate-800 bg-slate-950/90 text-slate-200'
                    }`}
                  >
                    {msg.role === 'assistant' && msgClaims.length > 0 ? (
                      <div className="space-y-1.5">
                        {msgClaims.map((claim, idx) => (
                          <ClaimBlock
                            key={`${msg.id}-${claim.claim_id}-${idx}`}
                            claim={{
                              ...claim,
                              claim_id: `${msg.id}:${claim.claim_id}`,
                            }}
                            ledger={msgLedger}
                            activeEvidence={activeEvidence}
                            onToggleClaim={handleToggleClaim}
                          />
                        ))}
                      </div>
                    ) : (
                      <>
                        <p>{msg.content}</p>
                        {msg.citations?.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1 border-t border-slate-800/80 pt-1.5">
                            {msg.citations.map((cite) => (
                              <span
                                key={cite}
                                className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-teal-300"
                              >
                                {cite}
                              </span>
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )
            })}

            {isAskingChat && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/90 px-3 py-2 text-xs text-slate-400">
                  <Loader2
                    className="h-3.5 w-3.5 animate-spin text-emerald-400"
                    aria-hidden="true"
                  />
                  <span>Retrieving facts &amp; verifying claims...</span>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Chat input form */}
        <form onSubmit={handleChatSubmit} className="flex items-center gap-2">
          <input
            type="text"
            value={chatInput}
            onChange={(event) => setChatInput(event.target.value)}
            placeholder="Ask about competitors, quadrants, zoning, or rent..."
            aria-label="Ask Locentis Analyst a question"
            className="min-w-0 flex-1 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 transition focus:border-emerald-500/70 focus:ring-2 focus:ring-emerald-500/20 focus:outline-none"
          />
          <button
            type="submit"
            disabled={!chatInput.trim() || isAskingChat}
            aria-label="Send message"
            className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 text-slate-950 transition hover:from-emerald-400 hover:to-teal-400 focus:ring-2 focus:ring-emerald-400/50 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          >
            <SendHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </form>
      </section>
    </div>
  )
}

function MemoSkeleton() {
  return (
    <div
      aria-label="Generating grounded investment memo"
      className="animate-pulse space-y-3"
    >
      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-36 rounded bg-slate-800" />
        <div className="space-y-1.5">
          <div className="h-2.5 w-full rounded bg-slate-800/90" />
          <div className="h-2.5 w-5/6 rounded bg-slate-800/90" />
        </div>
      </div>

      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-32 rounded bg-slate-800" />
        <div className="space-y-2">
          <div className="h-2.5 w-11/12 rounded bg-slate-800/90" />
          <div className="h-2.5 w-4/5 rounded bg-slate-800/90" />
        </div>
      </div>

      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-40 rounded bg-slate-800" />
        <div className="space-y-2">
          <div className="h-12 w-full rounded-lg bg-slate-900" />
          <div className="h-12 w-full rounded-lg bg-slate-900" />
        </div>
      </div>
    </div>
  )
}
