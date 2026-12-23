import { MOBILE_BREAKPOINT } from "../core/constants.js";

export function clearPopoverInlinePos(menuEl) {
  if (!menuEl) return;
  menuEl.style.position = "";
  menuEl.style.left = "";
  menuEl.style.right = "";
  menuEl.style.top = "";
  menuEl.style.bottom = "";
  menuEl.style.width = "";
  menuEl.style.maxWidth = "";
  menuEl.style.maxHeight = "";
}

export function positionMobilePopover(menuEl, triggerEl, mode = "sheet") {
  if (!menuEl) return;
  if (window.innerWidth > MOBILE_BREAKPOINT) {
    clearPopoverInlinePos(menuEl);
    return;
  }
  if (menuEl.classList.contains("hidden")) return;

  const vv = window.visualViewport;
  const vw = Math.round(vv ? vv.width : window.innerWidth);
  const vh = Math.round(vv ? vv.height : window.innerHeight);
  const rect = triggerEl ? triggerEl.getBoundingClientRect() : null;
  const viewTop = Math.round(vv?.offsetTop || 0);
  const anchorTop = rect ? rect.top : viewTop + vh - 80;
  // Координаты fixed и getBoundingClientRect относятся к layout viewport.
  // Клавиатура может одновременно уменьшить видимую высоту и сдвинуть её начало.
  const menuBottom = Math.min(anchorTop - 8, viewTop + vh - 12);
  const layoutHeight = document.documentElement.clientHeight || window.innerHeight;
  const bottomPx = Math.max(0, Math.round(layoutHeight - menuBottom));
  const availableHeight = Math.max(0, Math.floor(menuBottom - viewTop - 12));
  const maxW = Math.max(0, vw - 20);
  clearPopoverInlinePos(menuEl);
  menuEl.style.position = "fixed";
  menuEl.style.top = "auto";
  menuEl.style.bottom = `${bottomPx}px`;
  menuEl.style.maxWidth = `${maxW}px`;

  if (mode === "sheet") {
    menuEl.style.left = "10px";
    menuEl.style.right = "10px";
    menuEl.style.width = "auto";
    menuEl.style.maxHeight = `${Math.min(500, availableHeight)}px`;
    return;
  }

  // offsetWidth не зависит от масштаба во время анимации открытия.
  const w = Math.min(menuEl.offsetWidth || 220, maxW);
  let left = rect ? rect.left : 10;
  if (left + w > vw - 10) left = vw - w - 10;
  if (left < 10) left = 10;
  const maxH = Math.min(Math.round(vh * 0.62), availableHeight);
  menuEl.style.left = `${Math.round(left)}px`;
  menuEl.style.right = "auto";
  menuEl.style.maxHeight = `${maxH}px`;
}

export function syncStandaloneMode() {
  const isIOSStandalone = window.navigator.standalone === true;
  const isMediaStandalone =
    typeof window.matchMedia === "function" &&
    (window.matchMedia("(display-mode: standalone)").matches ||
      window.matchMedia("(display-mode: fullscreen)").matches);
  const isStandalone = isIOSStandalone || isMediaStandalone;
  document.documentElement.classList.toggle("pwa-standalone", isStandalone);
  document.documentElement.classList.toggle("pwa-ios-standalone", isIOSStandalone);
}
