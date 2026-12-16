/* =========================================================
   ตั้งชื่อตามโหราศาสตร์ไทย — frontend application
   Vanilla ES module. No build step.
   ========================================================= */

const API_BASE = window.location.protocol === 'file:' ? 'http://127.0.0.1:8000' : '';
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const WEEKDAY_IDS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const PAGE_TITLES = {
  home: 'ตั้งชื่อตามโหราศาสตร์ไทย · Thai Hora Naming',
  zodiac: 'ลักษณะแต่ละราศี · Thai Hora Naming',
  'birthday-letters': 'อักษรประจำวันเกิด · Thai Hora Naming',
  search: 'คัดกรองชื่อ · Thai Hora Naming',
  compound: 'สร้างชื่อมงคล · Thai Hora Naming',
  favorites: 'รายการโปรด · Thai Hora Naming',
  numerology: 'ตรวจเลขศาสตร์ชื่อ · Thai Hora Naming',
  sources: 'ที่มาและหลักการ · Thai Hora Naming',
  contact: 'ติดต่อเรา · Thai Hora Naming',
  privacy: 'นโยบายความเป็นส่วนตัว · Thai Hora Naming'
};

const state = {
  loaded: false,
  activeTab: 'home',
  home: null,
  zodiacs: [],
  weekdays: [],
  traits: [],
  favorites: [],
  favoriteType: 'all',
  compareVisible: false,
  favoriteCompare: { token: 0, loading: false, result: null, error: null, signature: null },
  clientId: '',
  privacyAccepted: false,
  reduceMotion: false,
  selectedWeekday: '',
  homeZodiacId: '',
  homeCurated: { real: [], nickname: [] },
  homeCuratedType: 'all',
  homeTraits: [],
  revealObserver: null,
  numberRefs: null,
  numerologyBank: null,
  zodiacNames: {},
  itemCache: new Map(),
  numerologyData: null,
  nameAnalysis: { token: 0, loading: false },
  compound: { result: null, aiResult: null, loading: false, historyNames: [], historyFronts: [] },
  search: {
    mode: 'meaning',
    traits: [],
    birthDate: '',
    birthTime: '',
    gender: 'any',
    zodiacId: '',
    strictGalkini: false,
    includeNumerology: true,
    result: null,
    aiResult: null,
    filtered: { real: [], nick: [] },
    activeResultType: 'real'
  }
};

const FALLBACK_TRAITS = [
  ['leader', 'ผู้นำ'], ['brave', 'กล้าหาญ'], ['calm', 'ใจเย็น'], ['kind', 'เมตตา'],
  ['wise', 'ปัญญา'], ['creative', 'สร้างสรรค์'], ['stable', 'มั่นคง'], ['free', 'อิสระ'],
  ['warm', 'อบอุ่น'], ['radiant', 'รุ่งโรจน์'], ['comm', 'สื่อสาร'], ['endure', 'อดทน'],
  ['gentle', 'อ่อนโยน']
];

/* ----------------------------- utilities ----------------------------- */

const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ESC_MAP[char]);
const fmt = (value) => new Intl.NumberFormat('th-TH').format(Number(value) || 0);
const symbolText = (value) => `${value || '✦'}\uFE0E`;
const RATING_LABELS = {
  very_good: 'ดีมาก',
  good: 'ดี',
  fair: 'พอใช้',
  neutral: 'กลาง ๆ',
  bad: 'ควรระวัง'
};
const ratingLabel = (value) => RATING_LABELS[value] || value || '—';

function icon(name, className = '') {
  return `<svg class="${className}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function localISO(date = new Date()) {
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return shifted.toISOString().slice(0, 10);
}

function thaiDate(dateString) {
  if (!dateString) return '';
  const date = new Date(`${dateString}T00:00:00`);
  if (Number.isNaN(date.getTime())) return dateString;
  return new Intl.DateTimeFormat('th-TH', { day: 'numeric', month: 'long', year: 'numeric' }).format(date);
}

function shortThaiDate(dateString) {
  if (!dateString) return '';
  const date = new Date(`${dateString}T00:00:00`);
  if (Number.isNaN(date.getTime())) return dateString;
  return new Intl.DateTimeFormat('th-TH', { day: 'numeric', month: 'short' }).format(date);
}

function weekdayForDate(date = new Date()) {
  return WEEKDAY_IDS[date.getDay()];
}

function debounce(fn, wait = 220) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

async function api(path, options = {}) {
  const controller = new AbortController();
  const timeout = options.timeout || 30000;
  const timer = setTimeout(() => controller.abort(), timeout);
  const headers = {
    Accept: 'application/json',
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {})
  };
  try {
    const response = await fetch(`${API_BASE}${path}`, { ...options, headers, signal: controller.signal });
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!response.ok) {
      const detail = data && typeof data === 'object' ? data.detail || data.message : data;
      const message = Array.isArray(detail)
        ? detail.map((item) => item.msg || item.message || String(item)).join(', ')
        : detail;
      throw new Error(message || `HTTP ${response.status}`);
    }
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('ระบบตอบสนองช้าเกินไป กรุณาลองอีกครั้ง');
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function toast(message, type = '') {
  const region = $('#toastRegion');
  if (!region) return;
  const item = document.createElement('div');
  item.className = `toast ${type ? `is-${type}` : ''}`;
  item.textContent = message;
  region.append(item);
  window.setTimeout(() => {
    item.style.opacity = '0';
    item.style.transform = 'translateY(8px)';
    window.setTimeout(() => item.remove(), 260);
  }, 3600);
}

function getClientId() {
  const key = 'thai-zodiac-client-id';
  try {
    let value = localStorage.getItem(key);
    if (!value) {
      value = window.crypto?.randomUUID?.() || `guest-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      localStorage.setItem(key, value);
    }
    return value;
  } catch {
    return `guest-${Date.now()}`;
  }
}

function cacheItem(item) {
  if (!item || !item.id) return item;
  state.itemCache.set(`${item.kind || 'real_name'}:${item.id}`, item);
  return item;
}

function cachedItem(kind, id) {
  return state.itemCache.get(`${kind || 'real_name'}:${id}`) || null;
}

function isFavorite(item) {
  if (!item) return false;
  return state.favorites.some((favorite) => (
    favorite.item_id === item.id ||
    (favorite.name === item.name && favorite.item_type === (item.kind || 'real_name'))
  ));
}

function favoriteFor(item) {
  if (!item) return null;
  return state.favorites.find((favorite) => (
    favorite.item_id === item.id ||
    (favorite.name === item.name && favorite.item_type === (item.kind || 'real_name'))
  )) || null;
}

/* ----------------------------- starfield ----------------------------- */

function setupStarfield() {
  const canvas = $('#starfield');
  if (!canvas) return null;
  const context = canvas.getContext('2d');
  let width = 0;
  let height = 0;
  let ratio = 1;
  let stars = [];
  let frame = 0;
  let reduced = false;
  let time = 0;
  const pointer = { x: 0, y: 0, targetX: 0, targetY: 0 };

  const makeStars = () => {
    const count = Math.min(180, Math.max(55, Math.round((width * height) / 15000)));
    stars = Array.from({ length: count }, (_, index) => ({
      x: Math.random() * width,
      y: Math.random() * height,
      r: Math.random() * 1.05 + 0.2,
      base: Math.random() * 0.38 + 0.12,
      phase: Math.random() * Math.PI * 2,
      speed: Math.random() * 0.35 + 0.12,
      z: Math.random() * 0.8 + 0.2,
      gold: index % 23 === 0
    }));
  };

  const resize = () => {
    width = window.innerWidth;
    height = window.innerHeight;
    ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    makeStars();
    if (reduced) drawStatic();
    else start();
  };

  const drawStatic = () => {
    context.clearRect(0, 0, width, height);
    for (const star of stars) drawStar(star, 0.72);
  };

  const drawStar = (star, boost = 1) => {
    const alpha = Math.max(0, Math.min(1, (star.base + Math.sin(time * star.speed + star.phase) * 0.14) * boost));
    const offsetX = (pointer.x - width / 2) * 0.004 * star.z;
    const offsetY = (pointer.y - height / 2) * 0.004 * star.z;
    context.beginPath();
    context.fillStyle = star.gold ? `rgba(178, 145, 95, ${alpha})` : `rgba(238, 231, 216, ${alpha})`;
    context.arc(star.x + offsetX, star.y + offsetY, star.r, 0, Math.PI * 2);
    context.fill();
  };

  let previous = 0;
  const loop = (now) => {
    if (reduced) return;
    const delta = Math.min(0.05, (now - previous) / 1000 || 0.016);
    previous = now;
    time += delta;
    pointer.x += (pointer.targetX - pointer.x) * 0.05;
    pointer.y += (pointer.targetY - pointer.y) * 0.05;
    context.clearRect(0, 0, width, height);
    for (const star of stars) drawStar(star);
    frame = requestAnimationFrame(loop);
  };

  const start = () => {
    cancelAnimationFrame(frame);
    if (reduced) { drawStatic(); return; }
    previous = performance.now();
    frame = requestAnimationFrame(loop);
  };

  const setReduced = (value) => {
    reduced = value;
    if (reduced) {
      cancelAnimationFrame(frame);
      drawStatic();
    } else {
      start();
    }
  };

  window.addEventListener('resize', debounce(resize, 120));
  window.addEventListener('pointermove', (event) => {
    pointer.targetX = event.clientX;
    pointer.targetY = event.clientY;
  }, { passive: true });

  resize();
  return { setReduced, resize };
}

/* ----------------------------- motion ----------------------------- */

let starfield = null;

function applyMotionState() {
  document.documentElement.classList.toggle('reduce-motion', state.reduceMotion);
  $$('#motionToggle, #footerMotion').forEach((button) => {
    button.setAttribute('aria-pressed', String(state.reduceMotion));
    button.title = state.reduceMotion ? 'เปิดการเคลื่อนไหวพื้นหลัง' : 'ลดการเคลื่อนไหวพื้นหลัง';
    if (button.id === 'footerMotion') {
      button.textContent = state.reduceMotion ? 'เปิดการเคลื่อนไหว' : 'ลดการเคลื่อนไหว';
    }
  });
  if (starfield) starfield.setReduced(state.reduceMotion);
  if (state.reduceMotion) $$('.reveal').forEach((item) => item.classList.add('is-visible'));
}

function toggleMotion() {
  state.reduceMotion = !state.reduceMotion;
  try { localStorage.setItem('thai-zodiac-reduce-motion', state.reduceMotion ? '1' : '0'); } catch { /* ignore */ }
  applyMotionState();
  toast(state.reduceMotion ? 'ลดการเคลื่อนไหวของหน้าเว็บแล้ว' : 'เปิดการเคลื่อนไหวของหน้าเว็บแล้ว');
}

/* ----------------------------- data loading ----------------------------- */

async function loadCore() {
  const [homeResult, zodiacResult, metaResult] = await Promise.allSettled([
    api('/api/home', { timeout: 20000 }),
    api('/api/zodiacs', { timeout: 20000 }),
    api('/api/meta', { timeout: 20000 })
  ]);

  if (homeResult.status === 'fulfilled') state.home = homeResult.value;
  if (zodiacResult.status === 'fulfilled') state.zodiacs = zodiacResult.value.items || [];
  else if (state.home?.zodiacs) state.zodiacs = state.home.zodiacs;

  if (metaResult.status === 'fulfilled') {
    state.traits = metaResult.value.traits || [];
    if (!state.weekdays.length) state.weekdays = metaResult.value.weekdays || [];
  }

  if (state.home?.weekdays?.length) state.weekdays = state.home.weekdays;
  if (!state.zodiacs.length) state.zodiacs = state.home?.zodiacs || [];
  if (!state.traits.length) {
    state.traits = FALLBACK_TRAITS.map(([id, label_th]) => ({ id, label_th }));
  }

  const failures = [homeResult, zodiacResult, metaResult].filter((result) => result.status === 'rejected');
  if (failures.length) {
    toast('ข้อมูลบางส่วนโหลดไม่สำเร็จ กรุณารีเฟรชอีกครั้ง', 'error');
  }

  renderHome();
  renderZodiacPage();
  renderTraitChips();
  populateSelects();
  setSearchMode(state.search.mode);
  setGender(state.search.gender);
  renderQuickQueries();
  renderSources();
  renderPrivacyState();
}

function renderSources() {
  const container = $('#sourcesList');
  if (!container) return;
  const sources = state.home?.sources || [];
  if (!sources.length) {
    container.innerHTML = '<p>ไม่พบรายการอ้างอิงในข้อมูลที่โหลด</p>';
    return;
  }
  container.innerHTML = `<h3>แหล่งอ้างอิงที่มีระบุในระบบ</h3><ul>${sources.map((source) => {
    const label = esc(source.label || source.name || 'ไม่ระบุชื่อแหล่ง');
    return `<li>${source.url ? `<a href="${esc(source.url)}" target="_blank" rel="noopener">${label}</a>` : label}</li>`;
  }).join('')}</ul><p class="field-note">รายการนี้แสดงเฉพาะแหล่งอ้างอิงที่มีอยู่ในไฟล์ข้อมูล ไม่ได้เพิ่มแหล่งอ้างอิงใหม่</p>`;
}

function renderPrivacyState() {
  const notice = $('#privacyNotice');
  if (!notice) return;
  notice.hidden = state.privacyAccepted;
}

function acceptPrivacy() {
  try { localStorage.setItem('namdara-privacy-ack', '1'); } catch { /* ignore */ }
  state.privacyAccepted = true;
  renderPrivacyState();
  toast('รับทราบนโยบายความเป็นส่วนตัวแล้ว');
}

async function deleteMyData() {
  confirmModal(
    'ลบข้อมูลของฉัน',
    'รายการโปรดทั้งหมดและรหัสผู้ใช้ในเบราว์เซอร์นี้จะถูกลบ ไม่สามารถกู้คืนได้',
    'ลบข้อมูลทั้งหมด',
    async () => {
      try {
        await api('/api/favorites', {
          method: 'DELETE',
          headers: { 'X-Client-Id': state.clientId }
        });
        try {
          localStorage.removeItem('thai-zodiac-client-id');
          localStorage.removeItem('namdara-privacy-ack');
        } catch { /* ignore */ }
        state.clientId = getClientId();
        state.privacyAccepted = false;
        state.favorites = [];
        updateFavoriteBadge();
        renderFavorites();
        renderPrivacyState();
        toast('ลบข้อมูลในเบราว์เซอร์และรายการโปรดแล้ว');
        window.setTimeout(() => window.location.reload(), 700);
      } catch (error) {
        toast(error.message || 'ลบข้อมูลไม่สำเร็จ', 'error');
      }
    }
  );
}

async function loadFavorites() {
  try {
    const data = await api('/api/favorites', {
      headers: { 'X-Client-Id': state.clientId }
    });
    state.favorites = data.items || [];
  } catch {
    state.favorites = [];
  }
  updateFavoriteBadge();
  refreshHomeFavoriteButtons();
  renderFavorites();
}

/* ----------------------------- home ----------------------------- */

const ZODIAC_GLYPHS = {
  aries: '<path d="M16 28V12M16 12C16 7.6 13.2 4 9 4S3 7 3 10.5 5.5 15 8.5 15M16 12c0-4.4 2.8-8 7-8s6 3 6 6.5-2.5 4.5-5.5 4.5"/>',
  taurus: '<path d="M4 5c2.5 6 6.5 8 12 8s9.5-2 12-8"/><circle cx="16" cy="20" r="7"/>',
  gemini: '<path d="M5 5h22M5 27h22M10 5v22M22 5v22"/>',
  cancer: '<path d="M27 9.5a5 5 0 1 0-5 8.5c4.5 0 6.5 2 6.5 4.5M5 22.5a5 5 0 1 0 5-8.5c-4.5 0-6.5-2-6.5-4.5"/>',
  leo: '<circle cx="8" cy="23" r="4.5"/><path d="M12.5 23c3.5 0 4.5-4 4.5-7 0-4 2.5-7 6-7 3 0 5 2 5 5 0 5-6 8-10 11.5"/>',
  virgo: '<path d="M4 7v16M4 12c0-3 2-5.5 5-5.5s5 2.5 5 5.5v6M14 12c0-3 2-5.5 5-5.5s5 2.5 5 5.5v7c0 3.5 1.5 6 4 6 2 0 2.5-1.5 2.5-3.5 0-4-5-4.5-5-8"/>',
  libra: '<path d="M4 26h24M8.5 26c0-5.5 3-9 7.5-9s7.5 3.5 7.5 9M9 8.5h14"/>',
  scorpio: '<path d="M4 7v15M4 12c0-3 2-5.5 5-5.5s5 2.5 5 5.5v10M14 12c0-3 2-5.5 5-5.5s5 2.5 5 5.5v9c0 2 1.5 3 3 3h2M25 20l4 4-4 4"/>',
  sagittarius: '<path d="M5 27L27 5M14 5h13v13M20 12l-6 6M7 18l7 7"/>',
  capricorn: '<path d="M4 6c0 8 2.5 17 6.5 17s4-17 8-17 4 17 8 17c2 0 3.5-2 3.5-5 0-2.5-1.5-4-3-4"/>',
  aquarius: '<path d="M3 13l4-4 4 4 4-4 4 4 4-4 4 4M3 22l4-4 4 4 4-4 4 4 4-4 4 4"/>',
  pisces: '<path d="M8 3c5 8 5 18 0 26M24 3c-5 8-5 18 0 26M11 16h10"/>'
};

const HOME_ACCENTS = {
  aries: '#C08B7A',
  taurus: '#8E9783',
  gemini: '#B9A78F',
  cancer: '#9FA9A3',
  leo: '#B98A55',
  virgo: '#A89B84',
  libra: '#C9A9A3',
  scorpio: '#8D6E63',
  sagittarius: '#B08968',
  capricorn: '#7F7A6E',
  aquarius: '#8B9DA3',
  pisces: '#A79AA5'
};

