// ══════════════════════════════════════════════════════════════════
//  Client Database (API Fetch)
//  All API calls go to the Flask backend at /api/*
//  Works whether the page is opened via file:// or localhost:3000
// ══════════════════════════════════════════════════════════════════

const CLIENT_BASE = window.location.origin.startsWith('file')
  ? 'http://localhost:3000'
  : '';

function clientFetch(url, options = {}) {
  const fullUrl = url.startsWith('http') ? url : CLIENT_BASE + url;
  options.credentials = options.credentials || 'include';
  return fetch(fullUrl, options);
}

// No IndexedDB needed — using server-side SQLite via Flask
function initClientDB() {
  return Promise.resolve();
}

// ── Save a new application to server ────────────────────────────
async function saveApplication(appData) {
  const res = await clientFetch('/api/applications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(appData)
  });
  const result = await res.json();
  if (!res.ok || !result.success) {
    throw new Error(result.error || 'Failed to save application');
  }
  return result.id;
}

// ── Fetch applications by phone number from server ─────────────
async function getApplicationsByPhone(phone) {
  const res  = await clientFetch(`/api/applications?phone=${encodeURIComponent(phone)}`);
  if (!res.ok) throw new Error('Server error: ' + res.status);
  const data = await res.json();
  if (data.error) throw new Error(data.error);
  return Array.isArray(data) ? data : [];
}

// ── Fetch appointments by phone number from server ─────────────
async function getAppointmentsByPhone(phone) {
  const res  = await clientFetch(`/api/appointments?phone=${encodeURIComponent(phone)}`);
  if (!res.ok) throw new Error('Server error: ' + res.status);
  const data = await res.json();
  if (data.error) throw new Error(data.error);
  return Array.isArray(data) ? data : [];
}

// ── Save a new appointment to server ────────────────────────────
async function saveAppointment(apptData) {
  const res = await clientFetch('/api/appointments', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(apptData)
  });
  const result = await res.json();
  if (!res.ok || !result.success) {
    throw new Error(result.error || 'Failed to book appointment');
  }
  return result.id;
}

// ── Toast notification (shared across client pages) ────────────
function showToast(msg, type = 'success') {
  const toast = document.getElementById('toast');
  if (!toast) return;

  const typeMap = {
    success: 'success-toast',
    error:   'error-toast',
    warn:    'warn-toast',
    warning: 'warn-toast',
    info:    'info-toast',
  };

  toast.textContent = msg;
  toast.className   = typeMap[type] || 'info-toast';
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 3800);
}
