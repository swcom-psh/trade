const API_BASE = 'http://localhost:5000/api';

// State management
let currentView = 'dashboard';
let portfolioData = null;
let newsData = [];
let activeAnalysis = null;
let currentExchangeRate = 1380.0; // Global USD/KRW exchange rate fallback

// Charts instances
let stockChart = null;
let allocationChart = null;

// DOM Elements
const views = {
    dashboard: document.getElementById('dashboard-view'),
    portfolio: document.getElementById('portfolio-view'),
    analysis: document.getElementById('analysis-view'),
    news: document.getElementById('news-view')
};

// Initialize Lucide Icons
document.addEventListener('DOMContentLoaded', () => {
    lucide.createIcons();
    initApp();
});

// App Entry Point
function initApp() {
    setupViewNavigation();
    setupEventListeners();
    
    // Initial data fetches
    fetchNews();
    fetchPortfolio();
    fetchMarketOverview();
    
    // Poll market indices and exchange rate every 30 seconds
    setInterval(fetchMarketOverview, 30000);
    
    // Check hash for direct links
    if (window.location.hash) {
        const hashTarget = window.location.hash.substring(1);
        if (views[hashTarget]) {
            switchView(hashTarget);
        }
    }
}

// View switching logic
function setupViewNavigation() {
    const navItems = document.querySelectorAll('.nav-item');
    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const target = item.getAttribute('data-target');
            switchView(target);
        });
    });
}

function switchView(viewName) {
    if (!views[viewName]) return;
    
    // Update navigation styles
    document.querySelectorAll('.nav-item').forEach(item => {
        if (item.getAttribute('data-target') === viewName) {
            item.classList.add('active');
        } else {
            item.classList.remove('active');
        }
    });
    
    // Toggle active view sections
    Object.keys(views).forEach(key => {
        if (key === viewName) {
            views[key].classList.add('active');
        } else {
            views[key].classList.remove('active');
        }
    });
    
    currentView = viewName;
    window.location.hash = viewName;
    
    // View-specific reloads
    if (viewName === 'portfolio') {
        fetchPortfolio();
    } else if (viewName === 'news') {
        fetchNews();
    } else if (viewName === 'dashboard') {
        fetchNews();
        fetchPortfolio();
    }
}

// Event Listeners Setup
function setupEventListeners() {
    // Global search button (Top Header)
    document.getElementById('global-search-btn').addEventListener('click', () => {
        const ticker = document.getElementById('global-ticker-search').value.trim();
        if (ticker) {
            switchView('analysis');
            document.getElementById('analysis-ticker-input').value = ticker;
            runStockAnalysis(ticker);
        }
    });
    
    // Analysis view search button
    document.getElementById('analyze-btn').addEventListener('click', () => {
        const ticker = document.getElementById('analysis-ticker-input').value.trim();
        if (ticker) {
            runStockAnalysis(ticker);
        }
    });
    
    // Listen for enter keys in search inputs
    document.getElementById('global-ticker-search').addEventListener('keypress', (e) => {
        if (e.key === 'Enter') document.getElementById('global-search-btn').click();
    });
    document.getElementById('analysis-ticker-input').addEventListener('keypress', (e) => {
        if (e.key === 'Enter') document.getElementById('analyze-btn').click();
    });

    // Refresh/Collect News Button
    document.getElementById('refresh-news-btn').addEventListener('click', triggerNewsCollection);

    // Modal Control
    const modal = document.getElementById('add-holding-modal');
    const openBtn = document.getElementById('open-add-holding-modal');
    const closeBtns = document.querySelectorAll('.close-modal, .close-modal-btn');
    
    openBtn.addEventListener('click', () => modal.classList.add('show'));
    closeBtns.forEach(btn => btn.addEventListener('click', () => modal.classList.remove('show')));
    
    // Close modal by clicking outside content
    window.addEventListener('click', (e) => {
        if (e.target === modal) modal.classList.remove('show');
    });
    
    // Add holding form submit
    document.getElementById('add-holding-form').addEventListener('submit', handleAddHolding);
    
    // Share portfolio button
    document.getElementById('share-portfolio-btn').addEventListener('click', sharePortfolioReport);
    
    // Autocomplete Setup
    setupAutocomplete(document.getElementById('global-ticker-search'), document.getElementById('global-autocomplete'));
    setupAutocomplete(document.getElementById('analysis-ticker-input'), document.getElementById('analysis-autocomplete'));
    
    // News filters
    const filterBtns = document.querySelectorAll('.news-filter-btn');
    filterBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            filterBtns.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            filterNewsDisplay(btn.getAttribute('data-filter'));
        });
    });
}

