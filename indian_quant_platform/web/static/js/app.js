
// Optional API_AUTH_TOKEN support for authenticated localhost sessions
const _origFetch = window.fetch.bind(window);
window.fetch = async function(input, init = {}) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (url.startsWith('/api/')) {
        const tok = localStorage.getItem('quantpulse_api_token') || '';
        if (tok) {
            init.headers = Object.assign({}, init.headers || {}, { 'Authorization': `Bearer ${tok}` });
        }
        let resp = await _origFetch(input, init);
        if (resp.status === 401) {
            const entered = window.prompt('API_AUTH_TOKEN is enabled. Enter your token to unlock the dashboard:');
            if (entered) {
                localStorage.setItem('quantpulse_api_token', entered.trim());
                init.headers = Object.assign({}, init.headers || {}, { 'Authorization': `Bearer ${entered.trim()}` });
                resp = await _origFetch(input, init);
            }
        }
        return resp;
    }
    return _origFetch(input, init);
};

/**
 * Indian Stock Market Quant Platform - Interactive Client Application
 */

let activeTab = 'portfolio';
let scannerData = [];
let isEnginePaused = false;

// Format Currency INR
function formatINR(val) {
    if (val === null || val === undefined || isNaN(val)) return '₹0.00';
    return '₹' + Number(val).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

// Switch Tab Navigation
function switchTab(tabId) {
    activeTab = tabId;
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));

    const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => b.getAttribute('onclick')?.includes(tabId));
    if (activeBtn) activeBtn.classList.add('active');

    const target = document.getElementById('tab-' + tabId);
    if (target) target.classList.add('active');

    // Trigger specific tab refreshes
    if (tabId === 'scanner') refreshScanner();
    if (tabId === 'charts') loadStockChart();
    if (tabId === 'strategies') loadStrategyRankings();
    if (tabId === 'risk') { refreshRiskDashboard(); loadRiskCorrelationAndVar(); loadPortfolioRebalance(); }
    if (tabId === 'orders') { refreshOrders(); refreshJournal(); }
}

// 1. Fetch System Health & Market Session

let currentChartLatestCandle = null;



async function runBudgetAllocator() {
    const budget = parseFloat(document.getElementById('alloc-budget')?.value || '0');
    const horizon = document.getElementById('alloc-horizon')?.value || 'ALL';
    const maxStocks = parseInt(document.getElementById('alloc-max-stocks')?.value || '3', 10);

    if (!budget || budget <= 0) {
        showToast('Invalid Budget', 'Enter a budget greater than ₹0.', 'WARNING');
        return;
    }

    showToast('Calculating Plan', `Finding best affordable picks for ${formatINR(budget)}...`, 'INFO');
    try {
        const res = await fetch('/api/portfolio/allocate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ budget_inr: budget, horizon: horizon, max_stocks: maxStocks })
        });
        const data = await res.json();
        const sumEl = document.getElementById('alloc-summary');
        const wrapEl = document.getElementById('alloc-table-wrap');
        const tbody = document.getElementById('alloc-tbody');

        sumEl.classList.remove('hidden');
        sumEl.innerHTML = `<strong>Allocated:</strong> ${formatINR(data.allocated_inr)} / ${formatINR(data.budget_inr)} | <strong>Remaining Cash:</strong> ${formatINR(data.remaining_cash_inr)} — <em>${data.note}</em>`;

        wrapEl.classList.remove('hidden');
        if (!data.allocations || data.allocations.length === 0) {
            tbody.innerHTML = `<tr><td colspan="12" class="text-center text-muted">${data.note}</td></tr>`;
            return;
        }
        tbody.innerHTML = data.allocations.map(a => {
            const sigCls = a.signal === 'BUY' ? 'badge-buy' : 'badge-no-trade';
            return `<tr>
                <td><strong>${a.symbol}</strong></td>
                <td>${a.sector}</td>
                <td><span class="badge ${sigCls}">${a.signal}</span></td>
                <td><span class="badge badge-info">${a.horizon}</span></td>
                <td style="font-size:11px;"><strong>${a.recommended_strategy || 'Regime-Based'}</strong></td>
                <td><strong>${a.score.toFixed(1)}</strong></td>
                <td>${formatINR(a.price)}</td>
                <td><strong>${a.quantity}</strong></td>
                <td>${formatINR(a.allocated_inr)}</td>
                <td>${formatINR(a.stop_loss)}</td>
                <td>${formatINR(a.target)}</td>
                <td class="text-danger">${formatINR(a.max_risk_inr)}</td>
            </tr>`;
        }).join('');
    } catch (e) {
        showToast('Allocator Error', e.message, 'DANGER');
    }
}

async function loadMarketNews() {
    try {
        const res = await fetch('/api/news/sentiment?limit=6');
        const data = await res.json();
        const badge = document.getElementById('news-sentiment-badge');
        const list = document.getElementById('news-headlines-list');
        if (badge) {
            badge.textContent = `News: ${data.overall_sentiment || 'NEUTRAL'} (+${data.positive_count || 0} / -${data.caution_count || 0})`;
            badge.className = 'badge ' + (data.overall_sentiment === 'POSITIVE' ? 'badge-buy' : (data.overall_sentiment === 'CAUTION' ? 'badge-sell' : 'badge-info'));
        }
        if (list) {
            const items = data.headlines || [];
            if (items.length === 0) {
                list.textContent = 'No RSS headlines fetched (offline or feed unavailable).';
            } else {
                list.innerHTML = items.map(h => {
                    const cls = h.sentiment === 'POSITIVE' ? 'badge-buy' : (h.sentiment === 'CAUTION' ? 'badge-sell' : 'badge-no-trade');
                    return `<div style="padding:5px 0; border-bottom:1px solid rgba(48,54,61,0.4);">
                        <span class="badge ${cls}" style="margin-right:6px;">${h.sentiment}</span>
                        <a href="${h.link || '#'}" target="_blank" rel="noopener" style="color:var(--text-primary); text-decoration:none;">${h.title}</a>
                    </div>`;
                }).join('');
            }
        }
    } catch (e) {
        console.debug('News load skipped:', e);
    }
}

async function loadMorningBriefing() {
    try {
        const res = await fetch('/api/assistant/morning-briefing');
        const data = await res.json();
        const box = document.getElementById('morning-brief-box');
        if (!box) return;
        box.classList.remove('hidden');
        const v = data.vix_risk_profile || {};
        const picks = (data.top_picks || []).map(p => `<strong>${p.symbol}</strong> (${p.signal} ${p.horizon} | Score ${p.score})`).join(', ') || 'No active setups';
        box.innerHTML = `<strong>☀ Morning Briefing:</strong> ${v.note || ''} | <strong>Top Picks:</strong> ${picks}`;
    } catch (e) {
        showToast('Briefing Error', e.message, 'DANGER');
    }
}

async function triggerBackup() {
    try {
        const res = await fetch('/api/system/backup', { method: 'POST' });
        const data = await res.json();
        showToast('Database Backed Up', `Saved ${data.filename} under storage/backups/`, 'SUCCESS');
    } catch (e) {
        showToast('Backup Error', e.message, 'DANGER');
    }
}

async function fetchMarketPulse() {
    try {
        const res = await fetch('/api/market/pulse');
        const data = await res.json();

        const nVal = document.getElementById('hdr-nifty-val');
        const nChg = document.getElementById('hdr-nifty-chg');
        if (data.nifty && nVal) {
            nVal.textContent = Number(data.nifty.price).toLocaleString('en-IN', { minimumFractionDigits: 2 });
            const pct = data.nifty.change_pct || 0;
            nChg.textContent = `(${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%)`;
            nChg.className = pct >= 0 ? 'text-success' : 'text-danger';
        }

        const sVal = document.getElementById('hdr-sensex-val');
        const sChg = document.getElementById('hdr-sensex-chg');
        if (data.sensex && sVal) {
            sVal.textContent = Number(data.sensex.price).toLocaleString('en-IN', { minimumFractionDigits: 2 });
            const pct = data.sensex.change_pct || 0;
            sChg.textContent = `(${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%)`;
            sChg.className = pct >= 0 ? 'text-success' : 'text-danger';
        }

        const vixEl = document.getElementById('hdr-vix-val');
        if (vixEl) {
            if (data.india_vix && data.india_vix.price) {
                const vp = Number(data.india_vix.price);
                vixEl.textContent = vp >= 20 ? `${vp.toFixed(2)} (HIGH FEAR)` : vp.toFixed(2);
                vixEl.className = vp >= 20 ? 'text-danger' : 'highlight';
            } else {
                vixEl.textContent = '--';
            }
        }
        const trEl = document.getElementById('hdr-overall-trend');
        if (trEl) {
            trEl.textContent = data.overall_trend && data.overall_trend !== 'UNKNOWN'
                ? `${data.overall_trend} (${(data.trend_confidence || 0).toFixed(0)}%)`
                : 'AWAITING FEED';
        }
    } catch (e) {
        console.debug('Market pulse error:', e);
    }
}