function zodiacIcon(zodiac, className = 'zodiac-line-icon') {
  return `<svg class="${className}" viewBox="0 0 32 32" aria-hidden="true">${ZODIAC_GLYPHS[zodiac.id] || ''}</svg>`;
}

function currentHomeZodiac() {
  return state.zodiacs.find((zodiac) => zodiac.id === state.homeZodiacId) || state.zodiacs[0] || null;
}

function renderHome() {
  if (state.zodiacs.length && !state.zodiacs.some((zodiac) => zodiac.id === state.homeZodiacId)) {
    state.homeZodiacId = state.zodiacs[0].id;
  }
  renderHomeZodiacGrid();
  renderHomeZodiacFeature();
  renderHomeTraitChips();
  syncHomeCuratedTabs();
  loadHomeCurated();
  setupReveal();
}

function renderHomeZodiacGrid() {
  const container = $('#homeZodiacGrid');
  if (!container) return;
  if (!state.zodiacs.length) {
    container.innerHTML = Array.from({ length: 6 }, () => '<div class="zodiac-rail-item is-loading"><span class="skeleton skeleton-line"></span></div>').join('');
    return;
  }
  container.innerHTML = state.zodiacs.map((zodiac, index) => `
    <button class="zodiac-rail-item ${zodiac.id === state.homeZodiacId ? 'is-active' : ''}" type="button" role="tab" aria-selected="${zodiac.id === state.homeZodiacId}" data-home-zodiac="${zodiac.id}">
      <span class="rail-index">${String(index + 1).padStart(2, '0')}</span>
      ${zodiacIcon(zodiac)}
      <span class="rail-name">${esc(zodiac.name_th)}</span>
      <span class="rail-en">${esc(zodiac.name_en)}</span>
    </button>
  `).join('');
}

