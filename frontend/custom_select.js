/* ============================================================================
 * Universal Custom Dropdown Enhancer for Lust & Love Master (v4.5.9)
 * Replaces ugly native OS square <select> popups with sleek, rounded,
 * theme-matched floating menus across the entire app while keeping native
 * <select> elements 100% synchronized (.value, change/input events, options).
 * ========================================================================== */
(function () {
  "use strict";

  const ENHANCED_FLAG = "data-cs-enhanced";
  const selectMap = new WeakMap();
  let activeState = null;

  // Single shared floating portal menu attached to document.body
  const portal = document.createElement("div");
  portal.id = "customSelectMenu";
  portal.className = "cs-menu hidden";
  portal.setAttribute("role", "listbox");
  document.body.appendChild(portal);

  function closeMenu(restoreFocus = false) {
    if (!activeState) return;
    const { trigger } = activeState;
    trigger.classList.remove("open");
    trigger.setAttribute("aria-expanded", "false");
    portal.classList.add("hidden");
    portal.innerHTML = "";
    activeState = null;
    if (restoreFocus && trigger.isConnected) trigger.focus({ preventScroll: true });
  }

  function syncTrigger(state) {
    const { select, trigger, labelEl, wrap } = state;
    const isHidden = select.hidden || select.classList.contains("hidden") || select.style.display === "none";
    wrap.classList.toggle("hidden", isHidden);
    trigger.disabled = Boolean(select.disabled);
    if ((isHidden || trigger.disabled) && activeState === state) closeMenu();

    const opt = select.selectedOptions && select.selectedOptions[0];
    const fallbackOpt = select.options && select.options[0];
    const text = opt ? opt.textContent : fallbackOpt ? fallbackOpt.textContent : "";
    labelEl.textContent = (text || "").trim() || "—";
    trigger.title = select.title || labelEl.textContent;
  }

  function positionMenu(trigger) {
    const rect = trigger.getBoundingClientRect();
    const vv = window.visualViewport;
    const vw = Math.round(vv ? vv.width : window.innerWidth);
    const vh = Math.round(vv ? vv.height : window.innerHeight);
    const vvTop = Math.round(vv ? (vv.offsetTop || 0) : 0);
    const isMobile = vw <= 960;
    const marginX = isMobile ? 10 : 8;
    const safeTop = isMobile ? Math.max(12, vvTop + 12) : 8;
    const safeBottom = isMobile ? 16 : 8;

    const maxAllowedW = Math.max(140, vw - marginX * 2);
    const menuWidth = Math.min(Math.max(rect.width, 170), Math.min(380, maxAllowedW));

    const spaceBelow = Math.max(0, (vvTop + vh - safeBottom) - rect.bottom - 6);
    const spaceAbove = Math.max(0, rect.top - safeTop - 6);
    const openBelow = spaceBelow >= 180 || spaceBelow >= spaceAbove;
    const availH = openBelow ? spaceBelow : spaceAbove;
    const maxH = Math.min(isMobile ? Math.round(vh * 0.48) : 260, Math.max(110, Math.round(availH)));

    portal.style.width = `${Math.round(menuWidth)}px`;
    portal.style.maxWidth = `${maxAllowedW}px`;
    portal.style.maxHeight = `${maxH}px`;

    // Measure height after rendering options
    const menuH = Math.min(portal.scrollHeight || 180, maxH);

    let top;
    if (openBelow) {
      top = Math.min(rect.bottom + 6, vvTop + vh - menuH - safeBottom);
    } else {
      top = Math.max(safeTop, rect.top - menuH - 6);
    }
    top = Math.max(safeTop, Math.min(top, vvTop + vh - menuH - safeBottom));

    let left = rect.left;
    if (left + menuWidth > vw - marginX) {
      left = vw - menuWidth - marginX;
    }
    if (left < marginX) {
      left = marginX;
    }

    portal.style.top = `${Math.round(top)}px`;
    portal.style.left = `${Math.round(left)}px`;
  }

  function openMenu(state, refresh = false) {
    if (state.select.disabled) return;
    if (activeState === state && !refresh) {
      closeMenu();
      return;
    }
    const hadOptionFocus = portal.contains(document.activeElement);
    closeMenu();
    activeState = state;

    const { select, trigger } = state;
    trigger.classList.add("open");
    trigger.setAttribute("aria-expanded", "true");

    portal.innerHTML = "";
    const options = Array.from(select.options || []).filter((opt) => !opt.hidden);
    if (!options.length) {
      const empty = document.createElement("div");
      empty.className = "cs-option cs-option-empty";
      empty.textContent = "Нет вариантов";
      portal.appendChild(empty);
    } else {
      let selectedItemEl = null;
      options.forEach((opt) => {
        const item = document.createElement("button");
        item.type = "button";
        item.tabIndex = -1;
        item.className = "cs-option";
        item.setAttribute("role", "option");
        const isSel = opt.value === select.value && opt.selected;
        item.setAttribute("aria-selected", String(isSel));
        if (isSel) {
          item.classList.add("selected");
          selectedItemEl = item;
        }
        if (opt.matches(":disabled")) {
          item.disabled = true;
          item.classList.add("disabled");
        }
        item.textContent = opt.textContent || "";
        item.addEventListener("click", (e) => {
          e.stopPropagation();
          if (select.disabled || opt.matches(":disabled")) return;
          const changed = select.selectedIndex !== opt.index;
          select.selectedIndex = opt.index;
          syncTrigger(state);
          closeMenu(true);
          if (changed) {
            select.dispatchEvent(new Event("input", { bubbles: true }));
            select.dispatchEvent(new Event("change", { bubbles: true }));
          }
        });
        portal.appendChild(item);
      });

      portal.classList.remove("hidden");
      positionMenu(trigger);
      selectedItemEl?.scrollIntoView({ block: "nearest" });
      if (hadOptionFocus) focusOption("selected");
      return;
    }

    portal.classList.remove("hidden");
    positionMenu(trigger);
  }

  function focusOption(key) {
    const items = Array.from(portal.querySelectorAll("button:not(:disabled)"));
    if (!items.length) return;
    let index = items.indexOf(document.activeElement);
    if (index < 0) index = items.findIndex((item) => item.classList.contains("selected"));
    if (key === "Home") index = 0;
    else if (key === "End") index = items.length - 1;
    else if (key === "ArrowDown") index += 1;
    else if (key === "ArrowUp") index -= 1;
    const option = items[Math.max(0, Math.min(index, items.length - 1))];
    option.focus({ preventScroll: true });
    option.scrollIntoView({ block: "nearest" });
  }

  function enhanceSelect(select) {
    if (!select || select.tagName !== "SELECT") return;
    if (select.hasAttribute(ENHANCED_FLAG)) return;
    if (select.multiple || (select.size && select.size > 1)) return;
    if (select.dataset.nativeSelect === "true") return;

    select.setAttribute(ENHANCED_FLAG, "1");

    const wrap = document.createElement("div");
    wrap.className = "cs-wrap";
    if (select.classList.contains("ss-select-wide")) wrap.classList.add("cs-wide");
    if (select.classList.contains("ss-select")) wrap.classList.add("cs-compact");

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "cs-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-controls", portal.id);
    trigger.setAttribute("aria-expanded", "false");

    const labelEl = document.createElement("span");
    labelEl.className = "cs-label";

    const chevron = document.createElement("span");
    chevron.className = "cs-chevron";
    chevron.setAttribute("aria-hidden", "true");
    chevron.innerHTML =
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>';

    trigger.appendChild(labelEl);
    trigger.appendChild(chevron);

    const parent = select.parentNode;
    if (!parent) return;
    parent.insertBefore(wrap, select);
    wrap.appendChild(select);
    wrap.appendChild(trigger);
    select.classList.add("cs-native-hidden");
    select.tabIndex = -1;

    const state = { select, wrap, trigger, labelEl };
    selectMap.set(select, state);

    // Hook programmatic select.value = "..." updates so UI always stays in sync
    const protoDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
    if (protoDesc && protoDesc.get && protoDesc.set) {
      try {
        Object.defineProperty(select, "value", {
          configurable: true,
          get() {
            return protoDesc.get.call(this);
          },
          set(v) {
            protoDesc.set.call(this, v);
            syncTrigger(state);
          },
        });
      } catch (_) {}
    }

    trigger.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      openMenu(state);
      if (activeState === state && e.detail === 0) focusOption("selected");
    });

    trigger.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      openMenu(state);
      focusOption("selected");
    });

    select.addEventListener("change", () => syncTrigger(state));

    // Watch dynamic option additions/removals & disabled/hidden attribute changes
    const optObs = new MutationObserver(() => {
      syncTrigger(state);
      if (activeState === state) {
        openMenu(state, true);
      }
    });
    optObs.observe(select, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["disabled", "hidden", "class", "style", "selected"],
    });

    syncTrigger(state);
  }

  function scanRoot(root) {
    if (!root) return;
    if (root.tagName === "SELECT") {
      enhanceSelect(root);
      return;
    }
    if (typeof root.querySelectorAll === "function") {
      root.querySelectorAll("select").forEach(enhanceSelect);
    }
  }

  // Global close handlers
  document.addEventListener("click", (e) => {
    if (!activeState) return;
    if (portal.contains(e.target) || activeState.trigger.contains(e.target)) return;
    closeMenu();
  });

  document.addEventListener("keydown", (e) => {
    if (!activeState || e.isComposing) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      closeMenu(true);
    } else if (e.key === "Tab") {
      // Продолжить обход с поля, а не с портала в конце документа.
      closeMenu(portal.contains(e.target));
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) {
      e.preventDefault();
      e.stopPropagation();
      focusOption(e.key);
    }
  }, true);

  document.addEventListener("focusin", (e) => {
    if (activeState && !portal.contains(e.target) && !activeState.wrap.contains(e.target)) {
      closeMenu();
    }
  });

  window.addEventListener("resize", () => {
    if (activeState) positionMenu(activeState.trigger);
  });

  window.addEventListener(
    "scroll",
    (e) => {
      if (!activeState) return;
      if (portal.contains(e.target)) return;
      closeMenu();
    },
    true
  );

  // Initial scan + observe dynamically injected modals/inspectors
  function init() {
    scanRoot(document.body);
    const bodyObs = new MutationObserver((mutations) => {
      if (activeState && !activeState.trigger.isConnected) closeMenu();
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) {
            scanRoot(node);
          }
        }
      }
    });
    bodyObs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