function renderHomeGraphics() {
    if (!scannerData || scannerData.length === 0 || typeof Plotly === 'undefined') return;

    // 1. Top 10 Opportunity Score Bar Chart
    const top10 = [...scannerData].sort((a, b) => (b.composite_score || 0) - (a.composite_score || 0)).slice(0, 10);
    const barColors = top10.map(item =>
        item.candidate_signal === 'BUY' ? '#10b981' : (item.candidate_signal === 'SELL' ? '#ef4444' : '#3b82f6')
    );
    const scoreTrace = {
        x: top10.map(i => i.symbol.replace(/\.(NS|BO)$/, '')),
        y: top10.map(i => i.composite_score),
        type: 'bar',
        marker: { color: barColors },
        customdata: top10.map(i => i.candidate_signal || 'HOLD'),
        hovertemplate: '<b>%{x}</b><br>Opportunity Score: %{y:.1f}/100<br>Signal: %{customdata}<extra></extra>'
    };
    const scoreLayout = {
        template: 'plotly_dark',
        paper_bgcolor: '#171d29',
        plot_bgcolor: '#121721',
        yaxis: { title: 'Score (/100)', range: [0, 100] },
        margin: { t: 15, b: 45, l: 45, r: 15 }
    };
    Plotly.newPlot('home-score-chart', [scoreTrace], scoreLayout, { responsive: true, displayModeBar: false });

    // 2. Market Regime Donut Chart
    const counts = {};
    scannerData.forEach(i => {
        const reg = i.regime || 'UNKNOWN';
        counts[reg] = (counts[reg] || 0) + 1;
    });
    const labels = Object.keys(counts);
    const values = Object.values(counts);
    const regTrace = {
        labels: labels,
        values: values,
        type: 'pie',
        hole: 0.55,
        marker: { colors: ['#10b981', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6', '#64748b'] },
        textinfo: 'percent',
        hovertemplate: '<b>%{label}</b><br>Stocks: %{value} (%{percent})<extra></extra>'
    };
    const regLayout = {
        template: 'plotly_dark',
        paper_bgcolor: '#171d29',
        plot_bgcolor: '#121721',
        margin: { t: 15, b: 45, l: 15, r: 15 },
        showlegend: true,
        legend: { orientation: 'h', x: 0.5, xanchor: 'center', y: -0.05, font: { size: 11 } }
    };
    Plotly.newPlot('home-regime-chart', [regTrace], regLayout, { responsive: true, displayModeBar: false });

    // 3. Market Strength Gauge (0-100)
    const avgSc = scannerData.reduce((a, b) => a + (b.composite_score || 0), 0) / scannerData.length;
    const gaugeColor = avgSc >= 60 ? '#10b981' : (avgSc >= 35 ? '#f59e0b' : '#ef4444');
    const gaugeZone = avgSc >= 60 ? 'Bullish / Strong' : (avgSc >= 35 ? 'Neutral / Sideways' : 'Bearish / Weak');
    const gaugeTrace = {
        type: 'indicator',
        mode: 'gauge+number',
        value: Number(avgSc.toFixed(1)),
        title: { text: gaugeZone, font: { color: gaugeColor, size: 14 } },
        number: { suffix: '/100', font: { color: '#edf2f7', size: 28 } },
        gauge: {
            axis: { range: [0, 100], tickcolor: '#94a3b8' },
            bar: { color: gaugeColor },
            bgcolor: '#121721',
            steps: [
                { range: [0, 35], color: 'rgba(239, 68, 68, 0.24)' },
                { range: [35, 60], color: 'rgba(245, 158, 11, 0.22)' },
                { range: [60, 100], color: 'rgba(16, 185, 129, 0.24)' }
            ]
        }
    };
    Plotly.newPlot('home-sentiment-gauge', [gaugeTrace], {
        template: 'plotly_dark',
        paper_bgcolor: '#171d29',
        margin: { t: 38, b: 10, l: 25, r: 25 }
    }, { responsive: true, displayModeBar: false });

    const gaugeEl = document.getElementById('home-sentiment-gauge');
    if (gaugeEl) {
        let tip = document.getElementById('gauge-hover-tooltip');
        if (!tip) {
            tip = document.createElement('div');
            tip.id = 'gauge-hover-tooltip';
            tip.style.cssText = 'position:fixed; z-index:9999; pointer-events:none; display:none; background:rgba(15,23,42,0.96); border:1px solid rgba(148,163,184,0.3); border-radius:8px; padding:10px 12px; color:#e2e8f0; font-size:12px; line-height:1.5; box-shadow:0 8px 24px rgba(0,0,0,0.45); min-width:220px;';
            document.body.appendChild(tip);
        }
        gaugeEl.onmousemove = (ev) => {
            tip.innerHTML = `
                <div style="font-weight:700; margin-bottom:4px; color:${gaugeColor};">Market Strength: ${avgSc.toFixed(1)}/100 (${gaugeZone})</div>
                <div style="display:flex; align-items:center; gap:6px;"><span style="width:8px;height:8px;border-radius:50%;background:#ef4444;display:inline-block;"></span><span><b>0–35 (Red):</b> Bearish / Weak</span></div>
                <div style="display:flex; align-items:center; gap:6px;"><span style="width:8px;height:8px;border-radius:50%;background:#f59e0b;display:inline-block;"></span><span><b>35–60 (Amber):</b> Neutral / Sideways</span></div>
                <div style="display:flex; align-items:center; gap:6px;"><span style="width:8px;height:8px;border-radius:50%;background:#10b981;display:inline-block;"></span><span><b>60–100 (Green):</b> Bullish / Strong</span></div>
                <div style="margin-top:4px; color:#94a3b8; font-size:11px;">Inner bar color reflects current watchlist score.</div>
            `;
            tip.style.display = 'block';
            tip.style.left = `${Math.min(ev.clientX + 14, window.innerWidth - 250)}px`;
            tip.style.top = `${Math.max(ev.clientY - 20, 12)}px`;
        };
        gaugeEl.onmouseleave = () => {
            tip.style.display = 'none';
        };
    }

    // 4. RSI vs Composite Score Bubble Scatter (Bubble Size = RVOL)
    const scColors = scannerData.map(i =>
        i.candidate_signal === 'BUY' ? '#10b981' : (i.candidate_signal === 'SELL' ? '#ef4444' : '#38bdf8')
    );
    const scatterTrace = {
        x: scannerData.map(i => i.rsi14 || 50),
        y: scannerData.map(i => i.composite_score || 0),
        text: scannerData.map(i => `${i.symbol} | ${i.candidate_signal} | RVOL: ${(i.rvol || 1).toFixed(2)}`),
        mode: 'markers',
        type: 'scatter',
        marker: {
            size: scannerData.map(i => Math.min(34, Math.max(10, (i.rvol || 1) * 14))),
            color: scColors,
            opacity: 0.85,
            line: { color: '#ffffff', width: 1 }
        }
    };
    Plotly.newPlot('home-scatter-chart', [scatterTrace], {
        template: 'plotly_dark',
        paper_bgcolor: '#171d29',
        plot_bgcolor: '#121721',
        xaxis: { title: 'RSI (14)', range: [15, 85] },
        yaxis: { title: 'Opportunity Score', range: [0, 105] },
        margin: { t: 15, b: 40, l: 45, r: 15 }
    }, { responsive: true, displayModeBar: false });

    // 5. Scanner Treemap (Colored by Day Change %, Sized by Score)
    const tmEl = document.getElementById('scanner-treemap-chart');
    if (tmEl) {
        const tmTrace = {
            type: 'treemap',
            labels: scannerData.map(i => `${i.symbol.replace(/\.(NS|BO)$/, '')}<br>${i.change_pct >= 0 ? '+' : ''}${i.change_pct.toFixed(2)}%`),
            parents: scannerData.map(() => ''),
            values: scannerData.map(i => Math.max(10, i.composite_score || 10)),
            marker: {
                colors: scannerData.map(i => i.change_pct || 0),
                colorscale: [[0, '#dc2626'], [0.5, '#334155'], [1, '#10b981']],
                cmid: 0,
                showscale: true,
                colorbar: { title: 'Day %', thickness: 12, len: 0.85 }
            },
            textinfo: 'label+value',
            hovertemplate: '<b>%{label}</b><br>Opportunity Score: %{value:.1f}/100<br>Day Change: %{color:.2f}%<extra></extra>'
        };
        Plotly.newPlot('scanner-treemap-chart', [tmTrace], {
            template: 'plotly_dark',
            paper_bgcolor: '#171d29',
            margin: { t: 10, b: 10, l: 10, r: 10 }
        }, { responsive: true, displayModeBar: false });
    }
}

function updateHeaderSentimentAndChartRecs() {
    const sentEl = document.getElementById('hdr-market-sentiment');
    const breadthEl = document.getElementById('hdr-breadth-summary');
    const recPillsEl = document.getElementById('chart-rec-pills');
    const chartSel = document.getElementById('chart-symbol-select');

    if (!scannerData || scannerData.length === 0) return;

    const buys = scannerData.filter(x => x.candidate_signal === 'BUY').length;
    const sells = scannerData.filter(x => x.candidate_signal === 'SELL').length;
    const bullish = scannerData.filter(x => x.regime === 'BULLISH_TREND' || x.change_pct > 0).length;
    const avgScore = scannerData.reduce((acc, x) => acc + (x.composite_score || 0), 0) / scannerData.length;

    if (sentEl) {
        if (buys > sells && avgScore >= 55) {
            sentEl.textContent = 'BULLISH';
            sentEl.className = 'badge badge-buy';
        } else if (sells > buys && avgScore < 45) {
            sentEl.textContent = 'BEARISH';
            sentEl.className = 'badge badge-sell';
        } else {
            sentEl.textContent = 'NEUTRAL / SELECTIVE';
            sentEl.className = 'badge badge-sim';
        }
    }
    if (breadthEl) {
        breadthEl.textContent = `Watchlist Breadth: ${bullish}/${scannerData.length} Advancing | ${buys} BUY, ${sells} SELL | Avg Score: ${avgScore.toFixed(1)}`;
    }

    // Sort chart dropdown so BUY/SELL recommendations appear first with labels
    if (chartSel) {
        const prev = chartSel.value;
        const sorted = [...scannerData].sort((a, b) => {
            const aAct = a.candidate_signal !== 'NO_TRADE' ? 1 : 0;
            const bAct = b.candidate_signal !== 'NO_TRADE' ? 1 : 0;
            if (aAct !== bAct) return bAct - aAct;
            return (b.composite_score || 0) - (a.composite_score || 0);
        });
        chartSel.innerHTML = sorted.map(item => {
            const tag = item.candidate_signal !== 'NO_TRADE' ? ` [${item.candidate_signal} ${item.composite_score.toFixed(0)}]` : ` (${item.composite_score.toFixed(0)})`;
            return `<option value="${item.symbol}">${item.symbol}${tag}</option>`;
        }).join('');
        if (prev && sorted.some(s => s.symbol === prev)) {
            chartSel.value = prev;
        }
    }

    // Populate quick-switch recommendation pills above chart
    if (recPillsEl) {
        const topRecs = scannerData.filter(x => x.candidate_signal !== 'NO_TRADE').slice(0, 6);
        if (topRecs.length === 0) {
            recPillsEl.innerHTML = '<span class="text-muted">Top Recommendations: None active right now (showing all watchlist symbols in dropdown).</span>';
        } else {
            recPillsEl.innerHTML = '<span class="text-muted">Top Recommendations:</span> ' + topRecs.map(r => {
                const cls = r.candidate_signal === 'BUY' ? 'btn-primary' : 'btn-danger';
                return `<button class="btn ${cls} btn-sm" onclick="viewStockChart('${r.symbol}')">${r.symbol} (${r.candidate_signal} ${r.composite_score.toFixed(0)})</button>`;
            }).join(' ');
        }
    }
}

async function stageChartTicket(side) {
    const symbol = document.getElementById('chart-symbol-select')?.value;
    if (!symbol) return;

    const scanItem = scannerData.find(x => x.symbol === symbol);
    const price = scanItem ? scanItem.price : (currentChartLatestCandle ? currentChartLatestCandle.close : 0);
    if (!price || price <= 0) {
        showToast('No Price Data', 'Load a valid chart before staging a ticket.', 'WARNING');
        return;
    }

    const atr = scanItem ? scanItem.atr14 : (price * 0.015);
    const sl = side === 'BUY' ? Number((price - atr * 2.0).toFixed(2)) : Number((price + atr * 2.0).toFixed(2));
    const tp = side === 'BUY' ? Number((price + atr * 3.5).toFixed(2)) : Number((price - atr * 3.5).toFixed(2));

    try {
        const res = await fetch('/api/trade-ticket', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                symbol: symbol,
                signal_type: side,
                entry: price,
                stop_loss: sl,
                target: tp,
                atr: atr
            })
        });
        const data = await res.json();
        if (!data.approved) {
            showToast('Ticket Blocked by RiskManager', data.reason || 'Risk limit reached', 'WARNING');
            return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(data.ticket_text);
        }
        showToast(
            `${side} Ticket Ready: ${data.quantity} ${data.symbol}`,
            `Entry ${formatINR(data.entry)} | SL ${formatINR(data.stop_loss)} | Target ${formatINR(data.target)} (Copied to clipboard)`,
            'SUCCESS'
        );
    } catch (e) {
        showToast('Ticket Error', e.message, 'DANGER');
    }
}