function syncHomeZodiacSelection() {
  $$('#homeZodiacGrid [data-home-zodiac]').forEach((button) => {
    const active = button.dataset.homeZodiac === state.homeZodiacId;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
  $$('#wheelRotator [data-home-zodiac]').forEach((button) => {
    const active = button.dataset.homeZodiac === state.homeZodiacId;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
  });
}

function selectHomeZodiac(zodiacId) {
  if (!zodiacId || zodiacId === state.homeZodiacId) return;
  state.homeZodiacId = zodiacId;
  syncHomeZodiacSelection();
  renderHomeZodiacFeature();
  loadHomeCurated();
  const rail = $('#homeZodiacGrid');
  const active = rail?.querySelector('.is-active');
  if (rail && active) {
    rail.scrollTo({
      left: active.offsetLeft - rail.clientWidth / 2 + active.offsetWidth / 2,
      behavior: state.reduceMotion ? 'auto' : 'smooth'
    });
  }
}

function renderHomeZodiacFeature() {
  const zodiac = currentHomeZodiac();
  if (!zodiac) return;
  const detail = zodiac.detail || {};
  const accent = HOME_ACCENTS[zodiac.id] || '#C9A9A3';
  const index = state.zodiacs.findIndex((item) => item.id === zodiac.id);
  const feature = $('#homeZodiacFeature');
  if (feature) {
    feature.style.setProperty('--accent', accent);
    feature.classList.toggle('is-flipped', index % 2 === 1);
  }

  const content = $('#homeZodiacContent');
  if (content) {
    content.innerHTML = `
      <p class="feature-kicker"><span class="accent-dot" aria-hidden="true"></span>ราศีที่ ${String(index + 1).padStart(2, '0')} · ${esc(zodiac.name_en)}</p>
      <h2 class="feature-title">ราศี${esc(zodiac.name_th)}</h2>
      <p class="feature-tagline">${esc(detail.tagline || '')}</p>
      <p class="feature-overview">${esc(detail.overview || '')}</p>
      ${(detail.keywords || []).length ? `<div class="feature-keywords">${detail.keywords.slice(0, 3).map((keyword) => `<span>${esc(keyword)}</span>`).join('')}</div>` : ''}
      <div class="feature-meta">
        <div><span>จุดแข็ง</span><p>${(detail.strengths || []).slice(0, 2).map(esc).join(' · ') || '—'}</p></div>
        <div><span>ช่วงวันที่</span><p>${esc(zodiac.dates?.label || '')}</p></div>
      </div>
      <div class="feature-actions">
        <button class="btn btn-primary" type="button" data-zodiac="${esc(zodiac.id)}">อ่านลักษณะราศี</button>
        <button class="link-btn" type="button" data-action="zodiac-search" data-zodiac-id="${esc(zodiac.id)}">คัดกรองชื่อในราศีนี้ ${icon('arrow-right')}</button>
      </div>
    `;
  }

  renderZodiacWheel();
  syncHomeZodiacSelection();

  const curatedHeading = $('#homeCuratedZodiac');
  if (curatedHeading) curatedHeading.textContent = `สำหรับราศี${zodiac.name_th}`;
  const curatedLink = $('#homeCuratedDetailLink');
  if (curatedLink) {
    curatedLink.dataset.zodiac = zodiac.id;
    curatedLink.setAttribute('href', `#zodiac/${zodiac.id}`);
  }

  const glyph = $('#wheelCenter .wheel-center-glyph');
  if (glyph) glyph.innerHTML = zodiacIcon(zodiac, 'wheel-center-icon');
  const name = $('#wheelCenter .wheel-center-name');
  if (name) name.textContent = zodiac.name_th;
  const date = $('#wheelCenter .wheel-center-date');
  if (date) date.textContent = zodiac.dates?.label || '';
}

function renderZodiacWheel() {
  const lines = $('#wheelLines');
  if (lines && !lines.dataset.ready) {
    const ticks = [];
    for (let i = 0; i < 60; i += 1) {
      const angle = ((i * 6) - 90) * (Math.PI / 180);
      const major = i % 5 === 0;
      const outer = 194;
      const inner = major ? 182 : 188;
      ticks.push(`<line x1="${(200 + Math.cos(angle) * inner).toFixed(1)}" y1="${(200 + Math.sin(angle) * inner).toFixed(1)}" x2="${(200 + Math.cos(angle) * outer).toFixed(1)}" y2="${(200 + Math.sin(angle) * outer).toFixed(1)}" />`);
    }
    lines.innerHTML = `
      <circle cx="200" cy="200" r="196"></circle>
      <circle cx="200" cy="200" r="160"></circle>
      <circle cx="200" cy="200" r="98"></circle>
      ${ticks.join('')}
    `;
    lines.dataset.ready = '1';
  }

  const rotator = $('#wheelRotator');
  if (rotator && !rotator.dataset.ready) {
    rotator.innerHTML = state.zodiacs.map((zodiac, index) => {
      const angle = ((index * 30) - 90) * (Math.PI / 180);
      const left = (50 + Math.cos(angle) * 39).toFixed(2);
      const top = (50 + Math.sin(angle) * 39).toFixed(2);
      return `<button class="wheel-sign" type="button" data-home-zodiac="${zodiac.id}" style="left:${left}%;top:${top}%" aria-label="ราศี${esc(zodiac.name_th)}" aria-pressed="false">
        <span class="wheel-sign-inner">${zodiacIcon(zodiac, 'wheel-sign-icon')}</span>
      </button>`;
    }).join('');
    rotator.dataset.ready = '1';
  }
}

let homeCuratedRequest = 0;

function syncHomeCuratedTabs() {
  $$('#homeCuratedTabs button').forEach((button) => {
    const active = button.dataset.curatedType === state.homeCuratedType;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
}

function setHomeCuratedType(type) {
  state.homeCuratedType = ['all', 'real', 'nickname'].includes(type) ? type : 'all';
  syncHomeCuratedTabs();
  renderHomeCurated();
}

async function loadHomeCurated() {
  const container = $('#homeCuratedNames');
  const zodiac = currentHomeZodiac();
  if (!container || !zodiac) return;
  const request = ++homeCuratedRequest;
  syncHomeCuratedTabs();
  container.innerHTML = Array.from({ length: 4 }, () => `
    <article class="nick-card is-loading">
      <span class="skeleton skeleton-line"></span>
      <span class="skeleton skeleton-line short"></span>
    </article>
  `).join('');
  try {
    const [realResult, nickResult] = await Promise.allSettled([
      api(`/api/zodiacs/${zodiac.id}/names?limit=8`, { timeout: 20000 }),
      api(`/api/zodiacs/${zodiac.id}/nicknames?limit=8`, { timeout: 20000 })
    ]);
    if (request !== homeCuratedRequest) return;
    state.homeCurated = {
      real: realResult.status === 'fulfilled' ? (realResult.value.items || []) : [],
      nickname: nickResult.status === 'fulfilled' ? (nickResult.value.items || []) : []
    };
  } catch {
    if (request !== homeCuratedRequest) return;
    state.homeCurated = { real: [], nickname: [] };
  }
  renderHomeCurated();
}

function homeCuratedItems() {
  const real = state.homeCurated.real || [];
  const nickname = state.homeCurated.nickname || [];
  if (state.homeCuratedType === 'real') return real.slice(0, 8);
  if (state.homeCuratedType === 'nickname') return nickname.slice(0, 8);
  // Balanced mix: alternate real names and nicknames (4 + 4 when both exist).
  // A name that exists in both banks is shown once (as a real name) for balance.
  const realNames = new Set(real.map((item) => (item.name || '').trim()));
  const nicknames = nickname.filter((item) => !realNames.has((item.name || '').trim()));
  const mixed = [];
  const max = Math.max(real.length, nicknames.length);
  for (let index = 0; index < max && mixed.length < 8; index += 1) {
    if (real[index]) mixed.push(real[index]);
    if (nicknames[index] && mixed.length < 8) mixed.push(nicknames[index]);
  }
  return mixed;
}

function renderHomeCurated() {
  const container = $('#homeCuratedNames');
  if (!container) return;
  syncHomeCuratedTabs();
  const items = homeCuratedItems();
  if (!items.length) {
    container.innerHTML = '<p class="nick-empty">ยังไม่มีชื่อแนะนำสำหรับราศีนี้ในคลังข้อมูล</p>';
    return;
  }
  container.innerHTML = items.map((item, index) => {
    cacheItem(item);
    const kind = (item.kind || 'real_name') === 'nickname' ? 'nickname' : 'real_name';
    const kindLabel = kind === 'nickname' ? 'ชื่อเล่น' : 'ชื่อจริง';
    const favorite = isFavorite(item);
    return `<article class="nick-card curated-card" data-action="detail" data-kind="${esc(kind)}" data-id="${esc(item.id)}">
      <div class="nick-card-top">
        <span class="nick-index">${String(index + 1).padStart(2, '0')}</span>
        <button class="nick-heart ${favorite ? 'is-fav' : ''}" type="button" data-action="fav" data-kind="${esc(kind)}" data-id="${esc(item.id)}" aria-label="บันทึก ${esc(item.name)} เป็นชื่อโปรด" aria-pressed="${favorite}">${icon('heart')}</button>
      </div>
      <h3><button type="button" data-action="detail" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${esc(item.name)}</button></h3>
      <p>${esc(item.meaning || 'ไม่ระบุความหมาย')}</p>
      <span class="nick-kind">• ${kindLabel}</span>
    </article>`;
  }).join('');
}

function refreshHomeFavoriteButtons() {
  $$('#homeCuratedNames .nick-heart').forEach((button) => {
    const item = cachedItem(button.dataset.kind, button.dataset.id);
    if (!item) return;
    const favorite = isFavorite(item);
    button.classList.toggle('is-fav', favorite);
    button.setAttribute('aria-pressed', String(favorite));
  });
}

function renderHomeTraitChips() {
  const container = $('#homeTraitChips');
  if (!container) return;
  const traits = (state.traits.length ? state.traits : FALLBACK_TRAITS.map(([id, label_th]) => ({ id, label_th }))).slice(0, 10);
  container.innerHTML = traits.map((trait) => `
    <button class="home-trait-chip ${state.homeTraits.includes(trait.id) ? 'is-active' : ''}" type="button" data-home-trait="${trait.id}" aria-pressed="${state.homeTraits.includes(trait.id)}">${esc(trait.label_th)}</button>
  `).join('');
}

function setupReveal() {
  const items = $$('.reveal');
  if (!items.length) return;
  if (state.reduceMotion || !('IntersectionObserver' in window)) {
    items.forEach((item) => item.classList.add('is-visible'));
    return;
  }
  state.revealObserver?.disconnect();
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('is-visible');
      observer.unobserve(entry.target);
    });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
  items.forEach((item) => observer.observe(item));
  state.revealObserver = observer;
}

function zodiacCard(zodiac, index = 0) {
  const tagline = zodiac.detail?.tagline || '';
  return `<button class="zodiac-card" type="button" data-zodiac="${zodiac.id}" aria-label="เปิดรายละเอียดราศี${esc(zodiac.name_th)}">
    <span class="zodiac-card-top">
      <span class="zodiac-card-index">${String(index + 1).padStart(2, '0')}</span>
      <span class="zodiac-symbol">${esc(symbolText(zodiac.symbol))}</span>
    </span>
    <span class="zodiac-card-body">
      <h3>ราศี${esc(zodiac.name_th)}<small>${esc(zodiac.name_en)}</small></h3>
      <p>${esc(tagline)}</p>
    </span>
    <span class="zodiac-card-foot">
      <span>${esc(zodiac.dates?.label || '')}</span>
      ${icon('arrow-up-right')}
    </span>
  </button>`;
}

/* ----------------------------- zodiac page ----------------------------- */

function renderZodiacPage() {
  renderZodiacGrid();
  renderWeekdayTabs();
  const day = state.selectedWeekday || weekdayForDate();
  state.selectedWeekday = state.weekdays.some((item) => item.id === day) ? day : state.weekdays[0]?.id;
  if (state.selectedWeekday) renderLetterPanel(state.selectedWeekday);
}

function renderZodiacGrid() {
  const container = $('#zodiacGrid');
  if (!container) return;
  container.innerHTML = state.zodiacs.map((zodiac, index) => zodiacCard(zodiac, index)).join('');
}

function renderWeekdayTabs() {
  const container = $('#weekdayTabs');
  if (!container) return;
  const selected = state.selectedWeekday || weekdayForDate();
  container.innerHTML = state.weekdays.map((day) => `
    <button class="weekday-tab ${day.id === selected ? 'is-active' : ''}" type="button" data-weekday="${day.id}" role="tab" aria-selected="${day.id === selected}">${esc(day.short_th || day.name_th)}</button>
  `).join('');
}

function renderLetterPanel(weekdayId) {
  const container = $('#letterPanel');
  if (!container) return;
  const day = state.weekdays.find((item) => item.id === weekdayId);
  if (!day) return;
  let categories = day.letter_banks?.categories || [];
  if (!categories.length) {
    const fallbackLetters = [...(day.galkini?.letters || [])];
    if (day.galkini?.include_vowels && !fallbackLetters.includes('สระทั้งหมด')) fallbackLetters.push('สระทั้งหมด');
    (day.galkini?.extra || []).forEach((letter) => {
      if (!fallbackLetters.includes(letter)) fallbackLetters.push(letter);
    });
    categories = [{
      category_id: 'galkini',
      category_th: 'อักษรกาลกิณี',
      meaning_th: 'อักษรอัปมงคลของวันเกิดที่ควรหลีกเลี่ยง',
      auspicious: false,
      letters: fallbackLetters
    }];
  }
  const auspicious = categories.filter((category) => category.auspicious !== false);
  const galkini = categories.filter((category) => category.auspicious === false);
  const taksaLabel = {
    relatives: 'บริวาร',
    health: 'อายุ',
    honor: 'เดช',
    beauty_wealth: 'ศรี',
    family_status: 'มูละ',
    diligence: 'อุตสาหะ',
    patron: 'มนตรี',
    kalakini: 'กาลกิณี'
  };
  const taksaNote = {
    relatives: 'คนรอบข้าง ครอบครัว ผู้ใต้บังคับบัญชา',
    health: 'สุขภาพ ความเป็นอยู่ และอายุขัย',
    honor: 'อำนาจ วาสนา เกียรติยศ และชื่อเสียง',
    beauty_wealth: 'เสน่ห์ โชคลาภ สิริมงคล และความเจริญ',
    family_status: 'ทรัพย์สิน ฐานะ และมรดกของวงศ์ตระกูล',
    diligence: 'ความขยัน อดทน และความสำเร็จจากการงาน',
    patron: 'ผู้ใหญ่ ผู้อุปถัมภ์ ครูอาจารย์ และผู้สนับสนุน',
    kalakini: 'อักษรอัปมงคลของวันเกิดที่ควรหลีกเลี่ยง'
  };
  const categoryCard = (category, danger = false) => {
    const label = taksaLabel[category.category_id] || category.category_th || category.category_id;
    const note = category.meaning_th || taksaNote[category.category_id] || '';
    return `
    <article class="letter-group ${danger ? 'is-galkini' : ''}">
      <h4><span></span>${esc(label)}</h4>
      ${note ? `<p class="letter-group-note">${esc(note)}</p>` : ''}
      <div class="letter-chips">${(category.letters || []).map((letter) => `<span class="letter-chip">${esc(letter)}</span>`).join('')}</div>
    </article>`;
  };
  container.innerHTML = `
    <div class="letter-panel-head">
      <div><p class="section-kicker latin-caps">${esc(day.name_en || '')}</p><h3>${esc(day.name_th)}</h3></div>
    </div>
    <div class="letter-groups">
      ${auspicious.map((category) => categoryCard(category)).join('')}
      ${galkini.map((category) => categoryCard(category, true)).join('')}
    </div>
    <p class="hint">อักษรกาลกิณีคือกลุ่มที่ควรหลีกเลี่ยงในชื่อ; อักษรด้านบนเป็นกลุ่มที่เชื่อว่าเสริมพลังแต่ละด้านตามหลักภูมิทักษา</p>
  `;
}

/* ----------------------------- search UI ----------------------------- */

function setSearchMode(mode) {
  state.search.mode = ['meaning', 'birthday', 'ai'].includes(mode) ? mode : 'meaning';
  $$('#modeSwitch button').forEach((button) => {
    const active = button.dataset.mode === state.search.mode;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
  const meaning = $('#meaningFields');
  const birth = $('#birthFields');
  const ai = $('#aiFields');
  if (meaning) meaning.hidden = state.search.mode !== 'meaning';
  if (birth) birth.hidden = state.search.mode !== 'birthday';
  if (ai) ai.hidden = state.search.mode !== 'ai';
  const button = $('#searchBtn');
  if (button && !button.disabled) button.textContent = state.search.mode === 'ai' ? 'ค้นหาด้วย AI' : 'คัดกรองชื่อ';
}

function setGender(gender) {
  state.search.gender = ['male', 'female', 'any'].includes(gender) ? gender : 'any';
  $$('#genderSwitch button').forEach((button) => {
    const active = button.dataset.gender === state.search.gender;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
}

function renderTraitChips() {
  const container = $('#traitChips');
  if (!container) return;
  const traits = state.traits.length ? state.traits : FALLBACK_TRAITS.map(([id, label_th]) => ({ id, label_th }));
  container.innerHTML = traits.map((trait) => `
    <button class="trait-chip ${state.search.traits.includes(trait.id) ? 'is-active' : ''}" type="button" data-trait="${trait.id}" data-label="${esc(trait.label_th)}">${esc(trait.label_th)}</button>
  `).join('');
}

function renderQuickQueries() {
  const container = $('#quickQueries');
  if (!container) return;
  const queries = ['อ่อนโยนนุ่มนวล', 'กล้าหาญ', 'ปัญญา', 'อบอุ่น', 'รุ่งเรือง', 'อิสระ'];
  container.innerHTML = queries.map((query) => `<button type="button" data-query="${query}">${query}</button>`).join('');
}

function populateSelects() {
  const zodiacSelect = $('#zodiacSelect');
  if (zodiacSelect) {
    zodiacSelect.innerHTML = `<option value="">ให้ระบบคำนวณ</option>${state.zodiacs.map((zodiac) => `<option value="${zodiac.id}">ราศี${esc(zodiac.name_th)} · ${esc(zodiac.name_en)}</option>`).join('')}`;
  }
  const weekdaySelect = $('#numWeekday');
  if (weekdaySelect) {
    weekdaySelect.innerHTML = `<option value="">ไม่ระบุ</option>${state.weekdays.map((day) => `<option value="${day.id}">${esc(day.name_th)}</option>`).join('')}`;
  }
  const birthDate = $('#birthDate');
  const numBirthDate = $('#numBirthDate');
  if (birthDate) birthDate.max = localISO();
  if (numBirthDate) numBirthDate.max = localISO();
  populateCompoundWeekdays();
}

function buildSearchQuery() {
  const typed = ($('#meaningQuery')?.value || '').trim();
  const labels = state.search.traits.map((id) => state.traits.find((trait) => trait.id === id)?.label_th).filter(Boolean);
  return [typed, ...labels].filter(Boolean).join(' ');
}

async function runSearch() {
  const mode = state.search.mode;
  const birthDate = $('#birthDate')?.value || state.search.birthDate || '';
  const birthTime = $('#birthTime')?.value || '';
  const query = buildSearchQuery();
  const zodiacId = $('#zodiacSelect')?.value || '';

  if (mode === 'meaning' && !query && !birthDate && !zodiacId) {
    toast('กรุณาระบุความหมายหรือเลือกวันเกิด/ราศีก่อนค้นหา');
    return;
  }
  if (mode === 'birthday' && !birthDate) {
    toast('กรุณาเลือกวันเกิดก่อนใช้โหมดวันเกิดและเพศ');
    return;
  }

  if (window.innerWidth <= 980) closeFilterPanel();
  state.search.birthDate = birthDate;
  state.search.birthTime = birthTime;
  state.search.zodiacId = zodiacId;
  state.search.strictGalkini = Boolean($('#strictGalkini')?.checked);
  state.search.includeNumerology = true;
  state.search.aiResult = null;

  const payload = {
    mode,
    gender: state.search.gender,
    birth_date: birthDate || null,
    birth_time: birthTime || null,
    zodiac_id: mode === 'meaning' ? (zodiacId || null) : null,
    limit: 30,
    include_numerology: true,
    filter_galkini: true,
    strict_galkini: state.search.strictGalkini
  };
  if (mode === 'meaning') payload.query = query || null;

  setSearchLoading(true, mode);
  try {
    const data = await api('/api/recommend', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeout: 120000
    });
    state.search.result = data;
    state.search.activeResultType = 'real';
    state.search.filtered.real = data.real_names || [];
    state.search.filtered.nick = data.nicknames || [];
    renderResults();
    if (!state.search.filtered.real.length && !state.search.filtered.nick.length) {
      toast('ไม่พบชื่อที่สอดคล้องกับเงื่อนไข กรุณาลดเงื่อนไขหรือเปลี่ยนคำค้นหา', 'error');
    }
    if (window.innerWidth < 760) {
      $('#resultsArea')?.scrollIntoView({ behavior: state.reduceMotion ? 'auto' : 'smooth', block: 'start' });
    }
  } catch (error) {
    toast(error.message || 'คัดกรองชื่อไม่สำเร็จ', 'error');
    showSearchIntro();
  } finally {
    setSearchLoading(false);
  }
}

function setSearchLoading(loading, mode = state.search.mode) {
  const button = $('#searchBtn');
  if (button) {
    button.disabled = loading;
    button.textContent = loading
      ? (mode === 'ai' ? 'กำลังค้นหา…' : 'กำลังคัดกรอง…')
      : (mode === 'ai' ? 'ค้นหาด้วย AI' : 'คัดกรองชื่อ');
  }
  const intro = $('#searchIntro');
  const resultsLoading = $('#resultsLoading');
  const aiSummary = $('#aiSummary');
  if (loading) {
    if (intro) intro.hidden = true;
    if (resultsLoading) resultsLoading.hidden = false;
    if (aiSummary) { aiSummary.hidden = true; aiSummary.innerHTML = ''; }
    const tabs = $('#resultTabs');
    if (tabs) tabs.hidden = true;
    const grid = $('#resultsGrid');
    if (grid) grid.innerHTML = '';
    const empty = $('#resultsEmpty');
    if (empty) empty.hidden = true;
    const profile = $('#resultProfile');
    if (profile) {
      profile.innerHTML = mode === 'ai'
        ? '<span class="profile-chip">กำลังให้ AI ตีความเงื่อนไขและค้นชื่อ…</span>'
        : `<span class="profile-chip">กำลังคัดกรอง${mode === 'birthday' ? 'ตามวันเกิด' : 'ตามความหมาย'}…</span>`;
    }
  } else {
    if (resultsLoading) resultsLoading.hidden = true;
  }
}

function showSearchIntro() {
  const intro = $('#searchIntro');
  if (intro) intro.hidden = false;
  const tabs = $('#resultTabs');
  if (tabs) tabs.hidden = true;
  const empty = $('#resultsEmpty');
  if (empty) empty.hidden = true;
  const grid = $('#resultsGrid');
  if (grid) grid.innerHTML = '';
  const profile = $('#resultProfile');
  if (profile) profile.innerHTML = '';
  const loading = $('#resultsLoading');
  if (loading) loading.hidden = true;
  const aiSummary = $('#aiSummary');
  if (aiSummary) { aiSummary.hidden = true; aiSummary.innerHTML = ''; }
  state.search.aiResult = null;
}

async function runAiSearch() {
  const input = $('#aiQuery');
  const query = (input?.value || '').trim();
  if (!query) {
    toast('กรุณาพิมพ์ประโยคที่ต้องการค้นหาก่อน');
    input?.focus();
    return;
  }
  if (window.innerWidth <= 980) closeFilterPanel();
  state.search.strictGalkini = Boolean($('#strictGalkini')?.checked);
  state.search.includeNumerology = true;
  state.search.zodiacId = $('#zodiacSelect')?.value || '';

  const payload = {
    query,
    limit: 30,
    include_numerology: true,
    filter_galkini: true,
    strict_galkini: state.search.strictGalkini
  };
  if (state.search.gender !== 'any') payload.gender = state.search.gender;
  if (state.search.zodiacId) payload.zodiac_id = state.search.zodiacId;

  state.search.aiResult = null;
  setSearchLoading(true, 'ai');
  try {
    const data = await api('/api/ai/smart-search', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeout: 45000
    });
    const real = data.real_names || [];
    const nick = data.nicknames || [];
    state.search.result = data;
    state.search.aiResult = data;
    state.search.filtered.real = real;
    state.search.filtered.nick = nick;
    state.search.activeResultType = real.length ? 'real' : (nick.length ? 'nick' : 'real');
    renderResults();
    if (!real.length && !nick.length) {
      toast('ไม่พบชื่อที่สอดคล้องกับเงื่อนไข ลองปรับประโยคหรือลดเงื่อนไขดูอีกครั้ง', 'error');
    }
    if (window.innerWidth < 760) {
      $('#resultsArea')?.scrollIntoView({ behavior: state.reduceMotion ? 'auto' : 'smooth', block: 'start' });
    }
  } catch (error) {
    state.search.result = null;
    state.search.aiResult = null;
    toast(error.message || 'ค้นหาด้วย AI ไม่สำเร็จ', 'error');
    showSearchIntro();
  } finally {
    setSearchLoading(false, 'ai');
  }
}

function renderAiSummary() {
  const container = $('#aiSummary');
  if (!container) return;
  const data = state.search.aiResult;
  if (!data || state.search.mode !== 'ai') {
    container.hidden = true;
    container.innerHTML = '';
    return;
  }
  const intent = data.intent || {};
  const profile = data.profile || {};
  const tags = [];
  if (intent.name_type_label_th) {
    tags.push(`<span class="profile-chip">ประเภท <strong>${esc(intent.name_type_label_th)}</strong></span>`);
  }
  tags.push(`<span class="profile-chip">เพศ <strong>${esc(intent.gender_label_th || 'ไม่จำกัดเพศ')}</strong></span>`);
  const weekdayLabel = profile.weekday?.name_th || intent.weekday_label_th;
  if (weekdayLabel) {
    tags.push(`<span class="profile-chip">วันเกิด <strong>${esc(weekdayLabel)}</strong></span>`);
  }
  const traits = intent.traits_th || [];
  if (traits.length) {
    tags.push(`<span class="profile-chip">คุณลักษณะ <strong>${traits.map((trait) => esc(trait.label_th)).join(' · ')}</strong></span>`);
  }
  if (intent.semantic_query) {
    tags.push(`<span class="profile-chip">ความหมาย <strong>${esc(intent.semantic_query)}</strong></span>`);
  }
  if (intent.exclude_leading_vowel) {
    tags.push('<span class="profile-chip is-accent">ไม่ขึ้นต้นด้วยสระ <strong>เ แ โ ใ ไ</strong></span>');
  }
  if (intent.excluded_initials?.length) {
    tags.push(`<span class="profile-chip is-accent">ไม่ขึ้นต้นด้วย <strong>${intent.excluded_initials.map(esc).join(' ')}</strong></span>`);
  }
  const warnings = data.meta?.warnings || [];
  warnings.forEach((warning) => {
    const shortWarning = warning.length > 120 ? `${warning.slice(0, 120)}…` : warning;
    tags.push(`<span class="profile-chip is-warning" title="${esc(warning)}">${esc(shortWarning)}</span>`);
  });
  const isLlm = data.mode === 'llm';
  const modeLabel = isLlm ? `ประมวลผลด้วย AI${data.model ? ` · ${data.model}` : ''}` : 'ประมวลผลด้วยโหมดสำรอง (Rule-based)';
  const modeTitle = isLlm
    ? 'ตีความประโยคด้วย Google Gemini แล้วค้นชื่อจากคลังข้อมูลจริง'
    : 'ไม่ได้เชื่อมต่อ Gemini จึงใช้ตัวสกัดเงื่อนไขภาษาไทยแบบกฎ แล้วค้นชื่อจากคลังข้อมูลจริง';
  const interpretation = data.interpretation_th || intent.interpretation_th || '';
  container.innerHTML = `
    <div class="ai-summary-head">
      <div class="ai-summary-copy">
        <p class="section-kicker">${icon('sparkles', 'ai-summary-icon')} AI เข้าใจเงื่อนไข</p>
        <p class="ai-summary-text">${esc(interpretation)}</p>
      </div>
      <span class="ai-mode-pill ${isLlm ? 'is-llm' : 'is-fallback'}" title="${esc(modeTitle)}">${esc(modeLabel)}</span>
    </div>
    <div class="ai-summary-tags">${tags.join('')}</div>`;
  container.hidden = false;
}

function renderResults() {
  const result = state.search.result;
  if (!result) return;
  const intro = $('#searchIntro');
  if (intro) intro.hidden = true;
  const tabs = $('#resultTabs');
  if (tabs) tabs.hidden = false;
  $('#realCount').textContent = state.search.filtered.real.length;
  $('#nickCount').textContent = state.search.filtered.nick.length;
  $$('#resultTabs button').forEach((button) => {
    const active = button.dataset.resultType === state.search.activeResultType;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-selected', String(active));
  });
  renderAiSummary();
  renderResultProfile(result);
  renderResultGrid();
}

function renderResultProfile(result) {
  const container = $('#resultProfile');
  if (!container) return;
  const profile = result.profile || {};
  const isAi = Boolean(state.search.aiResult);
  const chunks = [];
  if (profile.zodiac) chunks.push(`<span class="profile-chip">ราศี <strong>${esc(profile.zodiac.name_th)}</strong> · ${esc(profile.zodiac.name_en)}</span>`);
  if (profile.weekday && !isAi) chunks.push(`<span class="profile-chip">${esc(profile.weekday.name_th)}</span>`);
  if (profile.galkini?.letters?.length) {
    chunks.push(`<span class="profile-chip">กาลกิณี <strong>${profile.galkini.letters.slice(0, 5).map(esc).join(' ')}${profile.galkini.letters.length > 5 ? '…' : ''}</strong></span>`);
  }
  if (!isAi && result.query?.matched_phrases?.length) {
    chunks.push(`<span class="profile-chip">ความหมาย <strong>${result.query.matched_phrases.map(esc).join(' · ')}</strong></span>`);
  }
  if (!isAi && result.meta?.warnings?.length) {
    const warning = result.meta.warnings[0];
    const shortWarning = warning.length > 90 ? `${warning.slice(0, 90)}…` : warning;
    chunks.push(`<span class="profile-chip is-warning" title="${esc(warning)}">${esc(shortWarning)}</span>`);
  }
  container.innerHTML = chunks.join('');
}

function renderResultGrid() {
  const grid = $('#resultsGrid');
  if (!grid) return;
  const items = state.search.activeResultType === 'real'
    ? state.search.filtered.real
    : state.search.filtered.nick;
  const empty = $('#resultsEmpty');
  if (!items.length) {
    grid.innerHTML = '';
    if (empty) {
      empty.hidden = false;
      const title = empty.querySelector('h3');
      const description = empty.querySelector('p');
      if (title) title.textContent = state.search.activeResultType === 'real' ? 'ยังไม่พบชื่อจริงที่ตรงกัน' : 'ยังไม่พบชื่อเล่นที่ตรงกัน';
      if (description) description.textContent = 'ลองลดตัวกรอง เพิ่มคำความหมาย หรือเปลี่ยนโหมดคัดกรอง';
    }
    return;
  }
  if (empty) empty.hidden = true;
  const isAi = Boolean(state.search.aiResult && state.search.result === state.search.aiResult);
  grid.innerHTML = items.map((item) => (isAi ? renderAiNameCard(item) : renderNameCard(item))).join('');
}

function scoreBarsFor(item, mode = state.search.mode) {
  if (mode === 'birthday') {
    return [['วัน', Number(item.day_score || 0) * 100], ['เพศ', Number(item.gender_score || 0) * 100]];
  }
  const bars = [];
  if (item.meaning_similarity !== null && item.meaning_similarity !== undefined) {
    bars.push(['ความหมาย', Number(item.meaning_similarity) * 100]);
  }
  if (item.zodiac_similarity !== null && item.zodiac_similarity !== undefined) {
    bars.push(['ราศี', Number(item.zodiac_similarity) * 100]);
  }
  return bars.length ? bars : [['ความหมาย', 0]];
}

function renderNameCard(item) {
  cacheItem(item);
  const kind = item.kind || 'real_name';
  const favorite = isFavorite(item);
  const score = Math.max(0, Math.min(100, Number(item.score_100) || 0));
  const circumference = 2 * Math.PI * 21;
  const zodiac = state.search.result?.profile?.zodiac;
  const traits = (item.traits || []).slice(0, 6).map((trait) => `<span class="trait-chip">${esc(trait.label_th)}</span>`).join('');
  const numerologyEntryItem = item.numerology ? numerologyEntry(state.numerologyBank, item.numerology.name_effective_total) : null;
  const numerologyLevel = numerologyEntryItem ? state.numerologyBank?.levels[String(numerologyEntryItem.score)] : null;
  const numerology = item.numerology
    ? `<span class="badge is-violet">เลข ${esc(item.numerology.name_effective_total)}${numerologyLevel ? ` · ${esc(numerologyLevel.label)}` : ''}</span>`
    : '';
  const galkini = item.galkini
    ? `<span class="badge ${item.galkini.passed ? 'is-good' : 'is-warn'}">${item.galkini.passed ? 'ผ่านกาลกิณี' : 'มีอักษรกาลกิณี'}</span>`
    : '';
  const zodiacBadge = zodiac ? `<span class="badge">ราศี${esc(zodiac.name_th)}</span>` : '';
  const bars = scoreBarsFor(item);
  const barHtml = bars.map(([label, value]) => `
    <div class="score-bar"><span>${label}</span><i><b style="width:${Math.max(0, Math.min(100, value))}%"></b></i><span>${Math.round(value)}</span></div>
  `).join('');

  return `<article class="name-card" data-name-card="${esc(item.id)}" data-kind="${esc(kind)}">
    <div class="name-card-top">
      <div>
        <span class="name-kind">${kind === 'nickname' ? 'ชื่อเล่น' : 'ชื่อจริง'}</span>
        <h3>${esc(item.name)}</h3>
        <span class="name-roman">${esc(item.roman || item.gender_label_th || '')}</span>
      </div>
      <div class="score-ring" aria-label="คะแนน ${Math.round(score)} จาก 100">
        <svg viewBox="0 0 50 50"><circle class="ring-bg" cx="25" cy="25" r="21"></circle><circle class="ring-value" cx="25" cy="25" r="21" stroke-dasharray="${circumference.toFixed(2)}" stroke-dashoffset="${(circumference * (1 - score / 100)).toFixed(2)}"></circle></svg>
        <strong>${Math.round(score)}</strong>
      </div>
    </div>
    <p class="name-meaning">${esc(item.meaning || 'ไม่ระบุความหมาย')}</p>
    <div class="trait-cloud">${traits || '<span class="trait-chip">ไม่ระบุลักษณะ</span>'}</div>
    <div class="name-badges">${numerology}${galkini}${zodiacBadge}</div>
    <div class="score-bars">${barHtml}</div>
    <div class="name-card-footer">
      <div class="name-actions">
        <button class="mini-btn" type="button" data-action="detail" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${icon('info')} รายละเอียด</button>
        <button class="mini-btn ${favorite ? 'is-fav' : ''}" type="button" data-action="fav" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${icon('heart')} ${favorite ? 'บันทึกแล้ว' : 'บันทึก'}</button>
      </div>
      <span class="score-caption">คะแนน ${Math.round(score)} / 100</span>
    </div>
  </article>`;
}

function renderAiNameCard(item) {
  cacheItem(item);
  const kind = item.kind || 'real_name';
  const favorite = isFavorite(item);
  const weekdayLabel = state.search.aiResult?.profile?.weekday?.name_th || '';
  const traits = (item.traits || []).slice(0, 6).map((trait) => `<span class="trait-chip">${esc(trait.label_th)}</span>`).join('');
  const numerologyEntryItem = item.numerology ? numerologyEntry(state.numerologyBank, item.numerology.name_effective_total) : null;
  const numerologyLevel = numerologyEntryItem ? state.numerologyBank?.levels[String(numerologyEntryItem.score)] : null;
  const numerology = item.numerology
    ? `<span class="badge is-violet">เลข ${esc(item.numerology.name_effective_total)}${numerologyLevel ? ` · ${esc(numerologyLevel.label)}` : ''}</span>`
    : '';
  const galkini = item.galkini
    ? `<span class="badge ${item.galkini.passed ? 'is-good' : 'is-warn'}">${item.galkini.passed ? 'ผ่านกาลกิณี' : 'มีอักษรกาลกิณี'}</span>`
    : '';
  const weekdayBadge = weekdayLabel ? `<span class="badge">${esc(weekdayLabel)}</span>` : '';

  return `<article class="name-card name-card-ai" data-name-card="${esc(item.id)}" data-kind="${esc(kind)}">
    <div class="name-card-top">
      <div>
        <span class="name-kind">${kind === 'nickname' ? 'ชื่อเล่น' : 'ชื่อจริง'}</span>
        <h3>${esc(item.name)}</h3>
        <span class="name-roman">${esc(item.roman || item.gender_label_th || '')}</span>
      </div>
    </div>
    <p class="name-meaning">${esc(item.meaning || 'ไม่ระบุความหมาย')}</p>
    <div class="trait-cloud">${traits || '<span class="trait-chip">ไม่ระบุลักษณะ</span>'}</div>
    <div class="name-badges">${weekdayBadge}${galkini}${numerology}</div>
    <div class="name-card-footer">
      <div class="name-actions">
        <button class="mini-btn" type="button" data-action="detail" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${icon('info')} รายละเอียด</button>
        <button class="mini-btn ${favorite ? 'is-fav' : ''}" type="button" data-action="fav" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${icon('heart')} ${favorite ? 'บันทึกแล้ว' : 'บันทึก'}</button>
      </div>
    </div>
  </article>`;
}

/* ----------------------------- compound name generator ----------------------------- */

const COMPOUND_WEEKDAY_FALLBACK = [
  { id: 'sunday', name_th: 'วันอาทิตย์' },
  { id: 'monday', name_th: 'วันจันทร์' },
  { id: 'tuesday', name_th: 'วันอังคาร' },
  { id: 'wednesday', name_th: 'วันพุธ (กลางวัน)' },
  { id: 'wednesday_night', name_th: 'วันพุธ (กลางคืน)' },
  { id: 'thursday', name_th: 'วันพฤหัสบดี' },
  { id: 'friday', name_th: 'วันศุกร์' },
  { id: 'saturday', name_th: 'วันเสาร์' }
];

const COMPOUND_AI_DISCLAIMER = 'ชื่อที่สร้างขึ้นประสมตามหลักไวยากรณ์บาลี–สันสกฤตในคลังคำ นายทะเบียนท้องที่เป็นผู้มีอำนาจพิจารณาอนุมัติชื่อขั้นสุดท้าย และการตรวจนามสกุลซ้ำต้องดำเนินการกับสำนักทะเบียน';

function populateCompoundWeekdays() {
  const select = $('#compoundWeekday');
  if (!select) return;
  const days = state.weekdays.length ? state.weekdays : COMPOUND_WEEKDAY_FALLBACK;
  const previous = select.value;
  select.innerHTML = `<option value="">ไม่ระบุ</option>${days.map((day) => `<option value="${esc(day.id)}">${esc(day.name_th)}</option>`).join('')}`;
  if (previous && [...select.options].some((option) => option.value === previous)) select.value = previous;
}

function compoundFilterTags(data) {
  const filters = data.applied_filters || {};
  const tags = [];
  if (filters.name_type_label_th) tags.push(filters.name_type_label_th);
  if (filters.weekday_label_th) tags.push(filters.weekday_label_th);
  if (filters.strict_galkini) tags.push('กาลกิณีเข้มงวด');
  if (filters.exclude_leading_vowel) tags.push('ไม่ขึ้นต้นด้วยสระ');
  const initials = Array.isArray(filters.excluded_initials) ? filters.excluded_initials : [];
  if (initials.length) tags.push(`ไม่ขึ้นต้นด้วย ${initials.join(' ')}`);
  if (Array.isArray(filters.exclude_names) && filters.exclude_names.length) tags.push('ไม่ซ้ำชุดเดิม');
  if (filters.gender_hint && filters.gender_hint !== 'any' && filters.gender_label_th) tags.push(filters.gender_label_th);
  return tags.map((tag) => `<span class="compound-filter-tag">${esc(tag)}</span>`).join('');
}

function compoundAiBanner(data) {
  const isLlm = data.mode === 'llm';
  const modeLabel = isLlm ? 'Gemini AI' : 'Rule-based';
  const modeTitle = isLlm
    ? 'ตีความด้วย Gemini และตรวจความถูกต้องด้วยระบบ deterministic'
    : 'ไม่ได้เชื่อมต่อ Gemini จึงใช้การจับคู่ความหมายและตรวจความถูกต้องอัตโนมัติ';
  return `
    <div class="compound-ai-banner">
      <div class="compound-ai-banner-head">
        <span class="compound-mode-badge ${isLlm ? 'is-ai' : 'is-rule'}" title="${esc(modeTitle)}">${isLlm ? '✦ ' : ''}${esc(modeLabel)}</span>
        <span class="compound-ai-count">${Number(data.total || 0)} ชื่อที่ผ่านเงื่อนไข</span>
      </div>
      <p class="compound-ai-interpretation">${esc(data.interpretation_th || '')}</p>
      <div class="compound-filter-tags">${compoundFilterTags(data)}</div>
    </div>`;
}

function openCompoundNumerologyModal(item) {
  const numerology = item?.numerology || {};
  const total = numerology.name_effective_total ?? '—';
  const classification = numerology.classification || {};
  const meaning = (numerology.total_meaning?.meaning_th || '').trim();
  const breakdown = Array.isArray(numerology.breakdown) ? numerology.breakdown : [];
  const digits = breakdown
    .map((part) => `<span class="compound-num-char"><strong>${esc(part.char || '')}</strong><small>${esc(String(part.value ?? ''))}</small></span>`)
    .join('');
  const overlay = openModal(`
    <div class="modal-hero-copy" style="padding:18px 6px 0">
      <p class="section-kicker">เลขศาสตร์ของชื่อที่สร้าง</p>
      <h2 style="margin-top:6px">${esc(item.name || '')}</h2>
      <p style="margin-top:8px">ผลรวมเลขศาสตร์ ${esc(String(total))} · ${esc(classification.label_th || 'ไม่ระบุ')}</p>
    </div>
    <div class="modal-body">
      ${digits ? `<div class="compound-num-breakdown" aria-label="ค่าอักษรแต่ละตัว">${digits}</div>` : ''}
      <p class="numerology-full-text">${esc(meaning || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p>
      <div class="compound-modal-actions">
        <button class="btn btn-secondary" type="button" data-compound-num-page>เปิดหน้าเลขศาสตร์เต็ม</button>
      </div>
    </div>
  `, `เลขศาสตร์ ${item.name || ''}`);
  overlay.querySelector('[data-compound-num-page]')?.addEventListener('click', () => {
    openNumerologyForName(item.name);
  });
}

function compoundAiCard(item, index, filters) {
  const front = item.front || {};
  const back = item.back || {};
  const numerology = item.numerology || {};
  const total = numerology.name_effective_total ?? '—';
  const numberLabel = numerology.classification?.label_th || 'ไม่ระบุ';
  const galkini = item.galkini;
  let galkiniPill = '<span class="compound-pill is-muted">ยังไม่ตรวจกาลกิณี</span>';
  if (galkini) {
    const hits = Array.isArray(galkini.hit_chars) ? galkini.hit_chars.join(' ') : '';
    galkiniPill = galkini.passed
      ? '<span class="compound-pill is-good">กาลกิณีผ่าน</span>'
      : `<span class="compound-pill is-warn">กาลกิณี ${esc(hits || 'พบอักษรต้องห้าม')}</span>`;
  }
  return `
    <article class="compound-ai-card">
      <p class="compound-ai-index">ชื่อที่ ${index + 1}</p>
      <h2 class="compound-name">${esc(item.name || '')}</h2>
      <p class="compound-reading">อ่านว่า ${esc(item.reading || '—')}</p>
      <p class="compound-ai-meaning"><strong>แปลจากหลังมาหน้า:</strong> ${esc(back.meaning || '')} <span class="compound-arrow" aria-hidden="true">←</span> ${esc(front.meaning || '')}</p>
      <p class="compound-ai-roots">รากศัพท์: ${esc(front.word || '')} [${esc(front.origin || '')}] + ${esc(back.word || '')} [${esc(back.origin || '')}]</p>
      <div class="compound-ai-badges">
        ${galkiniPill}
        <span class="compound-pill is-num">เลขศาสตร์ ${esc(String(total))} · ${esc(numberLabel)}</span>
      </div>
      <div class="compound-actions">
        <button class="btn btn-secondary" type="button" data-action="compound-num" data-index="${index}">ดูรายละเอียดเลขศาสตร์</button>
        <button class="btn btn-secondary" type="button" data-action="save-compound" data-index="${index}">บันทึกเป็นรายการโปรด</button>
      </div>
    </article>`;
}

function renderCompoundAiLoading() {
  const container = $('#compoundResultArea');
  if (!container) return;
  container.innerHTML = `
    <div class="compound-ai-loading" role="status" aria-busy="true">
      <div class="compound-ai-loading-head">
        <span class="compound-mode-badge is-ai">✦ กำลังประมวลผล</span>
        <p>กำลังตีความความต้องการ สร้างคู่รากศัพท์ และตรวจความถูกต้องให้ทุกชื่อ...</p>
      </div>
      <div class="skeleton skeleton-card"></div>
      <div class="skeleton skeleton-card"></div>
      <div class="skeleton skeleton-card"></div>
      <div class="skeleton skeleton-card"></div>
    </div>`;
}

function rememberCompoundHistory(items) {
  const names = (Array.isArray(items) ? items : [])
    .map((item) => String(item?.name || '').trim())
    .filter(Boolean);
  const fronts = (Array.isArray(items) ? items : [])
    .map((item) => String(item?.front?.word || '').trim())
    .filter(Boolean);
  state.compound.historyNames = [...new Set([...state.compound.historyNames, ...names])].slice(-60);
  state.compound.historyFronts = [...new Set([...state.compound.historyFronts, ...fronts])].slice(-25);
}

function compoundExcludePayload() {
  return {
    exclude_names: state.compound.historyNames,
    exclude_fronts: state.compound.historyFronts
  };
}

function renderCompoundAiResult(data) {
  const container = $('#compoundResultArea');
  if (!container) return;
  if (!data || data.ok === false) {
    container.innerHTML = `<div class="state-card compound-error"><p class="section-kicker">เกิดข้อผิดพลาด</p><h2>สร้างชื่อไม่สำเร็จ</h2><p>${esc(data?.reason_th || 'กรุณาลองอีกครั้ง')}</p></div>`;
    return;
  }
  const items = Array.isArray(data.items) ? data.items : [];
  const disclaimer = data.legal_disclaimer || COMPOUND_AI_DISCLAIMER;
  const banner = compoundAiBanner(data);
  if (!items.length) {
    const filters = data.applied_filters || {};
    container.innerHTML = `
      ${banner}
      <div class="state-card compound-empty-state">
        <p class="section-kicker">ยังไม่พบชื่อที่ผ่านทุกเงื่อนไข</p>
        <h2>ลองปรับความต้องการอีกครั้ง</h2>
        <p>ระบบตรวจ ${Number(filters.pairs_checked || 0)} คู่คำ และปฏิเสธ ${Number(filters.pairs_rejected || 0)} คู่ที่ไม่ผ่านเงื่อนไขหรือติดข้อห้าม ลองลดเงื่อนไข เช่น ไม่ระบุวันเกิด หรือพิมพ์ความหมายกว้างขึ้น</p>
      </div>
      <p class="compound-legal">${esc(disclaimer)}</p>`;
    return;
  }
  const filters = data.applied_filters || {};
  const cards = items.map((item, index) => compoundAiCard(item, index, filters)).join('');
  container.innerHTML = `
    ${banner}
    <div class="compound-ai-grid">${cards}</div>
    <p class="compound-legal">${esc(disclaimer)}</p>`;
}

async function runCompoundAiCreate() {
  const input = $('#compoundPromptInput');
  const prompt = (input?.value || '').trim();
  if (!prompt) {
    toast('กรุณาพิมพ์ความต้องการของชื่อก่อน');
    input?.focus();
    return;
  }
  if (state.compound.loading) return;
  const button = $('#compoundAiBtn');
  const newButton = $('#compoundNewBtn');
  state.compound.loading = true;
  state.compound.aiResult = null;
  if (button) {
    button.disabled = true;
    button.innerHTML = '<span class="compound-spinner" aria-hidden="true"></span><span>กำลังประมวลผล…</span>';
  }
  if (newButton) newButton.disabled = true;
  renderCompoundAiLoading();
  try {
    const data = await api('/api/compound/ai-create', {
      method: 'POST',
      timeout: 120000,
      body: JSON.stringify({
        prompt,
        name_type: $('#compoundNameType')?.value || null,
        weekday_id: $('#compoundWeekday')?.value || null,
        strict_galkini: Boolean($('#compoundStrictGalkini')?.checked),
        limit: 6,
        ...compoundExcludePayload()
      })
    });
    state.compound.aiResult = data;
    rememberCompoundHistory(data.items);
    renderCompoundAiResult(data);
    $('#compoundResultArea')?.scrollIntoView({ behavior: state.reduceMotion ? 'auto' : 'smooth', block: 'start' });
  } catch (error) {
    state.compound.aiResult = null;
    const container = $('#compoundResultArea');
    if (container) {
      container.innerHTML = `<div class="state-card compound-error"><p class="section-kicker">เกิดข้อผิดพลาด</p><h2>สร้างชื่อไม่สำเร็จ</h2><p>${esc(error.message || 'กรุณาลองอีกครั้ง')}</p></div>`;
    }
    toast(error.message || 'สร้างชื่อไม่สำเร็จ', 'error');
  } finally {
    state.compound.loading = false;
    if (button) {
      button.disabled = false;
      button.innerHTML = '<span class="compound-ai-glyph" aria-hidden="true">✦</span><span>สร้างชื่อมงคลด้วย AI</span>';
    }
    if (newButton) newButton.disabled = false;
  }
}

async function saveCompoundFavorite(index = 0) {
  const result = state.compound.aiResult?.items?.[index];
  if (!result?.ok) return;
  if (!state.privacyAccepted) {
    renderPrivacyState();
    toast('โปรดรับทราบนโยบายความเป็นส่วนตัวก่อนบันทึกชื่อ');
    return;
  }
  if (state.favorites.some((favorite) => favorite.name === result.name)) {
    toast('ชื่อนี้อยู่ในรายการชื่อโปรดแล้ว');
    return;
  }
  try {
    await api('/api/favorites', {
      method: 'POST',
      headers: { 'X-Client-Id': state.clientId },
      body: JSON.stringify({
        item_type: 'custom',
        item_id: `custom-compound-${result.name}`,
        name: result.name,
        kind: 'custom',
        meaning: result.meaning_th || '',
        metadata: {
          source: 'compound',
          mode: state.compound.aiResult?.mode || 'fallback',
          reading: result.reading,
          front: result.front?.word || null,
          back: result.back?.word || null,
          numerology_total: result.numerology?.name_effective_total ?? null
        }
      })
    });
    await loadFavorites();
    const button = document.querySelector(`[data-action="save-compound"][data-index="${index}"]`);
    if (button) {
      button.disabled = true;
      button.textContent = 'บันทึกแล้ว';
    }
    toast(`บันทึก “${result.name}” ในรายการชื่อโปรดแล้ว`, 'success');
  } catch (error) {
    toast(error.message || 'บันทึกชื่อไม่สำเร็จ', 'error');
  }
}

/* ----------------------------- favorites ----------------------------- */

function updateFavoriteBadge() {
  const badge = $('#favBadge');
  if (!badge) return;
  const count = state.favorites.length;
  badge.hidden = count === 0;
  badge.textContent = String(count);
}

function filteredFavorites() {
  return state.favoriteType === 'all'
    ? state.favorites
    : state.favorites.filter((favorite) => favorite.item_type === state.favoriteType);
}

function buildFavoritesCompareContext() {
  const searchBirthday = ($('#birthDate')?.value || state.search.birthDate || '').trim();
  const numerologyBirthday = ($('#numBirthDate')?.value || '').trim();
  const birthday = searchBirthday || numerologyBirthday;

  let weekday = '';
  if (!birthday) {
    weekday = ($('#numWeekday')?.value || '').trim()
      || state.search.result?.profile?.weekday?.id
      || state.search.aiResult?.profile?.weekday?.id
      || state.search.aiResult?.intent?.weekday
      || '';
  }

  let zodiacId = ($('#zodiacSelect')?.value || state.search.zodiacId || '').trim();
  if (!zodiacId && !birthday) {
    zodiacId = state.search.result?.profile?.zodiac?.id || state.search.aiResult?.profile?.zodiac?.id || '';
  }

  let gender = state.search.gender || 'any';
  if (gender === 'any') {
    const aiGender = state.search.aiResult?.intent?.gender;
    if (['male', 'female', 'unisex'].includes(aiGender)) gender = aiGender;
  }

  const context = {};
  if (birthday) context.birthday = birthday;
  if (weekday) context.weekday = weekday;
  if (zodiacId) context.zodiac_id = zodiacId;
  if (gender && gender !== 'any') context.gender = gender;
  return context;
}

function resetFavoriteCompare() {
  state.favoriteCompare.token += 1;
  state.favoriteCompare.loading = false;
  state.favoriteCompare.result = null;
  state.favoriteCompare.error = null;
  const container = $('#aiFavoritesCompareResult');
  if (container) {
    container.hidden = true;
    container.innerHTML = '';
    container.setAttribute('aria-busy', 'false');
  }
}

function renderFavoritesAiBar() {
  const container = $('#aiFavoritesCompareBar');
  if (!container) return;
  if (state.favorites.length < 2) {
    container.hidden = true;
    container.innerHTML = '';
    return;
  }
  const context = buildFavoritesCompareContext();
  const hasBirthOrGender = Boolean(context.birthday || context.weekday || context.gender);
  const contextText = hasBirthOrGender
    ? 'ใช้ข้อมูลวันเกิดและเพศที่ตั้งค่าไว้ร่วมวิเคราะห์'
    : 'วิเคราะห์จากความหมายและเลขศาสตร์ (ระบุวันเกิดในหน้าค้นหาเพื่อตรวจกาลกิณีร่วมด้วย)';
  const limitNote = state.favorites.length > 5
    ? '<p class="ai-fav-limit">เปรียบเทียบ 5 ชื่อแรกในรายการโปรด</p>'
    : '';
  const loading = state.favoriteCompare.loading;
  container.innerHTML = `
    <div class="ai-fav-bar-copy">
      <p class="section-kicker">Mini RAG · เปรียบเทียบชื่อโปรด</p>
      <h2 class="ai-fav-title">เปรียบเทียบชื่อที่บันทึกไว้ด้วย AI</h2>
      <p class="ai-fav-context">${esc(contextText)}</p>
      ${limitNote}
    </div>
    <button id="aiCompareFavorites" class="btn btn-ai-compare" type="button" data-action="ai-compare-favorites" ${loading ? 'disabled' : ''}>✦ ให้ AI เปรียบเทียบชื่อที่บันทึกไว้</button>`;
  container.hidden = false;
}

function renderFavoritesCompareResult() {
  const container = $('#aiFavoritesCompareResult');
  if (!container) return;
  if (state.favorites.length < 2) {
    container.hidden = true;
    container.innerHTML = '';
    container.setAttribute('aria-busy', 'false');
    return;
  }
  if (state.favoriteCompare.loading) {
    container.hidden = false;
    container.setAttribute('aria-busy', 'true');
    container.innerHTML = `<div class="ai-compare-loading" role="status"><span class="ai-analyze-glyph" aria-hidden="true">✦</span><p>กำลังเปรียบเทียบความหมาย ทักษา และเลขศาสตร์ของชื่อที่บันทึกไว้...</p></div>`;
    return;
  }
  if (state.favoriteCompare.error) {
    container.hidden = false;
    container.setAttribute('aria-busy', 'false');
    container.innerHTML = `<div class="ai-compare-error"><p class="section-kicker">เปรียบเทียบไม่สำเร็จ</p><p>${esc(state.favoriteCompare.error)}</p></div>`;
    return;
  }
  const data = state.favoriteCompare.result;
  if (!data) {
    container.hidden = true;
    container.innerHTML = '';
    container.setAttribute('aria-busy', 'false');
    return;
  }
  const isLlm = data.mode === 'llm';
  const modeLabel = isLlm ? 'AI เปรียบเทียบจากฐานข้อมูล' : 'ระบบเปรียบเทียบอัตโนมัติ';
  const modeTitle = isLlm
    ? 'เรียบเรียงโดย Gemini จากข้อเท็จจริงที่ระบบคำนวณให้ทุกชื่อ'
    : 'ไม่ได้เชื่อมต่อ Gemini จึงเปรียบเทียบจากผลคำนวณจริงด้วยเทมเพลตอัตโนมัติ';
  const sources = Array.isArray(data.grounded_sources) ? data.grounded_sources : [];
  const sourceTags = sources.map((source) => `<span class="ai-source-chip">${esc(source)}</span>`).join('');
  const perName = Array.isArray(data.per_name_highlights) ? data.per_name_highlights : [];
  const cards = perName.map((item) => `
    <article class="ai-compare-name-card">
      <h3>${esc(item.name || '')}</h3>
      <div class="ai-compare-row"><span class="ai-compare-label">จุดเด่น</span><p>${esc(item.best_for || '')}</p></div>
      <div class="ai-compare-row"><span class="ai-compare-label">ข้อควรพิจารณา</span><p>${esc(item.caution || '')}</p></div>
    </article>`).join('');
  container.innerHTML = `
    <div class="ai-compare-head">
      <div class="ai-compare-title">
        <p class="section-kicker">${icon('sparkles', 'ai-analyze-icon')} ผลการเปรียบเทียบชื่อในรายการโปรด</p>
        <div class="ai-compare-sources" aria-label="แหล่งข้อมูลอ้างอิง">${sourceTags}</div>
      </div>
      <span class="ai-mode-pill ${isLlm ? 'is-llm' : 'is-fallback'}" title="${esc(modeTitle)}">${esc(modeLabel)}</span>
    </div>
    <p class="ai-compare-overview">${esc(data.overview_th || '')}</p>
    <div class="ai-compare-grid">${cards}</div>
    <div class="ai-compare-recommendation">
      <p class="section-kicker">${icon('sparkles', 'ai-analyze-icon')} คำแนะนำเพื่อช่วยตัดสินใจ</p>
      <p class="ai-compare-recommendation-text">${esc(data.recommendation_th || '')}</p>
    </div>`;
  container.hidden = false;
  container.setAttribute('aria-busy', 'false');
}

async function runFavoritesAiCompare() {
  if (state.favoriteCompare.loading) return;
  const favorites = state.favorites.slice(0, 5);
  if (favorites.length < 2) {
    toast('กรุณาบันทึกชื่ออย่างน้อย 2 ชื่อก่อนเปรียบเทียบ');
    return;
  }
  const context = buildFavoritesCompareContext();
  const items = favorites.map((favorite) => ({
    name: favorite.name,
    name_type: favorite.item_type === 'nickname' ? 'nickname' : favorite.item_type === 'real_name' ? 'real' : null
  }));
  const payload = { items, ...context };
  const token = state.favoriteCompare.token;
  state.favoriteCompare.loading = true;
  state.favoriteCompare.result = null;
  state.favoriteCompare.error = null;
  renderFavoritesAiBar();
  renderFavoritesCompareResult();
  const resultBox = $('#aiFavoritesCompareResult');
  if (resultBox && window.innerWidth < 760) {
    window.requestAnimationFrame(() => {
      if (state.favoriteCompare.token === token) {
        resultBox.scrollIntoView({ behavior: state.reduceMotion ? 'auto' : 'smooth', block: 'nearest' });
      }
    });
  }
  try {
    const data = await api('/api/ai/compare-favorites', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeout: 45000
    });
    if (state.favoriteCompare.token !== token) return;
    state.favoriteCompare.loading = false;
    state.favoriteCompare.result = data;
    state.favoriteCompare.error = null;
    renderFavoritesAiBar();
    renderFavoritesCompareResult();
  } catch (error) {
    if (state.favoriteCompare.token !== token) return;
    state.favoriteCompare.loading = false;
    state.favoriteCompare.result = null;
    state.favoriteCompare.error = error.message || 'ไม่สามารถเปรียบเทียบชื่อได้';
    renderFavoritesAiBar();
    renderFavoritesCompareResult();
    toast(state.favoriteCompare.error, 'error');
  }
}

function renderFavorites() {
  const favorites = filteredFavorites();
  const signature = state.favorites.map((favorite) => `${favorite.id}:${favorite.item_type}:${favorite.name}`).join('|');
  if (state.favoriteCompare.signature !== signature) {
    resetFavoriteCompare();
    state.favoriteCompare.signature = signature;
  }
  const title = $('#favoriteCountTitle');
  if (title) title.textContent = `${fmt(favorites.length)} รายการ`;
  renderFavoriteCards(favorites);
  const empty = $('#favoritesEmpty');
  if (empty) {
    empty.hidden = favorites.length > 0;
    const heading = empty.querySelector('h3');
    if (heading) {
      heading.textContent = state.favorites.length && !favorites.length
        ? 'ไม่มีรายการในหมวดนี้'
        : 'ยังไม่มีรายการชื่อโปรด';
    }
  }
  const clear = $('#clearFavorites');
  if (clear) clear.disabled = favorites.length === 0;
  renderFavoritesCompare(favorites);
  renderFavoritesAiBar();
  renderFavoritesCompareResult();
}

function renderFavoriteCards(favorites) {
  const container = $('#favoritesGrid');
  if (!container) return;
  container.innerHTML = favorites.map((favorite) => {
    const metadata = favorite.metadata || {};
    const type = favorite.item_type === 'nickname' ? 'ชื่อเล่น' : favorite.item_type === 'custom' ? 'ชื่อที่บันทึก' : 'ชื่อจริง';
    return `<article class="favorite-card" data-fav-card="${favorite.id}">
      <div class="favorite-card-head">
        <div><span class="name-kind">${type}</span><h3>${esc(favorite.name)}</h3><span class="name-roman">${esc(metadata.roman || '')}</span></div>
      </div>
      <p class="favorite-meaning">${esc(favorite.meaning || 'ไม่ระบุความหมาย')}</p>
      ${favorite.note ? `<div class="favorite-note">${esc(favorite.note)}</div>` : ''}
      <div class="favorite-actions">
        <button class="mini-btn" type="button" data-action="detail" data-kind="${esc(favorite.item_type)}" data-id="${esc(favorite.item_id)}">${icon('info')} ดูรายละเอียด</button>
        <button class="mini-btn" type="button" data-action="note" data-fav-id="${favorite.id}">${icon('note')} โน้ต</button>
        <button class="mini-btn" type="button" data-action="num" data-name="${esc(favorite.name)}">${icon('hash')} ตรวจเลข</button>
        <button class="mini-btn" type="button" data-action="unfav" data-fav-id="${favorite.id}">${icon('trash')} ลบ</button>
      </div>
    </article>`;
  }).join('');
}

function renderFavoritesCompare(favorites) {
  const container = $('#favoritesCompare');
  const button = $('#compareFavorites');
  if (!container || !button) return;
  const visible = state.compareVisible && favorites.length > 0;
  if (!favorites.length) state.compareVisible = false;
  container.hidden = !visible;
  button.textContent = state.compareVisible ? 'ซ่อนการเปรียบเทียบ' : 'เปรียบเทียบ';
  if (!visible) return;
  const columns = favorites.slice(0, 8);
  const genderLabel = (value) => ({ male: 'ชาย', female: 'หญิง', unisex: 'ทั้งสองเพศ', unknown: 'ไม่ระบุ' }[value] || 'ไม่ระบุ');
  container.innerHTML = `
    <div class="section-head compact">
      <div><p class="section-kicker">ตารางเปรียบเทียบ</p><h3>เปรียบเทียบรายการชื่อโปรด</h3></div>
      <p class="field-note">แสดงสูงสุด 8 รายการแรก</p>
    </div>
    <table class="compare-table">
      <thead><tr><th>รายละเอียด</th>${columns.map((favorite) => `<th>${esc(favorite.name)}</th>`).join('')}</tr></thead>
      <tbody>
        <tr><th>ประเภท</th>${columns.map((favorite) => `<td>${favorite.item_type === 'nickname' ? 'ชื่อเล่น' : favorite.item_type === 'custom' ? 'ชื่อที่บันทึก' : 'ชื่อจริง'}</td>`).join('')}</tr>
        <tr><th>ความหมาย</th>${columns.map((favorite) => `<td>${esc(favorite.meaning || '—')}</td>`).join('')}</tr>
        <tr><th>เพศ</th>${columns.map((favorite) => `<td>${esc(genderLabel(favorite.gender))}</td>`).join('')}</tr>
        <tr><th>โน้ต</th>${columns.map((favorite) => `<td>${esc(favorite.note || '—')}</td>`).join('')}</tr>
      </tbody>
    </table>`;
}

async function toggleFavorite(item) {
  if (!item) return;
  if (!state.privacyAccepted) {
    renderPrivacyState();
    toast('โปรดรับทราบนโยบายความเป็นส่วนตัวก่อนบันทึกชื่อ');
    return;
  }
  const existing = favoriteFor(item);
  try {
    if (existing) {
      await api(`/api/favorites/${existing.id}`, {
        method: 'DELETE',
        headers: { 'X-Client-Id': state.clientId }
      });
      toast(`นำ “${item.name}” ออกจากรายการชื่อโปรดแล้ว`);
    } else {
      const kind = item.kind || 'real_name';
      await api('/api/favorites', {
        method: 'POST',
        headers: { 'X-Client-Id': state.clientId },
        body: JSON.stringify({
          item_type: kind,
          item_id: item.id,
          name: item.name,
          kind,
          meaning: item.meaning || '',
          gender: item.gender || null,
          zodiac_id: state.search.result?.profile?.zodiac?.id || null,
          metadata: {
            score: item.score_100,
            roman: item.roman,
            traits: item.traits || [],
            source_url: item.source_url || null
          }
        })
      });
      toast(`บันทึก “${item.name}” ไว้ในรายการชื่อโปรดแล้ว`, 'success');
    }
    await loadFavorites();
    if (state.search.result) renderResultGrid();
  } catch (error) {
    toast(error.message || 'บันทึกชื่อโปรดไม่สำเร็จ', 'error');
  }
}

async function removeFavorite(favoriteId) {
  const favorite = state.favorites.find((item) => String(item.id) === String(favoriteId));
  if (!favorite) return;
  try {
    await api(`/api/favorites/${favoriteId}`, {
      method: 'DELETE',
      headers: { 'X-Client-Id': state.clientId }
    });
    await loadFavorites();
    toast(`ลบ “${favorite.name}” ออกจากรายการชื่อโปรดแล้ว`);
  } catch (error) {
    toast(error.message || 'ลบชื่อโปรดไม่สำเร็จ', 'error');
  }
}

function openNoteModal(favorite) {
  const overlay = openModal(`
    <div class="modal-hero-copy" style="padding:18px 6px 0">
      <p class="section-kicker">โน้ตชื่อโปรด</p>
      <h2 style="margin-top:6px">โน้ตสำหรับ ${esc(favorite.name)}</h2>
      <p style="margin-top:8px">เก็บเหตุผลหรือความรู้สึกที่อยากจำไว้กับชื่อนี้</p>
    </div>
    <div class="modal-body" style="padding-top:20px">
      <textarea id="favoriteNoteInput" rows="5" style="resize:vertical" placeholder="เช่น ชอบเพราะอ่านแล้วรู้สึกอบอุ่น…">${esc(favorite.note || '')}</textarea>
      <div class="filter-actions" style="flex-direction:row;margin-top:16px">
        <button class="btn btn-primary" type="button" data-modal-save-note="${favorite.id}">บันทึกโน้ต</button>
        <button class="btn btn-ghost" type="button" data-modal-close>ยกเลิก</button>
      </div>
    </div>
  `, 'โน้ตชื่อโปรด');
  overlay.querySelector('[data-modal-save-note]')?.addEventListener('click', async (event) => {
    const note = $('#favoriteNoteInput')?.value || '';
    event.currentTarget.disabled = true;
    try {
      await api(`/api/favorites/${favorite.id}`, {
        method: 'PATCH',
        headers: { 'X-Client-Id': state.clientId },
        body: JSON.stringify({ note })
      });
      await loadFavorites();
      closeModal();
      toast('บันทึกโน้ตแล้ว', 'success');
    } catch (error) {
      toast(error.message || 'บันทึกโน้ตไม่สำเร็จ', 'error');
      event.currentTarget.disabled = false;
    }
  });
}

function confirmModal(title, message, confirmLabel, onConfirm) {
  const overlay = openModal(`
    <div class="modal-hero-copy" style="padding:18px 6px 0">
      <p class="section-kicker">ยืนยันการดำเนินการ</p>
      <h2 style="margin-top:6px">${esc(title)}</h2>
      <p style="margin-top:8px">${esc(message)}</p>
    </div>
    <div class="modal-body" style="padding-top:20px">
      <div class="filter-actions" style="flex-direction:row">
        <button class="btn btn-danger-ghost" type="button" data-confirm>${esc(confirmLabel)}</button>
        <button class="btn btn-ghost" type="button" data-modal-close>ยกเลิก</button>
      </div>
    </div>
  `, title);
  overlay.querySelector('[data-confirm]')?.addEventListener('click', async () => {
    closeModal();
    await onConfirm();
  });
}

/* ----------------------------- zodiac modal ----------------------------- */

async function openZodiacModal(zodiacId) {
  if (!zodiacId) return;
  let zodiac = state.zodiacs.find((item) => item.id === zodiacId);
  if (!zodiac) {
    try { zodiac = await api(`/api/zodiacs/${zodiacId}`); } catch { return; }
  }
  if (!zodiac.detail) {
    try {
      const full = await api(`/api/zodiacs/${zodiacId}`);
      zodiac = { ...zodiac, ...full };
    } catch { /* keep summary */ }
  }
  const detail = zodiac.detail || {};
  const art = `/static/zodiac/art-${zodiac.id}.svg?v=2`;
  const overlay = openModal(`
    <div class="modal-hero">
      <div class="modal-hero-image"><img src="${esc(art)}" alt="ภาพราศี${esc(zodiac.name_th)}"></div>
      <div class="modal-hero-copy">
        <span class="zodiac-symbol">${esc(symbolText(zodiac.symbol))}</span>
        <h2>ราศี${esc(zodiac.name_th)}</h2>
        <div class="modal-sub">${esc(zodiac.name_en)}</div>
        <p class="modal-tagline">${esc(detail.tagline || '')}</p>
        <p class="modal-dates">${esc(zodiac.dates?.label || '')}</p>
        <div class="modal-meta-row">
          ${(detail.keywords || []).slice(0, 3).map((keyword) => `<span class="badge">${esc(keyword)}</span>`).join('')}
        </div>
        <div class="filter-actions" style="flex-direction:row;margin-top:18px">
          <button class="btn btn-primary" type="button" data-action="zodiac-search" data-zodiac-id="${esc(zodiac.id)}">คัดกรองชื่อในราศีนี้</button>
        </div>
      </div>
    </div>
    <div class="modal-tabs" id="zodiacModalTabs">
      <button type="button" class="is-active" data-z-tab="overview">ภาพรวม</button>
      <button type="button" data-z-tab="male">ลักษณะชาย</button>
      <button type="button" data-z-tab="female">ลักษณะหญิง</button>
      <button type="button" data-z-tab="names">ชื่อที่แนะนำ</button>
    </div>
    <div class="modal-body" id="zodiacModalBody"></div>
  `, `ราศี${zodiac.name_th}`);

  const body = $('#zodiacModalBody', overlay);
  const tabs = $('#zodiacModalTabs', overlay);
  let namesLoaded = false;

  const renderTab = (tab) => {
    $$('[data-z-tab]', tabs).forEach((button) => button.classList.toggle('is-active', button.dataset.zTab === tab));
    if (tab === 'overview') {
      body.innerHTML = `
        <p>${esc(detail.overview || '')}</p>
        <div class="modal-grid">
          <div class="modal-panel"><h4>จุดแข็ง</h4><ul class="modal-list">${(detail.strengths || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>
          <div class="modal-panel"><h4>จุดที่ควรระวัง</h4><ul class="modal-list">${(detail.weaknesses || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>
          <div class="modal-panel"><h4>คำสำคัญ</h4><div class="trait-cloud">${(detail.keywords || []).map((item) => `<span class="trait-chip">${esc(item)}</span>`).join('')}</div></div>
          <div class="modal-panel"><h4>อาชีพที่เข้ากัน</h4><ul class="modal-list">${(detail.careers || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div>
        </div>`;
    } else if (tab === 'male' || tab === 'female') {
      const profile = detail[tab] || {};
      body.innerHTML = `
        <p>${esc(profile.summary || '')}</p>
        <div class="modal-grid">
          <div class="modal-panel"><h4>การงาน</h4><p>${esc(profile.work || '')}</p></div>
          <div class="modal-panel"><h4>ความรัก</h4><p>${esc(profile.love || '')}</p></div>
        </div>`;
    } else {
      body.innerHTML = `<div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line short"></div>`;
      if (!namesLoaded) {
        namesLoaded = true;
        Promise.all([
          api(`/api/zodiacs/${zodiac.id}/names?limit=8`).catch(() => ({ items: [] })),
          api(`/api/zodiacs/${zodiac.id}/nicknames?limit=8`).catch(() => ({ items: [] }))
        ]).then(([real, nick]) => {
          state.zodiacNames[zodiac.id] = { real: real.items || [], nick: nick.items || [] };
          renderZodiacNamesTab(body, zodiac.id);
        });
      } else if (state.zodiacNames[zodiac.id]) {
        renderZodiacNamesTab(body, zodiac.id);
      }
    }
  };

  $$('[data-z-tab]', tabs).forEach((button) => {
    button.addEventListener('click', () => renderTab(button.dataset.zTab));
  });
  renderTab('overview');
}

function renderZodiacNamesTab(container, zodiacId) {
  const data = state.zodiacNames[zodiacId] || { real: [], nick: [] };
  const rows = [...data.real.slice(0, 5), ...data.nick.slice(0, 5)];
  if (!rows.length) {
    container.innerHTML = `<p>ยังไม่มีชื่อแนะนำสำหรับราศีนี้</p>`;
    return;
  }
  container.innerHTML = `
    <div class="section-head compact"><div><p class="section-kicker">ชื่อที่สอดคล้องกับราศี</p><h3>รายชื่อที่แนะนำ</h3></div></div>
    <div class="daily-names-list">${rows.map((item, index) => {
      cacheItem(item);
      return `<div class="daily-name-row">
        <span class="daily-name-index">${String(index + 1).padStart(2, '0')}</span>
        <div class="daily-name-main"><strong>${esc(item.name)}</strong><span>${esc(item.meaning || 'ไม่ระบุความหมาย')}</span></div>
        <span class="daily-name-score">${Math.round(item.score_100 || 0)}%</span>
        <button class="mini-btn" type="button" data-action="detail" data-kind="${esc(item.kind || 'real_name')}" data-id="${esc(item.id)}" aria-label="ดูรายละเอียด ${esc(item.name)}">${icon('info')}</button>
        <button class="mini-btn" type="button" data-action="fav" data-kind="${esc(item.kind || 'real_name')}" data-id="${esc(item.id)}" aria-label="บันทึก ${esc(item.name)} เป็นชื่อโปรด">${icon('heart')}</button>
      </div>`;
    }).join('')}</div>
    <div class="filter-actions" style="flex-direction:row;margin-top:18px"><button class="btn btn-primary" type="button" data-action="zodiac-search" data-zodiac-id="${esc(zodiacId)}">คัดกรองชื่อทั้งหมดในราศีนี้</button></div>`;
}

/* ----------------------------- name modal ----------------------------- */

function renderNumerologyPanel(numerology, name) {
  if (!numerology) {
    return `<div class="modal-panel" data-num-panel><h4>เลขศาสตร์</h4><p class="text-2xs">กำลังคำนวณเลขศาสตร์…</p></div>`;
  }
  const bank = state.numerologyBank;
  const entry = bank ? numerologyEntry(bank, numerology.name_effective_total) : null;
  const level = entry && bank ? bank.levels[String(entry.score)] : null;
  const meaningText = numerology.total_meaning?.meaning_th || '';
  if (!entry || !level) {
    return `<div class="modal-panel" data-num-panel><h4>เลขศาสตร์ · ${esc(numerology.name_effective_total)}</h4><p class="numerology-full-text text-2xs text-muted">${esc(meaningText || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p><button class="mini-btn" style="margin-top:10px" type="button" data-action="num" data-name="${esc(name)}">${icon('hash')} เปิดแผนที่ตัวเลขเต็ม</button></div>`;
  }
  return `<div class="modal-panel" data-num-panel>
    <h4>เลขศาสตร์ · ${esc(numerology.name_effective_total)}</h4>
    <div class="numerology-breakdown">${(numerology.breakdown || []).slice(0, 12).map((item) => `<span class="num-letter"><b>${esc(item.char)}</b><span>${item.value}</span></span>`).join('')}</div>
    <p class="numerology-full-text text-2xs text-muted">${esc(meaningText || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p>
    <div class="numerology-rating">${numerologyBadge(level)}</div>
    <button class="mini-btn" style="margin-top:10px" type="button" data-action="num" data-name="${esc(name)}">${icon('hash')} เปิดแผนที่ตัวเลขเต็ม</button>
  </div>`;
}

function invalidateNameAnalysis() {
  state.nameAnalysis.token += 1;
  state.nameAnalysis.loading = false;
  return state.nameAnalysis.token;
}

function buildNameAnalysisPayload(item) {
  const kind = item?.kind || 'real_name';
  let nameType = null;
  if (kind === 'nickname') nameType = 'nickname';
  else if (kind === 'real_name') nameType = 'real';
  const onSearchPage = state.activeTab === 'search';

  const searchBirthday = ($('#birthDate')?.value || state.search.birthDate || '').trim();
  const numerologyBirthday = ($('#numBirthDate')?.value || '').trim();
  const birthday = searchBirthday || numerologyBirthday;

  let zodiacId = ($('#zodiacSelect')?.value || state.search.zodiacId || '').trim();
  if (!zodiacId && !birthday && onSearchPage) {
    zodiacId = state.search.result?.profile?.zodiac?.id || state.search.aiResult?.profile?.zodiac?.id || '';
  }

  let weekday = '';
  if (!birthday) {
    if (onSearchPage) {
      weekday = state.search.result?.profile?.weekday?.id || state.search.aiResult?.profile?.weekday?.id || '';
    }
    if (!weekday) weekday = ($('#numWeekday')?.value || '').trim();
  }

  let gender = state.search.gender || 'any';
  if (gender === 'any' && onSearchPage) {
    const aiGender = state.search.aiResult?.intent?.gender;
    if (['male', 'female', 'unisex'].includes(aiGender)) gender = aiGender;
  }

  const payload = { name: item?.name || '', name_type: nameType };
  if (birthday) payload.birthday = birthday;
  if (weekday) payload.weekday = weekday;
  if (zodiacId) payload.zodiac_id = zodiacId;
  if (gender && gender !== 'any') payload.gender = gender;
  return payload;
}

function renderAiNameAnalysis(container, data) {
  if (!container) return;
  const sources = Array.isArray(data?.grounded_sources) ? data.grounded_sources : [];
  const highlights = Array.isArray(data?.highlights) ? data.highlights.slice(0, 3) : [];
  const isLlm = data?.mode === 'llm';
  const modeLabel = isLlm ? 'AI วิเคราะห์จากฐานข้อมูล' : 'ระบบวิเคราะห์อัตโนมัติ';
  const modeTitle = isLlm
    ? 'เรียบเรียงโดย Gemini จากข้อเท็จจริงที่ระบบคำนวณจากฐานข้อมูล'
    : 'ไม่ได้เชื่อมต่อ Gemini จึงเรียบเรียงจากผลคำนวณจริงด้วยเทมเพลตอัตโนมัติ';
  const sourceTags = sources.map((source) => `<span class="ai-source-chip">${esc(source)}</span>`).join('');
  const highlightItems = highlights.map((item) => `<li>${esc(item)}</li>`).join('');
  container.innerHTML = `
    <div class="ai-analyze-head">
      <div class="ai-analyze-title">
        <p class="section-kicker">${icon('sparkles', 'ai-analyze-icon')} บทวิเคราะห์ความเหมาะสมของชื่อ</p>
        <div class="ai-analyze-sources" aria-label="แหล่งข้อมูลอ้างอิง">${sourceTags}</div>
      </div>
      <span class="ai-mode-pill ${isLlm ? 'is-llm' : 'is-fallback'}" title="${esc(modeTitle)}">${esc(modeLabel)}</span>
    </div>
    <p class="ai-analyze-summary">${esc(data?.summary_th || '')}</p>
    <div class="ai-analyze-highlights">
      <p class="ai-analyze-subtitle">จุดเด่นและข้อควรรู้</p>
      <ul class="ai-analyze-list">${highlightItems}</ul>
    </div>`;
  container.hidden = false;
}

async function analyzeNameWithAi(button) {
  const overlay = activeModal;
  if (!overlay || !button || state.nameAnalysis.loading) return;
  const box = overlay.querySelector('[data-ai-analyze-box]');
  if (!box) return;
  const payload = buildNameAnalysisPayload({
    name: button.dataset.name || '',
    kind: button.dataset.kind || 'real_name'
  });
  if (!payload.name) return;

  const token = state.nameAnalysis.token;
  state.nameAnalysis.loading = true;
  button.disabled = true;
  button.classList.add('is-loading');
  button.setAttribute('aria-busy', 'true');
  box.hidden = false;
  box.setAttribute('aria-busy', 'true');
  box.innerHTML = `<div class="ai-analyze-loading" role="status"><span class="ai-analyze-glyph" aria-hidden="true">✦</span><p>กำลังวิเคราะห์ข้อมูลความหมาย ทักษา และเลขศาสตร์...</p></div>`;
  window.requestAnimationFrame(() => {
    if (state.nameAnalysis.token === token) {
      box.scrollIntoView({ behavior: state.reduceMotion ? 'auto' : 'smooth', block: 'nearest' });
    }
  });

  try {
    const data = await api('/api/ai/analyze-name', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeout: 45000
    });
    if (state.nameAnalysis.token !== token || activeModal !== overlay) return;
    state.nameAnalysis.loading = false;
    button.disabled = false;
    button.classList.remove('is-loading');
    button.removeAttribute('aria-busy');
    box.setAttribute('aria-busy', 'false');
    renderAiNameAnalysis(box, data);
  } catch (error) {
    if (state.nameAnalysis.token !== token || activeModal !== overlay) return;
    state.nameAnalysis.loading = false;
    button.disabled = false;
    button.classList.remove('is-loading');
    button.removeAttribute('aria-busy');
    box.setAttribute('aria-busy', 'false');
    box.innerHTML = `<div class="ai-analyze-error"><p class="section-kicker">วิเคราะห์ไม่สำเร็จ</p><p>${esc(error.message || 'กรุณาลองใหม่อีกครั้ง')}</p></div>`;
    toast(error.message || 'วิเคราะห์ชื่อไม่สำเร็จ', 'error');
  }
}

async function openNameModal(item) {
  if (!item) return;
  invalidateNameAnalysis();
  if (!state.numerologyBank) {
    try { await loadNumerologyBank(); } catch { /* the numerology page shows the load error when used */ }
  }
  cacheItem(item);
  const zodiac = state.search.result?.profile?.zodiac || state.zodiacs[0];
  const art = zodiac ? `/static/zodiac/art-${zodiac.id}.svg?v=2` : '/static/zodiac/art-aries.svg?v=2';
  const favorite = isFavorite(item);
  const kind = item.kind || 'real_name';
  const bars = scoreBarsFor(item);
  const barHtml = bars.map(([label, value]) => `<div class="score-bar"><span>${label}</span><i><b style="width:${Math.max(0, Math.min(100, value))}%"></b></i><span>${Math.round(value)}</span></div>`).join('');
  const traitHtml = (item.traits || []).map((trait) => `<span class="trait-chip">${esc(trait.label_th)}</span>`).join('');
  const galkiniHtml = item.galkini
    ? `<p class="text-2xs" style="color:${item.galkini.passed ? 'var(--mint)' : 'var(--gold)'}">${item.galkini.passed ? 'ผ่านการตรวจอักษรกาลกิณี' : `พบอักษรกาลกิณี: ${(item.galkini.hit_chars || []).join(' ')}`}</p>`
    : '<p class="text-2xs text-muted-2">ไม่ได้ระบุวันเกิดสำหรับตรวจกาลกิณี</p>';

  const overlay = openModal(`
    <div class="modal-hero">
      <div class="modal-hero-image"><img src="${art}" alt="ภาพประกอบราศี"></div>
      <div class="modal-hero-copy">
        <span class="name-kind">${kind === 'nickname' ? 'ชื่อเล่น' : 'ชื่อจริง'}</span>
        <h2>${esc(item.name)}</h2>
        <div class="modal-sub">${esc(item.roman || '')}</div>
        <p class="modal-tagline">${esc(item.meaning || 'ไม่ระบุความหมาย')}</p>
        <div class="modal-meta-row">
          <span class="badge is-violet">ความสอดคล้อง ${Math.round(item.score_100 || 0)}%</span>
          <span class="badge">${esc(item.gender_label_th || '')}</span>
          ${item.numerology ? `<span class="badge is-good">เลข ${esc(item.numerology.name_effective_total)}</span>` : ''}
        </div>
        <div class="filter-actions" style="flex-direction:row;margin-top:18px">
          <button class="btn ${favorite ? 'btn-ghost' : 'btn-primary'}" type="button" data-action="fav" data-kind="${esc(kind)}" data-id="${esc(item.id)}">${icon('heart')} ${favorite ? 'อยู่ในรายการโปรด' : 'บันทึกชื่อนี้'}</button>
          <button class="btn btn-ghost" type="button" data-action="num" data-name="${esc(item.name)}">${icon('hash')} ตรวจเลขศาสตร์</button>
        </div>
        <button class="btn btn-ai-analyze" type="button" data-action="ai-analyze" data-name="${esc(item.name)}" data-kind="${esc(kind)}">✦ ให้ AI วิเคราะห์ความเหมาะสมของชื่อนี้</button>
      </div>
    </div>
    <div class="modal-body">
      <div class="modal-grid">
        <div class="modal-panel"><h4>ลักษณะของชื่อ</h4><div class="trait-cloud">${traitHtml || '<span class="trait-chip">ไม่ระบุ</span>'}</div></div>
        <div class="modal-panel"><h4>คะแนนความเข้ากัน</h4><div class="score-bars">${barHtml}</div></div>
        <div class="modal-panel"><h4>กาลกิณี</h4>${galkiniHtml}</div>
        <div data-num-slot>${renderNumerologyPanel(item.numerology, item.name)}</div>
      </div>
      <section class="ai-analyze-box" data-ai-analyze-box hidden aria-live="polite"></section>
      ${item.reason_th ? `<div class="modal-panel" style="margin-top:14px"><h4>ทำไมชื่อนี้จึงถูกเลือก</h4><p class="text-xs text-muted">${esc(item.reason_th)}</p></div>` : ''}
      ${item.source_url ? `<p class="hint" style="margin-top:14px">แหล่งข้อมูลตัวอย่าง: <a href="${esc(item.source_url)}" target="_blank" rel="noopener" style="color:var(--cyan)">เปิดลิงก์</a></p>` : ''}
    </div>
  `, item.name);

  if (!item.numerology) {
    try {
      const numerology = await api('/api/numerology', {
        method: 'POST',
        body: JSON.stringify({
          name: item.name,
          birth_date: state.search.birthDate || null,
          weekday_id: null,
          strict_galkini: state.search.strictGalkini
        })
      });
      item.numerology = numerology;
      cacheItem(item);
      const slot = overlay.querySelector('[data-num-slot]');
      if (slot) slot.innerHTML = renderNumerologyPanel(numerology, item.name);
      const heroBadge = overlay.querySelector('.modal-meta-row');
      if (heroBadge) heroBadge.insertAdjacentHTML('beforeend', `<span class="badge is-good">เลข ${esc(numerology.name_effective_total)}</span>`);
    } catch {
      const slot = overlay.querySelector('[data-num-slot]');
      if (slot) slot.innerHTML = `<div class="modal-panel"><h4>เลขศาสตร์</h4><p class="text-2xs">ยังไม่สามารถคำนวณได้</p></div>`;
    }
  }
}

/* ----------------------------- modal base ----------------------------- */

let activeModal = null;
let previousFocus = null;

function openModal(content, label = 'รายละเอียด') {
  closeModal();
  previousFocus = document.activeElement;
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.innerHTML = `<div class="modal-shell" role="dialog" aria-modal="true" aria-label="${esc(label)}">
    <button class="icon-btn modal-close" type="button" data-modal-close aria-label="ปิด">${icon('close')}</button>
    ${content}
  </div>`;
  $('#modalRoot').append(overlay);
  document.body.classList.add('modal-open');
  activeModal = overlay;

  overlay.addEventListener('mousedown', (event) => {
    if (event.target === overlay) closeModal();
  });
  overlay.querySelectorAll('[data-modal-close]').forEach((button) => {
    button.addEventListener('click', closeModal);
  });
  overlay.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { closeModal(); return; }
    if (event.key !== 'Tab') return;
    const focusable = Array.from(overlay.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
      .filter((element) => !element.disabled && element.offsetParent !== null);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
  window.setTimeout(() => {
    const focusable = overlay.querySelector('[data-modal-close], button, [href], input, select, textarea');
    focusable?.focus?.();
  }, 30);
  return overlay;
}

function closeModal() {
  invalidateNameAnalysis();
  if (!activeModal) return;
  activeModal.remove();
  activeModal = null;
  document.body.classList.remove('modal-open');
  previousFocus?.focus?.();
  previousFocus = null;
}

/* ----------------------------- numerology ----------------------------- */

function numerologyEntry(bank, value) {
  const number = Number(value);
  if (!bank || !Number.isInteger(number) || number < 1 || number > 100) return null;
  return bank.numbers.find((item) => Number(item.number) === number) || null;
}

function numerologyBadge(level) {
  if (!level) return '';
  return `<span class="badge" style="background-color:${esc(level.color)};border-color:${esc(level.color)};color:${esc(level.textColor)}">${esc(level.emoji)} ${esc(level.label)}</span>`;
}

function smoothScrollToElement(element) {
  if (!element) return;
  element.hidden = false;
  const run = () => element.scrollIntoView({ behavior: 'smooth', block: 'start' });
  if (typeof window.requestAnimationFrame === 'function') {
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(run);
    });
  } else {
    window.setTimeout(run, 50);
  }
}

function renderNumerologyError(message, title = 'ไม่สามารถวิเคราะห์เลขศาสตร์ได้') {
  const container = $('#numerologyResult');
  if (!container) return;
  container.classList.remove('is-stack');
  container.innerHTML = `<div class="numerology-placeholder"><span class="placeholder-number">!</span><p class="section-kicker">เกิดข้อผิดพลาด</p><h2>${esc(title)}</h2><p>${esc(message || 'กรุณาลองอีกครั้ง')}</p></div>`;
}

async function loadNumerologyBank() {
  if (state.numerologyBank) return state.numerologyBank;
  const response = await fetch(`${API_BASE}/static/numerology_1-100.json?v=1`, {
    headers: { Accept: 'application/json' }
  });
  if (!response.ok) throw new Error('ไม่สามารถโหลดคลังคำทำนายเลขศาสตร์ 1–100 ได้');
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error('รูปแบบไฟล์คลังคำทำนายเลขศาสตร์ไม่ถูกต้อง');
  }
  if (!Array.isArray(data?.numbers) || !data?.levels || typeof data.levels !== 'object') {
    throw new Error('ข้อมูลคลังคำทำนายเลขศาสตร์ไม่ครบถ้วน');
  }
  for (const score of [1, 2, 3, 4, 5]) {
    if (!data.levels[String(score)]) throw new Error('ข้อมูลระดับคำทำนายเลขศาสตร์ไม่ครบถ้วน');
  }
  const seen = new Set();
  for (const item of data.numbers) {
    const number = Number(item?.number);
    const level = data.levels[String(item?.score)];
    if (
      !Number.isInteger(number) || number < 1 || number > 100 || seen.has(number) ||
      !level || typeof level.label !== 'string' || typeof level.emoji !== 'string' ||
      typeof level.color !== 'string' || typeof level.textColor !== 'string'
    ) {
      throw new Error('ข้อมูลคลังคำทำนายเลขศาสตร์ไม่ครบถ้วน');
    }
    seen.add(number);
  }
  if (seen.size !== 100) throw new Error('ข้อมูลคลังคำทำนายเลขศาสตร์ไม่ครบ 1–100');
  state.numerologyBank = data;
  return data;
}