// Fetch general News
async function fetchNews() {
    try {
        const r = await fetch(`${API_BASE}/news`);
        const data = await r.json();
        if (Array.isArray(data)) {
            newsData = data;
            renderNews();
        }
    } catch (e) {
        console.error('Error fetching news:', e);
    }
}

// Render News
function renderNews() {
    // Dashboard news (top 4)
    const miniContainer = document.getElementById('news-mini-list');
    if (miniContainer) {
        if (newsData.length === 0) {
            miniContainer.innerHTML = '<div class="no-news-msg">수집된 뉴스가 없습니다. 우측 상단의 뉴스 수집 버튼을 누르세요.</div>';
        } else {
            miniContainer.innerHTML = newsData.slice(0, 4).map(item => `
                <div class="news-item-mini">
                    <div class="news-meta">
                        <span>${item.source.toUpperCase()}</span>
                        <span>${formatDate(item.created_at)}</span>
                    </div>
                    <div class="news-title-mini" onclick="window.open('${item.url}', '_blank')">${item.title}</div>
                </div>
            `).join('');
        }
    }
    
    // News tab full grid
    filterNewsDisplay('all');
}

function filterNewsDisplay(sourceFilter) {
    const container = document.getElementById('full-news-grid');
    if (!container) return;
    
    let filtered = newsData;
    if (sourceFilter !== 'all') {
        filtered = newsData.filter(item => item.source.toLowerCase() === sourceFilter.toLowerCase());
    }
    
    if (filtered.length === 0) {
        container.innerHTML = `<div class="empty-state" style="grid-column: span 2"><h3>검색 결과 없음</h3><p>이 카테고리 또는 출처의 뉴스가 없습니다.</p></div>`;
        return;
    }
    
    container.innerHTML = filtered.map(item => {
        // Parse tickers if present
        const tickersTags = item.tickers ? item.tickers.split(',').map(t => `<span class="news-ticker-tag" onclick="quickAnalyze('${t}')">${t}</span>`).join('') : '';
        
        // Render bullet points summary
        let summaryHtml = '';
        if (item.summary) {
            const lines = item.summary.split('\n');
            summaryHtml = `
                <div class="news-bullets-box">
                    <h5>주요 요점</h5>
                    <ul>
                        ${lines.map(line => `<li>${line}</li>`).join('')}
                    </ul>
                </div>
            `;
        }
        
        // Conditionally render content block
        const hasContent = item.content && item.content.trim().length > 0;
        const contentHtml = hasContent ? `
            <p class="news-content-full">${item.content.length > 250 ? item.content.substring(0, 250) + '...' : item.content}</p>
        ` : '';
        
        // Conditionally render tickers block
        const hasTickers = item.tickers && item.tickers.trim().length > 0;
        const tickersHtml = hasTickers ? `
            <div class="news-tickers-row">
                ${tickersTags}
            </div>
        ` : '';
        
        return `
            <div class="news-card-full">
                <div class="news-meta">
                    <span>${item.source.toUpperCase()}</span>
                    <span>${item.author !== 'Unknown' ? item.author : ''}</span>
                    <span>${formatDate(item.created_at)}</span>
                </div>
                <h3 class="news-title-full" style="cursor:pointer;" onclick="window.open('${item.url}', '_blank')">${item.title}</h3>
                ${contentHtml}
                ${summaryHtml}
                ${tickersHtml}
            </div>
        `;
    }).join('');
}

// Trigger News Scraping
async function triggerNewsCollection() {
    const btn = document.getElementById('refresh-news-btn');
    const btnText = btn.querySelector('span');
    const btnIcon = btn.querySelector('i');
    
    btn.disabled = true;
    btnText.textContent = '수집 중...';
    if (btnIcon) btnIcon.style.animation = 'spin 1.5s linear infinite';
    
    try {
        const r = await fetch(`${API_BASE}/news/collect`, { method: 'POST' });
        const res = await r.json();
        
        if (res.status === 'success') {
            alert('뉴스를 수집하기 시작했습니다. 15초 뒤 결과가 자동 갱신됩니다.');
            setTimeout(() => {
                fetchNews();
                btn.disabled = false;
                btnText.textContent = '뉴스 수집';
                if (btnIcon) btnIcon.style.animation = 'none';
            }, 15000);
        } else {
            alert(res.message);
            btn.disabled = false;
            btnText.textContent = '뉴스 수집';
            if (btnIcon) btnIcon.style.animation = 'none';
        }
    } catch (e) {
        console.error(e);
        alert('뉴스 수집 요청 중 에러가 발생했습니다.');
        btn.disabled = false;
        btnText.textContent = '뉴스 수집';
        if (btnIcon) btnIcon.style.animation = 'none';
    }
}

