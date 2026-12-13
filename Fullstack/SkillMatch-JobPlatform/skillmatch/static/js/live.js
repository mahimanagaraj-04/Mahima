// Real-time updates via Server-Sent Events (no extra libraries needed).
// One persistent connection per tab listens on /stream and reacts instantly
// to: new job postings (job board), new applications (employer), and
// application status changes (worker) -- no page refresh required.

function ensureToastContainer() {
  let el = document.getElementById('toastContainer');
  if (!el) {
    el = document.createElement('div');
    el.id = 'toastContainer';
    el.className = 'toast-container';
    document.body.appendChild(el);
  }
  return el;
}

function showToast(message) {
  const container = ensureToastContainer();
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = message;
  container.appendChild(toast);
  requestAnimationFrame(() => toast.classList.add('toast-in'));
  setTimeout(() => {
    toast.classList.remove('toast-in');
    setTimeout(() => toast.remove(), 400);
  }, 5000);
}

function initLiveUpdates() {
  if (!window.EventSource) return; // very old browser fallback: no live updates, rest of app still works
  const es = new EventSource('/stream');

  es.addEventListener('new_application', (e) => {
    const data = JSON.parse(e.data);
    showToast(`New applicant: ${data.worker_name} applied for "${data.job_title}"`);
    const countEl = document.getElementById('applicant-count-' + data.job_id);
    if (countEl) countEl.textContent = data.applicant_count;
  });

  es.addEventListener('application_status', (e) => {
    const data = JSON.parse(e.data);
    showToast(`Your application for "${data.job_title}" was ${data.status}.`);
    const label = document.getElementById('status-label-app-' + data.application_id);
    if (label) {
      label.textContent = data.status;
      label.className = 'status-pill status-' + data.status;
    }
  });

  es.addEventListener('new_job', (e) => {
    const data = JSON.parse(e.data);
    showToast(`New job posted: ${data.title} — ${data.location}`);
    // If the live job-search page is open, refresh its results automatically.
    if (typeof window.fetchJobs === 'function') {
      window.fetchJobs();
    }
  });

  // EventSource auto-reconnects on drop; nothing extra needed here.
}

document.addEventListener('DOMContentLoaded', initLiveUpdates);