async function calculateNumerology(event) {
  event?.preventDefault?.();
  const name = ($('#numName')?.value || '').trim();
  if (!name) {
    toast('ใส่ชื่อก่อนเปิดแผนที่ตัวเลข');
    $('#numName')?.focus();
    return;
  }
  const payload = {
    name,
    surname: ($('#numSurname')?.value || '').trim() || null,
    birth_date: $('#numBirthDate')?.value || null,
    weekday_id: $('#numWeekday')?.value || null,
    strict_galkini: Boolean($('#numStrictGalkini')?.checked)
  };
  const container = $('#numerologyResult');
  container.classList.remove('is-stack');
  container.innerHTML = `<div class="numerology-placeholder"><span class="placeholder-number" aria-hidden="true">…</span><p class="section-kicker">กำลังประมวลผล</p><h2>กำลังวิเคราะห์เลขศาสตร์…</h2><p>ระบบกำลังแปลงอักษรเป็นตัวเลขและเปิดคลังความหมาย</p></div>`;
  try {
    const [data, bank] = await Promise.all([
      api('/api/numerology', {
        method: 'POST',
        body: JSON.stringify(payload),
        timeout: 30000
      }),
      loadNumerologyBank()
    ]);
    state.numerologyData = data;
    renderNumerologyResult(data, bank);
    container.hidden = false;
    smoothScrollToElement(container);
  } catch (error) {
    renderNumerologyError(error.message);
    toast(error.message || 'คำนวณเลขศาสตร์ไม่สำเร็จ', 'error');
  }
}