// Portfolio Actions
async function fetchPortfolio() {
    try {
        const r = await fetch(`${API_BASE}/portfolio`);
        const data = await r.json();
        if (data && data.holdings) {
            portfolioData = data;
            renderPortfolio();
            renderDashboardSignals();
        }
    } catch (e) {
        console.error('Error fetching portfolio:', e);
    }
}

function renderPortfolio() {
    const summary = portfolioData.summary;
    const holdings = portfolioData.holdings;
    
    // Update summary UI (showing both USD and KRW!)
    document.getElementById('port-total-value').innerHTML = `
        <div class="currency-primary" style="font-size: 24px; font-weight: 700; color: var(--text-primary);">${formatCurrency(summary.total_value_usd)}</div>
        <div class="currency-secondary" style="font-size: 13px; color: var(--text-muted); font-weight: normal; margin-top: 4px;">
            ${formatKRW(summary.total_value_krw)}
        </div>
    `;
    document.getElementById('port-total-cost').innerHTML = `
        <div class="currency-primary" style="font-size: 24px; font-weight: 700; color: var(--text-primary);">${formatCurrency(summary.total_cost_usd)}</div>
        <div class="currency-secondary" style="font-size: 13px; color: var(--text-muted); font-weight: normal; margin-top: 4px;">
            ${formatKRW(summary.total_cost_krw)}
        </div>
    `;
    
    const plEl = document.getElementById('port-total-pl');
    const plValUsd = summary.total_profit_loss_usd;
    const plValKrw = summary.total_profit_loss_krw;
    const plPct = summary.total_profit_loss_pct;
    
    plEl.className = 'summary-value';
    const plSign = plValUsd > 0 ? '+' : '';
    
    if (plValUsd > 0) {
        plEl.classList.add('pl-positive');
        plEl.innerHTML = `
            <div class="currency-primary" style="font-size: 24px; font-weight: 700;">${plSign}${formatCurrency(plValUsd)} (${plSign}${plPct.toFixed(2)}%)</div>
            <div class="currency-secondary" style="font-size: 13px; font-weight: normal; margin-top: 4px;">
                ${plSign}${formatKRW(plValKrw)}
            </div>
        `;
    } else if (plValUsd < 0) {
        plEl.classList.add('pl-negative');
        plEl.innerHTML = `
            <div class="currency-primary" style="font-size: 24px; font-weight: 700;">${formatCurrency(plValUsd)} (${plPct.toFixed(2)}%)</div>
            <div class="currency-secondary" style="font-size: 13px; font-weight: normal; margin-top: 4px;">
                ${formatKRW(plValKrw)}
            </div>
        `;
    } else {
        plEl.classList.add('pl-neutral');
        plEl.innerHTML = `
            <div class="currency-primary" style="font-size: 24px; font-weight: 700;">${formatCurrency(plValUsd)} (0.00%)</div>
            <div class="currency-secondary" style="font-size: 13px; font-weight: normal; margin-top: 4px;">
                ${formatKRW(plValKrw)}
            </div>
        `;
    }
    
    // Render Holdings table
    const tbody = document.getElementById('holdings-tbody');
    if (holdings.length === 0) {
        tbody.innerHTML = `<tr><td colspan="8" class="text-center">보유 주식이 없습니다. 우측 상단의 '자산 추가' 버튼을 눌러 등록하세요.</td></tr>`;
    } else {
        tbody.innerHTML = holdings.map(item => {
            const plClass = item.profit_loss > 0 ? 'pl-positive' : (item.profit_loss < 0 ? 'pl-negative' : 'pl-neutral');
            const plSymbol = item.profit_loss > 0 ? '+' : '';
            
            const isKrw = item.currency === 'KRW';
            const avgPriceStr = isKrw ? `${formatKRW(item.avg_price)}` : `${formatCurrency(item.avg_price)}`;
            const currPriceStr = isKrw ? `${formatKRW(item.current_price)}` : `${formatCurrency(item.current_price)}`;
            
            const costBasisStr = isKrw 
                ? `<div style="font-weight:600;">${formatKRW(item.cost_basis)}</div><div style="font-size:10px;color:var(--text-muted);">${formatCurrency(item.usd_cost)}</div>`
                : `<div style="font-weight:600;">${formatCurrency(item.cost_basis)}</div><div style="font-size:10px;color:var(--text-muted);">${formatKRW(item.krw_cost)}</div>`;
                
            const currValStr = isKrw
                ? `<div style="font-weight:600;">${formatKRW(item.current_value)}</div><div style="font-size:10px;color:var(--text-muted);">${formatCurrency(item.usd_value)}</div>`
                : `<div style="font-weight:600;">${formatCurrency(item.current_value)}</div><div style="font-size:10px;color:var(--text-muted);">${formatKRW(item.krw_value)}</div>`;
                
            const plStr = isKrw
                ? `${plSymbol}${formatKRW(item.profit_loss)}<br><span style="font-size:10px;">(${plSymbol}${item.profit_loss_pct.toFixed(2)}%)</span>`
                : `${plSymbol}${formatCurrency(item.profit_loss)}<br><span style="font-size:10px;">(${plSymbol}${item.profit_loss_pct.toFixed(2)}%)</span>`;
            
            return `
                <tr>
                    <td class="font-semibold" style="cursor:pointer;" onclick="quickAnalyze('${item.ticker}')">
                        <div class="table-ticker">${item.ticker}</div>
                        <div class="table-name" style="font-size:10px; color:var(--text-muted);">${item.company_name}</div>
                    </td>
                    <td>${item.shares}</td>
                    <td>${avgPriceStr}</td>
                    <td>${currPriceStr}</td>
                    <td>${costBasisStr}</td>
                    <td>${currValStr}</td>
                    <td class="${plClass}">${plStr}</td>
                    <td>
                        <button class="action-delete-btn" onclick="deletePortfolioItem('${item.ticker}')" title="삭제">
                            <i data-lucide="trash-2" style="width:16px; height:16px;"></i>
                        </button>
                    </td>
                </tr>
            `;
        }).join('');
        lucide.createIcons(); // Hydrate dynamic trash icons
    }
    
    // Draw Allocation Chart
    drawAllocationChart();
}

