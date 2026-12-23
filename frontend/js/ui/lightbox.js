/**
 * Лайтбокс просмотра изображений с зумом (колесо / pinch), панорамированием и скачиванием.
 */

let lbScale = 1;
let lbX = 0;
let lbY = 0;
let lbDragging = false;
let lbDragStartX = 0;
let lbDragStartY = 0;
let lbOriginX = 0;
let lbOriginY = 0;
let lbPinchStartDist = 0;
let lbPinchStartScale = 1;
let lbLastTapTs = 0;
let lbInitialized = false;

function getElements() {
  return {
    storyImageLightbox: document.getElementById("storyImageLightbox"),
    storyLightboxStage: document.getElementById("storyLightboxStage"),
    storyLightboxImg: document.getElementById("storyLightboxImg"),
    storyLightboxCloseBtn: document.getElementById("storyLightboxCloseBtn"),
    storyLightboxZoomInBtn: document.getElementById("storyLightboxZoomInBtn"),
    storyLightboxZoomOutBtn: document.getElementById("storyLightboxZoomOutBtn"),
    storyLightboxZoomResetBtn: document.getElementById("storyLightboxZoomResetBtn"),
    storyLightboxDownloadBtn: document.getElementById("storyLightboxDownloadBtn"),
  };
}

function clampLb(val, min, max) {
  return Math.max(min, Math.min(max, val));
}

function applyLightboxTransform() {
  const { storyLightboxImg, storyLightboxStage, storyLightboxZoomResetBtn } = getElements();
  if (!storyLightboxImg) return;
  lbScale = clampLb(lbScale, 1, 6);
  if (lbScale <= 1.01) {
    lbScale = 1;
    lbX = 0;
    lbY = 0;
  } else if (storyLightboxStage) {
    const rect = storyLightboxStage.getBoundingClientRect();
    const maxX = Math.max(0, (rect.width * (lbScale - 1)) / 2 + 120);
    const maxY = Math.max(0, (rect.height * (lbScale - 1)) / 2 + 120);
    lbX = clampLb(lbX, -maxX, maxX);
    lbY = clampLb(lbY, -maxY, maxY);
  }
  storyLightboxImg.style.transform = `translate3d(${lbX}px, ${lbY}px, 0) scale(${lbScale})`;
  if (storyLightboxStage) {
    storyLightboxStage.classList.toggle("is-zoomed", lbScale > 1.01);
  }
  if (storyLightboxZoomResetBtn) {
    storyLightboxZoomResetBtn.textContent = `${Math.round(lbScale * 100)}%`;
  }
}

export function resetLightboxTransform() {
  lbScale = 1;
  lbX = 0;
  lbY = 0;
  applyLightboxTransform();
}

export function zoomLightboxBy(delta, focalX = null, focalY = null) {
  const { storyLightboxStage } = getElements();
  const prevScale = lbScale;
  const nextScale = clampLb(prevScale * delta, 1, 6);
  if (storyLightboxStage && focalX !== null && focalY !== null && nextScale > 1.01) {
    const rect = storyLightboxStage.getBoundingClientRect();
    const cx = focalX - (rect.left + rect.width / 2);
    const cy = focalY - (rect.top + rect.height / 2);
    const ratio = nextScale / prevScale;
    lbX = cx - (cx - lbX) * ratio;
    lbY = cy - (cy - lbY) * ratio;
  }
  lbScale = nextScale;
  applyLightboxTransform();
}

export function openStoryImageLightbox(src, downloadFilename = "image.png") {
  const { storyImageLightbox, storyLightboxImg, storyLightboxDownloadBtn } = getElements();
  if (!storyImageLightbox || !storyLightboxImg || !src) return;
  storyLightboxImg.src = src;
  if (storyLightboxDownloadBtn) {
    storyLightboxDownloadBtn.href = src;
    storyLightboxDownloadBtn.download = downloadFilename || "image.png";
  }
  resetLightboxTransform();
  storyImageLightbox.classList.remove("hidden");
}

export function closeStoryImageLightbox() {
  const { storyImageLightbox, storyLightboxImg } = getElements();
  if (!storyImageLightbox) return;
  storyImageLightbox.classList.add("hidden");
  resetLightboxTransform();
  if (storyLightboxImg) storyLightboxImg.src = "";
}