function numerologyBreakdownHtml(items) {
  return (items || []).map((item) => `<span class="num-letter"><b>${esc(item.char)}</b><span>${item.value}</span></span>`).join('');
}

function numerologyPartBadge(bank, effectiveTotal, fallbackClassification) {
  const entry = numerologyEntry(bank, effectiveTotal);
  const level = entry && bank ? bank.levels[String(entry.score)] : null;
  if (entry && level) return numerologyBadge(level);
  const label = fallbackClassification?.label_th;
  return label ? `<span class="badge">${esc(label)}</span>` : '';
}

function numerologyReductionNote(rawTotal, effectiveTotal) {
  const raw = Number(rawTotal);
  const effective = Number(effectiveTotal);
  if (!Number.isFinite(raw) || !Number.isFinite(effective) || raw === effective) return '';
  return `<span class="numerology-total-note">ผลรวมดิบ ${fmt(raw)} · ปรับลดตามกฎเลขศาสตร์ 1–100</span>`;
}

function renderNumerologyResult(data, bank = state.numerologyBank) {
  const container = $('#numerologyResult');
  if (!container) return;
  const resultNumber = Number(data.name_effective_total ?? data.name_total);
  const entry = numerologyEntry(bank, resultNumber);
  const level = entry ? bank.levels[String(entry.score)] : null;
  if (!entry || !level) {
    renderNumerologyError('ผลลัพธ์ต้องอยู่ในช่วง 1–100 และต้องมีข้อมูลในคลังคำทำนาย');
    toast('ไม่พบข้อมูลคำทำนายสำหรับเลขนี้', 'error');
    return;
  }
  const levelBadge = numerologyBadge(level);
  const meaningText = data.total_meaning?.meaning_th || '';
  const nameBreakdown = numerologyBreakdownHtml(data.breakdown);
  const galkini = data.galkini ? `<span class="badge ${data.galkini.passed ? 'is-good' : 'is-warn'}">${data.galkini.passed ? 'ผ่านกาลกิณี' : `กาลกิณี: ${(data.galkini.hit_chars || []).join(' ')}`}</span>` : '';
  const hasSurname = Boolean(data.surname && data.surname_total !== null && data.surname_total !== undefined);

  let surnameCard = '';
  let fullCard = '';
  if (hasSurname) {
    const surnameEffective = Number(data.surname_effective_total ?? data.surname_total);
    const surnameMeaning = data.surname_total_meaning?.meaning_th || '';
    const surnameBadge = numerologyPartBadge(bank, surnameEffective, data.surname_classification);
    surnameCard = `<section class="numerology-card numerology-card-surname" data-numerology-part="surname" aria-labelledby="numerologySurnameTitle">
      <div class="numerology-card-head">
        <h3 class="numerology-card-title" id="numerologySurnameTitle">นามสกุล</h3>
        <span class="numerology-card-subject">${esc(data.surname)}</span>
      </div>
      <p class="section-kicker">อักษร → ตัวเลข</p>
      <div class="numerology-breakdown">${numerologyBreakdownHtml(data.surname_breakdown) || '<span class="field-note">ไม่มีข้อมูลอักษร</span>'}</div>
      <div class="numerology-total-block">
        <strong class="numerology-total-number">${fmt(surnameEffective)}</strong>
        <span class="numerology-total-caption">ผลรวมนามสกุล</span>
        ${numerologyReductionNote(data.surname_total, surnameEffective)}
      </div>
      <p class="section-kicker">ความหมายเลข ${fmt(surnameEffective)}</p>
      <div class="meaning-scroll"><p class="numerology-full-text">${esc(surnameMeaning || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p></div>
      <div class="numerology-rating">${surnameBadge}</div>
    </section>`;

    if (
      data.full_total !== null && data.full_total !== undefined &&
      data.full_effective_total !== null && data.full_effective_total !== undefined
    ) {
      const fullEffective = Number(data.full_effective_total);
      const fullMeaning = data.full_total_meaning?.meaning_th || '';
      const fullBadge = numerologyPartBadge(bank, fullEffective, data.full_classification);
      const fullItems = (data.full_breakdown && data.full_breakdown.length)
        ? data.full_breakdown
        : [...(data.breakdown || []), ...(data.surname_breakdown || [])];
      fullCard = `<section class="numerology-card numerology-card-full" data-numerology-part="full" aria-labelledby="numerologyFullTitle">
        <div class="numerology-card-head">
          <h3 class="numerology-card-title" id="numerologyFullTitle">ผลรวมชื่อ + นามสกุล</h3>
          <span class="numerology-card-subject">${esc(data.name)} + ${esc(data.surname)}</span>
        </div>
        <p class="section-kicker">อักษร → ตัวเลข</p>
        <div class="numerology-breakdown">${numerologyBreakdownHtml(fullItems) || '<span class="field-note">ไม่มีข้อมูลอักษร</span>'}</div>
        <div class="numerology-total-block">
          <strong class="numerology-total-number">${fmt(fullEffective)}</strong>
          <span class="numerology-total-caption">ผลรวมชื่อ + นามสกุล</span>
          ${numerologyReductionNote(data.full_total, fullEffective)}
        </div>
        <p class="section-kicker">ความหมายเลข ${fmt(fullEffective)}</p>
        <div class="meaning-scroll"><p class="numerology-full-text">${esc(fullMeaning || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p></div>
        <div class="numerology-rating">${fullBadge}</div>
      </section>`;
    }
  }

  container.classList.add('is-stack');
  container.innerHTML = `<div class="numerology-result-stack">
    <section class="numerology-card numerology-card-name" data-numerology-part="name">
      <div class="numerology-result-inner">
        <div class="numerology-hero">
          <span class="placeholder-number">${fmt(resultNumber)}</span>
          <h3>${esc(data.name)}</h3>
          <p>${esc(level.label)}</p>
          <div class="numerology-kpis">
            <div class="numerology-kpi"><strong>${fmt(data.name_total)}</strong><span>ผลรวมดิบ</span></div>
            <div class="numerology-kpi"><strong>${fmt(data.digital_root)}</strong><span>เลขฐาน</span></div>
            <div class="numerology-kpi"><strong>${entry.score}/5</strong><span>คะแนน</span></div>
            <div class="numerology-kpi"><strong>${esc(level.label)}</strong><span>ระดับ</span></div>
          </div>
          <div class="filter-actions" style="width:100%;margin-top:14px"><button class="btn btn-primary" type="button" data-action="save-num" data-name="${esc(data.name)}" data-total="${data.name_effective_total}">${icon('heart')} บันทึกชื่อนี้</button></div>
        </div>
        <div>
          <p class="section-kicker">อักษร → ตัวเลข</p>
          <div class="numerology-breakdown">${nameBreakdown || '<span class="field-note">ไม่มีข้อมูลอักษร</span>'}</div>
          <p class="section-kicker">ความหมายเลข ${fmt(resultNumber)}</p>
          <div class="meaning-scroll"><p class="numerology-full-text">${esc(meaningText || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p></div>
          <div class="numerology-rating">${galkini}${levelBadge}</div>
        </div>
      </div>
    </section>
    ${surnameCard}
    ${fullCard}
  </div>`;
}