async function handleAddHolding(e) {
    e.preventDefault();
    const ticker = document.getElementById('modal-ticker').value.trim().toUpperCase();
    const price = parseFloat(document.getElementById('modal-price').value);
    const shares = parseFloat(document.getElementById('modal-shares').value);
    
    if (!ticker || isNaN(price) || isNaN(shares)) return;
    
    try {
        const r = await fetch(`${API_BASE}/portfolio`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ticker, avg_price: price, shares })
        });
        const res = await r.json();
        if (res.status === 'success') {
            document.getElementById('add-holding-form').reset();
            document.getElementById('add-holding-modal').classList.remove('show');
            fetchPortfolio();
        } else {
            alert(res.error);
        }
    } catch (e) {
        console.error(e);
        alert('주식 등록 중 에러가 발생했습니다.');
    }
}

async function deletePortfolioItem(ticker) {
    if (!confirm(`${ticker} 종목을 포트폴리오에서 삭제하시겠습니까?`)) return;
    
    try {
        const r = await fetch(`${API_BASE}/portfolio?ticker=${ticker}`, {
            method: 'DELETE'
        });
        const res = await r.json();
        if (res.status === 'success') {
            fetchPortfolio();
        } else {
            alert(res.error);
        }
    } catch (e) {
        console.error(e);
        alert('삭제 요청 중 에러가 발생했습니다.');
    }
}

// Ticker quick analysis redirect
function quickAnalyze(ticker) {
    switchView('analysis');
    document.getElementById('analysis-ticker-input').value = ticker;
    runStockAnalysis(ticker);
}

