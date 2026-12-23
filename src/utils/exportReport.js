/**
 * Generates and downloads a self-contained, print-ready HTML executive location
 * intelligence report for the selected Indian city.
 */

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatSafeFileName(cityName) {
  const cleaned = String(cityName || 'City')
    .trim()
    .replace(/[^a-zA-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
  return `Locentis_${cleaned || 'City'}_Report.html`
}

function buildBriefSectionHtml(cityData, activeBrief) {
  if (activeBrief?.executive_verdict) {
    const modeLabel =
      activeBrief.source === 'live-gemini'
        ? `Live Gemini AI (${activeBrief.model})`
        : 'Deterministic Spatial Analyst'

    const strengthsHtml = (activeBrief.strengths || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join('')
    const risksHtml = (activeBrief.risks || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join('')
    const mitigationsHtml = (activeBrief.mitigation_strategies || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join('')
    const conceptsHtml = (activeBrief.recommended_concepts || [])
      .map(
        (concept) => `
          <div class="venture-card">
            <strong>${escapeHtml(concept.title)}</strong>
            <p><em>${escapeHtml(concept.target_audience)}</em> — ${escapeHtml(concept.positioning_why)}</p>
          </div>
        `,
      )
      .join('')
    const roadmapHtml = (activeBrief.launch_roadmap_90d || [])
      .map(
        (block) => `
          <li>
            <strong>${escapeHtml(block.phase)}</strong> (${escapeHtml(block.focus)}):
            ${escapeHtml((block.actions || []).join(' • '))}
          </li>
        `,
      )
      .join('')

    return `
      <div class="section">
        <div class="section-head">
          <h2>AI Investment-Grade Site Memo</h2>
          <span class="pill">${escapeHtml(modeLabel)}</span>
        </div>
        <div class="verdict-box">${escapeHtml(activeBrief.executive_verdict)}</div>
        ${
          activeBrief.micro_location_thesis
            ? `<p class="summary">${escapeHtml(activeBrief.micro_location_thesis)}</p>`
            : ''
        }
        <div class="two-col">
          <div class="panel">
            <h3>Key Strengths</h3>
            <ul>${strengthsHtml}</ul>
          </div>
          <div class="panel">
            <h3>Key Risks</h3>
            <ul>${risksHtml}</ul>
          </div>
        </div>
        <h3>Mitigation Strategies</h3>
        <ul>${mitigationsHtml}</ul>
        <h3>Recommended Concepts</h3>
        <div class="ventures-grid">${conceptsHtml}</div>
        <h3>90-Day Launch Roadmap</h3>
        <ol class="action-list">${roadmapHtml}</ol>
      </div>
    `
  }

  if (activeBrief) {
    const modeLabel =
      activeBrief.source === 'live-ai'
        ? 'Live AI Consultant'
        : 'Smart Analytics Engine'

    const strengthsHtml = (activeBrief.strengths || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join('')
    const risksHtml = (activeBrief.risks || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join('')
    const venturesHtml = (activeBrief.recommendedVentures || [])
      .map(
        (venture) => `
          <div class="venture-card">
            <strong>${escapeHtml(venture.title)}</strong>
            <p>${escapeHtml(venture.fitReason)}</p>
          </div>
        `,
      )
      .join('')
    const planHtml = (activeBrief.actionPlan || [])
      .map((step) => `<li>${escapeHtml(step)}</li>`)
      .join('')

    return `
      <div class="section">
        <div class="section-head">
          <h2>AI Opportunity Brief</h2>
          <span class="pill">${escapeHtml(modeLabel)}</span>
        </div>
        <div class="verdict-box">${escapeHtml(activeBrief.verdict)}</div>
        <div class="two-col">
          <div class="panel">
            <h3>Key Strengths</h3>
            <ul>${strengthsHtml}</ul>
          </div>
          <div class="panel">
            <h3>Key Risks</h3>
            <ul>${risksHtml}</ul>
          </div>
        </div>
        <h3>Recommended Ventures</h3>
        <div class="ventures-grid">${venturesHtml}</div>
        <h3>3-Step Entry Plan</h3>
        <ol class="action-list">${planHtml}</ol>
      </div>
    `
  }

  const baseline = cityData.aiBaseline || {}
  const strengthsHtml = (baseline.strengths || [])
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join('')
  const risksHtml = (baseline.risks || [])
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join('')
  const venturesHtml = (baseline.recommendedBusinesses || [])
    .map(
      (title) => `
        <div class="venture-card">
          <strong>${escapeHtml(title)}</strong>
          <p>Baseline strategic fit for ${escapeHtml(cityData.name)}, India.</p>
        </div>
      `,
    )
    .join('')

  return `
    <div class="section">
      <div class="section-head">
        <h2>AI Opportunity Baseline</h2>
        <span class="pill">Baseline Intelligence</span>
      </div>
      <div class="verdict-box">${escapeHtml(cityData.summary)}</div>
      <div class="two-col">
        <div class="panel">
          <h3>Key Strengths</h3>
          <ul>${strengthsHtml}</ul>
        </div>
        <div class="panel">
          <h3>Key Risks</h3>
          <ul>${risksHtml}</ul>
        </div>
      </div>
      <h3>Recommended Ventures</h3>
      <div class="ventures-grid">${venturesHtml}</div>
    </div>
  `
}

function buildReportHtml(cityData, activeBrief) {
  const generatedAt = new Date().toLocaleString('en-IN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })

  const rankedHotspots = [...(cityData.hotspots || [])].sort(
    (a, b) => b.opportunityScore - a.opportunityScore,
  )

  const hotspotsRows = rankedHotspots
    .map(
      (spot, index) => `
        <tr>
          <td>#${index + 1}</td>
          <td><strong>${escapeHtml(spot.name)}</strong></td>
          <td>${escapeHtml(spot.category)}</td>
          <td><strong>${escapeHtml(spot.opportunityScore)}/100</strong></td>
          <td>${escapeHtml(spot.highlight)}</td>
        </tr>
      `,
    )
    .join('')

  const categoryRows = (cityData.businessCategories || [])
    .map(
      (cat) => `
        <tr>
          <td><strong>${escapeHtml(cat.name)}</strong></td>
          <td>${escapeHtml(cat.share)}%</td>
          <td class="growth">+${escapeHtml(cat.growth)}% YoY</td>
        </tr>
      `,
    )
    .join('')

  const coordsText = Array.isArray(cityData.coordinates)
    ? `${Number(cityData.coordinates[1]).toFixed(4)}°, ${Number(cityData.coordinates[0]).toFixed(4)}°`
    : 'N/A'

  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Locentis Executive Report — ${escapeHtml(cityData.name)}, India</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 32px 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      color: #0f172a;
      background: #f8fafc;
      line-height: 1.5;
    }
    .page {
      max-width: 920px;
      margin: 0 auto;
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 16px;
      overflow: hidden;
      box-shadow: 0 12px 30px rgba(15, 23, 42, 0.06);
    }
    .header {
      background: linear-gradient(135deg, #020617 0%, #0f172a 100%);
      color: #f8fafc;
      padding: 28px 32px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand {
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: #34d399;
      margin-bottom: 6px;
    }
    h1 {
      margin: 0;
      font-size: 26px;
      line-height: 1.2;
    }
    .subtitle {
      margin: 6px 0 0;
      font-size: 13px;
      color: #94a3b8;
    }
    .meta {
      text-align: right;
      font-size: 12px;
      color: #cbd5e1;
    }
    .content { padding: 28px 32px; }
    .summary {
      margin: 0 0 22px;
      font-size: 14px;
      color: #334155;
      background: #f1f5f9;
      border-left: 4px solid #10b981;
      padding: 12px 16px;
      border-radius: 8px;
    }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 26px;
    }
    .kpi-card {
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 12px 14px;
      background: #ffffff;
    }
    .kpi-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #64748b;
      margin-bottom: 4px;
    }
    .kpi-value {
      font-size: 18px;
      font-weight: 700;
      color: #0f172a;
    }
    .section { margin-top: 26px; }
    .section-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
    }
    h2 {
      margin: 0 0 12px;
      font-size: 16px;
      color: #0f172a;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 6px;
    }
    .section-head h2 { margin-bottom: 0; border-bottom: none; padding-bottom: 0; }
    h3 { margin: 14px 0 8px; font-size: 13px; color: #0f172a; }
    .pill {
      font-size: 11px;
      font-weight: 600;
      padding: 3px 10px;
      border-radius: 9999px;
      background: #ecfdf5;
      color: #047857;
      border: 1px solid #a7f3d0;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      margin-bottom: 8px;
    }
    th, td {
      text-align: left;
      padding: 9px 10px;
      border-bottom: 1px solid #e2e8f0;
      vertical-align: top;
    }
    th {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #475569;
      background: #f8fafc;
    }
    .growth { color: #059669; font-weight: 600; }
    .verdict-box {
      padding: 12px 14px;
      border-radius: 10px;
      background: #ecfdf5;
      border: 1px solid #a7f3d0;
      color: #064e3b;
      font-size: 13px;
      margin-bottom: 14px;
    }
    .two-col {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }
    .panel {
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 12px 14px;
      background: #f8fafc;
    }
    ul, .action-list {
      margin: 0;
      padding-left: 18px;
      font-size: 13px;
      color: #334155;
    }
    li { margin-bottom: 6px; }
    .ventures-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }
    .venture-card {
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 10px 12px;
      font-size: 12px;
    }
    .venture-card strong { display: block; color: #047857; margin-bottom: 4px; }
    .venture-card p { margin: 0; color: #475569; }
    .footer {
      border-top: 1px solid #e2e8f0;
      padding: 14px 32px;
      font-size: 11px;
      color: #64748b;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
    }
    @media print {
      body { padding: 0; background: #ffffff; }
      .page { border: none; box-shadow: none; border-radius: 0; }
      .section { break-inside: avoid; }
    }
    @media (max-width: 720px) {
      .kpi-grid, .two-col, .ventures-grid { grid-template-columns: 1fr; }
      .meta { text-align: left; }
    }
  </style>
</head>
<body>
  <article class="page">
    <header class="header">
      <div>
        <div class="brand">Locentis • AI-Powered Business Location Intelligence</div>
        <h1>${escapeHtml(cityData.name)}, India — Executive Location Report</h1>
        <p class="subtitle">Your Business Consultant Agent • Coordinates: ${escapeHtml(coordsText)}</p>
      </div>
      <div class="meta">
        <div><strong>Generated:</strong> ${escapeHtml(generatedAt)}</div>
        <div><strong>Profile Type:</strong> ${cityData.isEstimated ? 'Estimated India Profile' : 'Curated Indian Hub'}</div>
      </div>
    </header>

    <div class="content">
      <p class="summary">${escapeHtml(cityData.summary)}</p>

      <h2>City Overview KPIs</h2>
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Opportunity Score</div>
          <div class="kpi-value">${escapeHtml(cityData.opportunityScore)}/100</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Market Growth</div>
          <div class="kpi-value">${escapeHtml(cityData.metrics.marketGrowth)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Foot Traffic Index</div>
          <div class="kpi-value">${escapeHtml(cityData.metrics.footTrafficIndex)}/100</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Competition Level</div>
          <div class="kpi-value">${escapeHtml(cityData.metrics.competitionLevel)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Avg Commercial Rent (Est.)</div>
          <div class="kpi-value">${escapeHtml(cityData.metrics.avgCommercialRent)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Startup Density</div>
          <div class="kpi-value">${escapeHtml(cityData.metrics.startupDensity)}</div>
        </div>
      </div>

      <div class="section">
        <h2>Top 5 Commercial Hotspots</h2>
        <table>
          <thead>
            <tr>
              <th>Rank</th>
              <th>Neighborhood</th>
              <th>Category</th>
              <th>Score</th>
              <th>Strategic Highlight</th>
            </tr>
          </thead>
          <tbody>${hotspotsRows}</tbody>
        </table>
      </div>

      <div class="section">
        <h2>Sector Share &amp; Growth Breakdown</h2>
        <table>
          <thead>
            <tr>
              <th>Business Sector</th>
              <th>Market Share</th>
              <th>Annual Growth</th>
            </tr>
          </thead>
          <tbody>${categoryRows}</tbody>
        </table>
      </div>

      ${buildBriefSectionHtml(cityData, activeBrief)}
    </div>

    <footer class="footer">
      <span>Locentis • India Business Location Intelligence</span>
      <span>Tip: Use browser Print (Ctrl/Cmd + P) to save as PDF</span>
    </footer>
  </article>
</body>
</html>`
}

/**
 * Generates and downloads a print-ready HTML report for the active city.
 *
 * @param {object} cityData - Resolved Indian city intelligence profile.
 * @param {object | null} [activeBrief=null] - Latest generated AI Opportunity Brief.
 */
export function exportCityReport(cityData, activeBrief = null) {
  if (!cityData) return

  const html = buildReportHtml(cityData, activeBrief)
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
  const url = URL.createObjectURL(blob)

  const link = document.createElement('a')
  link.href = url
  link.download = formatSafeFileName(cityData.name)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)

  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