async function fetchHealth() {
    try {
        const res = await fetch('/api/health');
        const data = await res.json();

        // Update Session Badge
        const badge = document.getElementById('market-session-badge');
        const text = document.getElementById('session-text');
        const session = data.market_session;

        if (session.is_open) {
            badge.className = 'session-badge status-open';
            text.textContent = 'INDIAN MARKET OPEN | ' + session.session;
        } else {
            badge.className = 'session-badge status-closed';
            text.textContent = 'INDIAN MARKET CLOSED | ' + session.session;
        }

        const kiteBadge = document.getElementById('kite-connection-badge');
        if (kiteBadge) {
            const prov = data.market_engine.active_provider;
            const healthy = data.market_engine.is_healthy;
            if (prov === 'KiteReadOnly' && healthy) {
                kiteBadge.textContent = '🟢 Zerodha Kite: Connected';
                kiteBadge.className = 'badge badge-buy';
            } else if (prov === 'KiteReadOnly') {
                kiteBadge.textContent = '🔴 Zerodha Kite: Token Needed';
                kiteBadge.className = 'badge badge-sell';
            } else {
                kiteBadge.textContent = `Source: ${prov}`;
                kiteBadge.className = 'badge badge-info';
            }
        }
        const strictBadge = document.getElementById('strict-live-badge');
        if (strictBadge) {
            const isStrict = data.market_engine.strict_live_data;
            strictBadge.textContent = isStrict ? 'STRICT REAL DATA MODE (NO SYNTHETIC FALLBACK)' : 'FALLBACK MODE ENABLED';
            strictBadge.className = isStrict ? 'badge badge-buy' : 'badge badge-sim';
        }
        document.getElementById('data-freshness').textContent = data.market_engine.last_sync_time ? data.market_engine.last_sync_time.split('T')[1].slice(0, 8) + ' IST' : 'Live Cache';

        isEnginePaused = data.execution_state === 'PAUSED';
        const pauseBtn = document.getElementById('btn-pause-engine');
        if (pauseBtn) {
            pauseBtn.innerHTML = isEnginePaused ? '<i data-lucide="play" class="icon-sm"></i> Resume' : '<i data-lucide="pause" class="icon-sm"></i> Pause'; if (window.lucide) lucide.createIcons();
            pauseBtn.className = isEnginePaused ? 'btn btn-primary' : 'btn btn-warning';
        }
    } catch (e) {
        console.error('Failed to fetch health:', e);
    }
}

