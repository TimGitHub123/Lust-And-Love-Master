import { escapeHtml } from "./markdown.js?v=5.17.25";

/**
 * Модальное окно истории обновлений («Что нового») и бейдж актуальной версии.
 */

const SEEN_CHANGELOG_KEY = "local_llm_seen_changelog_version";
const CHANGELOG_PAGE_SIZE = 10;
let changelogVisibleCount = CHANGELOG_PAGE_SIZE;
let changelogInitialized = false;
let resetMobileViewportCb = null;

function getElements() {
  return {
    openChangelogBtn: document.getElementById("openChangelogBtn"),
    brandVersionPill: document.getElementById("brandVersionPill"),
    changelogModal: document.getElementById("changelogModal"),
    changelogModalTitle: document.getElementById("changelogModalTitle"),
    changelogHeaderBadge: document.getElementById("changelogHeaderBadge"),
    changelogBody: document.getElementById("changelogBody"),
    closeChangelogBtn: document.getElementById("closeChangelogBtn"),
    changelogShowAllBtn: document.getElementById("changelogShowAllBtn"),
    changelogOkBtn: document.getElementById("changelogOkBtn"),
  };
}

export function getAppChangelog() {
  return Array.isArray(window.APP_CHANGELOG) ? window.APP_CHANGELOG : [];
}

export function renderReleaseCardHtml(rel, isLatest) {
  const sections = [
    { key: "added", label: "Нововведения", cls: "cat-added" },
    { key: "improved", label: "Улучшения", cls: "cat-improved" },
    { key: "fixed", label: "Исправления", cls: "cat-fixed" },
  ];
  const sectionsHtml = sections
    .map(({ key, label, cls }) => {
      const rawItems = key === "improved"
        ? [...(Array.isArray(rel.improved) ? rel.improved : []), ...(Array.isArray(rel.changed) ? rel.changed : [])]
        : (Array.isArray(rel[key]) ? rel[key] : []);
      const items = rawItems.filter(Boolean);
      if (!items.length) return "";
      const liHtml = items.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
      return `
          <div class="changelog-section">
            <span class="changelog-cat-label ${cls}">${label}</span>
            <ul class="changelog-list">${liHtml}</ul>
          </div>
        `;
    })
    .join("");

  return `
      <article class="changelog-release${isLatest ? " is-latest" : ""}">
        <div class="changelog-release-head">
          <div class="changelog-release-meta">
            <span class="changelog-ver">v${escapeHtml(String(rel.version || "").replace(/^v/i, ""))}</span>
            ${isLatest ? '<span class="changelog-latest-pill">Актуальное</span>' : ""}
          </div>
          <span class="changelog-date">${escapeHtml(rel.date || "")}</span>
        </div>
        ${rel.title ? `<h4 class="changelog-release-title">${escapeHtml(rel.title)}</h4>` : ""}
        ${sectionsHtml}
      </article>
    `;
}

export function markLatestChangelogSeen() {
  const list = getAppChangelog();
  if (!list.length) return;
  try {
    localStorage.setItem(SEEN_CHANGELOG_KEY, String(list[0].version || ""));
  } catch {}
}

function renderChangelogPage(list, isLatestOnly) {
  const { changelogBody } = getElements();
  if (!changelogBody) return;
  const slice = isLatestOnly ? [list[0]] : list.slice(0, changelogVisibleCount);
  const remaining = isLatestOnly ? 0 : Math.max(0, list.length - slice.length);
  const nextBatch = Math.min(CHANGELOG_PAGE_SIZE, remaining);

  changelogBody.innerHTML =
    slice.map((rel, idx) => renderReleaseCardHtml(rel, idx === 0)).join("") +
    (remaining > 0
      ? `<div class="changelog-load-more-wrap">
             <button type="button" class="btn-small changelog-load-more-btn" id="changelogLoadMoreBtn">
               Загрузить ещё ${nextBatch} (осталось ${remaining})
             </button>
           </div>`
      : "");

  const moreBtn = changelogBody.querySelector("#changelogLoadMoreBtn");
  if (moreBtn) {
    moreBtn.addEventListener("click", () => {
      const prevScroll = changelogBody.scrollTop;
      changelogVisibleCount += CHANGELOG_PAGE_SIZE;
      renderChangelogPage(list, false);
      changelogBody.scrollTop = prevScroll;
    });
  }
}

