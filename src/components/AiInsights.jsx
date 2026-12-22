import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  ListChecks,
  Loader2,
  MapPin,
  MessageSquare,
  RefreshCw,
  SendHorizontal,
  Sparkles,
  X,
} from 'lucide-react'
import {
  askBusinessConsultant,
  generateCityBrief,
  hasAiApiKey,
} from '../services/aiService.js'

const BUSINESS_SECTORS = [
  'All Sectors',
  'Cafes & F&B',
  'Retail',
  'Tech & SaaS',
  'Health & Wellness',
]

const STARTER_CHIPS = [
  'Best neighborhood to launch?',
  'How tough is competition?',
  'Rent & growth outlook',
]

/**
 * Interactive AI Business Consultant UI displaying sector-tailored opportunity
 * briefs and a grounded consultant Q&A chat inside the 35% sidebar.
 *
 * Mounts keyed by cityData.id in InsightsPanel so chat state resets cleanly on city changes.
 *
 * @param {object} props
 * @param {object} props.cityData - Resolved city intelligence profile.
 * @param {object | null} [props.focusedHotspot=null] - Currently selected map/chart hotspot.
 * @param {(hotspot: object | null) => void} [props.onSelectHotspot] - Updates/clears hotspot focus.
 * @param {(brief: object) => void} [props.onBriefLoaded] - Notifies parent when brief completes.
 */
