(() => {
  const $ = (id) => document.getElementById(id);
  const SHOP_ID = 'shop_1';
  const content = $('page-content');
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let isListening = false;
  let isSending = false;
  let pendingSpeech = '';
  let interimSpeech = '';
  let sarvamApiConfigured = null;
  let statusRequest = Promise.resolve();
  let salesChart = null;
  let spendingChart = null;
  const HISTORY_KEY = 'kirana_voice_history_shop_1';

  const money = (value) => new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
  }).format(Number(value) || 0);
  function animateMoney(id, value) {
    const node = $(id);
    if (!node) return;
    const target = Number(value) || 0;
    const start = Number(node.dataset.countValue) || 0;
    const token = (Number(node.dataset.countToken) || 0) + 1;
    node.dataset.countToken = String(token);
    node.dataset.countValue = String(target);
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      node.textContent = money(target);
      return;
    }
    const startedAt = performance.now();
    const duration = 680;
    const tick = (now) => {
      if (!node.isConnected || Number(node.dataset.countToken) !== token) return;
      const progress = Math.min(1, (now - startedAt) / duration);
      const eased = 1 - ((1 - progress) ** 3);
      node.textContent = money(start + ((target - start) * eased));
      if (progress < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[char]);
  const formatDate = (value, options = { day: 'numeric', month: 'short', year: 'numeric' }) => {
    if (!value) return '—';
    const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
    return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('en-IN', options).format(date);
  };
  const formatTime = (value) => formatDate(value, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

  function pageHeader(eyebrow, title, description, right = '') {
    return `<div class="mb-6 flex flex-wrap items-end justify-between gap-3"><div><p class="text-[10px] font-extrabold uppercase tracking-[.19em] text-leaf-600">${eyebrow}</p><h1 class="display mt-1 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-[28px]">${title}</h1><p class="mt-1 text-sm text-slate-500">${description}</p></div>${right}</div>`;
  }

  function metricCard(label, value, detail, icon, tint) {
    return `<article class="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-soft"><div class="flex items-center justify-between"><p class="text-xs font-bold text-slate-500">${label}</p><span class="grid h-8 w-8 place-items-center rounded-xl ${tint} text-sm font-bold">${icon}</span></div><p class="display mt-3 text-[27px] font-extrabold tracking-tight text-slate-900">${value}</p><p class="mt-2 text-[11px] text-slate-500">${detail}</p></article>`;
  }

  function localDateString(value = new Date()) {
    return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`;
  }

  function periodRange(period, offset = 0) {
    const today = new Date();
    let start;
    let end;
    if (period === 'year') {
      start = new Date(today.getFullYear() + offset, 0, 1);
      end = new Date(today.getFullYear() + offset, 11, 31);
    } else if (period === 'month') {
      start = new Date(today.getFullYear(), today.getMonth() + offset, 1);
      end = new Date(start.getFullYear(), start.getMonth() + 1, 0);
    } else {
      start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7) + (offset * 7));
      end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
    }
    return { date_from: localDateString(start), date_to: localDateString(end) };
  }

  function periodBadge(period, startValue, endValue) {
    const start = new Date(`${startValue}T12:00:00`);
    const end = new Date(`${endValue}T12:00:00`);
    if (period === 'year') return String(start.getFullYear());
    if (period === 'month') return new Intl.DateTimeFormat('en-IN', { month: 'long', year: 'numeric' }).format(start);
    const left = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' }).format(start);
    const right = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }).format(end);
    return `${left} – ${right}`;
  }

  function setPeriodPills(group, period) {
    content.querySelectorAll(`[data-period-option="${group}"]`).forEach((button) => {
      const active = button.dataset.period === period;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
  }

  function dashboardCard(id, label, valueId, detail, icon, tint, control = '') {
    return `<article data-dashboard-card="${id}" role="link" tabindex="0" class="group cursor-pointer rounded-2xl border border-slate-200/80 bg-white p-5 shadow-soft transition duration-150 hover:-translate-y-0.5 hover:border-leaf-200 hover:shadow-lg focus:outline-none focus:ring-2 focus:ring-leaf-200"><div class="flex items-center justify-between gap-2"><p class="text-xs font-bold text-slate-500">${label}</p><span class="grid h-8 w-8 shrink-0 place-items-center rounded-xl ${tint} text-sm font-bold">${icon}</span></div><p class="display mt-3 text-[27px] font-extrabold tracking-tight text-slate-900"><span id="${valueId}">₹0</span></p><p class="mt-2 text-[11px] text-slate-500">${detail}</p>${control}<p class="mt-3 text-[10px] font-bold text-leaf-700 opacity-80 transition group-hover:opacity-100">View Records →</p></article>`;
  }

  function panel(title, subtitle, body, extra = '') {
    return `<section class="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-soft"><div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-4"><div><h2 class="display text-sm font-extrabold text-slate-900">${title}</h2><p class="mt-1 text-xs text-slate-500">${subtitle}</p></div>${extra}</div>${body}</section>`;
  }

  function renderTable(headers, rows, emptyMessage, minWidth = '600px') {
    const headerHtml = headers.map((header) => `<th class="px-4 py-3 ${header.right ? 'text-right' : ''}">${header.label}</th>`).join('');
    const bodyHtml = rows.length ? rows.join('') : `<tr><td colspan="${headers.length}" class="px-4 py-9 text-center text-xs text-slate-400">${emptyMessage}</td></tr>`;
    return `<div class="scrollbar-thin overflow-x-auto"><table class="w-full text-left text-sm" style="min-width:${minWidth}"><thead class="bg-slate-50 text-[10px] font-extrabold uppercase tracking-wider text-slate-500"><tr>${headerHtml}</tr></thead><tbody class="divide-y divide-slate-100">${bodyHtml}</tbody></table></div>`;
  }

  function pagination(total, offset, limit, pageName) {
    if (total <= limit) return '';
    const start = total ? offset + 1 : 0;
    const end = Math.min(total, offset + limit);
    return `<div class="flex items-center justify-between border-t border-slate-100 px-4 py-3"><span class="text-[11px] text-slate-500">${start}–${end} of ${total}</span><div class="flex gap-2"><button data-page-offset="${Math.max(0, offset - limit)}" data-page-name="${pageName}" class="rounded-lg border border-slate-200 px-3 py-1.5 text-[11px] font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-40" ${offset === 0 ? 'disabled' : ''}>Previous</button><button data-page-offset="${offset + limit}" data-page-name="${pageName}" class="rounded-lg border border-slate-200 px-3 py-1.5 text-[11px] font-bold text-slate-600 hover:bg-slate-50" ${offset + limit >= total ? 'disabled' : ''}>Next</button></div></div>`;
  }

  function registerPagination() {
    content.querySelectorAll('[data-page-offset]').forEach((button) => button.addEventListener('click', () => {
      const params = new URLSearchParams(window.location.search);
      params.set('offset', button.dataset.pageOffset);
      navigate(`${window.location.pathname}?${params.toString()}`);
    }));
  }

  async function getJson(url) {
    const response = await fetch(url, { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load this page');
    return data;
  }

  function dashboardMarkup() {
    return `${pageHeader('Shop overview', 'Dashboard & analytics', 'A live view of sales, spending and shop balances.', '<button id="dashboard-refresh" class="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-600 shadow-sm hover:border-leaf-200 hover:text-leaf-700">Refresh</button>')}
      <div id="dashboard-error" class="mb-4 hidden rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"></div>
      <div id="dashboard-updated" class="mb-3 text-right text-[10px] text-slate-400">Loading current data…</div>
      <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        ${dashboardCard('day', 'Daily sales', 'metric-today-sales', '<span>Cash <b id="metric-cash-sales">₹0</b></span><span class="mx-1">·</span><span>UPI <b id="metric-upi-sales">₹0</b></span>', '↗', 'bg-emerald-50 text-emerald-700', '<label data-stop-card-nav class="mt-3 block cursor-auto text-[10px] font-bold text-slate-500">Sales date<input data-stop-card-nav id="daily-sales-date" type="date" class="mt-1 block w-full cursor-pointer rounded-lg border border-slate-200 px-2.5 py-2 text-xs text-slate-700"></label>')}
        ${dashboardCard('sales-period', 'Period sales', 'metric-weekly-sales', '<span id="sales-period-label" class="font-semibold text-slate-600">Current week</span>', '◷', 'bg-blue-50 text-blue-700', '<div data-stop-card-nav class="mt-3 flex items-center justify-between gap-1"><button data-period-shift="sales-period" data-shift="-1" type="button" class="rounded-lg border border-slate-200 px-2 py-1.5 text-[10px] font-bold text-slate-600 hover:border-leaf-200 hover:text-leaf-700">← Prev</button><span id="sales-period-badge" class="min-w-0 text-center text-[10px] font-bold text-slate-600">—</span><button data-period-shift="sales-period" data-shift="1" type="button" class="rounded-lg border border-slate-200 px-2 py-1.5 text-[10px] font-bold text-slate-600 hover:border-leaf-200 hover:text-leaf-700">Next →</button></div><div data-stop-card-nav class="period-toggle mt-2"><button type="button" data-period-option="sales-period" data-period="week" class="period-pill">Weekly</button><button type="button" data-period-option="sales-period" data-period="month" class="period-pill">Monthly</button><button type="button" data-period-option="sales-period" data-period="year" class="period-pill">Yearly</button></div><input id="sales-period-select" type="hidden" value="week">')}
        ${dashboardCard('spending-period', 'Total spending', 'metric-total-spending', '<span id="metric-spending-split" class="block">Expenses + wholesaler purchases</span><span id="spending-period-label" class="mt-1 block font-semibold text-slate-600">Current week</span>', '↘', 'bg-orange-50 text-orange-700', '<div data-stop-card-nav class="mt-3 flex items-center justify-between gap-1"><button data-period-shift="spending-period" data-shift="-1" type="button" class="rounded-lg border border-slate-200 px-2 py-1.5 text-[10px] font-bold text-slate-600 hover:border-leaf-200 hover:text-leaf-700">← Prev</button><span id="spending-period-badge" class="min-w-0 text-center text-[10px] font-bold text-slate-600">—</span><button data-period-shift="spending-period" data-shift="1" type="button" class="rounded-lg border border-slate-200 px-2 py-1.5 text-[10px] font-bold text-slate-600 hover:border-leaf-200 hover:text-leaf-700">Next →</button></div><div data-stop-card-nav class="period-toggle mt-2"><button type="button" data-period-option="spending-period" data-period="week" class="period-pill">Weekly</button><button type="button" data-period-option="spending-period" data-period="month" class="period-pill">Monthly</button><button type="button" data-period-option="spending-period" data-period="year" class="period-pill">Yearly</button></div><input id="spending-period-select" type="hidden" value="week">')}
        ${dashboardCard('udhaar', 'Pending customer udhaar', 'metric-udhaar', 'Customers with a balance due', '◌', 'bg-amber-50 text-amber-700')}
      </div>
      <div class="mt-5 grid gap-4 xl:grid-cols-2">
        ${panel('Daily sales · historical trend', 'Last 60 days · highest earning day highlighted · scroll horizontally to explore', '<div id="sales-chart-scroll" class="scrollbar-thin overflow-x-auto scroll-smooth"><div id="sales-chart-width" class="relative h-[270px] p-4"><canvas id="sales-trend-chart" aria-label="Historical daily sales trend"></canvas></div></div>', '<span id="peak-day-badge" class="rounded-full bg-leaf-50 px-2.5 py-1 text-[10px] font-extrabold text-leaf-700">Peak day —</span>')}
        ${panel('Sales vs. spending', 'This week · sales compared with expenses and purchases', '<div class="relative h-[270px] p-4"><canvas id="spending-chart" aria-label="Sales compared with spending"></canvas></div>')}
      </div>
      <section class="mt-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-soft">
        <div class="mb-4"><p class="text-[10px] font-extrabold uppercase tracking-[.17em] text-leaf-600">Pure SQL analysis · no AI tokens</p><h2 class="display mt-1 text-lg font-extrabold text-slate-900">Business Analysis &amp; Growth Insights</h2><p class="mt-1 text-xs text-slate-500">A quick read of shop performance from your recorded business data.</p></div>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <article class="rounded-xl border border-slate-100 bg-slate-50 p-4"><p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">Peak business day</p><p id="insight-peak" class="mt-2 text-sm font-bold leading-5 text-slate-800">Calculating…</p></article>
          <article class="rounded-xl border border-slate-100 bg-slate-50 p-4"><p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">Week-over-week growth</p><p id="insight-growth" class="mt-2 text-sm font-bold leading-5 text-slate-800">Calculating…</p></article>
          <article class="rounded-xl border border-slate-100 bg-slate-50 p-4"><p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">Payment mode trend</p><p id="insight-payment" class="mt-2 text-sm font-bold leading-5 text-slate-800">Calculating…</p></article>
          <article class="rounded-xl border border-slate-100 bg-slate-50 p-4"><p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">Cash flow &amp; udhaar health</p><p id="insight-udhaar" class="mt-2 text-sm font-bold leading-5 text-slate-800">Calculating…</p></article>
        </div>
      </section>`;
  }

  async function loadDashboard() {
    const selectedDate = $('daily-sales-date').value;
    const salesPeriod = $('sales-period-select').value;
    const spendingPeriod = $('spending-period-select').value;
    const salesCard = content.querySelector('[data-dashboard-card="sales-period"]');
    const spendingCard = content.querySelector('[data-dashboard-card="spending-period"]');
    const salesOffset = Number(salesCard.dataset.offset || 0);
    const spendingOffset = Number(spendingCard.dataset.offset || 0);
    const query = new URLSearchParams({ selected_date: selectedDate, sales_period: salesPeriod, spending_period: spendingPeriod, sales_period_offset: String(salesOffset), spending_period_offset: String(spendingOffset) });
    const data = await getJson(`/dashboard/${SHOP_ID}?${query}`);
    animateMoney('metric-today-sales', data.selected_day_sales);
    animateMoney('metric-cash-sales', data.selected_day_cash_sales);
    animateMoney('metric-upi-sales', data.selected_day_online_sales);
    animateMoney('metric-weekly-sales', data.selected_period_sales);
    $('sales-period-label').textContent = `${salesPeriod[0].toUpperCase()} sales`;
    $('sales-period-badge').textContent = periodBadge(salesPeriod, data.sales_period_start, data.sales_period_end);
    salesCard.dataset.dateFrom = data.sales_period_start;
    salesCard.dataset.dateTo = data.sales_period_end;
    animateMoney('metric-total-spending', data.selected_period_spending);
    $('metric-spending-split').textContent = `${money(data.selected_period_expenses)} expenses · ${money(data.selected_period_purchases)} purchases`;
    $('spending-period-label').textContent = `${spendingPeriod[0].toUpperCase()} spending`;
    $('spending-period-badge').textContent = periodBadge(spendingPeriod, data.spending_period_start, data.spending_period_end);
    spendingCard.dataset.dateFrom = data.spending_period_start;
    spendingCard.dataset.dateTo = data.spending_period_end;
    animateMoney('metric-udhaar', data.pending_customer_udhaar);
    $('dashboard-updated').textContent = `Updated ${new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' }).format(new Date())}`;

    if (!window.Chart) return;
    const days = data.daily_sales || [];
    const labels = days.map((day) => new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric' }).format(new Date(`${day.date}T12:00:00`)));
    const amounts = days.map((day) => Number(day.amount) || 0);
    const max = Math.max(0, ...amounts);
    const peakIndex = amounts.findIndex((amount) => amount === max && max > 0);
    $('peak-day-badge').textContent = peakIndex < 0 ? 'Peak day —' : `👑 Peak · ${labels[peakIndex]}`;
    $('sales-chart-width').style.width = `${Math.max(900, days.length * 54)}px`;
    if (salesChart) salesChart.destroy();
    salesChart = new Chart($('sales-trend-chart'), {
      type: 'bar',
      data: { labels, datasets: [{ label: 'Sales', data: amounts, backgroundColor: amounts.map((_, index) => index === peakIndex ? '#d79a36' : '#cfe8d5'), hoverBackgroundColor: '#26844f', borderRadius: 7, borderSkipped: false, maxBarThickness: 42 }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { displayColors: false, backgroundColor: 'rgba(20,44,30,.94)', titleColor: '#dcf4e2', bodyColor: '#fff', padding: 12, cornerRadius: 12, callbacks: { title: (items) => items.length ? formatDate(days[items[0].dataIndex].date, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : '', label: (context) => `Total sales: ${money(context.parsed.y)}`, afterBody: (items) => { if (!items.length) return []; const day = days[items[0].dataIndex]; return [`Cash: ${money(day.cash)}`, `UPI: ${money(day.online)}`, ...(items[0].dataIndex === peakIndex ? ['👑 Peak sales day'] : [])]; } } } }, onClick: (_event, elements) => { if (!elements.length) return; const day = days[elements[0].index]; navigate(`/sales?date_from=${day.date}&date_to=${day.date}`); }, scales: { x: { grid: { display: false }, border: { display: false }, ticks: { color: '#829087', font: { size: 11 }, maxRotation: 0, autoSkip: false } }, y: { beginAtZero: true, border: { display: false, dash: [3, 4] }, grid: { color: '#edf1ed' }, ticks: { color: '#9aa69e', font: { size: 10 }, callback: (value) => money(value) } } } },
    });
    const salesScroll = $('sales-chart-scroll');
    if (salesScroll) requestAnimationFrame(() => { salesScroll.scrollLeft = salesScroll.scrollWidth; });
    if (spendingChart) spendingChart.destroy();
    spendingChart = new Chart($('spending-chart'), {
      type: 'doughnut',
      data: { labels: ['Sales', 'Expenses', 'Wholesaler purchases'], datasets: [{ data: [Number(data.weekly_sales) || 0, Number(data.weekly_expenses) || 0, Number(data.weekly_wholesaler_purchases) || 0], backgroundColor: ['#26844f', '#f0a35e', '#89a8d5'], hoverOffset: 6, borderColor: '#fff', borderWidth: 4 }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: '68%', plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 7, boxHeight: 7, padding: 17, color: '#647269', font: { size: 10 } } }, tooltip: { callbacks: { label: (context) => ` ${context.label}: ${money(context.parsed)}` } } } },
    });
  }

  async function loadBusinessInsights() {
    const data = await getJson(`/api/analytics/insights?shop_id=${encodeURIComponent(SHOP_ID)}`);
    const peak = data.peak_business_day;
    $('insight-peak').textContent = !peak.weekday
      ? 'Record sales on several dates to find your busiest day.'
      : `${peak.weekday} averages ${money(peak.average_daily_sales)} per recorded day${peak.above_weekday_average_pct == null ? '.' : ` · ${Math.abs(peak.above_weekday_average_pct).toFixed(0)}% ${peak.above_weekday_average_pct >= 0 ? 'above' : 'below'} the Mon–Fri average.`}`;

    const growth = data.week_over_week;
    $('insight-growth').textContent = growth.percent_change == null
      ? `This week ${money(growth.current_week_sales)} · no previous-week sales to compare yet.`
      : `${growth.percent_change >= 0 ? '+' : ''}${growth.percent_change.toFixed(1)}% ${growth.percent_change >= 0 ? '↑' : '↓'} · ${money(growth.current_week_sales)} vs ${money(growth.previous_week_sales)} last week.`;

    const payment = data.payment_mode_trend;
    $('insight-payment').textContent = payment.total_sales
      ? `${payment.upi_pct.toFixed(0)}% UPI · ${payment.cash_pct.toFixed(0)}% cash across ${money(payment.total_sales)} recorded sales.`
      : 'Record sales to see the cash and UPI mix.';

    const health = data.udhaar_health;
    const customer = health.top_pending_customer;
    const reminder = customer ? `Top reminder: ${customer.name} · ${money(customer.balance)}${customer.phone ? ` · ${customer.phone}` : ''}.` : 'No customer has a pending balance.';
    $('insight-udhaar').textContent = `${health.udhaar_to_sales_pct == null ? 'Sales history needed for ratio.' : `Pending udhaar is ${health.udhaar_to_sales_pct.toFixed(1)}% of total sales.`} ${reminder}`;
  }

  async function renderDashboard() {
    content.innerHTML = dashboardMarkup();
    const params = new URLSearchParams(window.location.search);
    $('daily-sales-date').value = params.get('selected_date') || localDateString();
    $('sales-period-select').value = ['week', 'month', 'year'].includes(params.get('sales_period')) ? params.get('sales_period') : 'week';
    $('spending-period-select').value = ['week', 'month', 'year'].includes(params.get('spending_period')) ? params.get('spending_period') : 'week';
    setPeriodPills('sales-period', $('sales-period-select').value);
    setPeriodPills('spending-period', $('spending-period-select').value);
    const salesCard = content.querySelector('[data-dashboard-card="sales-period"]');
    const spendingCard = content.querySelector('[data-dashboard-card="spending-period"]');
    salesCard.dataset.offset = String(Number(params.get('sales_period_offset')) || 0);
    spendingCard.dataset.offset = String(Number(params.get('spending_period_offset')) || 0);
    $('dashboard-refresh').addEventListener('click', () => renderDashboard().catch(showPageError));
    content.querySelectorAll('[data-stop-card-nav]').forEach((control) => {
      control.addEventListener('click', (event) => event.stopPropagation());
      control.addEventListener('change', (event) => {
        event.stopPropagation();
        if (control.id === 'sales-period-select' || control.id === 'spending-period-select') {
          const cardType = control.id === 'sales-period-select' ? 'sales-period' : 'spending-period';
          const card = content.querySelector(`[data-dashboard-card="${cardType}"]`);
          card.dataset.offset = '0';
          const range = periodRange(control.value, 0);
          card.dataset.dateFrom = range.date_from;
          card.dataset.dateTo = range.date_to;
        }
        loadDashboard().catch((error) => { $('dashboard-error').textContent = error.message; $('dashboard-error').classList.remove('hidden'); });
      });
    });
    content.querySelectorAll('[data-period-option]').forEach((button) => button.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      const group = button.dataset.periodOption;
      const input = $(group === 'sales-period' ? 'sales-period-select' : 'spending-period-select');
      input.value = button.dataset.period;
      setPeriodPills(group, input.value);
      const card = content.querySelector(`[data-dashboard-card="${group}"]`);
      card.dataset.offset = '0';
      const range = periodRange(input.value);
      card.dataset.dateFrom = range.date_from;
      card.dataset.dateTo = range.date_to;
      loadDashboard().catch((error) => { $('dashboard-error').textContent = error.message; $('dashboard-error').classList.remove('hidden'); });
    }));
    content.querySelectorAll('[data-period-shift]').forEach((button) => button.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      const cardType = button.dataset.periodShift;
      const card = content.querySelector(`[data-dashboard-card="${cardType}"]`);
      const select = $(cardType === 'sales-period' ? 'sales-period-select' : 'spending-period-select');
      const shift = Number(button.dataset.shift);
      card.dataset.offset = String((Number(card.dataset.offset) || 0) + shift);
      const range = periodRange(select.value, Number(card.dataset.offset));
      card.dataset.dateFrom = range.date_from;
      card.dataset.dateTo = range.date_to;
      loadDashboard().catch((error) => { $('dashboard-error').textContent = error.message; $('dashboard-error').classList.remove('hidden'); });
    }));
    content.querySelectorAll('[data-dashboard-card]').forEach((card) => {
      const openRecords = () => {
        let route;
        if (card.dataset.dashboardCard === 'day') {
          const selected = $('daily-sales-date').value || localDateString();
          route = `/sales?date_from=${selected}&date_to=${selected}`;
        } else if (card.dataset.dashboardCard === 'sales-period') {
          const range = card.dataset.dateFrom ? { date_from: card.dataset.dateFrom, date_to: card.dataset.dateTo } : periodRange($('sales-period-select').value, Number(card.dataset.offset) || 0);
          route = `/sales?date_from=${range.date_from}&date_to=${range.date_to}`;
        } else if (card.dataset.dashboardCard === 'spending-period') {
          const range = card.dataset.dateFrom ? { date_from: card.dataset.dateFrom, date_to: card.dataset.dateTo } : periodRange($('spending-period-select').value, Number(card.dataset.offset) || 0);
          route = `/spending?date_from=${range.date_from}&date_to=${range.date_to}`;
        } else route = '/ledger?pending_only=1';
        navigate(route);
      };
      card.addEventListener('click', (event) => {
        if (event.target.closest('[data-stop-card-nav]')) { event.stopPropagation(); return; }
        openRecords();
      });
      card.addEventListener('keydown', (event) => {
        if (event.target.closest('[data-stop-card-nav]')) return;
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openRecords(); }
      });
    });
    try { await loadDashboard(); } catch (error) { $('dashboard-error').textContent = error.message; $('dashboard-error').classList.remove('hidden'); }
    loadBusinessInsights().catch((error) => {
      $('insight-peak').textContent = 'Insights unavailable right now.';
      $('insight-growth').textContent = escapeHtml(error.message);
      $('insight-payment').textContent = 'Please refresh to try again.';
      $('insight-udhaar').textContent = 'Insights are calculated locally from SQLite.';
    });
  }

  async function renderSales() {
    const params = new URLSearchParams(window.location.search);
    const mode = params.get('payment_mode') || '';
    const dateFrom = params.get('date_from') || '';
    const dateTo = params.get('date_to') || '';
    const offset = Number(params.get('offset')) || 0;
    const query = new URLSearchParams({ limit: '50', offset: String(offset) });
    if (mode) query.set('payment_mode', mode);
    if (dateFrom) query.set('date_from', dateFrom);
    if (dateTo) query.set('date_to', dateTo);
    const data = await getJson(`/api/records/${SHOP_ID}/sales?${query}`);
    const selectedRangeTotal = (data.daily_totals || []).reduce((sum, day) => sum + Number(day.amount || 0), 0);
    const filterLink = (label, value) => {
      const next = new URLSearchParams();
      if (value) next.set('payment_mode', value);
      if (dateFrom) next.set('date_from', dateFrom);
      if (dateTo) next.set('date_to', dateTo);
      const queryString = next.toString();
      return `<a data-nav href="/sales${queryString ? `?${queryString}` : ''}" class="filter-pill ${mode === value ? 'filter-active' : ''}">${label}</a>`;
    };
    const rows = data.rows.map((sale) => `<tr><td class="px-4 py-3 font-mono text-[11px] text-slate-400">#${sale.id}</td><td class="whitespace-nowrap px-4 py-3 text-slate-600">${formatTime(sale.created_at)}</td><td class="px-4 py-3"><span class="rounded-full px-2.5 py-1 text-[10px] font-bold ${sale.payment_mode === 'cash' ? 'bg-emerald-50 text-emerald-700' : 'bg-blue-50 text-blue-700'}">${sale.payment_mode === 'cash' ? 'Cash' : 'UPI'}</span></td><td class="px-4 py-3 text-right font-bold tabular-nums text-slate-800">${money(sale.amount)}</td></tr>`);
    const dateLabel = dateFrom && dateTo ? `${formatDate(dateFrom)} – ${formatDate(dateTo)}` : 'All dates';
    const showAllLink = dateFrom || dateTo ? '<a data-nav href="/sales" class="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] font-bold text-slate-600 hover:border-leaf-200 hover:text-leaf-700">Show All Dates</a>' : '';
    content.innerHTML = `${pageHeader('Counter activity', 'Daily sales', `Sales records · ${dateLabel}`, showAllLink)}
      <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Selected range total', money(selectedRangeTotal), dateLabel, '↗', 'bg-emerald-50 text-emerald-700')}${metricCard('Transactions', data.total.toLocaleString('en-IN'), 'Matching this filter', '▤', 'bg-blue-50 text-blue-700')}${metricCard('Payment view', mode ? (mode === 'cash' ? 'Cash' : 'UPI') : 'Cash + UPI', 'All payment modes included', '◉', 'bg-violet-50 text-violet-700')}</div>
      ${panel('Sales history', 'Newest transactions first', `${renderTable([{label:'Reference'},{label:'Date & time'},{label:'Payment mode'},{label:'Amount',right:true}], rows, 'No sales recorded for this filter.', '650px')}${pagination(data.total, offset, data.limit, 'sales')}`, `<div class="flex gap-1">${filterLink('All','')}${filterLink('Cash','cash')}${filterLink('UPI','online')}</div>`)}
      <section class="mt-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-soft"><div class="mb-3"><h2 class="display text-sm font-extrabold text-slate-900">Daily totals · selected range</h2><p class="mt-1 text-xs text-slate-500">${mode ? `Filtered to ${mode === 'cash' ? 'cash' : 'UPI'} sales` : 'Combined cash and UPI totals'}${(data.daily_totals || []).length > 7 ? ' · latest 7 dates shown' : ''}</p></div><div class="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">${(data.daily_totals || []).slice(0,7).map((day) => `<div class="rounded-xl bg-slate-50 p-3"><p class="text-[10px] font-semibold text-slate-500">${formatDate(day.date,{weekday:'short',day:'numeric',month:'short'})}</p><p class="mt-1 text-sm font-extrabold text-slate-800">${money(day.amount)}</p></div>`).join('') || '<p class="text-xs text-slate-400">No sales recorded for the selected range.</p>'}</div></section>`;
    registerPagination();
  }

  async function renderLedger() {
    const ledgerParams = new URLSearchParams(window.location.search);
    const customerId = ledgerParams.get('customer_id');
    if (customerId) {
      const data = await getJson(`/api/records/${SHOP_ID}/ledger/${encodeURIComponent(customerId)}`);
      const summary = await getJson(`/api/records/${SHOP_ID}/ledger`);
      const customer = summary.rows.find((row) => String(row.party_id) === String(customerId));
      const rows = data.rows.map((entry) => `<tr><td class="whitespace-nowrap px-4 py-3 text-slate-600">${formatTime(entry.created_at)}</td><td class="px-4 py-3"><span class="rounded-full px-2.5 py-1 text-[10px] font-bold ${entry.transaction_type === 'given' ? 'bg-amber-50 text-amber-700' : 'bg-emerald-50 text-emerald-700'}">${entry.transaction_type === 'given' ? 'Credit given' : 'Payment received'}</span></td><td class="px-4 py-3 text-right font-extrabold tabular-nums ${entry.signed_amount >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${entry.signed_amount >= 0 ? '+' : '−'} ${money(Math.abs(entry.signed_amount))}</td><td class="px-4 py-3 text-right font-bold tabular-nums text-slate-800">${money(entry.balance_after)}</td></tr>`);
      content.innerHTML = `${pageHeader('Customer passbook', escapeHtml(data.customer_name), `Phone: ${escapeHtml(data.phone || 'Not added')}`, '<a data-nav href="/ledger" class="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-600">← Back to Customer Ledger</a>')}
        <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Total udhaar given', money(customer?.total_credit), 'All credits recorded', '↗', 'bg-amber-50 text-amber-700')}${metricCard('Total paid', money(customer?.amount_paid), 'Payments received', '✓', 'bg-emerald-50 text-emerald-700')}${metricCard('Remaining balance', money(customer?.remaining_balance), 'Running passbook balance', '◌', 'bg-blue-50 text-blue-700')}</div>
        ${panel('Date-wise passbook', 'Credits increase the balance; payments reduce it', renderTable([{label:'Date & time'},{label:'Entry'},{label:'Credit / payment',right:true},{label:'Balance after entry',right:true}], rows, 'No ledger transactions for this customer.', '760px'))}`;
      return;
    }
    const balanceFilter = ledgerParams.get('balance') || (ledgerParams.get('pending_only') === '1' ? 'pending' : 'all');
    const data = await getJson(`/api/records/${SHOP_ID}/ledger?balance_filter=${encodeURIComponent(balanceFilter)}`);
    const totalCredit = data.rows.reduce((sum, row) => sum + Number(row.total_credit), 0);
    const totalPaid = data.rows.reduce((sum, row) => sum + Number(row.amount_paid), 0);
    const rows = data.rows.map((customer) => `<tr data-customer-row="${customer.party_id}" class="cursor-pointer transition hover:bg-leaf-50/60"><td class="px-4 py-3"><a data-nav href="/ledger?customer_id=${customer.party_id}" class="font-bold text-slate-800 hover:text-leaf-700">${escapeHtml(customer.customer_name)}</a></td><td class="px-4 py-3 text-slate-500">${escapeHtml(customer.phone || 'Not added')}</td><td class="px-4 py-3 text-right tabular-nums text-slate-600">${money(customer.total_credit)}</td><td class="px-4 py-3 text-right tabular-nums text-slate-600">${money(customer.amount_paid)}</td><td class="px-4 py-3 text-right font-extrabold tabular-nums ${customer.remaining_balance > 0 ? 'text-amber-700' : 'text-emerald-700'}">${money(customer.remaining_balance)}</td><td class="px-4 py-3 text-right text-xs font-bold text-leaf-700">Open passbook →</td></tr>`);
    const filterChips = `<div class="flex gap-1">${[['All','all'],['Pending Only','pending'],['Cleared','cleared']].map(([label,value]) => `<a data-nav href="/ledger${value === 'all' ? '' : `?balance=${value}`}" class="filter-pill ${balanceFilter === value ? 'filter-active' : ''}">${label}</a>`).join('')}</div>`;
    content.innerHTML = `${pageHeader('Customer accounts', balanceFilter === 'pending' ? 'Pending customer udhaar' : balanceFilter === 'cleared' ? 'Cleared customer accounts' : 'Customer ledger · Udhaar', balanceFilter === 'pending' ? 'Customers with a remaining balance, with passbooks available.' : balanceFilter === 'cleared' ? 'Customers whose recorded balance is zero or below.' : 'Track credit given, payments received and each customer balance.')}
      <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Customers', data.rows.length.toLocaleString('en-IN'), 'Active customer accounts', '♙', 'bg-blue-50 text-blue-700')}${metricCard('Credit given', money(totalCredit), 'Across all customers', '↗', 'bg-amber-50 text-amber-700')}${metricCard('Payments received', money(totalPaid), 'Across all customers', '✓', 'bg-emerald-50 text-emerald-700')}</div>
      ${panel('Customer balances', 'Select a customer to open their transaction history', renderTable([{label:'Customer'},{label:'Phone'},{label:'Total udhaar',right:true},{label:'Total paid',right:true},{label:'Remaining balance',right:true},{label:''}], rows, 'No customers found.', '900px'), filterChips)}`;
  }

  function itemsLabel(items) {
    if (!Array.isArray(items)) return String(items || '—');
    return items.map((item) => typeof item === 'string' ? item : (item.name || item.item || JSON.stringify(item))).join(', ') || '—';
  }

  async function renderWholesalers() {
    const params = new URLSearchParams(window.location.search);
    const wholesalerId = params.get('wholesaler_id');
    if (wholesalerId) {
      const data = await getJson(`/api/records/${SHOP_ID}/wholesalers/${encodeURIComponent(wholesalerId)}`);
      const billRows = data.purchases.map((bill) => {
        const itemRows = (Array.isArray(bill.items) ? bill.items : []).map((item) => {
          const name = typeof item === 'string' ? item : (item.name || item.item || 'Item');
          const quantity = typeof item === 'string' ? '—' : (item.quantity ?? item.qty ?? item.count ?? '—');
          const unitPrice = typeof item === 'string' ? null : (item.unit_price ?? item.price ?? item.rate ?? null);
          const lineTotal = typeof item === 'string' ? null : (item.line_total ?? item.total ?? item.amount ?? null);
          return `<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-slate-100 py-1.5 last:border-0"><span class="font-semibold text-slate-800">${escapeHtml(name)}</span><span class="text-[11px] text-slate-500">Qty ${escapeHtml(quantity)} · Rate ${unitPrice == null ? '—' : money(unitPrice)}${lineTotal == null ? '' : ` · Item total ${money(lineTotal)}`}</span></div>`;
        }).join('') || '<span class="text-xs text-slate-400">No item details in this bill.</span>';
        return `<tr><td class="whitespace-nowrap px-4 py-4 text-xs text-slate-600">${formatTime(bill.created_at)}<span class="mt-1 block font-mono text-[10px] text-slate-400">Bill #${bill.id}</span></td><td class="min-w-[330px] px-4 py-3"><div class="divide-y divide-slate-100">${itemRows}</div></td><td class="whitespace-nowrap px-4 py-4 text-right font-bold tabular-nums">${money(bill.total_bill)}</td><td class="whitespace-nowrap px-4 py-4 text-right tabular-nums">${money(bill.paid_amount)}</td><td class="whitespace-nowrap px-4 py-4 text-right font-extrabold tabular-nums text-amber-700">${money(bill.pending_due)}</td></tr>`;
      });
      content.innerHTML = `${pageHeader('Supplier passbook', escapeHtml(data.wholesaler_name), `Phone: ${escapeHtml(data.phone || 'Not added')} · Address: ${escapeHtml(data.shop_address || 'Not added')}`, '<a data-nav href="/wholesalers" class="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-600">← Back to Wholesalers</a>')}
        <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Total purchased', money(data.total_billed), 'All purchase bills', '↗', 'bg-blue-50 text-blue-700')}${metricCard('Total paid', money(data.total_paid), 'Payments made', '✓', 'bg-emerald-50 text-emerald-700')}${metricCard('Pending due', money(data.pending_due), 'Outstanding supplier balance', '◌', 'bg-amber-50 text-amber-700')}</div>
        ${panel('Purchase bill passbook', 'Every bill with its recorded item quantities and prices', renderTable([{label:'Date / bill'},{label:'Items · quantity · unit price'},{label:'Bill total',right:true},{label:'Paid',right:true},{label:'Pending due',right:true}], billRows, 'No purchase bills for this wholesaler.', '1050px'))}`;
      return;
    }

    const data = await getJson(`/api/records/${SHOP_ID}/wholesalers`);
    const totalBilled = data.rows.reduce((sum, row) => sum + Number(row.total_billed), 0);
    const totalPaid = data.rows.reduce((sum, row) => sum + Number(row.total_paid), 0);
    const totalDue = data.rows.reduce((sum, row) => sum + Number(row.pending_due), 0);
    const rows = data.rows.map((wholesaler) => `<tr data-wholesaler-row="${wholesaler.party_id}" class="cursor-pointer transition hover:bg-leaf-50/60"><td class="px-4 py-3"><a data-nav href="/wholesalers?wholesaler_id=${wholesaler.party_id}" class="font-bold text-slate-800 hover:text-leaf-700">${escapeHtml(wholesaler.wholesaler_name)}</a></td><td class="px-4 py-3 text-slate-500">${escapeHtml(wholesaler.phone || 'Not added')}</td><td class="px-4 py-3 text-slate-500">${escapeHtml(wholesaler.shop_address || 'Not added')}</td><td class="px-4 py-3 text-right tabular-nums">${money(wholesaler.total_billed)}</td><td class="px-4 py-3 text-right tabular-nums">${money(wholesaler.total_paid)}</td><td class="px-4 py-3 text-right font-extrabold tabular-nums text-amber-700">${money(wholesaler.pending_due)}</td><td class="px-4 py-3 text-right text-xs font-bold text-leaf-700">Bills →</td></tr>`);
    content.innerHTML = `${pageHeader('Stock & suppliers', 'Wholesalers', 'Supplier accounts, total bills, payments and pending dues.')}
      <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Wholesalers', data.rows.length.toLocaleString('en-IN'), 'Supplier accounts', '♙', 'bg-blue-50 text-blue-700')}${metricCard('Total billed', money(totalBilled), 'Across all suppliers', '↗', 'bg-violet-50 text-violet-700')}${metricCard('Pending due', money(totalDue), `Paid ${money(totalPaid)} in total`, '◌', 'bg-amber-50 text-amber-700')}</div>
      ${panel('Wholesaler accounts', 'Select a supplier to open every bill and item detail', renderTable([{label:'Wholesaler'},{label:'Phone'},{label:'Shop address'},{label:'Total billed',right:true},{label:'Total paid',right:true},{label:'Pending due',right:true},{label:''}], rows, 'No wholesalers found.', '1050px'))}`;
  }

  async function renderSpending() {
    const params = new URLSearchParams(window.location.search);
    const dateFrom = params.get('date_from');
    const dateTo = params.get('date_to');
    if (!dateFrom || !dateTo) { navigate('/expenses', true); return; }
    const query = new URLSearchParams({ date_from: dateFrom, date_to: dateTo });
    const data = await getJson(`/api/records/${SHOP_ID}/spending?${query}`);
    const entries = [
      ...data.expenses.map((row) => ({ created_at: row.created_at, label: row.category, details: row.notes || 'Shop expense', amount: row.amount, kind: 'Expense', tint: 'bg-orange-50 text-orange-700' })),
      ...data.purchases.map((row) => {
        const items = Array.isArray(row.items) ? row.items.map((item) => typeof item === 'string' ? item : `${item.name || item.item || 'Item'} × ${item.quantity ?? item.qty ?? '—'}`).join(', ') : '';
        return { created_at: row.created_at, label: row.wholesaler_name, details: `${items || 'Purchase bill'} · Paid ${money(row.paid_amount)} · Due ${money(row.pending_due)}`, amount: row.total_bill, kind: 'Purchase', tint: 'bg-blue-50 text-blue-700' };
      }),
    ].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
    const rows = entries.map((entry) => `<tr><td class="px-4 py-3"><span class="rounded-full px-2 py-1 text-[10px] font-bold ${entry.tint}">${entry.kind}</span></td><td class="whitespace-nowrap px-4 py-3 text-xs text-slate-500">${formatTime(entry.created_at)}</td><td class="px-4 py-3"><p class="font-bold text-slate-800">${escapeHtml(entry.label)}</p><p class="mt-1 text-xs text-slate-500">${escapeHtml(entry.details)}</p></td><td class="whitespace-nowrap px-4 py-3 text-right font-extrabold tabular-nums">${money(entry.amount)}</td></tr>`);
    const rangeLabel = `${formatDate(dateFrom)} – ${formatDate(dateTo)}`;
    content.innerHTML = `${pageHeader('Period records', 'Spending breakdown', `Shop expenses and wholesaler purchases · ${rangeLabel}`, '<a data-nav href="/dashboard" class="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-600">← Dashboard</a>')}
      <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Total spending', money(data.total_spending), rangeLabel, '↘', 'bg-orange-50 text-orange-700')}${metricCard('Shop expenses', money(data.expense_total), `${data.expenses.length} records`, '▤', 'bg-amber-50 text-amber-700')}${metricCard('Wholesaler purchases', money(data.purchase_total), `${data.purchases.length} bills`, '▣', 'bg-blue-50 text-blue-700')}</div>
      ${panel('All spending records', 'Newest records first · bill totals include unpaid portions', renderTable([{label:'Type'},{label:'Date'},{label:'Description'},{label:'Amount',right:true}], rows, 'No expenses or purchases in this period.', '780px'))}`;
  }

  async function renderExpenses() {
    const params = new URLSearchParams(window.location.search);
    const category = params.get('category') || '';
    const offset = Number(params.get('offset')) || 0;
    const query = new URLSearchParams({ limit: '50', offset: String(offset) });
    if (category) query.set('category', category);
    const data = await getJson(`/api/records/${SHOP_ID}/expenses?${query}`);
    const pageTotal = data.rows.reduce((sum, row) => sum + Number(row.amount), 0);
    const filter = (label, value) => `<a data-nav href="/expenses${value ? `?category=${encodeURIComponent(value)}` : ''}" class="filter-pill ${category === value ? 'filter-active' : ''}">${label}</a>`;
    const rows = data.rows.map((expense) => `<tr><td class="px-4 py-3"><span class="rounded-full bg-orange-50 px-2.5 py-1 text-[10px] font-bold text-orange-700">${escapeHtml(expense.category)}</span></td><td class="px-4 py-3 text-slate-600">${escapeHtml(expense.notes || '—')}</td><td class="px-4 py-3 text-right font-extrabold tabular-nums">${money(expense.amount)}</td><td class="whitespace-nowrap px-4 py-3 text-xs text-slate-500">${formatDate(expense.created_at)}</td></tr>`);
    const defaultCategories = ['Electricity', 'Rent', 'Transport', 'Misc'];
    const categories = [...new Set([...defaultCategories, ...(data.categories || [])])];
    content.innerHTML = `${pageHeader('Shop costs', 'Shop expenses', 'Review rent, electricity, transport and other day-to-day expenses.')}
      <div class="mb-5 grid gap-3 sm:grid-cols-3">${metricCard('Records', data.total.toLocaleString('en-IN'), category ? `Filtered: ${escapeHtml(category)}` : 'All expense categories', '▤', 'bg-blue-50 text-blue-700')}${metricCard('Visible total', money(pageTotal), 'For current filter and page', '↘', 'bg-orange-50 text-orange-700')}${metricCard('Categories', data.categories.length.toLocaleString('en-IN'), 'Used in recorded expenses', '▦', 'bg-violet-50 text-violet-700')}</div>
      ${panel('Expense register', 'Newest entries first', `${renderTable([{label:'Category'},{label:'Notes'},{label:'Amount',right:true},{label:'Date'}], rows, 'No expenses recorded for this category.', '660px')}${pagination(data.total, offset, data.limit, 'expenses')}`, `<div class="flex max-w-full gap-1 overflow-x-auto">${filter('All','')}${categories.map((value) => filter(value, value)).join('')}</div>`)}
      <p class="mt-3 text-[10px] text-slate-400">Common categories include electricity, rent, transport and miscellaneous costs.</p>`;
    registerPagination();
  }

  function renderVoiceHome() {
    content.innerHTML = `<section class="mx-auto flex min-h-[calc(100vh-230px)] max-w-4xl flex-col items-center justify-center py-7 text-center sm:py-10">
      <div class="mb-3 inline-flex items-center gap-2 rounded-full border border-leaf-100 bg-leaf-50 px-3 py-1.5 text-[10px] font-extrabold uppercase tracking-[.17em] text-leaf-700"><span class="h-1.5 w-1.5 rounded-full bg-emerald-500"></span>Your voice-first shop assistant</div>
      <h1 class="display text-3xl font-extrabold tracking-[-.04em] text-slate-900 sm:text-5xl">Namaste! <span class="text-leaf-700">Boliye.</span></h1>
      <p class="mt-3 max-w-lg text-sm leading-6 text-slate-500 sm:text-base">Sales, udhaar, suppliers and shop expenses — just say what you need.</p>
      <button id="home-mic-button" type="button" class="home-mic-ring mt-8 grid h-36 w-36 place-items-center rounded-full bg-leaf-700 text-white transition hover:scale-[1.035] hover:bg-leaf-600 focus:outline-none focus:ring-8 focus:ring-leaf-100 sm:mt-10 sm:h-44 sm:w-44" aria-label="Start speaking">
        <svg viewBox="0 0 24 24" class="h-14 w-14 sm:h-16 sm:w-16" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"></rect><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-4 0h8"></path></svg>
      </button>
      <p id="home-mic-status" class="mt-5 text-sm font-bold text-slate-700">Tap the microphone and speak in Hindi</p>
      <div class="mt-7 grid w-full gap-3 text-left sm:grid-cols-2">
        <article class="rounded-2xl border border-slate-200 bg-white p-4 shadow-soft"><p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Live transcript</p><p id="home-transcript" class="mt-2 min-h-6 text-sm leading-6 text-slate-700">Your words will appear here as you speak.</p></article>
        <article id="home-reply-card" class="rounded-2xl border border-leaf-100 bg-leaf-50/70 p-4 shadow-soft"><div class="flex items-center justify-between gap-2"><p class="text-[10px] font-extrabold uppercase tracking-wider text-leaf-700">Kirana Voice · spoken reply</p><span id="home-reply-state" class="rounded-full bg-white px-2 py-1 text-[9px] font-bold text-slate-500">Ready</span></div><p id="home-reply-text" class="mt-2 min-h-6 text-sm leading-6 text-slate-700">Aapka assistant yahin jawaab dega.</p></article>
      </div>
      <form id="home-chat-form" class="mt-6 flex w-full max-w-2xl gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-soft">
        <label class="sr-only" for="home-chat-input">Type a message</label>
        <input id="home-chat-input" type="text" autocomplete="off" placeholder="Type your message…" class="min-w-0 flex-1 rounded-xl px-3 py-2.5 text-sm outline-none placeholder:text-slate-400 focus:ring-2 focus:ring-leaf-100" />
        <button id="home-send-button" type="submit" class="rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-bold text-white hover:bg-leaf-700">Send</button>
      </form>
      <section class="mt-6 w-full max-w-2xl rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm">
        <div class="flex items-center justify-between gap-2"><h2 class="text-xs font-extrabold text-slate-700">Recent conversation</h2><a data-nav href="/history" class="text-[11px] font-bold text-leaf-700 hover:underline">View conversation history →</a></div>
        <div id="conversation-preview" class="mt-3 space-y-2"></div>
      </section>
      <div class="mt-8 w-full">
        <p class="mb-3 text-[10px] font-extrabold uppercase tracking-[.16em] text-slate-400">Try saying</p>
        <div class="flex flex-wrap justify-center gap-2">${[
          'Aaj ki bikri 2,500 rupaye cash',
          'Ramesh Sharma ka udhaar kitna hai?',
          'Is hafte ka kharcha batao',
        ].map((command) => `<button data-voice-command="${escapeHtml(command)}" class="quick-chip rounded-full border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-600 shadow-sm transition hover:border-leaf-200 hover:bg-leaf-50 hover:text-leaf-700">${escapeHtml(command)}</button>`).join('')}</div>
      </div>
      <details class="mt-7 w-full max-w-2xl rounded-2xl border border-slate-200 bg-white text-left shadow-sm">
        <summary class="cursor-pointer list-none px-4 py-3 text-xs font-bold text-slate-600">Agent Debug JSON <span id="home-debug-redis" class="ml-2 font-medium text-slate-400">Checking session…</span><span id="home-debug-tts" class="ml-2 font-medium text-slate-400">TTS pending</span></summary>
        <pre id="home-debug-action" class="scrollbar-thin max-h-48 overflow-auto border-t border-slate-100 bg-slate-950 p-4 text-[10px] leading-5 text-emerald-200">No agent action yet</pre>
      </details>
    </section>`;
    $('home-mic-button').addEventListener('click', toggleMicrophone);
    $('home-chat-form').addEventListener('submit', (event) => { event.preventDefault(); if (isListening && recognition) recognition.stop(); sendMessage($('home-chat-input').value); });
    renderConversationPreview();
    if (!SpeechRecognition) {
      $('home-mic-button').disabled = true;
      $('home-mic-button').classList.add('cursor-not-allowed', 'opacity-50');
      $('home-mic-status').textContent = 'Voice input is unavailable in this browser';
    }
    content.querySelectorAll('[data-voice-command]').forEach((button) => button.addEventListener('click', () => sendMessage(button.dataset.voiceCommand)));
  }

  function readConversationHistory() {
    try {
      const saved = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
      return Array.isArray(saved) ? saved : [];
    } catch (_) { return []; }
  }

  function renderConversationPreview() {
    const target = $('conversation-preview');
    if (!target) return;
    const entries = readConversationHistory().slice(-4);
    target.innerHTML = entries.length ? entries.map((entry) => `<div class="flex gap-2 text-xs ${entry.role === 'user' ? 'justify-end' : 'justify-start'}"><p class="max-w-[90%] rounded-xl px-3 py-2 leading-5 ${entry.role === 'user' ? 'bg-leaf-700 text-white' : 'bg-slate-100 text-slate-700'}">${escapeHtml(entry.text)}</p></div>`).join('') : '<p class="text-xs text-slate-400">Your recent messages will appear here.</p>';
  }

  function renderHistory() {
    const entries = readConversationHistory();
    const rows = entries.slice().reverse().map((entry) => `<article class="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"><div class="flex flex-wrap items-center justify-between gap-2"><span class="text-[10px] font-extrabold uppercase tracking-wider ${entry.role === 'user' ? 'text-leaf-700' : 'text-slate-500'}">${entry.role === 'user' ? 'You' : 'Kirana Voice'}</span><time class="text-[10px] text-slate-400">${escapeHtml(formatTime(entry.created_at || ''))}</time></div><p class="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">${escapeHtml(entry.text)}</p>${entry.action ? `<p class="mt-2 text-[10px] text-slate-400">Action: ${escapeHtml(entry.action)}${entry.target_table ? ` · ${escapeHtml(entry.target_table)}` : ''}</p>` : ''}</article>`);
    content.innerHTML = `${pageHeader('Voice assistant', 'Conversation history', 'Messages from this browser, newest first.', '<a data-nav href="/" class="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-600">← Voice Home</a>')}<div class="mx-auto max-w-3xl space-y-3">${rows.length ? rows.join('') : '<div class="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-400">No conversation history yet. Start by speaking or typing on Voice Home.</div>'}</div>`;
  }

  function setActiveNavigation(page) {
    document.querySelectorAll('[data-page]').forEach((link) => {
      const active = link.dataset.page === page;
      link.classList.toggle('nav-active', active);
      link.setAttribute('aria-current', active ? 'page' : 'false');
    });
  }

  function showPageError(error) {
    content.innerHTML = `<section class="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-700"><h1 class="font-bold">This page could not load</h1><p class="mt-1 text-xs">${escapeHtml(error?.message || 'Please refresh and try again.')}</p></section>`;
  }

  async function renderPage() {
    if (salesChart) { salesChart.destroy(); salesChart = null; }
    if (spendingChart) { spendingChart.destroy(); spendingChart = null; }
    let page = window.location.pathname.replace(/\/$/, '') || '/';
    const pageByPath = { '/': 'voice', '/dashboard': 'dashboard', '/sales': 'sales', '/ledger': 'ledger', '/wholesalers': 'wholesalers', '/expenses': 'expenses', '/spending': 'spending', '/history': 'history' };
    const activePage = pageByPath[page] || 'voice';
    if (!pageByPath[page]) { window.history.replaceState({}, '', '/'); page = '/'; }
    setActiveNavigation(activePage);
    try {
      if (activePage === 'voice') renderVoiceHome();
      else if (activePage === 'dashboard') await renderDashboard();
      else if (activePage === 'sales') await renderSales();
      else if (activePage === 'ledger') await renderLedger();
      else if (activePage === 'wholesalers') await renderWholesalers();
      else if (activePage === 'spending') await renderSpending();
      else if (activePage === 'history') renderHistory();
      else await renderExpenses();
      document.title = `${({voice:'Voice Home',dashboard:'Dashboard',sales:'Daily Sales',ledger:'Customer Ledger',wholesalers:'Wholesalers',expenses:'Shop Expenses',spending:'Spending Breakdown',history:'Conversation History'})[activePage]} · Kirana Voice`;
    } catch (error) { showPageError(error); }
  }

  function navigate(url, replace = false) {
    if (replace) window.history.replaceState({}, '', url);
    else window.history.pushState({}, '', url);
    renderPage();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function appendMessage(role, text, metadata = {}) {
    const entries = readConversationHistory();
    entries.push({ role, text, created_at: new Date().toISOString(), ...metadata });
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(entries.slice(-1000))); } catch (_) { /* browser storage may be full or disabled */ }
    renderConversationPreview();
  }

  function showToast(message) {
    const region = $('toast-region');
    if (!region) return;
    const toast = document.createElement('div');
    toast.className = 'toast-message';
    toast.setAttribute('role', 'status');
    toast.textContent = message;
    region.append(toast);
    window.setTimeout(() => {
      toast.classList.add('toast-leave');
      window.setTimeout(() => toast.remove(), 220);
    }, 3600);
  }

  function showSavedRecordToast(data) {
    const action = data?.debug?.raw_action || {};
    const draft = action.draft_data || action.draft || action.data || {};
    const table = data.target_table || action.target_table;
    const amount = draft.amount ?? draft.total_amount;
    if (table === 'sales' || table === 'daily_sales') {
      const mode = draft.payment_mode === 'online' || draft.payment_mode === 'upi' ? 'UPI' : draft.payment_mode === 'cash' ? 'Cash' : 'Sale';
      showToast(`✅ ${amount == null ? '' : `${money(amount)} `}${mode} added to Daily Sales`);
      return;
    }
    const labels = { expenses: 'Shop Expenses', customer_ledger: 'Customer Ledger', ledger: 'Customer Ledger', wholesalers: 'Wholesaler Purchases', wholesaler_purchases: 'Wholesaler Purchases' };
    const label = labels[table] || 'Shop Records';
    showToast(`✅ ${amount == null ? 'Record' : `${money(amount)} record`} added to ${label}`);
  }

  function setVoiceState(state, text) {
    const homeMic = $('home-mic-button');
    if (homeMic) {
      const activeVoice = state === 'listening' || state === 'speaking';
      homeMic.classList.toggle('mic-live', activeVoice);
      homeMic.classList.toggle('bg-rose-600', state === 'listening');
      homeMic.classList.toggle('bg-leaf-700', state !== 'listening');
      if ($('home-mic-status')) $('home-mic-status').textContent = text;
      if ($('home-reply-state')) $('home-reply-state').textContent = state === 'speaking' ? 'Speaking' : state === 'thinking' ? 'Thinking' : state === 'ready' ? 'Ready' : 'Listening';
    }
  }

  function updateDebug(data, ttsMode) {
    const raw = JSON.stringify(data?.debug?.raw_action ?? data ?? null, null, 2);
    const homeDebug = $('home-debug-action');
    if (homeDebug) homeDebug.textContent = raw;
    if (data?.debug?.redis_session_status) {
      const homeRedis = $('home-debug-redis');
      if (homeRedis) homeRedis.textContent = `Redis: ${data.debug.redis_session_status}`;
    }
    if (ttsMode && $('home-debug-tts')) $('home-debug-tts').textContent = ttsMode;
  }

  function browserSpeak(text) {
    return new Promise((resolve) => {
      if (!('speechSynthesis' in window)) { if ($('home-debug-tts')) $('home-debug-tts').textContent = 'Browser speech unavailable'; resolve(); return; }
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = 'hi-IN';
      utterance.rate = 0.96;
      utterance.onend = resolve;
      utterance.onerror = resolve;
      window.speechSynthesis.speak(utterance);
      if ($('home-debug-tts')) $('home-debug-tts').textContent = 'Browser window.speechSynthesis fallback';
    });
  }

  async function speakReply(text, shouldResume) {
    setVoiceState('speaking', 'Kirana Voice is replying');
    const homeReply = $('home-reply-text');
    if (homeReply) homeReply.textContent = text;
    await statusRequest;
    if (sarvamApiConfigured === false) {
      await browserSpeak(text);
    } else try {
      const response = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, language_code: 'hi-IN' }) });
      const tts = await response.json();
      if (tts.fallback || !tts.audio_base64) {
        await browserSpeak(text);
      } else {
        if ($('home-debug-tts')) $('home-debug-tts').textContent = 'Sarvam AI · Bulbul · audio/wav';
        const audio = new Audio(`data:${tts.audio_mime_type || 'audio/wav'};base64,${tts.audio_base64}`);
        await new Promise((resolve, reject) => { audio.onended = resolve; audio.onerror = reject; audio.play().catch(reject); });
      }
    } catch (_) { await browserSpeak(text); }
    if (shouldResume && recognition) window.setTimeout(startListening, 350);
    else setVoiceState('ready', recognition ? 'Tap to speak in Hindi' : 'Voice input is unavailable in this browser');
  }

  function moduleRoute(target) {
    return ({ dashboard: '/dashboard', sales: '/sales', ledger: '/ledger', wholesalers: '/wholesalers', expenses: '/expenses' })[target] || null;
  }

  async function sendMessage(rawText) {
    const text = rawText.trim();
    if (!text || isSending) return;
    isSending = true;
    if ($('home-chat-input')) $('home-chat-input').value = '';
    const homeTranscript = $('home-transcript');
    if (homeTranscript) homeTranscript.textContent = `You said: “${text}”`;
    appendMessage('user', text);
    setVoiceState('thinking', 'Understanding your request');
    try {
      const response = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ shop_id: SHOP_ID, text }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Chat service unavailable');
      const reply = data.reply_text || 'Kripya dobara batayein.';
      appendMessage('assistant', reply, { action: data.action, target_table: data.target_table });
      updateDebug(data);
      if (data.action === 'save_db' || data.action === 'answer_user') {
        if (data.action === 'save_db') showSavedRecordToast(data);
        isSending = false;
        const target = moduleRoute(data.target_table);
        if (target) navigate(target);
        else await renderPage();
      } else if (data.action === 'fetch_db' || data.debug?.did_fetch_db) {
        await renderPage();
      }
      isSending = false;
      await speakReply(reply, data.action === 'ask_user');
    } catch (error) {
      isSending = false;
      const reply = error.message || 'Connection mein dikkat hai. Kripya dobara try karein.';
      appendMessage('assistant', reply);
      updateDebug({ error: reply });
      if ($('home-debug-tts')) $('home-debug-tts').textContent = 'No reply audio';
      setVoiceState('ready', 'Tap to speak in Hindi');
    }
  }

  function startListening() {
    if (!recognition || isListening || isSending) return;
    pendingSpeech = '';
    interimSpeech = '';
    const homeTranscript = $('home-transcript');
    if (homeTranscript) homeTranscript.textContent = 'Listening for your words…';
    try { recognition.start(); } catch (_) { setVoiceState('ready', 'Mic busy — tap to try again'); }
  }

  function toggleMicrophone() {
    if (!recognition || isSending) return;
    if (isListening) recognition.stop(); else startListening();
  }

  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.lang = 'hi-IN';
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => { isListening = true; setVoiceState('listening', 'Listening — speak now'); };
    recognition.onresult = (event) => {
      interimSpeech = '';
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        if (result.isFinal) pendingSpeech += `${result[0].transcript} `;
        else interimSpeech += result[0].transcript;
      }
      const transcript = `${pendingSpeech}${interimSpeech}`.trim() || 'Listening…';
      const homeTranscript = $('home-transcript');
      if (homeTranscript) homeTranscript.textContent = transcript;
    };
    recognition.onerror = (event) => {
      if (event.error !== 'no-speech' && event.error !== 'aborted' && $('home-transcript')) $('home-transcript').textContent = 'Mic permission issue — type your message instead.';
    };
    recognition.onend = () => {
      isListening = false;
      const finalText = pendingSpeech.trim();
      pendingSpeech = '';
      interimSpeech = '';
      if (finalText && !isSending) sendMessage(finalText);
      else if (!isSending) setVoiceState('ready', 'Tap to speak in Hindi');
    };
    // The capability is displayed by the Home screen and is browser-dependent.
  } else {
    // Text entry remains available when this browser has no speech recognition.
  }

  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-nav]');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(link.getAttribute('href'));
  });
  document.addEventListener('click', (event) => {
    if (event.target.closest('a[data-nav]')) return;
    const customerRow = event.target.closest('[data-customer-row]');
    if (customerRow) { navigate(`/ledger?customer_id=${customerRow.dataset.customerRow}`); return; }
    const wholesalerRow = event.target.closest('[data-wholesaler-row]');
    if (wholesalerRow) navigate(`/wholesalers?wholesaler_id=${wholesalerRow.dataset.wholesalerRow}`);
  });
  window.addEventListener('popstate', renderPage);

  statusRequest = fetch('/status').then((response) => response.json()).then((status) => {
    sarvamApiConfigured = Boolean(status.sarvam_api_key_configured);
    const badge = (label, on, off) => `<span class="inline-flex items-center gap-1"><i class="h-1.5 w-1.5 rounded-full ${on ? 'bg-emerald-500' : 'bg-amber-500'}"></i>${label}: ${on ? on : off}</span>`;
    $('status-banner').innerHTML = [
      badge('Gemini', status.gemini_api_key_configured ? 'key set' : '', 'not set'),
      badge('Sarvam', status.sarvam_api_key_configured ? 'key set' : '', 'browser TTS'),
      badge('Redis', status.redis_session_status === 'connected' ? 'connected' : '', 'memory fallback'),
    ].join('');
    const homeRedis = $('home-debug-redis');
    if (homeRedis) homeRedis.textContent = `Redis: ${status.redis_session_status}`;
  }).catch(() => {
    $('status-banner').textContent = 'Service status unavailable';
  });

  renderPage();
})();