// Run Stock analysis and generate report
async function runStockAnalysis(ticker) {
    const resultsContainer = document.getElementById('analysis-results');
    const emptyState = document.getElementById('analysis-empty-state');
    
    // Show spinner in btn
    const btn = document.getElementById('analyze-btn');
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = '분석 중...';
    
    try {
        // Fetch Report (combines technical analysis and news)
        const r = await fetch(`${API_BASE}/report?ticker=${ticker}`);
        const data = await r.json();
        
        if (data.error) {
            alert(data.error);
            return;
        }
        
        activeAnalysis = data;
        
        const isKrw = data.ticker.endsWith('.KS') || data.ticker.endsWith('.KQ');
        const formatStockPrice = (val) => isKrw ? formatKRW(val) : formatCurrency(val);
        
        // Update UI Text values
        document.getElementById('analyzed-stock-name').textContent = `${data.company_name} (${data.ticker})`;
        document.getElementById('analyzed-stock-price').textContent = formatStockPrice(data.current_price);
        
        const changeEl = document.getElementById('analyzed-stock-change');
        const changeVal = data.change_pct;
        changeEl.textContent = `${changeVal > 0 ? '+' : ''}${changeVal.toFixed(2)}%`;
        changeEl.className = `stock-change ${changeVal > 0 ? 'pos' : (changeVal < 0 ? 'neg' : '')}`;
        
        // Recommendation Badge
        const decBadge = document.getElementById('decision-badge');
        decBadge.textContent = data.decision;
        decBadge.className = 'decision-badge ' + data.decision.toLowerCase().replace(' ', '-');
        
        // Target & Stop Loss
        document.getElementById('report-target-price').textContent = formatStockPrice(data.target_price);
        document.getElementById('report-stop-loss').textContent = formatStockPrice(data.stop_loss);
        if (data.summary_advice) {
            document.getElementById('report-rationale').innerHTML = `<div style="background: var(--bg-hover); border-left: 4px solid var(--accent-color); padding: 8px 12px; margin-bottom: 12px; font-weight: 500; border-radius: 0 4px 4px 0;">📢 AI 한줄 의견: ${data.summary_advice}</div><div>${data.rationale}</div>`;
        } else {
            document.getElementById('report-rationale').textContent = data.rationale;
        }
        
        // Technical Indicators
        document.getElementById('ind-rsi').textContent = data.indicators.rsi.toFixed(2);
        document.getElementById('ind-macd').textContent = data.indicators.macd.toFixed(4);
        document.getElementById('ind-macd-sig').textContent = data.indicators.macd_signal.toFixed(4);
        document.getElementById('ind-bb-upper').textContent = formatStockPrice(data.indicators.bb_upper);
        document.getElementById('ind-bb-lower').textContent = formatStockPrice(data.indicators.bb_lower);
        
        // Fetch full analysis for historical chart (we hit the /api/analyze endpoint to get the history)
        const historyRes = await fetch(`${API_BASE}/analyze?ticker=${ticker}`);
        const historyData = await historyRes.json();
        
        // Render Signal rules list
        const signalsUl = document.getElementById('detected-signals-ul');
        if (historyData.signals && historyData.signals.length > 0) {
            signalsUl.innerHTML = historyData.signals.map(sig => `<li>${sig}</li>`).join('');
        } else {
            signalsUl.innerHTML = '<li>포착된 특이 기술 지표 신호가 없습니다.</li>';
        }
        
        // Render Related News list
        const newsContainer = document.getElementById('related-news-list');
        if (data.related_news && data.related_news.length > 0) {
            newsContainer.innerHTML = data.related_news.map(n => `
                <div class="news-item-mini">
                    <div class="news-meta">
                        <span>${n.source.toUpperCase()}</span>
                        <span>${n.date}</span>
                    </div>
                    <div class="news-title-mini">${n.title}</div>
                    ${n.summary ? `<div class="news-content-full" style="font-size:11.5px; border-left:1px solid rgba(255,255,255,0.05); padding-left:8px; margin-top:4px;">${n.summary}</div>` : ''}
                </div>
            `).join('');
        } else {
            newsContainer.innerHTML = '<div class="no-news-msg">관련 뉴스가 없습니다.</div>';
        }
        
        // Draw Chart
        drawHistoricalChart(historyData.history);
        
        // Toggle view container visibility
        emptyState.classList.add('hidden');
        resultsContainer.classList.remove('hidden');
        
    } catch (e) {
        console.error(e);
        alert('종목 분석 요청 중 오류가 발생했습니다.');
    } finally {
        btn.disabled = false;
        btn.textContent = origText;
    }
}