// 2. Fetch Portfolio & Positions
async function fetchPortfolio() {
    try {
        const res = await fetch('/api/portfolio');
        const data = await res.json();
        const s = data.summary;

        document.getElementById('kpi-total-equity').textContent = formatINR(s.total_equity);
        document.getElementById('kpi-cash-balance').textContent = formatINR(s.cash_balance);
        document.getElementById('kpi-margin-used').textContent = formatINR(s.margin_utilized);

        const unpnlEl = document.getElementById('kpi-unrealized-pnl');
        unpnlEl.textContent = formatINR(s.unrealized_pnl);
        unpnlEl.className = 'kpi-value ' + (s.unrealized_pnl >= 0 ? 'text-success' : 'text-danger');

        const rpnlEl = document.getElementById('kpi-realized-pnl');
        rpnlEl.textContent = formatINR(s.realized_pnl);
        rpnlEl.className = 'kpi-value ' + (s.realized_pnl >= 0 ? 'text-success' : 'text-danger');

        document.getElementById('kpi-open-count').textContent = s.open_positions_count;
        document.getElementById('kpi-daily-dd').textContent = s.daily_drawdown_pct.toFixed(2) + '%';
        document.getElementById('kpi-exposure').textContent = s.exposure_pct.toFixed(1) + '%';
        document.getElementById('badge-active-positions').textContent = s.open_positions_count + ' Active';

        // Render Positions Table
        const tbody = document.getElementById('positions-tbody');
        if (!data.positions || data.positions.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted">No active open positions. Scanner will simulate entries automatically upon valid signals.</td></tr>';
            return;
        }

        tbody.innerHTML = data.positions.map(p => {
            const pnlClass = p.unrealized_pnl >= 0 ? 'text-success' : 'text-danger';
            const sideBadge = p.side === 'BUY' ? 'badge-buy' : 'badge-sell';
            return `
                <tr>
                    <td><strong>${p.symbol}</strong></td>
                    <td><span class="badge ${sideBadge}">${p.side}</span></td>
                    <td>${p.quantity}</td>
                    <td>${formatINR(p.average_price)}</td>
                    <td>${formatINR(p.current_price)}</td>
                    <td>${formatINR(p.stop_loss)}</td>
                    <td>${formatINR(p.target_price)}</td>
                    <td class="${pnlClass} font-bold">${formatINR(p.unrealized_pnl)}</td>
                    <td>${p.opened_at}</td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        console.error('Failed to fetch portfolio:', e);
    }
}

// 3. Refresh Scanner Table
async function refreshScanner() {
    try {
        const res = await fetch('/api/scanner');
        const data = await res.json();
        scannerData = data.results || [];
        filterScannerTable();
        renderOverviewSignals();
        updateHeaderSentimentAndChartRecs();
        renderHomeGraphics();
    } catch (e) {
        console.error('Failed to refresh scanner:', e);
    }
}


function renderOverviewSignals() {
    const tbody = document.getElementById('overview-signals-tbody');
    const badge = document.getElementById('badge-actionable-signals');
    if (!tbody) return;

    const actionable = scannerData.filter(item => item.candidate_signal === 'BUY' || item.candidate_signal === 'SELL');
    if (badge) badge.textContent = `${actionable.length} Signals`;

    if (actionable.length === 0) {
        tbody.innerHTML = '<tr><td colspan="10" class="text-center text-muted">No active BUY or SELL indications right now (market conditions neutral/sideways).</td></tr>';
        return;
    }

    tbody.innerHTML = actionable.map(item => {
        const badgeClass = item.candidate_signal === 'BUY' ? 'badge-buy' : 'badge-sell';
        return `
            <tr>
                <td><strong>${item.symbol}</strong></td>
                <td><span class="badge ${badgeClass}">${item.candidate_signal}</span></td>
                <td><span class="badge badge-info">${item.horizon || "SHORT_TERM"}</span></td>
                <td>${formatINR(item.price)}</td>
                <td><strong>${item.composite_score.toFixed(1)}</strong></td>
                <td><span class="badge badge-info">${item.regime}</span></td>
                <td>${formatINR(item.suggested_entry)}</td>
                <td>${formatINR(item.suggested_stop_loss)}</td>
                <td>${formatINR(item.suggested_target)}</td>
                <td>${item.risk_reward_ratio}:1</td>
                <td style="white-space:nowrap;">
                    <button class="btn btn-primary btn-sm" onclick="exportTradeTicket('${item.symbol}')">Ticket</button>
                    <button class="btn btn-secondary btn-sm" onclick="viewStockChart('${item.symbol}')">Chart</button>
                </td>
            </tr>
        `;
    }).join('');
}

function filterScannerTable() {
    const filter = document.getElementById('scanner-signal-filter').value;
    const regFilter = (document.getElementById('scanner-regime-filter')?.value) || 'ALL';
    const minScore = parseFloat(document.getElementById('scanner-min-score')?.value || '0') || 0;
    const minRvol = parseFloat(document.getElementById('scanner-min-rvol')?.value || '0') || 0;
    const tbody = document.getElementById('scanner-tbody');

    const filtered = scannerData.filter(item => {
        if (filter !== 'ALL' && item.candidate_signal !== filter) return false;
        if (regFilter !== 'ALL' && item.regime !== regFilter) return false;
        if ((item.composite_score || 0) < minScore) return false;
        if ((item.rvol || 0) < minRvol) return false;
        return true;
    });

    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="13" class="text-center text-muted">No stocks match filter: ${filter}</td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map(item => {
        let badgeClass = 'badge-no-trade';
        if (item.candidate_signal === 'BUY') badgeClass = 'badge-buy';
        if (item.candidate_signal === 'SELL') badgeClass = 'badge-sell';

        const chgClass = item.change_pct >= 0 ? 'text-success' : 'text-danger';

        return `
            <tr>
                <td><strong>${item.symbol}</strong></td>
                <td>${formatINR(item.price)}</td>
                <td class="${chgClass}">${item.change_pct >= 0 ? '+' : ''}${item.change_pct.toFixed(2)}%</td>
                <td>${item.rvol.toFixed(2)}</td>
                <td><span class="badge badge-info">${item.regime}</span></td>
                <td><strong>${item.composite_score.toFixed(1)}</strong></td>
                <td><span class="badge ${badgeClass}">${item.candidate_signal}</span></td>
                <td><span class="badge badge-info">${item.horizon || "SHORT_TERM"}</span></td>
                <td>${formatINR(item.suggested_entry)}</td>
                <td>${formatINR(item.suggested_stop_loss)}</td>
                <td>${formatINR(item.suggested_target)}</td>
                <td>${item.risk_reward_ratio}:1</td>
                <td style="max-width:280px; font-size:11px;">${item.explanation}</td>
                <td style="white-space:nowrap;">
                    <button class="btn btn-secondary btn-sm" onclick="viewStockChart('${item.symbol}')">Chart</button>
                    ${item.candidate_signal !== 'NO_TRADE' ? `<button class="btn btn-primary btn-sm" onclick="exportTradeTicket('${item.symbol}')">Ticket</button>` : ''}
                    <button class="btn btn-danger btn-sm" title="Remove from watchlist" onclick="removeWatchlistSymbol('${item.symbol}')">✕</button>
                </td>
            </tr>
        `;
    }).join('');
}

function viewStockChart(symbol) {
    document.getElementById('chart-symbol-select').value = symbol;
    switchTab('charts');
}

async function exportTradeTicket(symbol) {
    const item = scannerData.find(x => x.symbol === symbol);
    if (!item) return;

    try {
        const res = await fetch('/api/trade-ticket', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                symbol: item.symbol,
                signal_type: item.candidate_signal,
                entry: item.suggested_entry,
                stop_loss: item.suggested_stop_loss,
                target: item.suggested_target,
                atr: item.atr14 || 0
            })
        });
        const data = await res.json();
        if (!data.approved) {
            showToast('Trade Ticket Blocked', data.reason || 'Risk check failed', 'WARNING');
            return;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(data.ticket_text);
        }
        showToast(
            `Manual Ticket: ${data.side} ${data.quantity} ${data.symbol}`,
            `Entry ${formatINR(data.entry)} | SL ${formatINR(data.stop_loss)} | Target ${formatINR(data.target)} (Copied to clipboard)`,
            'SUCCESS'
        );
    } catch (e) {
        showToast('Ticket Error', e.message, 'DANGER');
    }
}

// 4. Interactive Stock Chart (Plotly)


async function removeWatchlistSymbol(symbol) {
    try {
        await fetch(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: 'DELETE' });
        await loadDynamicWatchlist();
        await refreshScanner();
        showToast('Symbol Removed', `Removed ${symbol} from watchlist.`, 'INFO');
    } catch (e) {
        showToast('Remove Error', e.message, 'DANGER');
    }
}

async function loadNiftyPulse() {
    try {
        const res = await fetch('/api/fno/summary?index=NIFTY%2050');
        const data = await res.json();
        const ltpEl = document.getElementById('kpi-nifty-ltp');
        const stEl = document.getElementById('kpi-nifty-status');
        if (data.configured && data.last_price) {
            if (ltpEl) ltpEl.textContent = Number(data.last_price).toLocaleString('en-IN', { minimumFractionDigits: 2 });
            if (stEl) stEl.textContent = `Zerodha Live Index | OI: ${Number(data.oi || 0).toLocaleString('en-IN')}`;
        } else {
            if (ltpEl) ltpEl.textContent = 'Kite Offline';
            if (stEl) stEl.textContent = 'Set Kite credentials for live index';
        }
    } catch (e) {
        console.debug('NIFTY pulse skipped:', e);
    }
}

async function runCustomStrategyBuilder() {
    const payload = {
        trend_ema: parseInt(document.getElementById('cs-trend-ema').value, 10),
        min_rsi: parseFloat(document.getElementById('cs-min-rsi').value),
        max_rsi: parseFloat(document.getElementById('cs-max-rsi').value),
        min_rvol: parseFloat(document.getElementById('cs-min-rvol').value),
        min_adx: parseFloat(document.getElementById('cs-min-adx').value),
        atr_mult_sl: parseFloat(document.getElementById('cs-sl-atr').value),
        atr_mult_tp: parseFloat(document.getElementById('cs-tp-atr').value),
        max_risk_per_trade_pct: parseFloat(document.getElementById('cs-risk-pct')?.value || '1.0'),
        require_macd_positive: true
    };
    showToast('Screening Watchlist', 'Evaluating your custom strategy rules...', 'INFO');
    try {
        const res = await fetch('/api/strategies/custom', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        const cont = document.getElementById('cs-results-container');
        const tbody = document.getElementById('cs-results-tbody');
        cont.classList.remove('hidden');

        const matches = (data.results || []).filter(r => r.signal !== 'NO_TRADE');
        if (matches.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted">No stocks currently match all custom criteria. Try relaxing RSI, RVOL, or ADX thresholds.</td></tr>';
        } else {
            tbody.innerHTML = matches.map(m => `
                <tr>
                    <td><strong>${m.symbol}</strong></td>
                    <td><span class="badge badge-buy">${m.signal}</span></td>
                    <td><strong>${m.confidence.toFixed(1)}%</strong></td>
                    <td>${formatINR(m.price)}</td>
                    <td>${formatINR(m.stop_loss)}</td>
                    <td>${formatINR(m.target)}</td>
                    <td>${m.risk_reward}:1</td>
                    <td><strong>${m.suggested_qty}</strong> <span class="text-muted" style="font-size:11px;">(${formatINR(m.max_risk_inr)})</span></td>
                    <td style="font-size:11px;">${m.reason}</td>
                </tr>
            `).join('');
        }
        showToast('Custom Screener Complete', `Found ${matches.length} matching setups.`, 'SUCCESS');
    } catch (e) {
        showToast('Custom Strategy Error', e.message, 'DANGER');
    }
}

async function switchProvider() {
    const sel = document.getElementById('provider-select');
    if (!sel) return;
    try {
        const res = await fetch('/api/provider', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider: sel.value })
        });
        const data = await res.json();
        showToast('Provider Switched', `Active read-only feed: ${data.active_provider}`, 'INFO');
        fetchHealth();
    fetchMarketPulse();
        refreshScanner();
    } catch (e) {
        showToast('Provider Error', e.message, 'DANGER');
    }
}

async function loadStockDepth(symbol) {
    try {
        const res = await fetch(`/api/quote/${symbol}`);
        const q = await res.json();
        const ltpEl = document.getElementById('depth-ltp');
        const chgEl = document.getElementById('depth-chg');
        const volEl = document.getElementById('depth-vol');
        const oiEl = document.getElementById('depth-oi');
        const tbody = document.getElementById('market-depth-tbody');

        if (ltpEl) ltpEl.textContent = formatINR(q.price);
        if (chgEl) {
            const pct = q.change_pct || 0;
            chgEl.textContent = `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`;
            chgEl.className = 'kpi-value ' + (pct >= 0 ? 'text-success' : 'text-danger');
        }
        if (volEl) volEl.textContent = Number(q.volume || 0).toLocaleString('en-IN');
        if (oiEl) oiEl.textContent = Number(q.oi || 0).toLocaleString('en-IN');

        const buys = q.buy_depth || [];
        const sells = q.sell_depth || [];
        if (tbody) {
            if (buys.length === 0 && sells.length === 0) {
                tbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">5-level bid/ask depth appears when KiteReadOnly is configured.</td></tr>';
            } else {
                const rows = [];
                for (let i = 0; i < 5; i++) {
                    const b = buys[i] || {};
                    const s = sells[i] || {};
                    rows.push(`<tr>
                        <td class="text-success">${b.quantity || '--'}</td>
                        <td class="text-success">${b.price ? formatINR(b.price) : '--'}</td>
                        <td class="text-danger">${s.price ? formatINR(s.price) : '--'}</td>
                        <td class="text-danger">${s.quantity || '--'}</td>
                    </tr>`);
                }
                tbody.innerHTML = rows.join('');
            }
        }
    } catch (e) {
        console.debug('Depth load skipped:', e);
    }
}

async function loadStockChart() {
    const symbol = document.getElementById('chart-symbol-select').value;
    loadStockDepth(symbol);
    try {
        const tf = document.getElementById('chart-timeframe-select')?.value || '1d';
        const res = await fetch(`/api/stock/${symbol}/candles?lookback_days=180&timeframe=${tf}`);
        const data = await res.json();

        // Update Regime Pill
        const pill = document.getElementById('chart-regime-pill');
        pill.textContent = `Regime: ${data.regime.name} (${data.regime.confidence}%)`;

        currentChartLatestCandle = (data.candles && data.candles.length > 0) ? data.candles[data.candles.length - 1] : null;
        const dates = data.candles.map(c => c.date);
        const opens = data.candles.map(c => c.open);
        const highs = data.candles.map(c => c.high);
        const lows = data.candles.map(c => c.low);
        const closes = data.candles.map(c => c.close);
        const ema9 = data.candles.map(c => c.ema9);
        const vwap = data.candles.map(c => c.vwap);
        const ema20 = data.candles.map(c => c.ema20);
        const ema50 = data.candles.map(c => c.ema50);
        const ema200 = data.candles.map(c => c.ema200);
        const bb_upper = data.candles.map(c => c.bb_upper);
        const bb_lower = data.candles.map(c => c.bb_lower);
        const volumes = data.candles.map(c => c.volume);
        const rsi = data.candles.map(c => c.rsi14);
        const macd = data.candles.map(c => c.macd);
        const macd_sig = data.candles.map(c => c.macd_signal);
        const macd_hist = data.candles.map(c => c.macd_hist);

        // 1. Candlestick + EMA + BB Chart
        const candleTrace = {
            x: dates, open: opens, high: highs, low: lows, close: closes,
            type: 'candlestick', name: symbol,
            increasing: { line: { color: '#2ea043' } },
            decreasing: { line: { color: '#f85149' } }
        };

        const ema20Trace = { x: dates, y: ema20, type: 'scatter', mode: 'lines', name: '20 EMA', line: { color: '#e3b341', width: 1.5 } };
        const ema50Trace = { x: dates, y: ema50, type: 'scatter', mode: 'lines', name: '50 EMA', line: { color: '#388bfd', width: 1.5 } };
        const ema200Trace = { x: dates, y: ema200, type: 'scatter', mode: 'lines', name: '200 EMA', line: { color: '#a371f7', width: 2 } };
        const bbuTrace = { x: dates, y: bb_upper, type: 'scatter', mode: 'lines', name: 'BB Upper', line: { color: 'rgba(255,255,255,0.3)', dash: 'dot', width: 1 } };
        const bblTrace = { x: dates, y: bb_lower, type: 'scatter', mode: 'lines', name: 'BB Lower', line: { color: 'rgba(255,255,255,0.3)', dash: 'dot', width: 1 } };

        const candleLayout = {
            title: {
                text: `${symbol} (${(data.timeframe || tf || '1d').toUpperCase()}) - OHLCV with EMA, Bollinger Bands & BUY/SELL Signals`,
                x: 0.01,
                xanchor: 'left',
                y: 0.97,
                yanchor: 'top',
                font: { size: 15 }
            },
            template: 'plotly_dark',
            paper_bgcolor: '#1f242d',
            plot_bgcolor: '#161b22',
            xaxis: { rangeslider: { visible: false } },
            margin: { t: 85, b: 25, l: 55, r: 20 },
            legend: { orientation: 'h', x: 0.01, xanchor: 'left', y: 1.02, yanchor: 'bottom' }
        };

        const buyMarkersTrace = {
            x: (data.buy_markers || []).map(m => m.date),
            y: (data.buy_markers || []).map(m => m.price * 0.992),
            text: (data.buy_markers || []).map(m => m.reason),
            type: 'scatter',
            mode: 'markers',
            name: 'BUY Signal',
            marker: { symbol: 'triangle-up', size: 12, color: '#2ea043', line: { color: '#ffffff', width: 1 } }
        };
        const sellMarkersTrace = {
            x: (data.sell_markers || []).map(m => m.date),
            y: (data.sell_markers || []).map(m => m.price * 1.008),
            text: (data.sell_markers || []).map(m => m.reason),
            type: 'scatter',
            mode: 'markers',
            name: 'SELL Signal',
            marker: { symbol: 'triangle-down', size: 12, color: '#f85149', line: { color: '#ffffff', width: 1 } }
        };

        const ema9Trace = { x: dates, y: ema9, type: 'scatter', mode: 'lines', name: '9 EMA', line: { color: '#22d3ee', width: 1.2 } };
        const vwapTrace = { x: dates, y: vwap, type: 'scatter', mode: 'lines', name: 'VWAP', line: { color: '#f472b6', dash: 'dash', width: 1.4 } };
        Plotly.newPlot('candlestick-chart', [candleTrace, ema9Trace, ema20Trace, ema50Trace, ema200Trace, vwapTrace, bbuTrace, bblTrace, buyMarkersTrace, sellMarkersTrace], candleLayout);

        // 2. Sub-Indicators (Volume, RSI with 70/30 bounds, and MACD + Signal + Histogram)
        const volColors = data.candles.map(c => c.close >= c.open ? 'rgba(16,185,129,0.55)' : 'rgba(239,68,68,0.55)');
        const volTrace = { x: dates, y: volumes, type: 'bar', name: 'Volume', marker: { color: volColors }, xaxis: 'x', yaxis: 'y' };
        const rsiTrace = { x: dates, y: rsi, type: 'scatter', mode: 'lines', name: 'RSI(14)', line: { color: '#a371f7', width: 1.6 }, xaxis: 'x2', yaxis: 'y2' };
        const rsi70 = { x: dates, y: dates.map(() => 70), type: 'scatter', mode: 'lines', name: 'OB (70)', line: { color: 'rgba(239,68,68,0.4)', dash: 'dot', width: 1 }, xaxis: 'x2', yaxis: 'y2' };
        const rsi30 = { x: dates, y: dates.map(() => 30), type: 'scatter', mode: 'lines', name: 'OS (30)', line: { color: 'rgba(16,185,129,0.4)', dash: 'dot', width: 1 }, xaxis: 'x2', yaxis: 'y2' };
        const macdHistTrace = { x: dates, y: macd_hist, type: 'bar', name: 'MACD Hist', marker: { color: macd_hist.map(v => v >= 0 ? 'rgba(16,185,129,0.6)' : 'rgba(239,68,68,0.6)') }, xaxis: 'x3', yaxis: 'y3' };
        const macdLineTrace = { x: dates, y: macd, type: 'scatter', mode: 'lines', name: 'MACD', line: { color: '#3b82f6', width: 1.4 }, xaxis: 'x3', yaxis: 'y3' };
        const macdSigTrace = { x: dates, y: macd_sig, type: 'scatter', mode: 'lines', name: 'Signal', line: { color: '#f59e0b', width: 1.2 }, xaxis: 'x3', yaxis: 'y3' };

        const subLayout = {
            template: 'plotly_dark',
            paper_bgcolor: '#171d29',
            plot_bgcolor: '#121721',
            grid: { rows: 3, columns: 1, pattern: 'independent', roworder: 'top to bottom' },
            yaxis: { title: 'Vol' },
            yaxis2: { title: 'RSI', range: [10, 90] },
            yaxis3: { title: 'MACD' },
            margin: { t: 42, b: 25, l: 55, r: 20 },
            showlegend: true,
            legend: { orientation: 'h', x: 0.01, xanchor: 'left', y: 1.04, yanchor: 'bottom', font: { size: 10 } }
        };

        Plotly.newPlot('rsi-macd-chart', [volTrace, rsiTrace, rsi70, rsi30, macdHistTrace, macdLineTrace, macdSigTrace], subLayout);

        // Render Strategy Signal Matrix
        const sigTbody = document.getElementById('stock-signals-tbody');
        sigTbody.innerHTML = data.signals.map(s => {
            let badgeClass = 'badge-no-trade';
            if (s.signal === 'BUY') badgeClass = 'badge-buy';
            if (s.signal === 'SELL') badgeClass = 'badge-sell';
            return `
                <tr>
                    <td><strong>${s.strategy}</strong></td>
                    <td><span class="badge ${badgeClass}">${s.signal}</span></td>
                    <td>${s.confidence.toFixed(1)}%</td>
                    <td>${formatINR(s.entry)}</td>
                    <td>${formatINR(s.stop_loss)}</td>
                    <td>${formatINR(s.target)}</td>
                    <td style="font-size:11px;">${s.reason}</td>
                </tr>
            `;
        }).join('');

    } catch (e) {
        console.error('Failed to load stock chart:', e);
    }
}

// 5. Strategy Walk-Forward Ranking
async function loadStrategyRankings() {
    const symbol = document.getElementById('ranking-symbol-select').value;
    const tbody = document.getElementById('rankings-tbody');
    tbody.innerHTML = '<tr><td colspan="12" class="text-center">Computing Walk-Forward out-of-sample matrices across all 9 strategies...</td></tr>';

    try {
        const res = await fetch(`/api/strategies/rank?symbol=${symbol}`);
        const data = await res.json();

        const rChartEl = document.getElementById('rankings-bar-chart');
        if (rChartEl && data.rankings && data.rankings.length > 0) {
            rChartEl.classList.remove('hidden');
            const names = data.rankings.map(r => r.strategy);
            const isTrace = { x: names, y: data.rankings.map(r => r.is_sharpe), name: 'In-Sample Sharpe', type: 'bar', marker: { color: '#3b82f6' } };
            const oosTrace = { x: names, y: data.rankings.map(r => r.oos_sharpe), name: 'Out-Of-Sample Sharpe', type: 'bar', marker: { color: '#10b981' } };
            Plotly.newPlot('rankings-bar-chart', [isTrace, oosTrace], {
                barmode: 'group',
                title: { text: `In-Sample vs. Out-Of-Sample Sharpe (${symbol})`, font: { size: 14 } },
                template: 'plotly_dark',
                paper_bgcolor: '#171d29',
                plot_bgcolor: '#121721',
                margin: { t: 40, b: 65, l: 45, r: 15 }
            }, { responsive: true, displayModeBar: false });
        }
        tbody.innerHTML = data.rankings.map((r, idx) => {
            let verdictBadge = 'badge-no-trade';
            if (r.verdict.includes('APPROVED')) verdictBadge = 'badge-buy';
            if (r.verdict.includes('REJECTED')) verdictBadge = 'badge-sell';
            if (r.verdict.includes('CAUTION')) verdictBadge = 'badge-sim';

            return `
                <tr>
                    <td><strong>#${idx + 1}</strong></td>
                    <td><strong>${r.strategy}</strong></td>
                    <td><strong class="highlight">${r.final_rank_score.toFixed(1)}</strong></td>
                    <td><span class="badge ${verdictBadge}">${r.verdict}</span></td>
                    <td>${r.is_sharpe.toFixed(2)}</td>
                    <td class="${r.oos_sharpe >= 0.5 ? 'text-success' : 'text-danger'}">${r.oos_sharpe.toFixed(2)}</td>
                    <td>${r.oos_return_pct.toFixed(2)}%</td>
                    <td class="text-danger">${r.oos_drawdown_pct.toFixed(2)}%</td>
                    <td>${r.oos_win_rate_pct.toFixed(1)}%</td>
                    <td>${r.oos_profit_factor.toFixed(2)}</td>
                    <td>${r.oos_trades}</td>
                    <td>${r.overfit_penalty.toFixed(1)}</td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="12" class="text-danger text-center">Failed to load rankings: ${e.message}</td></tr>`;
    }
}

// 6. Backtesting Lab Execution

async function loadBacktestSensitivity(strategy, symbol, lookback, capital) {
    try {
        const res = await fetch('/api/backtest/sensitivity', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ strategy_name: strategy, symbol: symbol, lookback_days: lookback, initial_capital: capital })
        });
        if (!res.ok) return;
        const data = await res.json();
        const el = document.getElementById('bt-sensitivity-heatmap');
        if (!el || !data.sharpe_matrix) return;
        el.classList.remove('hidden');
        Plotly.newPlot('bt-sensitivity-heatmap', [{
            z: data.sharpe_matrix,
            x: data.tp_values.map(v => `TP ${v}x ATR`),
            y: data.sl_values.map(v => `SL ${v}x ATR`),
            type: 'heatmap',
            colorscale: 'Viridis',
            colorbar: { title: 'Sharpe', thickness: 12 },
            hovertemplate: '<b>%{y}, %{x}</b><br>Sharpe Ratio: %{z:.2f}<extra></extra>'
        }], {
            title: { text: '2D Parameter Sensitivity (Sharpe Ratio: SL vs TP ATR)', font: { size: 13 } },
            template: 'plotly_dark',
            paper_bgcolor: '#171d29',
            plot_bgcolor: '#121721',
            margin: { t: 40, b: 40, l: 85, r: 20 }
        }, { responsive: true, displayModeBar: false });
    } catch (e) {
        console.debug('Sensitivity heatmap skipped:', e);
    }
}

async function runBacktest() {
    const strategy = document.getElementById('bt-strategy').value;
    const symbol = document.getElementById('bt-symbol').value;
    const lookback = parseInt(document.getElementById('bt-lookback').value) || 365;
    const capital = parseFloat(document.getElementById('bt-capital').value) || 1000000;

    showToast('Executing Backtest', `Running chronological simulation for ${strategy} on ${symbol}...`, 'INFO');

    try {
        const res = await fetch('/api/backtest/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                strategy_name: strategy,
                symbol: symbol,
                lookback_days: lookback,
                initial_capital: capital
            })
        });

        const data = await res.json();
        const m = data.metrics;

        // Unhide elements
        document.getElementById('bt-kpi-container').classList.remove('hidden');
        document.getElementById('bt-equity-chart').classList.remove('hidden');
        document.getElementById('bt-trades-container').classList.remove('hidden');

        // Populate KPIs
        const retEl = document.getElementById('bt-net-return');
        retEl.textContent = `${m.total_return_pct.toFixed(2)}% (${formatINR(m.final_equity)})`;
        retEl.className = 'kpi-value ' + (m.total_return_pct >= 0 ? 'text-success' : 'text-danger');

        document.getElementById('bt-alpha').textContent = `Alpha vs NIFTY: ${m.alpha_pct.toFixed(2)}%`;
        document.getElementById('bt-sharpe').textContent = m.sharpe_ratio.toFixed(2);
        document.getElementById('bt-sortino').textContent = `Sortino: ${m.sortino_ratio.toFixed(2)}`;
        document.getElementById('bt-max-dd').textContent = `${m.max_drawdown_pct.toFixed(2)}%`;
        document.getElementById('bt-calmar').textContent = `Calmar: ${m.calmar_ratio.toFixed(2)}`;
        document.getElementById('bt-win-rate').textContent = `${m.win_rate_pct.toFixed(1)}% (${m.winning_trades}W / ${m.losing_trades}L)`;
        document.getElementById('bt-trade-counts').textContent = `Total Trades: ${m.total_trades}`;
        document.getElementById('bt-profit-factor').textContent = m.profit_factor.toFixed(2);
        document.getElementById('bt-expectancy').textContent = `Expectancy: ${formatINR(m.expectancy_per_trade)}`;
        document.getElementById('bt-total-fees').textContent = formatINR(m.total_fees_paid);
        if (data.monte_carlo) {
            const mc = data.monte_carlo;
            const mcDdEl = document.getElementById('bt-mc-dd');
            const mcProbEl = document.getElementById('bt-mc-prob');
            if (mcDdEl) mcDdEl.textContent = `${(mc.p95_max_drawdown_pct || 0).toFixed(2)}%`;
            if (mcProbEl) mcProbEl.textContent = `95% Worst DD | Prob Profit: ${(mc.prob_profit_pct || 0).toFixed(1)}%`;
        }

        // Plot Equity Curve
        const dates = data.equity_curve.map(d => d.date);
        const equities = data.equity_curve.map(d => d.equity);
        const trace = {
            x: dates, y: equities, type: 'scatter', mode: 'lines',
            name: 'Strategy Equity', line: { color: '#2ea043', width: 2 }
        };

        const layout = {
            title: `Simulated Equity Curve (Chronological Execution with Fees & Slippage)`,
            template: 'plotly_dark',
            paper_bgcolor: '#1f242d',
            plot_bgcolor: '#161b22',
            yaxis: { title: 'Portfolio Value (₹)' },
            margin: { t: 40, b: 30, l: 60, r: 20 }
        };

        Plotly.newPlot('bt-equity-chart', [trace], layout);
        const ddEl = document.getElementById('bt-drawdown-chart');
        if (ddEl && data.drawdown_curve) {
            ddEl.classList.remove('hidden');
            const ddTrace = {
                x: data.drawdown_curve.map(d => d.date),
                y: data.drawdown_curve.map(d => d.drawdown_pct),
                type: 'scatter',
                mode: 'lines',
                fill: 'tozeroy',
                name: 'Drawdown %',
                line: { color: '#ef4444', width: 1.5 },
                fillcolor: 'rgba(239, 68, 68, 0.25)'
            };
            Plotly.newPlot('bt-drawdown-chart', [ddTrace], {
                title: { text: 'Underwater Drawdown Curve (%)', font: { size: 13 } },
                template: 'plotly_dark',
                paper_bgcolor: '#171d29',
                plot_bgcolor: '#121721',
                yaxis: { title: 'Drawdown %' },
                margin: { t: 35, b: 25, l: 55, r: 20 }
            }, { responsive: true, displayModeBar: false });
        }

        // Populate Trades
        const tbody = document.getElementById('bt-trades-tbody');
        if (!data.trades || data.trades.length === 0) {
            tbody.innerHTML = '<tr><td colspan="10" class="text-center text-muted">No trades generated during this period.</td></tr>';
        } else {
            tbody.innerHTML = data.trades.map(t => {
                const pnlClass = t.net_pnl >= 0 ? 'text-success' : 'text-danger';
                return `
                    <tr>
                        <td><span class="badge ${t.side === 'BUY' ? 'badge-buy' : 'badge-sell'}">${t.side}</span></td>
                        <td>${t.entry_date}</td>
                        <td>${formatINR(t.entry_price)}</td>
                        <td>${t.exit_date}</td>
                        <td>${formatINR(t.exit_price)}</td>
                        <td>${t.quantity}</td>
                        <td class="${pnlClass}">${formatINR(t.net_pnl)}</td>
                        <td class="${pnlClass}">${t.return_pct.toFixed(2)}%</td>
                        <td>${t.exit_reason}</td>
                        <td><span class="badge badge-info">${t.regime}</span></td>
                    </tr>
                `;
            }).join('');
        }

        loadBacktestSensitivity(strategy, symbol, lookback, capital);
        showToast('Backtest Complete', `Return: ${m.total_return_pct.toFixed(2)}%, Sharpe: ${m.sharpe_ratio.toFixed(2)}`, 'SUCCESS');
    } catch (e) {
        showToast('Backtest Failed', e.message, 'DANGER');
    }
}

// 7. Machine Learning Model Training
async function trainMLModel() {
    const symbol = document.getElementById('ml-symbol-select').value;
    showToast('Training Model', `Running time-series split and probability calibration for ${symbol}...`, 'INFO');

    try {
        const res = await fetch(`/api/ml/train?symbol=${symbol}`);
        const data = await res.json();

        document.getElementById('ml-results-container').classList.remove('hidden');
        document.getElementById('ml-verdict').textContent = data.verdict;
        document.getElementById('ml-verdict').className = 'kpi-value ' + (data.is_approved ? 'text-success' : 'text-danger');

        const badge = document.getElementById('ml-approval-badge');
        badge.textContent = data.is_approved ? 'APPROVED' : 'REJECTED';
        badge.className = data.is_approved ? 'badge badge-buy' : 'badge badge-sell';

        document.getElementById('ml-roc-auc').textContent = data.roc_auc.toFixed(3);
        document.getElementById('ml-brier').textContent = data.brier_score.toFixed(4);
        document.getElementById('ml-baseline-brier').textContent = `Baseline Naive: ${data.baseline_brier.toFixed(4)}`;
        document.getElementById('ml-high-conf-wr').textContent = `${data.high_confidence_win_rate_pct.toFixed(1)}%`;

        // Render features
        const tbody = document.getElementById('ml-features-tbody');
        tbody.innerHTML = Object.entries(data.feature_importances)
            .sort((a, b) => b[1] - a[1])
            .map(([feat, wt]) => `
                <tr>
                    <td><strong>${feat}</strong></td>
                    <td><strong>${wt.toFixed(2)}%</strong></td>
                    <td style="font-size:11px;">Normalized input computed without future leakage</td>
                </tr>
            `).join('');

        showToast('ML Validation Complete', `Verdict: ${data.verdict}`, data.is_approved ? 'SUCCESS' : 'WARNING');
    } catch (e) {
        showToast('ML Training Failed', e.message, 'DANGER');
    }
}

// 8. Risk Management Dashboard

async function loadRiskCorrelationAndVar() {
    try {
        const res = await fetch('/api/risk/analytics');
        const data = await res.json();
        const varEl = document.getElementById('risk-var-95');
        const corrEl = document.getElementById('risk-avg-corr');
        if (varEl) varEl.textContent = `${(data.var_95_pct || 0).toFixed(2)}% (${formatINR(data.var_95_inr || 0)})`;
        if (corrEl) corrEl.textContent = `Avg Pairwise Correlation: ${(data.avg_correlation || 0).toFixed(2)}`;

        if (data.matrix && data.matrix.length > 0) {
            const trace = {
                z: data.matrix,
                x: data.symbols,
                y: data.symbols,
                type: 'heatmap',
                colorscale: 'RdBu',
                zmin: -1,
                zmax: 1,
                colorbar: { title: 'Corr', thickness: 12 },
                hovertemplate: '<b>%{y} vs %{x}</b><br>Correlation: %{z:.2f}<br>(+1 = moves together, -1 = inverse)<extra></extra>'
            };
            const layout = {
                template: 'plotly_dark',
                paper_bgcolor: '#171d29',
                plot_bgcolor: '#121721',
                margin: { t: 20, b: 70, l: 100, r: 20 }
            };
            Plotly.newPlot('risk-correlation-heatmap', [trace], layout);
        }
    } catch (e) {
        console.debug('Risk analytics skipped:', e);
    }
}

async function refreshJournal() {
    try {
        const res = await fetch('/api/journal');
        const rows = await res.json();
        const tbody = document.getElementById('journal-tbody');
        if (!tbody) return;
        if (!rows || rows.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">No manual journal entries logged yet.</td></tr>';
            return;
        }
        tbody.innerHTML = rows.map(r => {
            const pnlCls = (r.pnl || 0) >= 0 ? 'text-success' : 'text-danger';
            return `<tr>
                <td style="font-size:11px;">${String(r.created_at).slice(0, 16)}</td>
                <td><strong>${r.symbol}</strong></td>
                <td><span class="badge ${r.side === 'BUY' ? 'badge-buy' : 'badge-sell'}">${r.side}</span></td>
                <td>${r.quantity}</td>
                <td>${formatINR(r.entry_price)}</td>
                <td>${r.exit_price ? formatINR(r.exit_price) : '--'}</td>
                <td class="${pnlCls}">${formatINR(r.pnl)}</td>
                <td style="font-size:11px;">${r.notes || ''}</td>
            </tr>`;
        }).join('');
    } catch (e) {
        console.debug('Journal load skipped:', e);
    }
}

async function saveJournalEntry() {
    const symbol = document.getElementById('j-symbol')?.value.trim();
    const side = document.getElementById('j-side')?.value || 'BUY';
    const qty = parseInt(document.getElementById('j-qty')?.value || '0', 10);
    const entry = parseFloat(document.getElementById('j-entry')?.value || '0');
    const exitVal = document.getElementById('j-exit')?.value;
    const exit = exitVal ? parseFloat(exitVal) : null;
    const notes = document.getElementById('j-notes')?.value || '';

    if (!symbol || qty <= 0 || entry <= 0) {
        showToast('Invalid Entry', 'Provide valid symbol, quantity, and entry price.', 'WARNING');
        return;
    }

    try {
        await fetch('/api/journal', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol, side, quantity: qty, entry_price: entry, exit_price: exit, notes })
        });
        document.getElementById('j-symbol').value = '';
        document.getElementById('j-notes').value = '';
        refreshJournal();
        showToast('Trade Logged', `Saved manual ${side} ${qty} ${symbol} to journal.`, 'SUCCESS');
    } catch (e) {
        showToast('Journal Error', e.message, 'DANGER');
    }
}

async function refreshRiskDashboard() {
    try {
        const res = await fetch('/api/risk/dashboard');
        const data = await res.json();

        document.getElementById('risk-daily-dd').textContent = `${data.daily_drawdown_pct.toFixed(2)}%`;
        const cbState = document.getElementById('risk-cb-state');
        if (data.is_circuit_breaker_active) {
            cbState.textContent = 'CIRCUIT BREAKER HALTED';
            cbState.className = 'kpi-value text-danger';
        } else {
            cbState.textContent = 'NORMAL';
            cbState.className = 'kpi-value text-success';
        }

        document.getElementById('risk-open-pos').textContent = `${data.open_positions} / ${data.max_open_positions}`;

        const tbody = document.getElementById('risk-events-tbody');
        if (!data.recent_risk_events || data.recent_risk_events.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">No risk breaches recorded. System operating safely.</td></tr>';
            return;
        }

        tbody.innerHTML = data.recent_risk_events.map(ev => `
            <tr>
                <td>${ev.timestamp}</td>
                <td><strong>${ev.event_type}</strong></td>
                <td><span class="badge ${ev.severity === 'CRITICAL' ? 'badge-sell' : 'badge-sim'}">${ev.severity}</span></td>
                <td>${ev.symbol || '--'}</td>
                <td style="font-size:11px;">${ev.details_json || ''}</td>
            </tr>
        `).join('');
    } catch (e) {
        console.error('Failed to load risk dashboard:', e);
    }
}

// 9. Orders & Audit Log
async function refreshOrders() {
    try {
        const res = await fetch('/api/orders');
        const orders = await res.json();
        const tbody = document.getElementById('orders-tbody');

        if (!orders || orders.length === 0) {
            tbody.innerHTML = '<tr><td colspan="11" class="text-center text-muted">No simulated orders yet.</td></tr>';
            return;
        }

        tbody.innerHTML = orders.map(o => {
            let statusBadge = 'badge-no-trade';
            if (o.status === 'FILLED') statusBadge = 'badge-buy';
            if (o.status === 'REJECTED') statusBadge = 'badge-sell';

            return `
                <tr>
                    <td style="font-family:monospace; font-size:11px;">${o.id.slice(0, 8)}...</td>
                    <td><strong>${o.symbol}</strong></td>
                    <td><span class="badge ${o.side === 'BUY' ? 'badge-buy' : 'badge-sell'}">${o.side}</span></td>
                    <td>${o.order_type}</td>
                    <td>${o.quantity}</td>
                    <td>${formatINR(o.requested_price)}</td>
                    <td>${o.filled_price ? formatINR(o.filled_price) : '--'}</td>
                    <td>${formatINR(o.commission)}</td>
                    <td><span class="badge ${statusBadge}">${o.status}</span></td>
                    <td style="font-size:11px;">${o.rejection_reason || 'Simulated Fill'}</td>
                    <td style="font-size:11px;">${o.created_at}</td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        console.error('Failed to fetch orders:', e);
    }
}

// Engine Controls
async function triggerScanCycle() {
    showToast('Running Scan', 'Executing automated market data scan...', 'INFO');
    try {
        const res = await fetch('/api/engine/control?action=run_cycle', { method: 'POST' });
        const data = await res.json();
        showToast('Scan Completed', `Scanned ${data.stocks_scanned || 0} stocks, Found: ${data.candidates_found || 0}`, 'SUCCESS');
        fetchPortfolio();
        refreshScanner();
    } catch (e) {
        showToast('Scan Error', e.message, 'DANGER');
    }
}

async function toggleEnginePause() {
    const action = isEnginePaused ? 'resume' : 'pause';
    try {
        await fetch(`/api/engine/control?action=${action}`, { method: 'POST' });
        isEnginePaused = !isEnginePaused;
        showToast('Engine State', `Paper trading engine is now ${isEnginePaused ? 'PAUSED' : 'RUNNING'}.`, 'WARNING');
        fetchHealth();
    } catch (e) {
        showToast('Control Error', e.message, 'DANGER');
    }
}

async function triggerEmergencyStop() {
    if (!confirm('EMERGENCY STOP: Liquidate all simulated open positions immediately?')) return;
    try {
        const res = await fetch('/api/engine/control?action=emergency_stop', { method: 'POST' });
        const data = await res.json();
        showToast('Emergency Stop Active', data.message, 'DANGER');
        fetchPortfolio();
        fetchHealth();
    } catch (e) {
        showToast('Emergency Stop Error', e.message, 'DANGER');
    }
}

// Notifications Toast


let soundAlertsEnabled = true;

function toggleSoundAlerts() {
    soundAlertsEnabled = !soundAlertsEnabled;
    const btn = document.getElementById('btn-sound-toggle');
    if (btn) { btn.innerHTML = soundAlertsEnabled ? '<i data-lucide="volume-2" class="icon-sm"></i> Sound: ON' : '<i data-lucide="volume-x" class="icon-sm"></i> Sound: OFF'; if (window.lucide) lucide.createIcons(); }
    if (soundAlertsEnabled) playAlertSound('BUY');
}

function playAlertSound(kind) {
    if (!soundAlertsEnabled) return;
    try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const now = ctx.currentTime;

        const playTone = (freq, startOffset, duration, type = 'sine') => {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = type;
            osc.frequency.setValueAtTime(freq, now + startOffset);
            gain.gain.setValueAtTime(0.12, now + startOffset);
            gain.gain.exponentialRampToValueAtTime(0.001, now + startOffset + duration);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(now + startOffset);
            osc.stop(now + startOffset + duration);
        };

        const upper = (kind || '').toUpperCase();
        if (upper.includes('STOP') || upper === 'WARNING' || upper === 'DANGER') {
            // Urgent double-beep for Stop-Loss / Risk alert
            playTone(340, 0.0, 0.16, 'triangle');
            playTone(260, 0.20, 0.22, 'triangle');
        } else if (upper.includes('SELL')) {
            // Descending two-tone chime for SELL indication
            playTone(659, 0.0, 0.14);
            playTone(440, 0.15, 0.22);
        } else {
            // Ascending two-tone chime for BUY / Profit-Book
            playTone(523, 0.0, 0.14);
            playTone(784, 0.15, 0.22);
        }
    } catch (e) {
        console.debug('Audio chime skipped:', e);
    }
}

let seenAlertIds = new Set();
async function pollLiveAlerts() {
    try {
        const res = await fetch('/api/alerts?limit=15');
        const alerts = await res.json();
        if (!Array.isArray(alerts)) return;
        // On first load, mark existing alerts as seen without spamming toasts
        if (seenAlertIds.size === 0 && alerts.length > 0) {
            alerts.forEach(a => seenAlertIds.add(a.id));
            return;
        }
        alerts.slice().reverse().forEach(a => {
            if (!seenAlertIds.has(a.id)) {
                seenAlertIds.add(a.id);
                showToast(a.title, a.message, a.severity || 'INFO');
                const txt = `${a.title} ${a.message}`.toUpperCase();
                if (txt.includes('STOP-LOSS') || txt.includes('STOP LOSS') || a.severity === 'WARNING' || a.severity === 'DANGER') {
                    playAlertSound('STOP');
                } else if (txt.includes('SELL')) {
                    playAlertSound('SELL');
                } else if (txt.includes('BUY') || txt.includes('PROFIT')) {
                    playAlertSound('BUY');
                }
            }
        });
    } catch (e) {
        console.debug('Alert poll skipped:', e);
    }
}

function showToast(title, message, severity = 'INFO') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${severity}`;
    toast.innerHTML = `<strong>${title}</strong><div>${message}</div>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 4500);
}