export default function AiInsights({
  cityData,
  focusedHotspot = null,
  onSelectHotspot,
  onBriefLoaded,
}) {
  const [businessType, setBusinessType] = useState('All Sectors')
  const [regenerateNonce, setRegenerateNonce] = useState(0)
  const [briefResult, setBriefResult] = useState(null)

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

  const requestKey = `${cityData.id}|${businessType}|${focusedHotspot?.name || ''}|${regenerateNonce}`
  const isLoadingBrief = briefResult?.requestKey !== requestKey
  const brief = isLoadingBrief ? null : briefResult.data

  // Abort any pending chat request on unmount.
  useEffect(() => {
    return () => {
      if (chatAbortRef.current) {
        chatAbortRef.current.abort()
        chatAbortRef.current = null
      }
    }
  }, [])

  // Auto-scroll chat log to newest message without shifting outer page scroll.
  useEffect(() => {
    const container = chatContainerRef.current
    if (!container) return
    container.scrollTop = container.scrollHeight
  }, [chatMessages, isAskingChat])

  // Fetch / synthesize AI Opportunity Brief when city, sector, hotspot, or regenerate changes.
  useEffect(() => {
    const controller = new AbortController()

    generateCityBrief(cityData, businessType, focusedHotspot, {
      signal: controller.signal,
    }).then((data) => {
      if (controller.signal.aborted || !data) return
      setBriefResult({ requestKey, data })
      onBriefLoadedRef.current?.(data)
    })

    return () => {
      controller.abort()
    }
  }, [cityData, businessType, focusedHotspot, requestKey])

  const sendQuestion = async (rawQuestion) => {
    const trimmed = rawQuestion.trim()
    if (!trimmed || isAskingChat || !cityData) return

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
      const response = await askBusinessConsultant(cityData, trimmed, {
        businessType,
        focusedHotspot,
        history: chatMessages,
        signal: controller.signal,
      })

      if (
        controller.signal.aborted ||
        requestId !== chatRequestIdRef.current ||
        !response
      ) {
        return
      }

      setChatMessages((prev) => [
        ...prev,
        {
          id: `assistant-${requestId}-${Date.now()}`,
          role: 'assistant',
          content: response.reply,
          source: response.source,
        },
      ])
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

  const isLiveAiMode = brief ? brief.source === 'live-ai' : hasAiApiKey()

  return (
    <div className="flex flex-col gap-3.5">
      {/* Header & Context Bar */}
      <div className="space-y-2.5 rounded-xl border border-slate-800/90 bg-slate-950/75 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
              isLiveAiMode
                ? 'border-emerald-500/35 bg-emerald-500/15 text-emerald-300'
                : 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
            }`}
          >
            {isLiveAiMode ? (
              <>
                <Sparkles className="h-3 w-3" aria-hidden="true" />
                <span>Live AI Connected</span>
              </>
            ) : (
              <>
                <Cpu className="h-3 w-3" aria-hidden="true" />
                <span>Smart Analytics Mode</span>
              </>
            )}
          </span>

          {focusedHotspot && (
            <div className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-teal-500/35 bg-teal-500/10 px-2.5 py-0.5 text-[11px] font-medium text-teal-200">
              <MapPin
                className="h-3 w-3 shrink-0 text-teal-400"
                aria-hidden="true"
              />
              <span className="truncate">Focus: {focusedHotspot.name}</span>
              <button
                type="button"
                onClick={() => onSelectHotspot?.(null)}
                aria-label="Clear focused hotspot"
                className="ml-0.5 cursor-pointer rounded-full p-0.5 text-teal-300 transition hover:bg-teal-500/20 hover:text-white"
              >
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </div>
          )}
        </div>

        {/* Business Sector Selector Pills */}
        <div
          role="group"
          aria-label="Business sector selector"
          className="flex flex-wrap gap-1.5"
        >
          {BUSINESS_SECTORS.map((sector) => {
            const isActive = businessType === sector
            return (
              <button
                key={sector}
                type="button"
                onClick={() => setBusinessType(sector)}
                aria-pressed={isActive}
                className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-medium transition focus:ring-2 focus:ring-emerald-500/40 focus:outline-none ${
                  isActive
                    ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                    : 'border-slate-800 bg-slate-900/75 text-slate-400 hover:border-slate-700 hover:text-slate-200'
                }`}
              >
                {sector}
              </button>
            )
          })}
        </div>
      </div>

      {/* AI Opportunity Brief */}
      {isLoadingBrief || !brief ? (
        <BriefSkeleton />
      ) : (
        <div className="space-y-3">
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
                aria-label="Regenerate AI brief"
                title="Regenerate AI brief"
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/80 px-2 py-1 text-[11px] font-medium text-slate-300 transition hover:border-slate-700 hover:text-emerald-300 focus:ring-2 focus:ring-emerald-500/40 focus:outline-none"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                <span>Regenerate</span>
              </button>
            </div>

            <p className="text-xs leading-relaxed text-slate-300">
              {brief.verdict}
            </p>
          </section>

          {/* Strengths & Key Risks */}
          <div className="grid grid-cols-1 gap-2.5">
            <section className="rounded-xl border border-emerald-500/20 bg-emerald-950/15 p-3.5">
              <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Key Strengths</span>
              </h4>
              <ul className="space-y-1.5">
                {brief.strengths.map((point) => (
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
            </section>

            <section className="rounded-xl border border-amber-500/20 bg-amber-950/15 p-3.5">
              <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Key Risks</span>
              </h4>
              <ul className="space-y-1.5">
                {brief.risks.map((point) => (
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
            </section>
          </div>

          {/* Recommended Ventures */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <h4 className="mb-2.5 text-xs font-semibold text-slate-100">
              Recommended Ventures
            </h4>
            <div className="space-y-2">
              {brief.recommendedVentures.map((venture) => (
                <div
                  key={venture.title}
                  className="rounded-lg border border-slate-800/80 bg-slate-900/70 p-2.5"
                >
                  <p className="text-xs font-semibold text-emerald-300">
                    {venture.title}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-slate-400">
                    {venture.fitReason}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* 3-Step Entry Plan */}
          <section className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
            <h4 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-slate-100">
              <ListChecks
                className="h-3.5 w-3.5 text-teal-400"
                aria-hidden="true"
              />
              <span>3-Step Entry Plan</span>
            </h4>
            <ol className="space-y-2">
              {brief.actionPlan.map((step, index) => (
                <li
                  key={step}
                  className="flex items-start gap-2.5 text-xs leading-relaxed text-slate-300"
                >
                  <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border border-teal-500/40 bg-teal-500/15 font-mono text-[10px] font-bold text-teal-300">
                    {index + 1}
                  </span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}

      {/* Interactive Consultant Chat */}
      <section
        aria-label="Ask Locentis Agent"
        className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <MessageSquare
              className="h-3.5 w-3.5 text-emerald-400"
              aria-hidden="true"
            />
            <h4 className="text-xs font-semibold text-slate-100">
              Ask Locentis Agent
            </h4>
          </div>
          <span className="text-[10px] text-slate-500">{businessType}</span>
        </div>

        {/* Starter chips */}
        <div className="mb-2.5 flex flex-wrap gap-1.5">
          {STARTER_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={isAskingChat}
              onClick={() => sendQuestion(chip)}
              className="cursor-pointer rounded-full border border-slate-800 bg-slate-900/85 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-emerald-500/40 hover:bg-emerald-500/10 hover:text-emerald-200 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {chip}
            </button>
          ))}
        </div>

        {/* Scrollable message list */}
        {(chatMessages.length > 0 || isAskingChat) && (
          <div
            ref={chatContainerRef}
            className="mb-3 max-h-60 space-y-2 overflow-y-auto rounded-lg border border-slate-800/70 bg-slate-900/50 p-2.5"
          >
            {chatMessages.map((msg) => (
              <div
                key={msg.id}
                className={`flex ${
                  msg.role === 'user' ? 'justify-end' : 'justify-start'
                }`}
              >
                <div
                  className={`max-w-[88%] rounded-xl px-3 py-2 text-xs leading-relaxed ${
                    msg.role === 'user'
                      ? 'border border-emerald-500/35 bg-emerald-500/15 text-emerald-100'
                      : 'border border-slate-800 bg-slate-950/90 text-slate-200'
                  }`}
                >
                  <p>{msg.content}</p>
                </div>
              </div>
            ))}

            {isAskingChat && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/90 px-3 py-2 text-xs text-slate-400">
                  <Loader2
                    className="h-3.5 w-3.5 animate-spin text-emerald-400"
                    aria-hidden="true"
                  />
                  <span>Analyzing {cityData.name} metrics...</span>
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
            placeholder={`Ask about ${cityData.name}...`}
            aria-label="Ask Locentis Agent a question"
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

function BriefSkeleton() {
  return (
    <div
      aria-label="Loading AI opportunity brief"
      className="animate-pulse space-y-3"
    >
      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-32 rounded bg-slate-800" />
        <div className="space-y-1.5">
          <div className="h-2.5 w-full rounded bg-slate-800/90" />
          <div className="h-2.5 w-5/6 rounded bg-slate-800/90" />
        </div>
      </div>

      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-28 rounded bg-slate-800" />
        <div className="space-y-2">
          <div className="h-2.5 w-11/12 rounded bg-slate-800/90" />
          <div className="h-2.5 w-4/5 rounded bg-slate-800/90" />
        </div>
      </div>

      <div className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5">
        <div className="mb-2.5 h-3 w-36 rounded bg-slate-800" />
        <div className="space-y-2">
          <div className="h-10 w-full rounded-lg bg-slate-900" />
          <div className="h-10 w-full rounded-lg bg-slate-900" />
        </div>
      </div>
    </div>
  )
}