// Render buy/sell decisions for popular stocks on the dashboard
async function renderDashboardSignals() {
    const listEl = document.getElementById('reco-summary-list');
    if (!listEl) return;
    
    // Pick 4 stocks (either from portfolio, or default ones like AAPL, TSLA, MSFT, NVDA)
    let tickers = ['AAPL', 'TSLA', 'MSFT', 'NVDA'];
    if (portfolioData && portfolioData.holdings && portfolioData.holdings.length > 0) {
        // Include holdings
        tickers = portfolioData.holdings.map(h => h.ticker).slice(0, 4);
        // Fill up to 4 if less
        while (tickers.length < 4) {
            const fallback = ['AAPL', 'TSLA', 'MSFT', 'NVDA'].find(t => !tickers.includes(t));
            if (fallback) tickers.push(fallback);
            else break;
        }
    }
    
    try {
        const itemsPromises = tickers.map(async (t) => {
            try {
                const r = await fetch(`${API_BASE}/analyze?ticker=${t}`);
                if (r.status === 200) {
                    return await r.json();
                }
            } catch (e) {
                console.error(e);
            }
            return null;
        });
        
        const results = await Promise.all(itemsPromises);
        const validResults = results.filter(r => r && !r.error);
        
        if (validResults.length === 0) {
            listEl.innerHTML = '<div class="no-news-msg">분석된 종목이 없습니다.</div>';
            return;
        }
        
        listEl.innerHTML = validResults.map(item => {
            const isKrw = item.ticker.endsWith('.KS') || item.ticker.endsWith('.KQ');
            const priceStr = isKrw ? formatKRW(item.current_price) : formatCurrency(item.current_price);
            return `
                <div class="reco-item" onclick="quickAnalyze('${item.ticker}')">
                    <div class="reco-left">
                        <span class="reco-symbol">${item.ticker}</span>
                        <span class="reco-name">${priceStr} (${item.change_pct > 0 ? '+' : ''}${item.change_pct.toFixed(2)}%)</span>
                    </div>
                    <span class="reco-badge ${item.decision.toLowerCase().replace(' ', '-')}">${item.decision}</span>
                </div>
            `;
        }).join('');
    } catch (e) {
        console.error(e);
        listEl.innerHTML = '<div class="no-news-msg">오류 발생</div>';
    }
}

// Draw allocation doughnut chart
function drawAllocationChart() {
    const ctx = document.getElementById('allocation-chart');
    if (!ctx) return;
    
    // Destroy existing chart to prevent redraw bugs
    if (allocationChart) {
        allocationChart.destroy();
    }
    
    if (!portfolioData || !portfolioData.holdings || portfolioData.holdings.length === 0) {
        ctx.style.display = 'none';
        return;
    }
    
    ctx.style.display = 'block';
    const holdings = portfolioData.holdings;
    const labels = holdings.map(h => h.ticker);
    const data = holdings.map(h => h.current_value);
    
    allocationChart = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: [
                    '#6365ff', '#1bb874', '#ffa500', '#f72b72',
                    '#00d2fc', '#f368e0', '#ff9f43', '#1dd1a1'
                ],
                borderWidth: 1,
                borderColor: '#121620'
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        color: '#9dadbc',
                        font: { family: 'Inter', size: 11 }
                    }
                }
            }
        }
    });
}

// Draw Stock analysis chart (30-day historical with Bollinger Bands)
function drawHistoricalChart(history) {
    const ctx = document.getElementById('stock-main-chart');
    if (!ctx) return;
    
    if (stockChart) {
        stockChart.destroy();
    }
    
    const dates = history.map(h => h.date);
    const closePrices = history.map(h => h.close);
    const bbUpper = history.map(h => h.bb_upper);
    const bbMiddle = history.map(h => h.bb_middle);
    const bbLower = history.map(h => h.bb_lower);
    
    stockChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: dates,
            datasets: [
                {
                    label: '종가 (Close)',
                    data: closePrices,
                    borderColor: '#6365ff',
                    borderWidth: 2,
                    pointRadius: 1,
                    pointHoverRadius: 4,
                    fill: false,
                    tension: 0.1
                },
                {
                    label: '볼린저 밴드 상단',
                    data: bbUpper,
                    borderColor: 'rgba(255, 165, 0, 0.4)',
                    borderWidth: 1.5,
                    borderDash: [5, 5],
                    pointRadius: 0,
                    fill: false
                },
                {
                    label: '볼린저 밴드 중간',
                    data: bbMiddle,
                    borderColor: 'rgba(157, 173, 188, 0.3)',
                    borderWidth: 1,
                    pointRadius: 0,
                    fill: false
                },
                {
                    label: '볼린저 밴드 하단',
                    data: bbLower,
                    borderColor: 'rgba(255, 165, 0, 0.4)',
                    borderWidth: 1.5,
                    borderDash: [5, 5],
                    pointRadius: 0,
                    fill: false
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#6e7a8a', font: { family: 'Inter', size: 10 } }
                },
                y: {
                    grid: { color: 'rgba(255, 255, 255, 0.03)' },
                    ticks: { color: '#6e7a8a', font: { family: 'Inter', size: 10 } }
                }
            },
            plugins: {
                legend: {
                    labels: {
                        color: '#9dadbc',
                        font: { family: 'Inter', size: 11 }
                    }
                }
            }
        }
    });
}