// Auto-Refresh Poll

async function loadDynamicWatchlist() {
    try {
        const res = await fetch('/api/watchlist');
        const data = await res.json();
        const symbols = data.symbols || [];
        if (symbols.length === 0) return;

        const dl = document.getElementById('watchlist-datalist');
        if (dl) {
            dl.innerHTML = symbols.map(s => `<option value="${s}">`).join('');
        }
        const dropdownIds = [
            'chart-symbol-select',
            'ranking-symbol-select'
        ];
        dropdownIds.forEach(id => {
            const el = document.getElementById(id);
            if (!el) return;
            const prev = el.value;
            el.innerHTML = symbols.map(s => `<option value="${s}">${s}</option>`).join('');
            if (prev && symbols.includes(prev)) {
                el.value = prev;
            }
        });
    } catch (e) {
        console.error('Failed to load dynamic watchlist:', e);
    }
}


async function addWatchlistSymbol() {
    const input = document.getElementById('add-symbol-input');
    if (!input || !input.value.trim()) return;
    try {
        const res = await fetch('/api/watchlist/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol: input.value.trim() })
        });
        const data = await res.json();
        input.value = '';
        await loadDynamicWatchlist();
        await refreshScanner();
        showToast('Watchlist Updated', `Added ${data.symbol} to active NSE watchlist.`, 'SUCCESS');
    } catch (e) {
        showToast('Add Symbol Error', e.message, 'DANGER');
    }
}


