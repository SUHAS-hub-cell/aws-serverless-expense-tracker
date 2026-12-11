'use strict';

const C = window.CONFIG;
const CATEGORIES = ['Food', 'Transport', 'Shopping', 'Bills', 'Health', 'Salary', 'Other'];
const TOKEN_KEY = 'id_token';
const VERIFIER_KEY = 'pkce_verifier';
const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const $ = (id) => document.getElementById(id);

/* ---------- Cognito Hosted UI: authorization code flow with PKCE ---------- */
const b64url = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)))
  .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

async function login() {
  const verifier = b64url(crypto.getRandomValues(new Uint8Array(32)));
  sessionStorage.setItem(VERIFIER_KEY, verifier);
  const challenge = b64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
  const params = new URLSearchParams({
    response_type: 'code', client_id: C.clientId, redirect_uri: C.redirectUri,
    scope: 'openid email', code_challenge: challenge, code_challenge_method: 'S256',
  });
  location.href = `${C.cognitoDomain}/oauth2/authorize?${params}`;
}

async function completeLogin() {
  const code = new URLSearchParams(location.search).get('code');
  if (!code) return;
  const res = await fetch(`${C.cognitoDomain}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: C.clientId, code,
      redirect_uri: C.redirectUri, code_verifier: sessionStorage.getItem(VERIFIER_KEY) || '',
    }),
  });
  history.replaceState({}, '', location.pathname);      // remove ?code=... from the address bar
  sessionStorage.removeItem(VERIFIER_KEY);
  if (res.ok) sessionStorage.setItem(TOKEN_KEY, (await res.json()).id_token);
}

function token() {
  const t = sessionStorage.getItem(TOKEN_KEY);
  if (!t) return null;
  try {
    const payload = JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    if (payload.exp * 1000 > Date.now()) return t;
  } catch { /* fall through */ }
  sessionStorage.removeItem(TOKEN_KEY);
  return null;
}

function logout() {
  sessionStorage.removeItem(TOKEN_KEY);
  const p = new URLSearchParams({ client_id: C.clientId, logout_uri: C.redirectUri });
  location.href = `${C.cognitoDomain}/logout?${p}`;
}

/* ---------- API ---------- */
async function api(path, options = {}) {
  const res = await fetch(C.apiUrl + path, {
    ...options,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token()}` },
  });
  if (res.status === 401) { sessionStorage.removeItem(TOKEN_KEY); show(false); throw new Error('Session expired'); }
  const body = res.status === 204 ? null : await res.json();
  if (!res.ok) throw new Error(body?.message || 'Request failed');
  return body;
}

/* ---------- UI ---------- */
function show(loggedIn) {
  $('loginView').hidden = loggedIn;
  $('appView').hidden = !loggedIn;
  $('logout').hidden = !loggedIn;
}

async function refresh() {
  const [items, summary] = await Promise.all([api('/expenses'), api('/summary')]);
  $('balance').textContent = money.format(summary.balance);
  $('income').textContent = money.format(summary.income);
  $('expense').textContent = money.format(summary.expense);
  $('list').replaceChildren(...items.map(row));
}

function row(item) {
  const li = document.createElement('li');
  const left = document.createElement('div');
  const title = document.createElement('span');
  title.textContent = item.title;                         // textContent prevents HTML injection
  const meta = document.createElement('small');
  meta.textContent = `${item.category} • ${item.date}`;
  left.append(title, meta);

  const amount = document.createElement('strong');
  amount.className = item.type;
  amount.textContent = (item.type === 'income' ? '+' : '−') + money.format(item.amount);

  const del = document.createElement('button');
  del.textContent = '✕';
  del.setAttribute('aria-label', `Delete ${item.title}`);
  del.addEventListener('click', () => run(() => api(`/expenses/${encodeURIComponent(item.id)}`, { method: 'DELETE' })));

  li.append(left, amount, del);
  return li;
}

async function run(action) {
  $('msg').textContent = '';
  try { await action(); await refresh(); } catch (err) { $('msg').textContent = err.message; }
}

async function init() {
  CATEGORIES.forEach((c) => $('category').add(new Option(c, c)));
  $('date').value = new Date().toISOString().slice(0, 10);
  $('login').addEventListener('click', login);
  $('logout').addEventListener('click', logout);
  $('form').addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      await api('/expenses', { method: 'POST', body: JSON.stringify({
        title: $('title').value.trim(), amount: Number($('amount').value),
        type: $('type').value, category: $('category').value, date: $('date').value,
      }) });
      $('title').value = ''; $('amount').value = '';
    });
  });

  await completeLogin();
  if (token()) { show(true); run(async () => {}); } else { show(false); }
}

init();