// Market indexes overview (fetches real-time indexes and exchange rate from backend)
async function fetchMarketOverview() {
    try {
        const r = await fetch(`${API_BASE}/market-overview`);
        if (r.status === 200) {
            const data = await r.json();
            
            if (data.usdkrw && data.usdkrw.price > 0) {
                currentExchangeRate = data.usdkrw.price;
                if (portfolioData) {
                    renderPortfolio();
                }
            }
            
            const updateCard = (idPrefix, val) => {
                const valEl = document.getElementById(`${idPrefix}-val`);
                const changeEl = document.getElementById(`${idPrefix}-change`);
                if (!valEl || !changeEl) return;
                
                if (idPrefix === 'exchange') {
                    valEl.textContent = `${val.price.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}원`;
                } else {
                    valEl.textContent = val.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                }
                
                const sign = val.change_pct > 0 ? '+' : '';
                changeEl.textContent = `${sign}${val.change_pct.toFixed(2)}%`;
                
                changeEl.className = 'index-change';
                if (val.change_pct > 0) {
                    changeEl.classList.add('pos');
                } else if (val.change_pct < 0) {
                    changeEl.classList.add('neg');
                }
            };
            
            if (data.nasdaq) updateCard('nasdaq', data.nasdaq);
            if (data.sp500) updateCard('sp', data.sp500);
            if (data.kospi) updateCard('kospi', data.kospi);
            if (data.kosdaq) updateCard('kosdaq', data.kosdaq);
            if (data.usdkrw) updateCard('exchange', data.usdkrw);
        }
    } catch (e) {
        console.error('Error fetching market overview:', e);
    }
}

// Date formatter helper
function formatDate(dateStr) {
    if (!dateStr) return '';
    try {
        const d = new Date(dateStr);
        return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
    } catch (e) {
        return dateStr;
    }
}

// Currency formatter helper (USD)
function formatCurrency(val) {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(val);
}

// Currency formatter helper (KRW)
function formatKRW(val) {
    return new Intl.NumberFormat('ko-KR', { style: 'currency', currency: 'KRW' }).format(val);
}