let wsStreaming = false;
async function loginZerodhaKite() {
    try {
        const res = await fetch('/api/zerodha/login-url');
        if (!res.ok) {
            const err = await res.json();
            showToast('Kite Login Setup', err.detail || 'Set KITE_API_KEY in .env first.', 'WARNING');
            return;
        }
        const data = await res.json();
        window.open(data.login_url, '_blank');
    } catch (e) {
        showToast('Kite Login Error', e.message, 'DANGER');
    }
}

async function toggleWebSocketStream() {
    const btn = document.getElementById('btn-ws-toggle');
    try {
        const ep = wsStreaming ? '/api/stream/stop' : '/api/stream/start';
        const res = await fetch(ep, { method: 'POST' });
        const data = await res.json();
        if (!res.ok) {
            showToast('Stream Unavailable', data.detail || 'Configure Kite credentials first.', 'WARNING');
            return;
        }
        wsStreaming = !!data.is_streaming;
        if (btn) { btn.innerHTML = wsStreaming ? `<i data-lucide="radio" class="icon-sm"></i> Live Stream: ON (${data.subscribed_count})` : '<i data-lucide="radio" class="icon-sm"></i> Live Stream: OFF'; if (window.lucide) lucide.createIcons(); }
        showToast('KiteTicker WebSocket', wsStreaming ? 'Sub-second tick stream started.' : 'Tick stream stopped.', 'INFO');
    } catch (e) {
        showToast('Stream Error', e.message, 'DANGER');
    }
}