export function initStoryImageLightbox() {
  if (lbInitialized) return;
  lbInitialized = true;

  const {
    storyImageLightbox,
    storyLightboxStage,
    storyLightboxImg,
    storyLightboxCloseBtn,
    storyLightboxZoomInBtn,
    storyLightboxZoomOutBtn,
    storyLightboxZoomResetBtn,
  } = getElements();

  if (storyLightboxCloseBtn) storyLightboxCloseBtn.addEventListener("click", closeStoryImageLightbox);
  if (storyLightboxZoomInBtn) storyLightboxZoomInBtn.addEventListener("click", () => zoomLightboxBy(1.3));
  if (storyLightboxZoomOutBtn) storyLightboxZoomOutBtn.addEventListener("click", () => zoomLightboxBy(1 / 1.3));
  if (storyLightboxZoomResetBtn) storyLightboxZoomResetBtn.addEventListener("click", resetLightboxTransform);

  if (storyLightboxStage) {
    storyLightboxStage.addEventListener("click", (e) => {
      if (e.target === storyLightboxStage) closeStoryImageLightbox();
    });
    storyLightboxStage.addEventListener(
      "wheel",
      (e) => {
        if (storyImageLightbox?.classList.contains("hidden")) return;
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
        zoomLightboxBy(factor, e.clientX, e.clientY);
      },
      { passive: false }
    );
    storyLightboxStage.addEventListener("dblclick", (e) => {
      if (e.target !== storyLightboxImg) return;
      if (lbScale > 1.05) {
        resetLightboxTransform();
      } else {
        zoomLightboxBy(2.5, e.clientX, e.clientY);
      }
    });
    storyLightboxStage.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || lbScale <= 1.01) return;
      e.preventDefault();
      lbDragging = true;
      lbDragStartX = e.clientX;
      lbDragStartY = e.clientY;
      lbOriginX = lbX;
      lbOriginY = lbY;
      storyLightboxStage.classList.add("is-dragging");
    });
    window.addEventListener("mousemove", (e) => {
      if (!lbDragging) return;
      lbX = lbOriginX + (e.clientX - lbDragStartX);
      lbY = lbOriginY + (e.clientY - lbDragStartY);
      applyLightboxTransform();
    });
    window.addEventListener("mouseup", () => {
      if (!lbDragging) return;
      lbDragging = false;
      storyLightboxStage.classList.remove("is-dragging");
    });

    // Сенсорный зум двумя пальцами + панорамирование одним пальцем внутри лайтбокса
    const touchDist = (t1, t2) => Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
    storyLightboxStage.addEventListener(
      "touchstart",
      (e) => {
        if (e.touches.length === 2) {
          e.preventDefault();
          lbDragging = false;
          lbPinchStartDist = touchDist(e.touches[0], e.touches[1]);
          lbPinchStartScale = lbScale;
          storyLightboxStage.classList.add("is-pinching");
        } else if (e.touches.length === 1) {
          const now = Date.now();
          if (now - lbLastTapTs < 280 && e.target === storyLightboxImg) {
            e.preventDefault();
            if (lbScale > 1.05) {
              resetLightboxTransform();
            } else {
              zoomLightboxBy(2.5, e.touches[0].clientX, e.touches[0].clientY);
            }
            lbLastTapTs = 0;
            return;
          }
          lbLastTapTs = now;
          if (lbScale > 1.01) {
            lbDragging = true;
            lbDragStartX = e.touches[0].clientX;
            lbDragStartY = e.touches[0].clientY;
            lbOriginX = lbX;
            lbOriginY = lbY;
            storyLightboxStage.classList.add("is-dragging");
          }
        }
      },
      { passive: false }
    );
    storyLightboxStage.addEventListener(
      "touchmove",
      (e) => {
        if (e.touches.length === 2 && lbPinchStartDist > 0) {
          e.preventDefault();
          const dist = touchDist(e.touches[0], e.touches[1]);
          const midX = (e.touches[0].clientX + e.touches[1].clientX) / 2;
          const midY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
          const targetScale = clampLb(lbPinchStartScale * (dist / lbPinchStartDist), 1, 6);
          zoomLightboxBy(targetScale / lbScale, midX, midY);
        } else if (e.touches.length === 1 && lbDragging && lbScale > 1.01) {
          e.preventDefault();
          lbX = lbOriginX + (e.touches[0].clientX - lbDragStartX);
          lbY = lbOriginY + (e.touches[0].clientY - lbDragStartY);
          applyLightboxTransform();
        }
      },
      { passive: false }
    );
    storyLightboxStage.addEventListener("touchend", (e) => {
      if (e.touches.length < 2) {
        lbPinchStartDist = 0;
        storyLightboxStage.classList.remove("is-pinching");
      }
      if (e.touches.length === 0) {
        lbDragging = false;
        storyLightboxStage.classList.remove("is-dragging");
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if (!storyImageLightbox || storyImageLightbox.classList.contains("hidden")) return;
    if (e.key === "Escape") {
      closeStoryImageLightbox();
    } else if (e.key === "+" || e.key === "=") {
      e.preventDefault();
      zoomLightboxBy(1.25);
    } else if (e.key === "-") {
      e.preventDefault();
      zoomLightboxBy(1 / 1.25);
    } else if (e.key === "0") {
      e.preventDefault();
      resetLightboxTransform();
    }
  });
}