async function loadNumberReference() {
  const container = $('#numberReference');
  if (!container) return;
  if (state.numberRefs) {
    renderNumberReference();
    return;
  }
  container.innerHTML = Array.from({ length: 30 }, () => `<div class="skeleton" style="height:82px"></div>`).join('');
  try {
    const [bank, meanings] = await Promise.all([
      loadNumerologyBank(),
      api('/api/numerology/numbers', { timeout: 20000 })
    ]);
    const meaningItems = meanings?.items;
    if (!Array.isArray(meaningItems) || meaningItems.length !== 100) {
      throw new Error('ข้อมูลความหมายเลข 1–100 ไม่ครบถ้วน');
    }
    const meaningMap = new Map(meaningItems.map((item) => [Number(item.number), item.meaning_th]));
    state.numberRefs = [...bank.numbers]
      .sort((a, b) => Number(a.number) - Number(b.number))
      .map((item) => ({
        number: Number(item.number),
        score: item.score,
        meaning_th: meaningMap.get(Number(item.number))
      }))
      .filter((item) => (
        item.number >= 1 && item.number <= 100 && typeof item.meaning_th === 'string' && item.meaning_th.length > 0
      ));
    if (state.numberRefs.length !== 100) {
      throw new Error('ข้อมูลความหมายเลข 1–100 ไม่ครบถ้วน');
    }
  } catch {
    state.numberRefs = [];
  }
  renderNumberReference();
}