export function openChangelogModal(mode = "full") {
  const {
    changelogModal,
    changelogModalTitle,
    changelogHeaderBadge,
    changelogBody,
    changelogShowAllBtn,
    changelogOkBtn,
  } = getElements();
  const list = getAppChangelog();
  if (!changelogModal || !changelogBody || !list.length) return;
  const isLatestOnly = mode === "latest";
  changelogVisibleCount = CHANGELOG_PAGE_SIZE;

  if (changelogModalTitle) {
    changelogModalTitle.textContent = isLatestOnly ? "Что нового в обновлении" : "История обновлений";
  }
  if (changelogHeaderBadge) {
    changelogHeaderBadge.textContent = isLatestOnly
      ? `v${String(list[0].version || "").replace(/^v/i, "")} • ${list[0].date}`
      : `Всего релизов: ${list.length}`;
    changelogHeaderBadge.classList.remove("hidden");
  }
  if (changelogShowAllBtn) {
    changelogShowAllBtn.classList.toggle("hidden", !isLatestOnly || list.length <= 1);
  }
  if (changelogOkBtn) {
    changelogOkBtn.textContent = isLatestOnly ? "Понятно" : "Закрыть";
  }

  renderChangelogPage(list, isLatestOnly);
  changelogBody.scrollTop = 0;
  changelogModal.classList.remove("hidden");
}

export function closeChangelogModal() {
  const { changelogModal } = getElements();
  if (!changelogModal) return;
  changelogModal.classList.add("hidden");
  markLatestChangelogSeen();
  if (resetMobileViewportCb) resetMobileViewportCb();
}

export function maybeShowWhatsNewModal() {
  const list = getAppChangelog();
  if (!list.length) return;
  const latestVer = String(list[0].version || "");
  if (!latestVer) return;
  let seen = "";
  try {
    seen = localStorage.getItem(SEEN_CHANGELOG_KEY) || "";
  } catch {}
  if (seen !== latestVer) {
    openChangelogModal("latest");
  }
}

export function initChangelogUI({ onCloseMobileSidebar, onResetMobileViewport } = {}) {
  resetMobileViewportCb = typeof onResetMobileViewport === "function" ? onResetMobileViewport : null;
  if (changelogInitialized) return;
  changelogInitialized = true;

  const {
    openChangelogBtn,
    brandVersionPill,
    changelogModal,
    closeChangelogBtn,
    changelogShowAllBtn,
    changelogOkBtn,
  } = getElements();

  if (brandVersionPill) {
    const list = getAppChangelog();
    if (list.length && list[0].version) {
      brandVersionPill.textContent = `v${list[0].version}`;
    } else {
      brandVersionPill.classList.add("hidden");
    }
  }

  if (openChangelogBtn) {
    openChangelogBtn.addEventListener("click", () => {
      if (window.innerWidth <= 960 && typeof onCloseMobileSidebar === "function") {
        onCloseMobileSidebar();
      }
      openChangelogModal("full");
    });
  }
  if (closeChangelogBtn) closeChangelogBtn.addEventListener("click", closeChangelogModal);
  if (changelogOkBtn) changelogOkBtn.addEventListener("click", closeChangelogModal);
  if (changelogShowAllBtn) {
    changelogShowAllBtn.addEventListener("click", () => openChangelogModal("full"));
  }
  if (changelogModal) {
    changelogModal.addEventListener("click", (e) => {
      if (e.target === changelogModal) closeChangelogModal();
    });
  }
}
