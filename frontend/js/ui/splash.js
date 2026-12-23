const splashStartedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
let splashDismissed = false;

export function sleepMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export function setSplashStatus(text) {
  const el = document.getElementById("splashStatusText");
  if (el && text) el.textContent = text;
}

export async function dismissSplashScreen(minVisibleMs = 920) {
  const el = document.getElementById("appSplashScreen");
  if (splashDismissed || !el) return;
  splashDismissed = true;
  const now = typeof performance !== "undefined" ? performance.now() : Date.now();
  const elapsed = now - splashStartedAt;
  if (elapsed < minVisibleMs) {
    await sleepMs(Math.round(minVisibleMs - elapsed));
  }
  el.classList.add("is-leaving");
  setTimeout(() => {
    el.classList.add("is-gone");
  }, 440);
}

export function showTransitionLoader(message = "Загрузка…") {
  const textEl = document.getElementById("transitionLoaderText");
  const loaderEl = document.getElementById("appTransitionLoader");
  if (textEl) textEl.textContent = message;
  if (loaderEl) loaderEl.classList.remove("hidden");
}

export function hideTransitionLoader() {
  const loaderEl = document.getElementById("appTransitionLoader");
  if (loaderEl) loaderEl.classList.add("hidden");
}

export async function withTransitionLoader(message, minMs, taskFn) {
  const started = Date.now();
  showTransitionLoader(message);
  try {
    const result = await taskFn();
    const elapsed = Date.now() - started;
    if (elapsed < minMs) await sleepMs(minMs - elapsed);
    return result;
  } finally {
    hideTransitionLoader();
  }
}

export function initSplashSafetyTimer(timeoutMs = 5500) {
  setTimeout(() => {
    if (!splashDismissed) dismissSplashScreen(0);
  }, timeoutMs);
}