function renderNumberReference() {
  const container = $('#numberReference');
  if (!container) return;
  if (!state.numberRefs?.length) {
    container.innerHTML = '<p class="field-note">ไม่สามารถโหลดความหมายเลขได้</p>';
    return;
  }
  container.innerHTML = state.numberRefs.map((item) => {
    const level = state.numerologyBank?.levels[String(item.score)];
    return `<button class="number-ref-card" type="button" data-action="open-number" data-number="${item.number}">
      <strong>${item.number}</strong>
      <span>${esc(level?.label || '')}</span>
    </button>`;
  }).join('');
}

function showNumberMeaning(number) {
  const box = $('#numberMeaningBox');
  const item = state.numberRefs?.find((ref) => Number(ref.number) === Number(number));
  const level = item ? state.numerologyBank?.levels[String(item.score)] : null;
  if (!box || !item || !level) return;
  box.innerHTML = `
    <div class="number-meaning-head">
      <div>
        <p class="section-kicker">ความหมายเลข</p>
        <h3>เลข ${item.number} · ${esc(level.label)}</h3>
      </div>
      ${numerologyBadge(level)}
    </div>
    <div class="meaning-scroll"><p class="numerology-full-text">${esc(item.meaning_th || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p></div>`;
  smoothScrollToElement(box);
}

