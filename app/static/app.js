/* Paisa Ledger — frontend logic.
   No framework: this is a small internal tool, vanilla JS keeps it
   inspectable in one file and trivial to run with zero build step. */

const dropzone = document.getElementById('dropzone');
const fileInput = document.getElementById('file-input');
const browseBtn = document.getElementById('browse-btn');
const statusLine = document.getElementById('status-line');
const receiptStrip = document.getElementById('receipt-strip');
const expenseCount = document.getElementById('expense-count');
const healthPill = document.getElementById('health-pill');

function setStatus(message, type) {
  statusLine.textContent = message;
  statusLine.className = 'status-line' + (type ? ' ' + type : '');
}

async function checkHealth() {
  try {
    const res = await fetch('/health');
    const data = await res.json();
    if (data.status === 'healthy' && data.db === 'ok') {
      healthPill.textContent = 'system ok';
      healthPill.className = 'health-pill ok';
    } else {
      healthPill.textContent = 'degraded';
      healthPill.className = 'health-pill error';
    }
  } catch {
    healthPill.textContent = 'unreachable';
    healthPill.className = 'health-pill error';
  }
}

function renderReceiptRow(expense) {
  const row = document.createElement('article');
  row.className = 'receipt-row' + (expense.confidence < 0.5 ? ' needs-review' : '');
  row.dataset.id = expense.expense_id ?? expense.id;

  const amountText = expense.amount != null
    ? `₹${Number(expense.amount).toFixed(2)}`
    : '<span class="unknown">—</span>';

  row.innerHTML = `
    <div class="receipt-amount">${amountText}</div>
    <div class="receipt-mid">
      <div class="receipt-merchant">${expense.merchant ?? 'Unrecognized merchant'}</div>
      <div class="receipt-meta">just now</div>
    </div>
    <div class="receipt-category">${expense.category}</div>
    ${expense.confidence < 0.5 ? '<div class="review-flag" title="Low OCR confidence — verify this entry">review</div>' : '<div></div>'}
  `;
  return row;
}

async function uploadFile(file) {
  if (!file) return;

  const validTypes = ['image/png', 'image/jpeg', 'image/jpg', 'image/webp'];
  if (!validTypes.includes(file.type)) {
    setStatus('Unsupported file type. Use PNG, JPEG, or WEBP.', 'error');
    return;
  }

  setStatus('Reading screenshot…');
  const formData = new FormData();
  formData.append('file', file);

  try {
    const res = await fetch('/api/upload', { method: 'POST', body: formData });
    const data = await res.json();

    if (!res.ok) {
      setStatus(data.message || data.detail || 'Could not process this screenshot.', 'error');
      return;
    }

    if (data.status === 'ocr_failed' || data.status === 'no_text_found') {
      setStatus(data.message, 'error');
      return;
    }

    // clear empty-state if present
    const empty = receiptStrip.querySelector('.empty-state');
    if (empty) empty.remove();

    receiptStrip.prepend(renderReceiptRow(data));
    const currentCount = parseInt(expenseCount.textContent, 10) || 0;
    expenseCount.textContent = `${currentCount + 1} entries`;

    if (data.needs_review) {
      setStatus(`Logged ₹${data.amount ?? '?'} at ${data.merchant ?? 'unknown merchant'} — low confidence, please verify.`, 'error');
    } else {
      setStatus(`Logged ₹${data.amount} at ${data.merchant} → ${data.category}`, 'success');
    }

    refreshSummary();
  } catch (err) {
    setStatus('Upload failed — is the server running?', 'error');
    console.error(err);
  }
}

async function refreshSummary() {
  try {
    const res = await fetch('/api/summary');
    const summary = await res.json();
    const bars = document.getElementById('category-bars');
    if (!summary.length) return;

    const maxTotal = Math.max(...summary.map(s => s.total));
    bars.innerHTML = summary.map(s => `
      <div class="cat-row">
        <div class="cat-label">
          <span>${s.category}</span>
          <span class="cat-amount">₹${Math.round(s.total)}</span>
        </div>
        <div class="cat-bar-track">
          <div class="cat-bar-fill" style="width: ${maxTotal > 0 ? (s.total / maxTotal * 100) : 0}%"></div>
        </div>
      </div>
    `).join('');
  } catch (err) {
    console.error('Failed to refresh summary', err);
  }
}

browseBtn.addEventListener('click', () => fileInput.click());
dropzone.addEventListener('click', (e) => {
  if (e.target !== browseBtn) fileInput.click();
});

fileInput.addEventListener('change', (e) => {
  uploadFile(e.target.files[0]);
  fileInput.value = '';
});

['dragenter', 'dragover'].forEach(evt => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.add('drag-over');
  });
});
['dragleave', 'drop'].forEach(evt => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.remove('drag-over');
  });
});
dropzone.addEventListener('drop', (e) => {
  const file = e.dataTransfer.files[0];
  uploadFile(file);
});

checkHealth();
