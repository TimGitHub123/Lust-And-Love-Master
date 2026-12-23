let _appToastEl = null;
let _appToastTimer = null;

function _toastIconSvg(type) {
  if (type === "success") {
    return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>';
  }
  if (type === "error") {
    return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>';
  }
  if (type === "warning") {
    return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';
  }
  return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>';
}

export function hideAppToast() {
  if (_appToastTimer) {
    clearTimeout(_appToastTimer);
    _appToastTimer = null;
  }
  if (_appToastEl) {
    _appToastEl.classList.remove("visible", "swap-in");
  }
}

export function showAppToast(message, type = "info", durationMs = 0) {
  const msg = String(message || "").trim();
  if (!msg) return;
  const normType = ["success", "error", "warning", "info"].includes(type) ? type : "info";
  if (!_appToastEl) {
    _appToastEl = document.createElement("div");
    _appToastEl.className = "app-toast";
    _appToastEl.setAttribute("role", "status");
    _appToastEl.setAttribute("aria-live", "polite");
    _appToastEl.innerHTML = `
      <span class="app-toast-icon" aria-hidden="true"></span>
      <span class="app-toast-text"></span>
      <button type="button" class="app-toast-close" aria-label="Скрыть уведомление">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
      </button>`;
    const closeBtn = _appToastEl.querySelector(".app-toast-close");
    if (closeBtn) closeBtn.addEventListener("click", hideAppToast);
    document.body.appendChild(_appToastEl);
  }
  const wasVisible = _appToastEl.classList.contains("visible");
  const iconEl = _appToastEl.querySelector(".app-toast-icon");
  const textEl = _appToastEl.querySelector(".app-toast-text");
  if (iconEl) iconEl.innerHTML = _toastIconSvg(normType);
  if (textEl) textEl.textContent = msg;
  _appToastEl.className = `app-toast type-${normType} visible`;
  if (wasVisible) {
    void _appToastEl.offsetWidth;
    _appToastEl.classList.add("swap-in");
  }
  if (_appToastTimer) clearTimeout(_appToastTimer);
  const ttl = durationMs > 0 ? durationMs : (normType === "error" ? 4500 : 3200);
  _appToastTimer = setTimeout(() => {
    hideAppToast();
  }, ttl);
}