function openNumberModal(number) {
  const item = state.numberRefs?.find((ref) => Number(ref.number) === Number(number));
  const level = item ? state.numerologyBank?.levels[String(item.score)] : null;
  if (!item || !level) return;
  openModal(`
    <div class="modal-hero-copy" style="padding:18px 6px 0">
      <p class="section-kicker">ความหมายเลข</p>
      <h2 style="margin-top:6px">เลข ${item.number} · ${esc(level.label)}</h2>
      <p style="margin-top:8px">คะแนน ${item.score}/5</p>
    </div>
    <div class="modal-body">
      <p class="numerology-full-text">${esc(item.meaning_th || 'ไม่พบคำอธิบายสำหรับเลขนี้')}</p>
      <div class="numerology-rating" style="margin-top:16px">${numerologyBadge(level)}</div>
    </div>
  `, `ความหมายเลข ${number}`);
}

/* ----------------------------- navigation / events ----------------------------- */

function navigate(page) {
  const allowed = ['home', 'zodiac', 'birthday-letters', 'search', 'compound', 'favorites', 'numerology', 'sources', 'contact', 'privacy'];
  const target = allowed.includes(page) ? page : 'home';
  state.activeTab = target;
  $$('.page').forEach((element) => element.classList.toggle('is-active', element.dataset.page === target));
  $$('.nav-link[data-route], .bottom-nav a[data-route]').forEach((link) => {
    const active = link.dataset.route === target;
    link.classList.toggle('is-active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  document.title = PAGE_TITLES[target] || PAGE_TITLES.home;
  if (target === 'compound') populateCompoundWeekdays();
  closeModal();
  closeFilterPanel();
  if (target === 'favorites') loadFavorites();
  if (target === 'numerology') loadNumberReference();
  window.scrollTo(0, 0);
}

function go(page, sub = '') {
  const hash = sub ? `${page}/${sub}` : page;
  if (window.location.hash === `#${hash}`) applyRoute();
  else window.location.hash = hash;
}

function applyRoute() {
  const raw = window.location.hash.replace(/^#/, '') || 'home';
  const [page, sub] = raw.split('/');
  navigate(page);
  if (page === 'zodiac' && sub && state.loaded) {
    openZodiacModal(decodeURIComponent(sub));
  }
}

function openFilterPanel() {
  $('#filterPanel')?.classList.add('is-open');
  document.body.classList.add('filter-open');
  const scrim = $('#filterScrim');
  if (scrim) scrim.hidden = false;
}

function closeFilterPanel() {
  $('#filterPanel')?.classList.remove('is-open');
  document.body.classList.remove('filter-open');
  const scrim = $('#filterScrim');
  if (scrim) scrim.hidden = true;
}

function resetSearch() {
  state.search.traits = [];
  state.search.birthDate = '';
  state.search.birthTime = '';
  state.search.gender = 'any';
  state.search.zodiacId = '';
  state.search.strictGalkini = false;
  state.search.includeNumerology = true;
  state.search.result = null;
  state.search.aiResult = null;
  state.search.filtered = { real: [], nick: [] };
  if ($('#meaningQuery')) $('#meaningQuery').value = '';
  if ($('#aiQuery')) $('#aiQuery').value = '';
  if ($('#birthDate')) $('#birthDate').value = '';
  if ($('#birthTime')) $('#birthTime').value = '';
  if ($('#zodiacSelect')) $('#zodiacSelect').value = '';
  if ($('#strictGalkini')) $('#strictGalkini').checked = false;
  renderTraitChips();
  setGender('any');
  showSearchIntro();
}

function useZodiacForSearch(zodiacId) {
  setSearchMode('meaning');
  if ($('#zodiacSelect')) $('#zodiacSelect').value = zodiacId;
  closeModal();
  go('search');
  window.setTimeout(() => runSearch(), 180);
}

function openNumerologyForName(name) {
  closeModal();
  go('numerology');
  const run = () => {
    const input = $('#numName');
    if (input) input.value = name;
    $('#numerologyForm')?.requestSubmit();
  };
  if (state.activeTab === 'numerology') {
    window.setTimeout(run, 120);
  } else {
    window.setTimeout(run, 320);
  }
}

function openDrawer() {
  const drawer = $('#mobileDrawer');
  if (!drawer) return;
  drawer.hidden = false;
  requestAnimationFrame(() => drawer.classList.add('is-open'));
  $('#menuToggle')?.setAttribute('aria-expanded', 'true');
  document.body.classList.add('drawer-open');
}

function closeDrawer() {
  const drawer = $('#mobileDrawer');
  if (!drawer || drawer.hidden) return;
  drawer.classList.remove('is-open');
  $('#menuToggle')?.setAttribute('aria-expanded', 'false');
  document.body.classList.remove('drawer-open');
  window.setTimeout(() => { drawer.hidden = true; }, state.reduceMotion ? 0 : 320);
}

function bindEvents() {
  document.addEventListener('click', (event) => {
    const route = event.target.closest('[data-route]');
    if (route) {
      event.preventDefault();
      if (route.dataset.searchMode) setSearchMode(route.dataset.searchMode);
      go(route.dataset.route);
      return;
    }
    const action = event.target.closest('[data-action]');
    if (action) {
      const dataset = action.dataset;
      if (dataset.action === 'fav') {
        const item = cachedItem(dataset.kind, dataset.id);
        if (item) toggleFavorite(item);
      } else if (dataset.action === 'detail') {
        const item = cachedItem(dataset.kind, dataset.id) || state.favorites.find((favorite) => favorite.item_id === dataset.id);
        if (item && item.name) {
          if (item.item_type) {
            openNameModal({
              ...item,
              kind: item.item_type,
              id: item.item_id,
              score_100: item.metadata?.score || 0,
              roman: item.metadata?.roman || '',
              traits: item.metadata?.traits || [],
              source_url: item.metadata?.source_url || null
            });
          } else {
            openNameModal(item);
          }
        }
      } else if (dataset.action === 'unfav') {
        removeFavorite(dataset.favId);
      } else if (dataset.action === 'note') {
        const favorite = state.favorites.find((item) => String(item.id) === String(dataset.favId));
        if (favorite) openNoteModal(favorite);
      } else if (dataset.action === 'ai-analyze') {
        analyzeNameWithAi(action);
      } else if (dataset.action === 'ai-compare-favorites') {
        runFavoritesAiCompare();
      } else if (dataset.action === 'num') {
        openNumerologyForName(dataset.name);
      } else if (dataset.action === 'zodiac-search') {
        useZodiacForSearch(dataset.zodiacId);
      } else if (dataset.action === 'save-num') {
        saveNumerologyFavorite(dataset.name, dataset.total);
      } else if (dataset.action === 'save-compound') {
        saveCompoundFavorite(Number(dataset.index || 0));
      } else if (dataset.action === 'compound-num') {
        const item = state.compound.aiResult?.items?.[Number(dataset.index || 0)];
        if (item) openCompoundNumerologyModal(item);
      } else if (dataset.action === 'open-number') {
        showNumberMeaning(dataset.number);
      }
      return;
    }
    const homeZodiac = event.target.closest('[data-home-zodiac]');
    if (homeZodiac) {
      event.preventDefault();
      selectHomeZodiac(homeZodiac.dataset.homeZodiac);
      return;
    }
    const zodiac = event.target.closest('[data-zodiac]');
    if (zodiac) {
      event.preventDefault();
      openZodiacModal(zodiac.dataset.zodiac);
    }
  });

  window.addEventListener('hashchange', applyRoute);

  $('#motionToggle')?.addEventListener('click', toggleMotion);
  $('#footerMotion')?.addEventListener('click', toggleMotion);
  $('#privacyAccept')?.addEventListener('click', acceptPrivacy);
  $('#deleteMyData')?.addEventListener('click', deleteMyData);
  $('#menuToggle')?.addEventListener('click', openDrawer);
  $('#menuClose')?.addEventListener('click', closeDrawer);
  $('#mobileDrawer')?.addEventListener('click', (event) => {
    if (event.target.closest('[data-route]')) closeDrawer();
  });
  $('#homeTraitChips')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-home-trait]');
    if (!chip) return;
    const id = chip.dataset.homeTrait;
    if (state.homeTraits.includes(id)) state.homeTraits = state.homeTraits.filter((trait) => trait !== id);
    else state.homeTraits.push(id);
    renderHomeTraitChips();
  });
  $('#homeFilterForm')?.addEventListener('submit', (event) => {
    event.preventDefault();
    const query = ($('#homeMeaningQuery')?.value || '').trim();
    if (!query && !state.homeTraits.length) {
      toast('พิมพ์ความหมายหรือเลือกนิสัยก่อนค้นหา');
      $('#homeMeaningQuery')?.focus();
      return;
    }
    state.search.traits = [...state.homeTraits];
    state.search.mode = 'meaning';
    const meaning = $('#meaningQuery');
    if (meaning) meaning.value = query;
    setSearchMode('meaning');
    renderTraitChips();
    go('search');
    window.setTimeout(() => runSearch(), 200);
  });
  $('#homeCuratedTabs')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-curated-type]');
    if (button) setHomeCuratedType(button.dataset.curatedType);
  });
  $('#homeFilterClear')?.addEventListener('click', () => {
    state.homeTraits = [];
    const input = $('#homeMeaningQuery');
    if (input) input.value = '';
    renderHomeTraitChips();
    input?.focus();
  });
  $('#openFilters')?.addEventListener('click', openFilterPanel);
  $('#closeFilters')?.addEventListener('click', closeFilterPanel);
  $('#filterScrim')?.addEventListener('click', closeFilterPanel);

  $('#modeSwitch')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-mode]');
    if (button) setSearchMode(button.dataset.mode);
  });
  $('#genderSwitch')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-gender]');
    if (button) setGender(button.dataset.gender);
  });
  $('#traitChips')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-trait]');
    if (!chip) return;
    const id = chip.dataset.trait;
    if (state.search.traits.includes(id)) state.search.traits = state.search.traits.filter((trait) => trait !== id);
    else state.search.traits.push(id);
    renderTraitChips();
  });
  $('#quickQueries')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-query]');
    if (!button) return;
    const input = $('#meaningQuery');
    if (input) input.value = button.dataset.query;
    state.search.traits = [];
    renderTraitChips();
    runSearch();
  });
  $('#meaningQuery')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      runSearch();
    }
  });
  $('#aiExamples')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-ai-query]');
    if (!button) return;
    const input = $('#aiQuery');
    if (input) input.value = button.dataset.aiQuery;
    runAiSearch();
  });
  $('#aiQuery')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      runAiSearch();
    }
  });
  $('#searchBtn')?.addEventListener('click', () => (state.search.mode === 'ai' ? runAiSearch() : runSearch()));
  $('#emptyReset')?.addEventListener('click', resetSearch);
  $('#clearFilters')?.addEventListener('click', resetSearch);

  $('#resultTabs')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-result-type]');
    if (!button) return;
    state.search.activeResultType = button.dataset.resultType;
    renderResults();
  });

  $('#favoriteTypeSwitch')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-fav-type]');
    if (!button) return;
    state.favoriteType = button.dataset.favType;
    $$('#favoriteTypeSwitch button').forEach((item) => {
      const active = item.dataset.favType === state.favoriteType;
      item.classList.toggle('is-active', active);
      item.setAttribute('aria-selected', String(active));
    });
    renderFavorites();
  });

  $('#compareFavorites')?.addEventListener('click', () => {
    state.compareVisible = !state.compareVisible;
    renderFavorites();
  });

  $('#weekdayTabs')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-weekday]');
    if (!button) return;
    state.selectedWeekday = button.dataset.weekday;
    renderWeekdayTabs();
    renderLetterPanel(state.selectedWeekday);
  });

  $('#numerologyForm')?.addEventListener('submit', calculateNumerology);

  $('#compoundForm')?.addEventListener('submit', (event) => {
    event.preventDefault();
    runCompoundAiCreate();
  });
  $('#compoundNewBtn')?.addEventListener('click', () => {
    runCompoundAiCreate();
  });
  $('#compoundPromptChips')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-prompt]');
    if (!button) return;
    const input = $('#compoundPromptInput');
    if (!input) return;
    input.value = button.dataset.prompt || '';
    input.focus();
  });

  $('#clearFavorites')?.addEventListener('click', () => {
    if (!state.favorites.length) return;
    confirmModal('ล้างรายการชื่อโปรดทั้งหมด', 'รายการชื่อโปรดทั้งหมดจะถูกลบออกจากอุปกรณ์นี้', 'ล้างรายการ', async () => {
      try {
        await api('/api/favorites', {
          method: 'DELETE',
          headers: { 'X-Client-Id': state.clientId }
        });
        await loadFavorites();
        toast('ล้างรายการชื่อโปรดแล้ว');
      } catch (error) {
        toast(error.message || 'ล้างรายการชื่อโปรดไม่สำเร็จ', 'error');
      }
    });
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeFilterPanel();
      closeDrawer();
      if (activeModal) closeModal();
    }
  });

  const header = $('.site-header');
  const syncHeader = () => header?.classList.toggle('is-scrolled', window.scrollY > 12);
  window.addEventListener('scroll', syncHeader, { passive: true });
  syncHeader();
  window.addEventListener('resize', () => {
    if (window.innerWidth > 900) closeDrawer();
  }, { passive: true });
}

async function saveNumerologyFavorite(name, total) {
  if (!state.privacyAccepted) {
    renderPrivacyState();
    toast('โปรดรับทราบนโยบายความเป็นส่วนตัวก่อนบันทึกชื่อ');
    return;
  }
  try {
    const existing = state.favorites.find((favorite) => favorite.name === name);
    if (existing) {
      toast('ชื่อนี้อยู่ในรายการชื่อโปรดแล้ว');
      return;
    }
    await api('/api/favorites', {
      method: 'POST',
      headers: { 'X-Client-Id': state.clientId },
      body: JSON.stringify({
        item_type: 'custom',
        item_id: `custom-num-${name}`,
        name,
        meaning: `ผลรวมเลขศาสตร์ ${total}`,
        metadata: { numerology: Number(total), source: 'numerology' }
      })
    });
    await loadFavorites();
    toast(`บันทึก “${name}” ในรายการชื่อโปรดแล้ว`, 'success');
  } catch (error) {
    toast(error.message || 'บันทึกชื่อไม่สำเร็จ', 'error');
  }
}

/* ----------------------------- pan mode ----------------------------- */

function setupPanToggle() {
  const btn = $('#panToggle');
  if (!btn) return;
  btn.addEventListener('click', () => {
    document.body.classList.toggle('pannable');
    const on = document.body.classList.contains('pannable');
    btn.setAttribute('aria-pressed', String(on));
    btn.textContent = on ? 'ปิดการขยับรูป' : 'ขยับรูป';
  });
}

function setupPanDrag() {
  document.addEventListener('pointerdown', (event) => {
    if (!document.body.classList.contains('pannable')) return;
    const container = event.target.closest('.hero, .zodiac-wheel-panel');
    if (!container) return;
    const img = container.querySelector('img');
    if (!img) return;
    let startX = event.clientX;
    let startY = event.clientY;
    img.style.transition = 'none';
    const onMove = (ev) => {
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      img.style.transform = `translate(${dx}px, ${dy}px)`;
    };
    const onEnd = () => {
      img.style.transition = '';
      img.removeEventListener('pointermove', onMove);
      img.removeEventListener('pointerup', onEnd);
      img.removeEventListener('pointercancel', onEnd);
    };
    img.addEventListener('pointermove', onMove);
    img.addEventListener('pointerup', onEnd);
    img.addEventListener('pointercancel', onEnd);
  });
}

/* ----------------------------- video toggle ----------------------------- */

function setupVideoToggle() {
  const btn = $('#videoToggle');
  if (!btn) return;
  const updateLabel = () => {
    const videos = [...document.querySelectorAll('video')];
    const nowPlaying = videos.some((video) => !video.paused);
    btn.setAttribute('aria-pressed', String(nowPlaying));
    btn.textContent = nowPlaying ? 'หยุดการเล่นวิดีโอ' : 'เล่นวิดีโอ';
  };
  btn.addEventListener('click', () => {
    const videos = [...document.querySelectorAll('video')];
    const anyPlaying = videos.some((video) => !video.paused);
    videos.forEach((video) => {
      if (anyPlaying) video.pause();
      else video.play();
    });
    updateLabel();
  });
  updateLabel();
  setTimeout(updateLabel, 500);
}
/* ----------------------------- init ----------------------------- */

async function init() {
  document.documentElement.classList.add('js');
  state.clientId = getClientId();
  try { state.privacyAccepted = localStorage.getItem('namdara-privacy-ack') === '1'; } catch { state.privacyAccepted = false; }
  const storedMotion = (() => {
    try { return localStorage.getItem('thai-zodiac-reduce-motion'); } catch { return null; }
  })();
  state.reduceMotion = storedMotion === '1' || (!storedMotion && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  starfield = setupStarfield();
  applyMotionState();
  bindEvents();
  setupPanToggle();
  setupPanDrag();
  setupVideoToggle();
  const year = $('#footerYear');
  if (year) year.textContent = String(new Date().getFullYear() + 543);
  await loadCore();
  try { await loadNumerologyBank(); } catch { /* numerology views show the load error when used */ }
  await loadFavorites();
  populateCompoundWeekdays();
  state.loaded = true;
  applyRoute();
}

document.addEventListener('DOMContentLoaded', init);