async function loadPortfolioRebalance() {
    try {
        const res = await fetch('/api/portfolio/rebalance');
        const data = await res.json();
        const sugEl = document.getElementById('rebalance-suggestions');
        const tbody = document.getElementById('rebalance-tbody');
        if (!tbody) return;
        const rows = data.holdings_analysis || [];
        if (rows.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No Zerodha holdings synced.</td></tr>';
            return;
        }
        const sugs = (data.rebalance_suggestions || []).map(s => `<strong>${s.symbol}:</strong> ${s.suggested_action} (${s.reason})`).join(' | ');
        if (sugEl) sugEl.innerHTML = sugs || 'All synced holdings are within single-stock (25%) and sector (35%) diversification limits.';
        tbody.innerHTML = rows.map(r => `<tr>
            <td><strong>${r.symbol}</strong></td>
            <td>${r.sector}</td>
            <td>${r.quantity}</td>
            <td>${formatINR(r.market_value_inr)}</td>
            <td><strong>${r.weight_pct.toFixed(1)}%</strong></td>
            <td><span class="badge ${r.status === 'BALANCED' ? 'badge-buy' : 'badge-sell'}">${r.status}</span></td>
        </tr>`).join('');
    } catch (e) {
        console.debug('Rebalance load skipped:', e);
    }
}

async function loadOptionChainGreeks() {
    const spot = parseFloat(document.getElementById('oc-spot')?.value || '24200');
    const dte = parseInt(document.getElementById('oc-dte')?.value || '7', 10);
    const iv = (parseFloat(document.getElementById('oc-iv')?.value || '14') / 100.0);
    try {
        const res = await fetch(`/api/fno/option-chain?spot=${spot}&volatility=${iv}&days_to_expiry=${dte}`);
        const data = await res.json();
        const tbody = document.getElementById('oc-tbody');
        if (!tbody) return;
        tbody.innerHTML = (data.chain || []).map(r => `<tr ${r.is_atm ? 'style="background:rgba(59,130,246,0.12);"' : ''}>
            <td class="text-success">${formatINR(r.ce_price)}</td>
            <td>${r.ce_delta.toFixed(3)}</td>
            <td class="text-danger">${r.ce_theta.toFixed(2)}</td>
            <td><strong>${r.strike}${r.is_atm ? ' (ATM)' : ''}</strong></td>
            <td class="text-success">${formatINR(r.pe_price)}</td>
            <td>${r.pe_delta.toFixed(3)}</td>
            <td class="text-danger">${r.pe_theta.toFixed(2)}</td>
        </tr>`).join('');
    } catch (e) {
        showToast('Option Chain Error', e.message, 'DANGER');
    }
}