// Share Portfolio Report generator
async function sharePortfolioReport() {
    if (!portfolioData || !portfolioData.holdings || portfolioData.holdings.length === 0) {
        alert("공유할 포트폴리오 자산 정보가 없습니다. 먼저 종목을 등록해 주세요.");
        return;
    }
    
    const summary = portfolioData.summary;
    const holdings = portfolioData.holdings;
    
    let reportText = `📊 [SAVETICKER TRADE] 내 포트폴리오 요약 및 AI 의견\n`;
    reportText += `────────────────────────\n`;
    reportText += `• 총 평가자산: ${formatCurrency(summary.total_value_usd)} (약 ${formatKRW(summary.total_value_krw)})\n`;
    reportText += `• 총 매수금액: ${formatCurrency(summary.total_cost_usd)} (약 ${formatKRW(summary.total_cost_krw)})\n`;
    
    const sign = summary.total_profit_loss_usd > 0 ? '+' : '';
    reportText += `• 총 평가손익: ${sign}${formatCurrency(summary.total_profit_loss_usd)} (${sign}${summary.total_profit_loss_pct.toFixed(2)}%) | 약 ${sign}${formatKRW(summary.total_profit_loss_krw)}\n`;
    reportText += `• 적용 환율: ${summary.exchange_rate.toFixed(2)}원\n\n`;
    
    reportText += `📈 보유 종목 현황 및 추천 의견:\n`;
    
    // Show spinner or loading indicators
    const shareBtn = document.getElementById('share-portfolio-btn');
    const origBtnText = shareBtn.innerHTML;
    shareBtn.disabled = true;
    shareBtn.innerHTML = '<span>공유 생성 중...</span>';
    
    try {
        const promises = holdings.map(async (item, index) => {
            let recText = `HOLD`;
            let recRationale = `보조지표 중립 영역. 관망 추천.`;
            try {
                const r = await fetch(`${API_BASE}/report?ticker=${item.ticker}`);
                if (r.status === 200) {
                    const rep = await r.json();
                    recText = rep.decision;
                    recRationale = rep.rationale;
                }
            } catch (e) {
                console.error("Error fetching report for sharing:", e);
            }
            
            const itemSign = item.profit_loss > 0 ? '+' : '';
            const isKrw = item.currency === 'KRW';
            const avgPriceStr = isKrw ? formatKRW(item.avg_price) : formatCurrency(item.avg_price);
            const currPriceStr = isKrw ? formatKRW(item.current_price) : formatCurrency(item.current_price);
            
            const plStr = isKrw 
                ? `${itemSign}${formatKRW(item.profit_loss)} (${itemSign}${item.profit_loss_pct.toFixed(2)}%)`
                : `${itemSign}${formatCurrency(item.profit_loss)} (${itemSign}${item.profit_loss_pct.toFixed(2)}%)`;
            
            return `${index + 1}. ${item.ticker} (${item.company_name})\n` +
                   `   - 보유량: ${item.shares}주 | 평단가: ${avgPriceStr}\n` +
                   `   - 현재가: ${currPriceStr} | 평가손익: ${plStr}\n` +
                   `   - AI 매매 의견: [${recText}]\n` +
                   `   - 분석 근거: ${recRationale}\n`;
        });
        
        const itemsTexts = await Promise.all(promises);
        reportText += itemsTexts.join('\n');
        reportText += `────────────────────────\n`;
        reportText += `Generated by SAVETICKER TRADE System`;
        
        await navigator.clipboard.writeText(reportText);
        alert("포트폴리오 요약 및 AI 분석 의견이 클립보드에 복사되었습니다! 카카오톡이나 커뮤니티에 공유해 보세요.");
    } catch (err) {
        console.error("Clipboard copy failed:", err);
        alert("클립보드 자동 복사에 실패했습니다. 아래 텍스트를 복사하세요:\n\n" + reportText);
    } finally {
        shareBtn.disabled = false;
        shareBtn.innerHTML = origBtnText;
    }
}

// Autocomplete logic
function setupAutocomplete(inputEl, dropdownEl) {
    let debounceTimer;
    
    inputEl.addEventListener('input', () => {
        clearTimeout(debounceTimer);
        const query = inputEl.value.trim();
        
        if (query.length < 2) {
            dropdownEl.classList.add('hidden');
            dropdownEl.innerHTML = '';
            return;
        }
        
        debounceTimer = setTimeout(async () => {
            try {
                const r = await fetch(`${API_BASE}/search?q=${encodeURIComponent(query)}`);
                const data = await r.json();
                
                if (Array.isArray(data) && data.length > 0) {
                    dropdownEl.innerHTML = data.map(item => `
                        <div class="autocomplete-item" data-symbol="${item.symbol}">
                            <span class="autocomplete-symbol">${item.symbol}</span>
                            <span class="autocomplete-name">${item.name} (${item.exchange})</span>
                        </div>
                    `).join('');
                    
                    dropdownEl.classList.remove('hidden');
                    
                    // Attach click listener to items
                    dropdownEl.querySelectorAll('.autocomplete-item').forEach(item => {
                        item.addEventListener('click', () => {
                            const symbol = item.getAttribute('data-symbol');
                            inputEl.value = symbol;
                            dropdownEl.classList.add('hidden');
                            
                            // Trigger analysis
                            if (inputEl.id === 'global-ticker-search') {
                                document.getElementById('global-search-btn').click();
                            } else {
                                document.getElementById('analyze-btn').click();
                            }
                        });
                    });
                } else {
                    dropdownEl.classList.add('hidden');
                }
            } catch (e) {
                console.error("Autocomplete fetch error:", e);
            }
        }, 300);
    });
    
    // Close dropdown on click outside
    document.addEventListener('click', (e) => {
        if (e.target !== inputEl && e.target !== dropdownEl && !dropdownEl.contains(e.target)) {
            dropdownEl.classList.add('hidden');
        }
    });
}