async function syncZerodha(silent = false) {
    try {
        const res = await fetch('/api/zerodha/sync');
        const data = await res.json();
        const badge = document.getElementById('zerodha-cash-badge');
        const tbody = document.getElementById('zerodha-holdings-tbody');

        if (!data.configured) {
            if (badge) badge.textContent = 'Kite Not Configured';
            if (tbody) tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted">${data.error || 'Set KITE_API_KEY and KITE_ACCESS_TOKEN in .env'}</td></tr>`;
            return;
        }

        if (badge) badge.textContent = `Available Cash: ${formatINR(data.available_cash)} | Net: ${formatINR(data.net_margin)}`;
        const allocInp = document.getElementById('alloc-budget');
        if (allocInp && (data.available_cash || 0) > 0) allocInp.value = Math.floor(data.available_cash);

        const rows = [];
        (data.holdings || []).forEach(h => {
            rows.push({
                sym: h.tradingsymbol,
                exch: h.exchange || 'NSE',
                state: h.current_state || 'DEMAT HOLDING',
                qty: h.quantity,
                avg: h.average_price,
                ltp: h.last_price,
                pnl: h.pnl,
                action: h.assistant_action || 'HOLD',
                best_price: h.best_price || h.last_price || 0,
                target_price: h.target_price || 0,
                stop_loss_price: h.stop_loss_price || 0
            });
        });
        (data.positions || []).forEach(p => {
            rows.push({
                sym: p.tradingsymbol,
                exch: p.exchange || 'NSE',
                state: p.current_state || ((p.quantity || 0) !== 0 ? 'OPEN' : 'FLAT (CLOSED)'),
                qty: p.quantity,
                avg: p.average_price,
                ltp: p.last_price,
                pnl: p.pnl,
                action: p.assistant_action || 'HOLD',
                best_price: p.best_price || p.last_price || 0,
                target_price: p.target_price || 0,
                stop_loss_price: p.stop_loss_price || 0
            });
        });

        if (rows.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted">Zerodha synced — no active holdings or positions found.</td></tr>';
        } else {
            tbody.innerHTML = rows.map(r => {
                const pnlClass = (r.pnl || 0) >= 0 ? 'text-success' : 'text-danger';
                const actionCls = r.action.includes('BUY') ? 'badge-buy' : (r.action.includes('SELL') || r.action.includes('EXIT') ? 'badge-sell' : 'badge-info');
                const fullSym = r.exch === 'NSE' ? `${r.sym}.NS` : (r.exch === 'BSE' ? `${r.sym}.BO` : `${r.exch}:${r.sym}`);
                const ticketSide = r.action.includes('SELL') ? 'SELL' : 'BUY';
                return `
                    <tr>
                        <td><strong>${r.sym}</strong></td>
                        <td><span class="badge ${r.state.includes('FLAT') ? 'badge-no-trade' : 'badge-info'}">${r.state}</span></td>
                        <td>${r.qty}</td>
                        <td>${formatINR(r.avg)}</td>
                        <td>${formatINR(r.ltp)}</td>
                        <td class="${pnlClass}">${formatINR(r.pnl)}</td>
                        <td><span class="badge ${actionCls}">${r.action}</span></td>
                        <td style="font-size:11px; line-height:1.35;">
                            <strong>Best: ${formatINR(r.best_price)}</strong><br>
                            <span class="text-muted">Tgt: ${formatINR(r.target_price)} | SL: ${formatINR(r.stop_loss_price)}</span>
                        </td>
                        <td><button class="btn btn-secondary btn-sm" onclick="openManualTicket('${fullSym}', '${ticketSide}')">Ticket</button></td>
                    </tr>
                `;
            }).join('');
        }

        // Render Live Order History (Kite Order Book)
        const orders = data.orders || [];
        const ordersBadge = document.getElementById('zerodha-orders-count');
        const ordersTbody = document.getElementById('zerodha-orders-tbody');
        if (ordersBadge) ordersBadge.textContent = `${orders.length} Orders`;
        if (ordersTbody) {
            if (orders.length === 0) {
                ordersTbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No Kite orders placed today.</td></tr>';
            } else {
                ordersTbody.innerHTML = orders.map(o => {
                    const st = String(o.status || 'UNKNOWN').toUpperCase();
                    const stCls = st === 'COMPLETE' ? 'badge-buy' : (st === 'REJECTED' || st === 'CANCELLED' ? 'badge-sell' : 'badge-info');
                    const sideCls = o.transaction_type === 'BUY' ? 'badge-buy' : 'badge-sell';
                    const ts = String(o.order_timestamp || o.exchange_timestamp || '').slice(11, 19) || '--';
                    const px = o.average_price > 0 ? o.average_price : (o.price || 0);
                    return `<tr>
                        <td style="font-size:11px;">${ts}</td>
                        <td><strong>${o.tradingsymbol || '--'}</strong></td>
                        <td><span class="badge ${sideCls}">${o.transaction_type || '--'}</span></td>
                        <td>${o.filled_quantity || 0}/${o.quantity || 0}</td>
                        <td>${formatINR(px)}</td>
                        <td><span class="badge ${stCls}">${st}</span></td>
                    </tr>`;
                }).join('');
            }
        }

        // Render Executed Trade History (Post-Execution Fills)
        const trades = data.trades || [];
        const tradesBadge = document.getElementById('zerodha-trades-count');
        const tradesTbody = document.getElementById('zerodha-trades-tbody');
        if (tradesBadge) tradesBadge.textContent = `${trades.length} Fills`;
        if (tradesTbody) {
            if (trades.length === 0) {
                tradesTbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">No executed fills today. Multi-day post-execution logs are in Risk &amp; Controls → Personal Trade Journal.</td></tr>';
            } else {
                tradesTbody.innerHTML = trades.map(t => {
                    const sideCls = t.transaction_type === 'BUY' ? 'badge-buy' : 'badge-sell';
                    const ts = String(t.fill_timestamp || t.exchange_timestamp || '').slice(11, 19) || '--';
                    return `<tr>
                        <td style="font-size:11px;">${ts}</td>
                        <td><strong>${t.tradingsymbol || '--'}</strong></td>
                        <td><span class="badge ${sideCls}">${t.transaction_type || '--'}</span></td>
                        <td>${t.quantity || 0}</td>
                        <td>${formatINR(t.average_price || 0)}</td>
                        <td style="font-size:11px;">${t.order_id || '--'}</td>
                    </tr>`;
                }).join('');
            }
        }

        if (!silent) {
            await loadDynamicWatchlist();
            showToast('Zerodha Synced', `Available Cash: ${formatINR(data.available_cash)} (${rows.length} holdings/positions)`, 'SUCCESS');
        }
    } catch (e) {
        if (!silent) showToast('Zerodha Sync Error', e.message, 'DANGER');
    }
}


window.addEventListener('DOMContentLoaded', async () => {
    await loadDynamicWatchlist();
    fetchHealth();
    fetchPortfolio();
    refreshScanner();
    syncZerodha(true);
    loadNiftyPulse();
    loadMarketNews();

    // Poll health and portfolio every 5 seconds
    setInterval(fetchHealth, 5000);
    setInterval(fetchMarketPulse, 5000);
    setInterval(fetchPortfolio, 5000);
    setInterval(() => syncZerodha(true), 15000);
    setInterval(pollLiveAlerts, 5000);
    pollLiveAlerts();
});


async function autoGenerateStrategy() {
    const sym = (document.getElementById('auto-strat-symbol')?.value || 'RELIANCE.NS').trim().toUpperCase();
    const box = document.getElementById('auto-strat-summary');
    if (box) {
        box.classList.remove('hidden');
        box.innerHTML = `Synthesizing optimal strategy for <b>${sym}</b> across regime, indicators, pivots, 52W levels &amp; backtest validation...`;
    }
    try {
        const res = await fetch('/api/strategies/auto-generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol: sym, lookback_days: 365 })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Auto-generation failed');

        const p = data.parameters || {};
        if (document.getElementById('cs-trend-ema')) document.getElementById('cs-trend-ema').value = String(p.trend_ema ?? 50);
        if (document.getElementById('cs-min-rsi')) document.getElementById('cs-min-rsi').value = p.min_rsi ?? 45;
        if (document.getElementById('cs-max-rsi')) document.getElementById('cs-max-rsi').value = p.max_rsi ?? 70;
        if (document.getElementById('cs-min-rvol')) document.getElementById('cs-min-rvol').value = p.min_rvol ?? 1.2;
        if (document.getElementById('cs-min-adx')) document.getElementById('cs-min-adx').value = p.min_adx ?? 18;
        if (document.getElementById('cs-sl-atr')) document.getElementById('cs-sl-atr').value = p.atr_mult_sl ?? 2.0;
        if (document.getElementById('cs-tp-atr')) document.getElementById('cs-tp-atr').value = p.atr_mult_tp ?? 3.5;
        if (document.getElementById('cs-risk-pct')) document.getElementById('cs-risk-pct').value = p.max_risk_per_trade_pct ?? 1.0;

        const sig = data.latest_signal || {};
        const sigCls = sig.signal === 'BUY' ? 'badge-buy' : (sig.signal === 'SELL' ? 'badge-sell' : 'badge-no-trade');
        if (box) {
            box.innerHTML = `
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:6px;">
                    <div><strong>Synthesized Profile for ${data.symbol}:</strong> <span class="badge badge-info">${data.selected_profile}</span> <span class="badge ${sigCls}">Latest Signal: ${sig.signal || 'NO_TRADE'} (${sig.confidence || 0}%)</span></div>
                    <div class="text-muted">Entry: ${formatINR(sig.entry || 0)} | SL: ${formatINR(sig.stop_loss || 0)} | Target: ${formatINR(sig.target || 0)}</div>
                </div>
                <ul style="margin:4px 0 0 18px; padding:0;">${(data.rationale || []).map(r => `<li>${r}</li>`).join('')}</ul>
            `;
        }
        showToast('Strategy Synthesized', `${data.selected_profile} saved for ${data.symbol} (Sharpe: ${data.backtest?.sharpe_ratio ?? 0})`, 'SUCCESS');
    } catch (e) {
        if (box) box.innerHTML = `<span class="text-danger">Auto-generation failed: ${e.message}</span>`;
        showToast('Auto-Strategy Failed', e.message, 'DANGER');
    }
}
