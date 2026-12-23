/* ============================================================================
 * Structure Studio — двухуровневый интерактивный графовый редактор структур
 * Уровень 1 (overview): все структуры и связи между ними
 * Уровень 2 (detail):   внутренние зоны/комнаты и проходы выбранной структуры
 * Lust & Love Master (v4.7.0)
 * ========================================================================== */
(function () {
  "use strict";

  const CONNECTION_TYPES = [
    "дверь",
    "лестница",
    "коридор",
    "окно",
    "тропа",
    "выход",
    "тайный ход",
    "арка",
    "проход",
  ];

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function trimText(str, maxLen) {
    const s = String(str || "").trim();
    return s.length > maxLen ? s.slice(0, maxLen - 1) + "…" : s;
  }

  function parsePropsText(text) {
    const out = {};
    String(text || "")
      .split(/\r?\n/)
      .forEach((line) => {
        const idx = line.indexOf(":");
        if (idx > 0) {
          const k = line.slice(0, idx).trim();
          const v = line.slice(idx + 1).trim();
          if (k && v) out[k] = v;
        }
      });
    return out;
  }

  function formatPropsText(props) {
    if (!props || typeof props !== "object") return "";
    return Object.entries(props)
      .filter(([k, v]) => k && v !== undefined && v !== null && String(v).trim() !== "")
      .map(([k, v]) => `${k}: ${v}`)
      .join("\n");
  }

  function notifyToast(message, type = "info", duration = 3600) {
    if (typeof window.showAppToast === "function") {
      window.showAppToast(message, type, duration);
    }
  }

  window.createStructureStudio = function createStructureStudio({
    api,
    getChatId,
    getCharacters,
    getWorldGraph,
    confirmDiscard,
    onSaved,
  }) {
    const modal = document.getElementById("structureStudioModal");
    const closeBtn = document.getElementById("ssCloseBtn");
    const backBtn = document.getElementById("ssBackToOverviewBtn");
    const titleEl = document.getElementById("ssStudioTitle");
    const subtitleEl = document.getElementById("ssStudioSubtitle");
    const bodyEl = document.getElementById("ssBody");
    const locFilterSelect = document.getElementById("ssLocationFilter");
    const structSelect = document.getElementById("ssStructureSelect");
    const createStructBtn = document.getElementById("ssCreateStructBtn");
    const addZoneBtn = document.getElementById("ssAddZoneBtn");
    const connectModeBtn = document.getElementById("ssConnectModeBtn");
    const structPropsBtn = document.getElementById("ssStructPropsBtn");
    const autoLayoutBtn = document.getElementById("ssAutoLayoutBtn");
    const canvasWrap = document.getElementById("ssCanvasWrap");
    const canvasSvg = document.getElementById("ssCanvasSvg");
    const canvasEmpty = document.getElementById("ssCanvasEmpty");
    const inspector = document.getElementById("ssInspector");
    const zoomInBtn = document.getElementById("ssZoomInBtn");
    const zoomOutBtn = document.getElementById("ssZoomOutBtn");
    const zoomResetBtn = document.getElementById("ssZoomResetBtn");
    const dirtyBadge = document.getElementById("ssDirtyBadge");
    const saveCloseBtn = document.getElementById("ssSaveCloseBtn");

    // 2-mode Create Structure Modal
    const createModal = document.getElementById("structCreateModal");
    const createCloseBtn = document.getElementById("scCloseBtn");
    const tabExistingBtn = document.getElementById("scTabExisting");
    const tabGenerateBtn = document.getElementById("scTabGenerate");
    const paneExisting = document.getElementById("scPaneExisting");
    const paneGenerate = document.getElementById("scPaneGenerate");
    const existingTypeSelect = document.getElementById("scExistingTypeSelect");
    const existingTypePreview = document.getElementById("scExistingTypePreview");
    const existingNameInput = document.getElementById("scExistingName");
    const existingLocInput = document.getElementById("scExistingLocation");
    const existingDescInput = document.getElementById("scExistingDesc");
    const existingSubmitBtn = document.getElementById("scExistingSubmitBtn");
    const genTypeNameInput = document.getElementById("scGenTypeName");
    const genPromptInput = document.getElementById("scGenPrompt");
    const genInstanceNameInput = document.getElementById("scGenInstanceName");
    const genLocInput = document.getElementById("scGenLocation");
    const genSubmitBtn = document.getElementById("scGenSubmitBtn");
    const createStatus = document.getElementById("scStatus");
    const locDatalist = document.getElementById("scLocationOptions");

    if (!modal || !canvasSvg || !inspector) {
      return { open: () => {}, close: () => {}, openCreateModal: () => {} };
    }

    const st = {
      isOpen: false,
      viewMode: "overview", // "overview" | "detail"
      selectedLocation: "",
      selectedStructureId: "",
      selectedType: "none", // "none" | "structure" | "zone" | "edge"
      selectedId: null,
      connectMode: false,
      connectSourceZone: null,
      panX: 0,
      panY: 0,
      scale: 1,
      draggingNode: null, // { kind: "structure"|"zone", id, startClientX, startClientY, origX, origY, moved }
      panning: null,      // { startClientX, startClientY, origPanX, origPanY, moved }
      pinching: null,     // { startDist, startScale, startMidX, startMidY, origPanX, origPanY }
      lastTapInfo: { id: "", time: 0 },
      createMode: "existing", // "existing" | "generate"
      dirty: false,
      dirtyPositions: new Map(),
      overviewPositions: new Map(), // structureId -> { x, y }
    };

    function overviewStorageKey() {
      const chatId = getChatId();
      return chatId ? `llm_struct_overview_pos_${chatId}` : "";
    }

    function loadOverviewPositions() {
      st.overviewPositions.clear();
      const key = overviewStorageKey();
      if (!key) return;
      try {
        const raw = localStorage.getItem(key);
        if (!raw) return;
        const obj = JSON.parse(raw);
        if (obj && typeof obj === "object") {
          Object.entries(obj).forEach(([id, pt]) => {
            if (pt && Number.isFinite(pt.x) && Number.isFinite(pt.y)) {
              st.overviewPositions.set(id, { x: pt.x, y: pt.y });
            }
          });
        }
      } catch (_) {}
    }

    function saveOverviewPositions() {
      const key = overviewStorageKey();
      if (!key) return;
      try {
        const obj = {};
        st.overviewPositions.forEach((pt, id) => {
          obj[id] = { x: Math.round(pt.x), y: Math.round(pt.y) };
        });
        localStorage.setItem(key, JSON.stringify(obj));
      } catch (_) {}
    }

    function setDirty(val) {
      st.dirty = Boolean(val);
      if (dirtyBadge) {
        dirtyBadge.classList.toggle("hidden", !st.dirty);
      }
    }

    function bindDirtyListeners() {
      inspector.querySelectorAll("input, textarea, select").forEach((el) => {
        if (el.id === "ssMoveCharSelect") return;
        el.addEventListener("input", () => setDirty(true));
        el.addEventListener("change", () => setDirty(true));
      });
    }

    function getStructures() {
      const wg = getWorldGraph() || {};
      return Array.isArray(wg.structures) ? wg.structures : [];
    }

    function getFilteredStructures() {
      const structs = getStructures();
      if (!st.selectedLocation) return structs;
      const locLow = st.selectedLocation.toLowerCase();
      return structs.filter((s) => (s.location_name || "").toLowerCase() === locLow);
    }

    function getStructureTypes() {
      const wg = getWorldGraph() || {};
      return Array.isArray(wg.structure_types) ? wg.structure_types : [];
    }

    function getLocations() {
      const wg = getWorldGraph() || {};
      return Array.isArray(wg.locations) ? wg.locations : [];
    }

    function getLocationEdges() {
      const wg = getWorldGraph() || {};
      return Array.isArray(wg.location_edges) ? wg.location_edges : [];
    }

    function getAllLocationNames(extraName) {
      const set = new Set();
      getLocations().forEach((l) => { if (l && l.name) set.add(l.name.trim()); });
      getStructures().forEach((s) => { if (s && s.location_name) set.add(s.location_name.trim()); });
      if (extraName && extraName.trim()) set.add(extraName.trim());
      return Array.from(set).filter(Boolean);
    }

    function buildLocationSelectHtml(selectedLoc) {
      const names = getAllLocationNames(selectedLoc);
      if (!names.length) {
        return '<option value="">Нет созданных локаций</option>';
      }
      const selLow = (selectedLoc || "").trim().toLowerCase();
      return names
        .map((ln) => `<option value="${esc(ln)}" ${ln.toLowerCase() === selLow ? "selected" : ""}>${esc(ln)}</option>`)
        .join("");
    }

    function getCurrentStructure() {
      const all = getStructures();
      if (!all.length || !st.selectedStructureId) return null;
      return all.find((s) => s.id === st.selectedStructureId) || null;
    }

    function charsInStructure(structureName) {
      const chars = getCharacters() || [];
      const sLow = (structureName || "").trim().toLowerCase();
      if (!sLow) return [];
      return chars.filter((c) => {
        if (c.is_alive === false) return false;
        return (c.structure_name || "").trim().toLowerCase() === sLow;
      });
    }

    function charsInZone(structureName, zoneName) {
      const chars = getCharacters() || [];
      const sLow = (structureName || "").trim().toLowerCase();
      const zLow = (zoneName || "").trim().toLowerCase();
      return chars.filter((c) => {
        if (c.is_alive === false) return false;
        return (
          (c.structure_name || "").trim().toLowerCase() === sLow &&
          (c.zone_name || "").trim().toLowerCase() === zLow
        );
      });
    }

    function getOverviewPositions(structs) {
      const posMap = new Map();
      const cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(1, structs.length))));
      structs.forEach((s, i) => {
        const saved = st.overviewPositions.get(s.id);
        if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) {
          posMap.set(s.id, { x: saved.x, y: saved.y });
        } else {
          const col = i % cols;
          const row = Math.floor(i / cols);
          const pt = { x: 165 + col * 265, y: 120 + row * 170 };
          posMap.set(s.id, pt);
          st.overviewPositions.set(s.id, pt);
        }
      });
      return posMap;
    }

    function getZonePositions(structure) {
      const zones = Array.isArray(structure?.zones) ? structure.zones : [];
      const posMap = new Map();
      const cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(1, zones.length))));
      zones.forEach((z, i) => {
        const hasCoords = Number.isFinite(z.pos_x) && Number.isFinite(z.pos_y) && (z.pos_x !== 0 || z.pos_y !== 0);
        if (hasCoords) {
          posMap.set(z.id, { x: z.pos_x, y: z.pos_y });
        } else {
          const col = i % cols;
          const row = Math.floor(i / cols);
          posMap.set(z.id, { x: 140 + col * 240, y: 110 + row * 155 });
        }
      });
      return posMap;
    }

    function syncToolbarModeUI() {
      const isDetail = st.viewMode === "detail";
      const curStruct = getCurrentStructure();

      backBtn?.classList.toggle("hidden", !isDetail);
      locFilterSelect?.classList.toggle("hidden", isDetail);
      structSelect?.classList.toggle("hidden", !isDetail);
      addZoneBtn?.classList.toggle("hidden", !isDetail);
      connectModeBtn?.classList.toggle("hidden", !isDetail);
      structPropsBtn?.classList.toggle("hidden", !isDetail);

      // Keep custom_select wrappers synced if enhanced
      if (locFilterSelect && locFilterSelect._csWrap) {
        locFilterSelect._csWrap.classList.toggle("hidden", isDetail);
      }
      if (structSelect && structSelect._csWrap) {
        structSelect._csWrap.classList.toggle("hidden", !isDetail);
      }

      if (titleEl) {
        titleEl.textContent = isDetail && curStruct ? curStruct.name : "Студия структур";
      }
      if (subtitleEl) {
        if (isDetail && curStruct) {
          const meta = [curStruct.type_name || curStruct.type_key, curStruct.location_name].filter(Boolean).join(" · ");
          subtitleEl.textContent = meta || "Внутренние зоны, комнаты и проходы";
        } else {
          subtitleEl.textContent = "Все структуры и связи · нажмите дважды или «Внутрь», чтобы открыть комнаты";
        }
      }

      if (bodyEl) {
        bodyEl.classList.toggle("no-selection", st.selectedType === "none");
      }
    }

    function populateSelectors() {
      const locs = getLocations();
      const structs = getStructures();
      const locNames = new Set(locs.map((l) => l.name).filter(Boolean));
      structs.forEach((s) => {
        if (s.location_name) locNames.add(s.location_name);
      });

      if (locFilterSelect) {
        const prev = st.selectedLocation;
        locFilterSelect.innerHTML = `<option value="">Все локации (${structs.length})</option>`;
        Array.from(locNames).forEach((ln) => {
          const cnt = structs.filter((s) => (s.location_name || "").toLowerCase() === ln.toLowerCase()).length;
          const opt = document.createElement("option");
          opt.value = ln;
          opt.textContent = `${ln} (${cnt})`;
          locFilterSelect.appendChild(opt);
        });
        locFilterSelect.value = locNames.has(prev) ? prev : "";
        st.selectedLocation = locFilterSelect.value;
      }

      const filtered = getFilteredStructures();

      if (structSelect) {
        structSelect.innerHTML = "";
        if (!filtered.length) {
          const opt = document.createElement("option");
          opt.value = "";
          opt.textContent = "Нет структур";
          structSelect.appendChild(opt);
          st.selectedStructureId = "";
        } else {
          filtered.forEach((s) => {
            const opt = document.createElement("option");
            opt.value = s.id;
            const meta = [s.type_name || s.type_key, s.location_name].filter(Boolean).join(" · ");
            opt.textContent = meta ? `${s.name} (${meta})` : s.name;
            structSelect.appendChild(opt);
          });
          if (st.selectedStructureId && filtered.some((s) => s.id === st.selectedStructureId)) {
            structSelect.value = st.selectedStructureId;
          } else if (st.viewMode === "detail") {
            st.selectedStructureId = filtered[0].id;
            structSelect.value = st.selectedStructureId;
          }
        }
      }

      if (locDatalist) {
        locDatalist.innerHTML = Array.from(locNames)
          .map((ln) => `<option value="${esc(ln)}"></option>`)
          .join("");
      }
    }

    function deselectAll() {
      st.selectedType = "none";
      st.selectedId = null;
      if (st.viewMode === "overview") {
        st.selectedStructureId = "";
      }
      setConnectMode(false, true);
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    }

    async function enterStructureDetail(structureId) {
      if (!structureId) return;
      if (st.dirty && st.selectedStructureId && st.selectedStructureId !== structureId) {
        await savePendingChanges();
      }
      st.selectedStructureId = structureId;
      st.viewMode = "detail";
      st.selectedType = "none";
      st.selectedId = null;
      st.panX = 0;
      st.panY = 0;
      st.scale = 1;
      setConnectMode(false, true);
      populateSelectors();
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    }

    async function exitToOverview() {
      if (st.dirty || st.dirtyPositions.size > 0) {
        try {
          await savePendingChanges();
        } catch (err) {
          notifyToast(`Не удалось сохранить изменения: ${err.message || err}`, "error");
          return;
        }
      }
      st.viewMode = "overview";
      st.selectedType = "none";
      st.selectedId = null;
      st.selectedStructureId = "";
      st.panX = 0;
      st.panY = 0;
      st.scale = 1;
      setConnectMode(false, true);
      populateSelectors();
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    }

    function setConnectMode(active, silent = false) {
      st.connectMode = Boolean(active);
      st.connectSourceZone = null;
      if (connectModeBtn) {
        connectModeBtn.classList.toggle("active", st.connectMode);
      }
      if (!silent && st.connectMode) {
        notifyToast("Режим прохода: нажмите на исходную зону, затем на целевую", "info", 4200);
      }
      if (!silent) renderCanvas();
    }

    function computeStructureLinks(structs) {
      const links = [];
      const seenPairs = new Set();
      const locEdges = getLocationEdges();

      // 1. Structures in the same location
      for (let i = 0; i < structs.length; i++) {
        for (let j = i + 1; j < structs.length; j++) {
          const a = structs[i];
          const b = structs[j];
          const la = (a.location_name || "").trim().toLowerCase();
          const lb = (b.location_name || "").trim().toLowerCase();
          if (la && lb && la === lb) {
            const pairKey = [a.id, b.id].sort().join("|");
            if (!seenPairs.has(pairKey)) {
              seenPairs.add(pairKey);
              links.push({
                fromId: a.id,
                toId: b.id,
                kind: "same_location",
                label: a.location_name.trim(),
              });
            }
          }
        }
      }

      // 2. Structures in connected locations (via location_edges)
      locEdges.forEach((le) => {
        const fLow = (le.from_location || "").trim().toLowerCase();
        const tLow = (le.to_location || "").trim().toLowerCase();
        if (!fLow || !tLow || fLow === tLow) return;
        const fromStructs = structs.filter((s) => (s.location_name || "").trim().toLowerCase() === fLow);
        const toStructs = structs.filter((s) => (s.location_name || "").trim().toLowerCase() === tLow);
        if (!fromStructs.length || !toStructs.length) return;
        // Connect primary structure of each location to keep overview graph clean
        const a = fromStructs[0];
        const b = toStructs[0];
        const pairKey = [a.id, b.id].sort().join("|");
        if (!seenPairs.has(pairKey)) {
          seenPairs.add(pairKey);
          links.push({
            fromId: a.id,
            toId: b.id,
            kind: "location_edge",
            label: (le.travel_note || "Переход").trim(),
          });
        }
      });

      return links;
    }

    function renderOverviewCanvas() {
      const structs = getFilteredStructures();
      if (!structs.length) {
        canvasSvg.innerHTML = "";
        if (canvasEmpty) {
          canvasEmpty.textContent = "Пока нет структур. Нажмите «+ Создать структуру» сверху.";
          canvasEmpty.classList.remove("hidden");
        }
        return;
      }
      canvasEmpty?.classList.add("hidden");

      const posMap = getOverviewPositions(structs);
      const links = computeStructureLinks(structs);

      const parts = [];
      parts.push(`
        <defs>
          <filter id="ssSelectGlow" x="-25%" y="-25%" width="150%" height="150%">
            <feDropShadow dx="0" dy="0" stdDeviation="6" flood-color="#6366f1" flood-opacity="0.65"></feDropShadow>
          </filter>
        </defs>
      `);
      parts.push(`<g id="ssViewport" transform="translate(${st.panX.toFixed(1)}, ${st.panY.toFixed(1)}) scale(${st.scale.toFixed(3)})">`);

      // Links between structures
      links.forEach((lk, idx) => {
        const p1 = posMap.get(lk.fromId);
        const p2 = posMap.get(lk.toId);
        if (!p1 || !p2) return;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const dist = Math.hypot(dx, dy) || 1;
        const mx = (p1.x + p2.x) / 2;
        const my = (p1.y + p2.y) / 2;
        const nx = -dy / dist;
        const ny = dx / dist;
        const bend = lk.kind === "same_location" ? 18 : 30 * (idx % 2 === 0 ? 1 : -1);
        const qx = mx + nx * bend;
        const qy = my + ny * bend;
        const lx = 0.25 * p1.x + 0.5 * qx + 0.25 * p2.x;
        const ly = 0.25 * p1.y + 0.5 * qy + 0.25 * p2.y;
        const stroke = lk.kind === "same_location" ? "#818cf8" : "#38bdf8";
        const dash = lk.kind === "same_location" ? 'stroke-dasharray="4,4"' : 'stroke-dasharray="7,4"';
        const lbl = trimText(lk.label || "", 20);
        const lw = Math.max(66, lbl.length * 6.4 + 14);

        parts.push(`
          <g class="ss-struct-link">
            <path d="M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}"
              fill="none" stroke="${stroke}" stroke-opacity="0.7" stroke-width="2" ${dash} stroke-linecap="round"></path>
            ${
              lbl
                ? `<rect x="${(lx - lw / 2).toFixed(1)}" y="${(ly - 10).toFixed(1)}" width="${lw.toFixed(1)}" height="20" rx="6"
                     fill="var(--bg-elev, #11141d)" stroke="${stroke}" stroke-opacity="0.55" stroke-width="1"></rect>
                   <text x="${lx.toFixed(1)}" y="${(ly + 3.2).toFixed(1)}" text-anchor="middle"
                     fill="var(--text-secondary, #cbd5e1)" font-size="9.5" font-weight="500">${esc(lbl)}</text>`
                : ""
            }
          </g>
        `);
      });

      // Structure cards
      structs.forEach((s) => {
        const p = posMap.get(s.id) || { x: 200, y: 140 };
        const isSelected = st.selectedType === "structure" && st.selectedId === s.id;
        const zonesCount = Array.isArray(s.zones) ? s.zones.length : 0;
        const edgesCount = Array.isArray(s.zone_edges) ? s.zone_edges.length : 0;
        const present = charsInStructure(s.name);
        const hasProtag = present.some((c) => c.tag === "protagonist");

        const w = 216;
        const h = present.length ? 108 : 92;
        const rx = p.x - w / 2;
        const ry = p.y - h / 2;

        let border = "var(--border-strong, rgba(255,255,255,0.16))";
        if (hasProtag) border = "var(--rose, #e06c8f)";
        if (isSelected) border = "#818cf8";

        const typeLabel = trimText(s.type_name || s.type_key || "Структура", 16);
        const locLabel = trimText(s.location_name || "Без локации", 18);
        const charLine = present.length
          ? present
              .slice(0, 2)
              .map((c) => (c.tag === "protagonist" ? `[ГГ] ${c.name}` : c.name))
              .join(", ") + (present.length > 2 ? ` +${present.length - 2}` : "")
          : "";

        parts.push(`
          <g class="ss-struct-node ${isSelected ? "selected" : ""}" data-struct-id="${esc(s.id)}" transform="translate(${rx.toFixed(1)}, ${ry.toFixed(1)})" style="cursor:grab" ${isSelected ? 'filter="url(#ssSelectGlow)"' : ""}>
            ${
              isSelected
                ? `<rect x="-4" y="-4" width="${w + 8}" height="${h + 8}" rx="16" fill="rgba(99,102,241,0.16)" stroke="#818cf8" stroke-width="1.4" stroke-dasharray="5,3"></rect>`
                : ""
            }
            <rect width="${w}" height="${h}" rx="13" fill="${isSelected ? "var(--bg-surface, #171b26)" : "var(--bg-elev, #11141d)"}" stroke="${border}" stroke-width="${isSelected ? 2.6 : hasProtag ? 2.1 : 1.4}"></rect>
            <rect x="10" y="9" width="${Math.min(104, Math.max(48, typeLabel.length * 6.1 + 14))}" height="17" rx="5" fill="var(--accent-soft, rgba(99,102,241,0.18))"></rect>
            <text x="16" y="20.5" fill="var(--accent-hover, #a5b4fc)" font-size="9.5" font-weight="600">${esc(typeLabel)}</text>
            <text x="${w - 10}" y="20.5" text-anchor="end" fill="var(--text-muted, #94a3b8)" font-size="9.5">${esc(locLabel)}</text>
            <text x="10" y="44" fill="var(--text, #edf0f7)" font-size="13" font-weight="600">${esc(trimText(s.name, 24))}</text>
            <text x="10" y="61" fill="var(--text-secondary, #b5bdd0)" font-size="10.5">${zonesCount} зон · ${edgesCount} проходов</text>
            ${
              charLine
                ? `<rect x="10" y="69" width="${w - 86}" height="17" rx="5" fill="${hasProtag ? "var(--rose-soft, rgba(224,108,143,0.16))" : "var(--accent-soft, rgba(99,102,241,0.16))"}"></rect>
                   <text x="16" y="80.5" fill="${hasProtag ? "var(--rose, #e06c8f)" : "var(--accent-hover, #a5b4fc)"}" font-size="9.5" font-weight="600">${esc(trimText(charLine, 18))}</text>`
                : ""
            }
            <g class="ss-struct-drill-btn" data-drill-id="${esc(s.id)}" style="cursor:pointer">
              <rect x="${w - 72}" y="${h - 28}" width="62" height="20" rx="6" fill="rgba(99,102,241,0.22)" stroke="rgba(129,140,248,0.65)" stroke-width="1"></rect>
              <text x="${w - 41}" y="${h - 14.5}" text-anchor="middle" fill="var(--text, #edf0f7)" font-size="10" font-weight="600">Внутрь →</text>
            </g>
          </g>
        `);
      });

      parts.push("</g>");
      canvasSvg.innerHTML = parts.join("");

      // Bind overview structure node interactions (mouse + touch + drill)
      canvasSvg.querySelectorAll(".ss-struct-drill-btn").forEach((btn) => {
        const triggerDrill = (e) => {
          e.stopPropagation();
          e.preventDefault();
          const sId = btn.getAttribute("data-drill-id");
          if (sId) enterStructureDetail(sId);
        };
        btn.addEventListener("mousedown", (e) => e.stopPropagation());
        btn.addEventListener("click", triggerDrill);
        btn.addEventListener("touchend", triggerDrill, { passive: false });
      });

      canvasSvg.querySelectorAll(".ss-struct-node").forEach((nodeEl) => {
        nodeEl.addEventListener("mousedown", (e) => {
          if (e.target.closest(".ss-struct-drill-btn")) return;
          e.stopPropagation();
          const sId = nodeEl.getAttribute("data-struct-id");
          const pos = posMap.get(sId) || { x: 200, y: 140 };
          st.draggingNode = {
            kind: "structure",
            id: sId,
            startClientX: e.clientX,
            startClientY: e.clientY,
            origX: pos.x,
            origY: pos.y,
            moved: false,
          };
          st.selectedStructureId = sId;
          st.selectedType = "structure";
          st.selectedId = sId;
          syncToolbarModeUI();
          renderCanvas();
          renderInspector();
        });

        nodeEl.addEventListener("dblclick", (e) => {
          if (e.target.closest(".ss-struct-drill-btn")) return;
          e.stopPropagation();
          const sId = nodeEl.getAttribute("data-struct-id");
          if (sId) enterStructureDetail(sId);
        });
      });
    }

    function renderDetailCanvas() {
      const structure = getCurrentStructure();
      if (!structure) {
        canvasSvg.innerHTML = "";
        if (canvasEmpty) {
          canvasEmpty.textContent = "Структура не выбрана. Вернитесь к обзору структур или создайте новую.";
          canvasEmpty.classList.remove("hidden");
        }
        return;
      }
      canvasEmpty?.classList.add("hidden");

      const zones = Array.isArray(structure.zones) ? structure.zones : [];
      const edges = Array.isArray(structure.zone_edges) ? structure.zone_edges : [];
      if (!zones.length) {
        canvasSvg.innerHTML = "";
        if (canvasEmpty) {
          canvasEmpty.textContent = `В структуре «${structure.name}» пока нет зон. Нажмите «+ Зона» сверху.`;
          canvasEmpty.classList.remove("hidden");
        }
        return;
      }

      const posMap = getZonePositions(structure);
      const zoneByName = new Map();
      zones.forEach((z) => zoneByName.set((z.name || "").trim().toLowerCase(), z));

      const parts = [];
      parts.push(`
        <defs>
          <marker id="ssArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--amber, #fbbf24)"></path>
          </marker>
          <marker id="ssArrowLocked" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--danger, #f87171)"></path>
          </marker>
          <marker id="ssArrowSelected" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#818cf8"></path>
          </marker>
          <filter id="ssSelectGlow" x="-25%" y="-25%" width="150%" height="150%">
            <feDropShadow dx="0" dy="0" stdDeviation="6" flood-color="#6366f1" flood-opacity="0.65"></feDropShadow>
          </filter>
        </defs>
      `);

      parts.push(`<g id="ssViewport" transform="translate(${st.panX.toFixed(1)}, ${st.panY.toFixed(1)}) scale(${st.scale.toFixed(3)})">`);

      // Zone Edges
      edges.forEach((e) => {
        const z1 = zoneByName.get((e.from_zone || "").trim().toLowerCase());
        const z2 = zoneByName.get((e.to_zone || "").trim().toLowerCase());
        if (!z1 || !z2) return;
        const p1 = posMap.get(z1.id);
        const p2 = posMap.get(z2.id);
        if (!p1 || !p2) return;

        const isSelected = st.selectedType === "edge" && st.selectedId === e.id;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const dist = Math.hypot(dx, dy) || 1;
        const pad = 64;
        const ux = dx / dist;
        const uy = dy / dist;
        const sx = p1.x + ux * Math.min(pad, dist * 0.35);
        const sy = p1.y + uy * Math.min(pad, dist * 0.35);
        const ex = p2.x - ux * Math.min(pad, dist * 0.35);
        const ey = p2.y - uy * Math.min(pad, dist * 0.35);
        const mx = (sx + ex) / 2;
        const my = (sy + ey) / 2;

        let stroke = "var(--text-muted, #7f889e)";
        if (e.is_locked) stroke = "var(--danger, #f87171)";
        else if (e.is_one_way) stroke = "var(--amber, #fbbf24)";
        if (isSelected) stroke = "var(--accent, #6366f1)";

        const dash = e.is_locked ? 'stroke-dasharray="6,4"' : e.is_one_way ? 'stroke-dasharray="8,3"' : "";
        const marker = e.is_one_way
          ? isSelected
            ? 'marker-end="url(#ssArrowSelected)"'
            : e.is_locked
              ? 'marker-end="url(#ssArrowLocked)"'
              : 'marker-end="url(#ssArrow)"'
          : "";

        const flags = [];
        if (e.is_locked) flags.push("заперто");
        if (e.is_one_way) flags.push("1-стор.");
        const label = flags.length ? `${e.connection_type} (${flags.join(", ")})` : e.connection_type;

        parts.push(`
          <g class="ss-edge ${isSelected ? "selected" : ""}" data-edge-id="${esc(e.id)}" ${isSelected ? 'filter="url(#ssSelectGlow)"' : ""}>
            <line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}"
              stroke="transparent" stroke-width="20" style="cursor:pointer"></line>
            ${
              isSelected
                ? `<line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}"
                     stroke="rgba(99,102,241,0.35)" stroke-width="8" stroke-linecap="round" style="pointer-events:none"></line>`
                : ""
            }
            <line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}"
              stroke="${isSelected ? "#818cf8" : stroke}" stroke-width="${isSelected ? 3.4 : 2}" ${dash} ${marker} style="cursor:pointer"></line>
            <rect x="${(mx - Math.max(40, label.length * 3.5)).toFixed(1)}" y="${(my - 11.5).toFixed(1)}"
              width="${Math.max(80, label.length * 7.0).toFixed(1)}" height="22" rx="7"
              fill="${isSelected ? "rgba(99,102,241,0.24)" : "var(--bg-elev, #11141d)"}" stroke="${isSelected ? "#818cf8" : stroke}" stroke-width="${isSelected ? 1.8 : 1}" style="cursor:pointer"></rect>
            <text x="${mx.toFixed(1)}" y="${(my + 3.2).toFixed(1)}" text-anchor="middle"
              fill="var(--text, #edf0f7)" font-size="10.5" font-weight="${isSelected ? 600 : 500}" style="pointer-events:none">${esc(trimText(label, 24))}</text>
          </g>
        `);
      });

      // Zone Nodes
      zones.forEach((z) => {
        const p = posMap.get(z.id) || { x: 200, y: 150 };
        const isSelected = st.selectedType === "zone" && st.selectedId === z.id;
        const isConnectSrc = st.connectMode && st.connectSourceZone === z.name;
        const present = charsInZone(structure.name, z.name);
        const hasProtag = present.some((c) => c.tag === "protagonist");

        const w = 176;
        const h = present.length ? 86 : 68;
        const rx = p.x - w / 2;
        const ry = p.y - h / 2;

        let border = "var(--border-strong, rgba(255,255,255,0.14))";
        if (hasProtag) border = "var(--rose, #e06c8f)";
        if (isConnectSrc) border = "var(--amber, #fbbf24)";
        if (isSelected) border = "var(--accent, #6366f1)";

        const charLine = present.length
          ? present
              .slice(0, 3)
              .map((c) => (c.tag === "protagonist" ? `[ГГ] ${c.name}` : c.name))
              .join(", ") + (present.length > 3 ? ` +${present.length - 3}` : "")
          : "";

        parts.push(`
          <g class="ss-node ${isSelected ? "selected" : ""}" data-zone-id="${esc(z.id)}" data-zone-name="${esc(z.name)}" transform="translate(${rx.toFixed(1)}, ${ry.toFixed(1)})" style="cursor:grab" ${isSelected ? 'filter="url(#ssSelectGlow)"' : ""}>
            ${
              isSelected
                ? `<rect x="-4" y="-4" width="${w + 8}" height="${h + 8}" rx="15" fill="rgba(99,102,241,0.16)" stroke="#818cf8" stroke-width="1.4" stroke-dasharray="5,3"></rect>`
                : ""
            }
            <rect width="${w}" height="${h}" rx="12" fill="${isSelected ? "var(--bg-surface, #171b26)" : "var(--bg-elev, #11141d)"}" stroke="${isSelected ? "#818cf8" : border}" stroke-width="${isSelected ? 2.8 : isConnectSrc || hasProtag ? 2.2 : 1.3}"></rect>
            ${
              z.floor
                ? `<rect x="10" y="8" width="${Math.min(w - 20, Math.max(44, z.floor.length * 6.5 + 14))}" height="16" rx="4" fill="var(--bg-surface, #171b26)"></rect>
                   <text x="16" y="19.5" fill="var(--text-muted, #7f889e)" font-size="9.5" font-weight="600">${esc(trimText(z.floor, 20))}</text>`
                : ""
            }
            <text x="10" y="${z.floor ? 39 : 26}" fill="var(--text, #edf0f7)" font-size="12.5" font-weight="600">${esc(trimText(z.name, 22))}</text>
            <text x="10" y="${z.floor ? 55 : 44}" fill="var(--text-secondary, #b5bdd0)" font-size="10">${esc(trimText(z.features || z.description || "Без особых деталей", 27))}</text>
            ${
              charLine
                ? `<rect x="8" y="${h - 23}" width="${w - 16}" height="17" rx="5" fill="${hasProtag ? "var(--rose-soft, rgba(224,108,143,0.16))" : "var(--accent-soft, rgba(99,102,241,0.16))"}"></rect>
                   <text x="14" y="${h - 11.5}" fill="${hasProtag ? "var(--rose, #e06c8f)" : "var(--accent-hover, #7578f6)"}" font-size="9.5" font-weight="600">${esc(trimText(charLine, 26))}</text>`
                : ""
            }
          </g>
        `);
      });

      parts.push("</g>");
      canvasSvg.innerHTML = parts.join("");

      // Bind zone node mouse interactions
      canvasSvg.querySelectorAll(".ss-node").forEach((nodeEl) => {
        nodeEl.addEventListener("mousedown", (e) => {
          e.stopPropagation();
          const zId = nodeEl.getAttribute("data-zone-id");
          const zName = nodeEl.getAttribute("data-zone-name");
          if (st.connectMode) {
            handleConnectClick(zName);
            return;
          }
          const pos = posMap.get(zId) || { x: 200, y: 150 };
          st.draggingNode = {
            kind: "zone",
            id: zId,
            startClientX: e.clientX,
            startClientY: e.clientY,
            origX: pos.x,
            origY: pos.y,
            moved: false,
          };
          st.selectedType = "zone";
          st.selectedId = zId;
          syncToolbarModeUI();
          renderCanvas();
          renderInspector();
        });
      });

      canvasSvg.querySelectorAll(".ss-edge").forEach((edgeEl) => {
        edgeEl.addEventListener("click", (e) => {
          e.stopPropagation();
          const eId = edgeEl.getAttribute("data-edge-id");
          st.selectedType = "edge";
          st.selectedId = eId;
          syncToolbarModeUI();
          renderCanvas();
          renderInspector();
        });
      });
    }

    function renderCanvas() {
      if (st.viewMode === "detail") {
        renderDetailCanvas();
      } else {
        renderOverviewCanvas();
      }
    }

    async function handleConnectClick(zoneName) {
      const structure = getCurrentStructure();
      if (!structure) return;
      if (!st.connectSourceZone) {
        st.connectSourceZone = zoneName;
        notifyToast(`Исходная зона: «${zoneName}» — выберите целевую зону`, "info", 3800);
        renderCanvas();
        return;
      }
      if (st.connectSourceZone.toLowerCase() === zoneName.toLowerCase()) {
        st.connectSourceZone = null;
        renderCanvas();
        return;
      }
      const chatId = getChatId();
      if (!chatId) return;
      try {
        const edge = await api(`/api/chats/${chatId}/structures/${structure.id}/edges`, {
          method: "POST",
          body: JSON.stringify({
            from_zone: st.connectSourceZone,
            to_zone: zoneName,
            connection_type: "дверь",
            is_locked: false,
            is_one_way: false,
            note: "",
          }),
        });
        setConnectMode(false, true);
        await refreshAfterSave("edge", edge.id);
      } catch (err) {
        notifyToast(`Не удалось создать проход: ${err.message || err}`, "error");
      }
    }

    async function refreshAfterSave(selectType, selectId) {
      setDirty(false);
      st.dirtyPositions.clear();
      if (typeof onSaved === "function") {
        await onSaved();
      }
      populateSelectors();
      if (selectType) {
        st.selectedType = selectType;
        st.selectedId = selectId || null;
      }
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    }

    function deselectHeaderBtnHtml() {
      return `<button type="button" class="icon-btn icon-only ss-deselect-btn" id="ssDeselectBtn" title="Снять выделение" aria-label="Снять выделение"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>`;
    }

    function bindDeselectBtn() {
      document.getElementById("ssDeselectBtn")?.addEventListener("click", () => deselectAll());
    }

    function renderInspector() {
      syncToolbarModeUI();

      // Nothing selected
      if (st.selectedType === "none") {
        const structs = getFilteredStructures();
        if (st.viewMode === "overview") {
          inspector.innerHTML = `
            <div class="ss-insp-empty">
              <div class="ss-insp-head">
                <span class="ss-insp-badge">Обзор структур</span>
                <h4>Структур на карте: ${structs.length}</h4>
              </div>
              <p class="ss-insp-sub">Нажмите на любую структуру на поле, чтобы посмотреть её свойства, или нажмите <strong>«Внутрь →»</strong> (либо дважды кликните по карточке), чтобы открыть её комнаты, зоны и проходы.</p>
              <button type="button" class="btn-primary btn-small" id="ssEmptyCreateBtn">+ Создать структуру</button>
            </div>
          `;
          document.getElementById("ssEmptyCreateBtn")?.addEventListener("click", () => openCreateModal());
          return;
        }
        const cur = getCurrentStructure();
        inspector.innerHTML = `
          <div class="ss-insp-empty">
            <div class="ss-insp-head">
              <span class="ss-insp-badge">${esc(cur?.type_name || "Планировка")}</span>
              <h4>${esc(cur?.name || "Структура")}</h4>
            </div>
            <p class="ss-insp-sub">Кликните по зоне или проходу на холсте для редактирования, либо нажмите «Свойства» сверху для правки самой структуры.</p>
            <div class="ss-insp-actions">
              <button type="button" class="btn-secondary btn-small" id="ssInspBackBtn">← Все структуры</button>
              <button type="button" class="btn-secondary btn-small" id="ssInspPropsBtn">Свойства</button>
            </div>
          </div>
        `;
        document.getElementById("ssInspBackBtn")?.addEventListener("click", () => exitToOverview());
        document.getElementById("ssInspPropsBtn")?.addEventListener("click", () => {
          if (!cur) return;
          st.selectedType = "structure";
          st.selectedId = cur.id;
          renderCanvas();
          renderInspector();
        });
        return;
      }

      const structure = getCurrentStructure();
      if (!structure) {
        st.selectedType = "none";
        st.selectedId = null;
        renderInspector();
        return;
      }

      const zones = Array.isArray(structure.zones) ? structure.zones : [];
      const edges = Array.isArray(structure.zone_edges) ? structure.zone_edges : [];

      if (st.selectedType === "zone") {
        const z = zones.find((x) => x.id === st.selectedId);
        if (z) {
          const present = charsInZone(structure.name, z.name);
          const allChars = (getCharacters() || []).filter((c) => c.is_alive !== false);
          inspector.innerHTML = `
            <div class="ss-insp-head">
              <div class="ss-insp-head-row">
                <span class="ss-insp-badge">Зона / комната</span>
                ${deselectHeaderBtnHtml()}
              </div>
              <h4>${esc(z.name)}</h4>
            </div>
            <div class="ss-field">
              <label>Название зоны</label>
              <input type="text" id="ssZoneName" value="${esc(z.name)}" maxlength="100" />
            </div>
            <div class="ss-field">
              <label>Этаж / уровень</label>
              <input type="text" id="ssZoneFloor" value="${esc(z.floor || "")}" placeholder="Напр. 2 этаж, Улица, Подвал" maxlength="60" />
            </div>
            <div class="ss-field">
              <label>Описание</label>
              <textarea id="ssZoneDesc" rows="3" maxlength="320">${esc(z.description || "")}</textarea>
            </div>
            <div class="ss-field">
              <label>Особенности (окна, укрытия, двери, акустика)</label>
              <textarea id="ssZoneFeatures" rows="2" maxlength="240">${esc(z.features || "")}</textarea>
            </div>
            <div class="ss-insp-actions">
              <button type="button" class="btn-primary btn-small" id="ssSaveZoneBtn">Сохранить зону</button>
              <button type="button" class="btn-danger-outline btn-small" id="ssDeleteZoneBtn">Удалить</button>
            </div>
            <div class="ss-divider"></div>
            <div class="ss-field">
              <label>Персонажи в этой зоне (${present.length})</label>
              <div class="ss-char-pills">
                ${
                  present.length
                    ? present
                        .map(
                          (c) =>
                            `<span class="ss-char-pill ${c.tag === "protagonist" ? "protag" : ""}">${esc(
                              c.tag === "protagonist" ? `[ГГ] ${c.name}` : c.name
                            )}</span>`
                        )
                        .join("")
                    : `<span class="ss-muted">Здесь никого нет</span>`
                }
              </div>
            </div>
            ${
              allChars.length
                ? `<div class="ss-field">
                     <label>Переместить персонажа в эту зону</label>
                     <div class="ss-inline-row">
                       <select id="ssMoveCharSelect">
                         ${allChars
                           .map(
                             (c) =>
                               `<option value="${esc(c.id)}">${esc(
                                 c.tag === "protagonist" ? `[ГГ] ${c.name}` : c.name
                               )}</option>`
                           )
                           .join("")}
                       </select>
                       <button type="button" class="btn-secondary btn-small" id="ssMoveCharBtn">Поместить</button>
                     </div>
                   </div>`
                : ""
            }
          `;

          bindDeselectBtn();
          bindDirtyListeners();
          document.getElementById("ssSaveZoneBtn")?.addEventListener("click", async () => {
            const chatId = getChatId();
            if (!chatId) return;
            const name = (document.getElementById("ssZoneName")?.value || "").trim();
            if (!name) return;
            await api(`/api/chats/${chatId}/structures/${structure.id}/zones`, {
              method: "POST",
              body: JSON.stringify({
                zone_id: z.id,
                name,
                floor: (document.getElementById("ssZoneFloor")?.value || "").trim(),
                description: (document.getElementById("ssZoneDesc")?.value || "").trim(),
                features: (document.getElementById("ssZoneFeatures")?.value || "").trim(),
                pos_x: z.pos_x,
                pos_y: z.pos_y,
              }),
            });
            await refreshAfterSave("zone", z.id);
          });

          document.getElementById("ssDeleteZoneBtn")?.addEventListener("click", async () => {
            const chatId = getChatId();
            if (!chatId || !confirm(`Удалить зону «${z.name}»?`)) return;
            await api(`/api/chats/${chatId}/structures/${structure.id}/zones/${z.id}`, {
              method: "DELETE",
            });
            await refreshAfterSave("none", null);
          });

          document.getElementById("ssMoveCharBtn")?.addEventListener("click", async () => {
            const chatId = getChatId();
            const chId = document.getElementById("ssMoveCharSelect")?.value;
            if (!chatId || !chId) return;
            await api(`/api/chats/${chatId}/characters/${chId}`, {
              method: "PATCH",
              body: JSON.stringify({
                location_name: structure.location_name || undefined,
                structure_name: structure.name,
                zone_name: z.name,
              }),
            });
            await refreshAfterSave("zone", z.id);
          });
          return;
        }
      }

      if (st.selectedType === "edge") {
        const e = edges.find((x) => x.id === st.selectedId);
        if (e) {
          const zOpts = (cur) =>
            zones
              .map(
                (z) =>
                  `<option value="${esc(z.name)}" ${
                    z.name.toLowerCase() === (cur || "").toLowerCase() ? "selected" : ""
                  }>${esc(z.name)}</option>`
              )
              .join("");
          const tOpts = CONNECTION_TYPES.map(
            (t) =>
              `<option value="${esc(t)}" ${
                t === (e.connection_type || "проход") ? "selected" : ""
              }>${esc(t)}</option>`
          ).join("");

          inspector.innerHTML = `
            <div class="ss-insp-head">
              <div class="ss-insp-head-row">
                <span class="ss-insp-badge">Проход между зонами</span>
                ${deselectHeaderBtnHtml()}
              </div>
              <h4>${esc(e.from_zone)} → ${esc(e.to_zone)}</h4>
            </div>
            <div class="ss-field">
              <label>Откуда</label>
              <select id="ssEdgeFrom">${zOpts(e.from_zone)}</select>
            </div>
            <div class="ss-field">
              <label>Куда</label>
              <select id="ssEdgeTo">${zOpts(e.to_zone)}</select>
            </div>
            <div class="ss-field">
              <label>Тип прохода</label>
              <select id="ssEdgeType">${tOpts}</select>
            </div>
            <label class="ss-check">
              <input type="checkbox" id="ssEdgeLocked" ${e.is_locked ? "checked" : ""} />
              <span>Заперто (нужен ключ / взлом)</span>
            </label>
            <label class="ss-check">
              <input type="checkbox" id="ssEdgeOneWay" ${e.is_one_way ? "checked" : ""} />
              <span>Односторонний (напр. прыжок из окна)</span>
            </label>
            <div class="ss-field">
              <label>Примечание</label>
              <input type="text" id="ssEdgeNote" value="${esc(e.note || "")}" placeholder="Напр. высота 2 этажа, скрипящие ступени" maxlength="180" />
            </div>
            <div class="ss-insp-actions">
              <button type="button" class="btn-primary btn-small" id="ssSaveEdgeBtn">Сохранить проход</button>
              <button type="button" class="btn-danger-outline btn-small" id="ssDeleteEdgeBtn">Удалить</button>
            </div>
          `;

          bindDeselectBtn();
          bindDirtyListeners();
          document.getElementById("ssSaveEdgeBtn")?.addEventListener("click", async () => {
            const chatId = getChatId();
            if (!chatId) return;
            await api(`/api/chats/${chatId}/structures/${structure.id}/edges`, {
              method: "POST",
              body: JSON.stringify({
                edge_id: e.id,
                from_zone: document.getElementById("ssEdgeFrom")?.value || e.from_zone,
                to_zone: document.getElementById("ssEdgeTo")?.value || e.to_zone,
                connection_type: document.getElementById("ssEdgeType")?.value || "проход",
                is_locked: Boolean(document.getElementById("ssEdgeLocked")?.checked),
                is_one_way: Boolean(document.getElementById("ssEdgeOneWay")?.checked),
                note: (document.getElementById("ssEdgeNote")?.value || "").trim(),
              }),
            });
            await refreshAfterSave("edge", e.id);
          });

          document.getElementById("ssDeleteEdgeBtn")?.addEventListener("click", async () => {
            const chatId = getChatId();
            if (!chatId) return;
            await api(`/api/chats/${chatId}/structures/${structure.id}/edges/${e.id}`, {
              method: "DELETE",
            });
            await refreshAfterSave("none", null);
          });
          return;
        }
      }

      // Structure properties inspector (both overview & detail)
      inspector.innerHTML = `
        <div class="ss-insp-head">
          <div class="ss-insp-head-row">
            <span class="ss-insp-badge">${esc(structure.type_name || structure.type_key || "Структура")}</span>
            ${deselectHeaderBtnHtml()}
          </div>
          <h4>${esc(structure.name)}</h4>
        </div>
        ${
          st.viewMode === "overview"
            ? `<button type="button" class="btn-primary ss-drill-primary-btn" id="ssOpenDetailBtn">Открыть планировку (${zones.length} зон) →</button>`
            : ""
        }
        <div class="ss-field">
          <label>Название структуры</label>
          <input type="text" id="ssStructName" value="${esc(structure.name)}" maxlength="120" />
        </div>
        <div class="ss-field">
          <label>Локация</label>
          <select id="ssStructLoc">${buildLocationSelectHtml(structure.location_name || "")}</select>
        </div>
        <div class="ss-field">
          <label>Описание</label>
          <textarea id="ssStructDesc" rows="3" maxlength="480">${esc(structure.description || "")}</textarea>
        </div>
        <div class="ss-field">
          <label>Постоянные характеристики (Ключ: Значение на каждой строке)</label>
          <textarea id="ssStructProps" rows="4" placeholder="Этажность: 2 этажа&#10;Входы и выходы: парадная дверь, окно спальни&#10;Акустика: стены тонкие">${esc(formatPropsText(structure.properties))}</textarea>
        </div>
        <div class="ss-insp-actions">
          <button type="button" class="btn-primary btn-small" id="ssSaveStructBtn">Сохранить</button>
          <button type="button" class="btn-danger-outline btn-small" id="ssDeleteStructBtn">Удалить</button>
        </div>
        <div class="ss-insp-meta">Зон: ${zones.length} · Проходов: ${edges.length}</div>
      `;

      bindDeselectBtn();
      bindDirtyListeners();

      document.getElementById("ssOpenDetailBtn")?.addEventListener("click", () => {
        enterStructureDetail(structure.id);
      });

      document.getElementById("ssSaveStructBtn")?.addEventListener("click", async () => {
        const chatId = getChatId();
        if (!chatId) return;
        const name = (document.getElementById("ssStructName")?.value || "").trim();
        if (!name) return;
        await api(`/api/chats/${chatId}/structures/${structure.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            name,
            location_name: (document.getElementById("ssStructLoc")?.value || "").trim(),
            type_key: structure.type_key || "",
            type_name: structure.type_name || "",
            description: (document.getElementById("ssStructDesc")?.value || "").trim(),
            properties: parsePropsText(document.getElementById("ssStructProps")?.value || ""),
          }),
        });
        await refreshAfterSave("structure", structure.id);
      });

      document.getElementById("ssDeleteStructBtn")?.addEventListener("click", async () => {
        const chatId = getChatId();
        if (!chatId || !confirm(`Удалить структуру «${structure.name}» вместе со всеми зонами?`)) return;
        await api(`/api/chats/${chatId}/structures/${structure.id}`, { method: "DELETE" });
        st.selectedStructureId = "";
        st.viewMode = "overview";
        await refreshAfterSave("none", null);
      });
    }

    // ---- 2-Mode Create Structure Modal ----
    function renderExistingTypePreview() {
      const types = getStructureTypes();
      const t = types.find((x) => x.type_key === existingTypeSelect?.value);
      if (!existingTypePreview) return;
      if (!t) {
        existingTypePreview.innerHTML = `<span class="ss-muted">Выберите тип из библиотеки</span>`;
        return;
      }
      const traitsHtml = Object.entries(t.fixed_traits || {})
        .slice(0, 5)
        .map(([k, v]) => `<li><strong>${esc(k)}:</strong> ${esc(v)}</li>`)
        .join("");
      const zoneNames = (t.default_zones || []).map((z) => z.name).filter(Boolean).join(", ");
      existingTypePreview.innerHTML = `
        <div class="sc-preview-desc">${esc(t.description || "")}</div>
        ${traitsHtml ? `<ul class="sc-preview-traits">${traitsHtml}</ul>` : ""}
        ${zoneNames ? `<div class="sc-preview-zones"><strong>Типовые зоны:</strong> ${esc(zoneNames)}</div>` : ""}
      `;
    }

    function setCreateMode(mode) {
      st.createMode = mode === "generate" ? "generate" : "existing";
      tabExistingBtn?.classList.toggle("active", st.createMode === "existing");
      tabGenerateBtn?.classList.toggle("active", st.createMode === "generate");
      paneExisting?.classList.toggle("hidden", st.createMode !== "existing");
      paneGenerate?.classList.toggle("hidden", st.createMode !== "generate");
      if (createStatus) createStatus.textContent = "";
    }

    function openCreateModal(defaultLocation) {
      if (!createModal) return;
      populateSelectors();
      const types = getStructureTypes();
      if (existingTypeSelect) {
        existingTypeSelect.innerHTML = types
          .map(
            (t) =>
              `<option value="${esc(t.type_key)}">${esc(t.name)}${
                t.is_builtin ? " (базовый)" : " (сохранённый ИИ)"
              }</option>`
          )
          .join("");
      }
      renderExistingTypePreview();

      const locDefault = defaultLocation || st.selectedLocation || (getLocations()[0]?.name || "");
      const locSelectHtml = buildLocationSelectHtml(locDefault);
      if (existingLocInput) {
        existingLocInput.innerHTML = locSelectHtml;
        if (locDefault) existingLocInput.value = locDefault;
      }
      if (genLocInput) {
        genLocInput.innerHTML = locSelectHtml;
        if (locDefault) genLocInput.value = locDefault;
      }
      if (existingNameInput) existingNameInput.value = "";
      if (existingDescInput) existingDescInput.value = "";
      if (genTypeNameInput) genTypeNameInput.value = "";
      if (genPromptInput) genPromptInput.value = "";
      if (genInstanceNameInput) genInstanceNameInput.value = "";
      if (createStatus) createStatus.textContent = "";

      setCreateMode("existing");
      createModal.classList.remove("hidden");
    }

    function closeCreateModal() {
      createModal?.classList.add("hidden");
    }

    tabExistingBtn?.addEventListener("click", () => setCreateMode("existing"));
    tabGenerateBtn?.addEventListener("click", () => setCreateMode("generate"));
    existingTypeSelect?.addEventListener("change", renderExistingTypePreview);
    createCloseBtn?.addEventListener("click", closeCreateModal);
    createModal?.addEventListener("click", (e) => {
      if (e.target === createModal) closeCreateModal();
    });

    existingSubmitBtn?.addEventListener("click", async () => {
      const chatId = getChatId();
      if (!chatId) return;
      const typeKey = existingTypeSelect?.value || "";
      const name = (existingNameInput?.value || "").trim();
      const locName = (existingLocInput?.value || "").trim();
      if (!name) {
        if (createStatus) createStatus.textContent = "Укажите название структуры (например, «Дом Анны»).";
        return;
      }
      existingSubmitBtn.disabled = true;
      if (createStatus) createStatus.textContent = "Создаю структуру из шаблона…";
      try {
        const created = await api(`/api/chats/${chatId}/structures`, {
          method: "POST",
          body: JSON.stringify({
            name,
            location_name: locName,
            type_key: typeKey,
            description: (existingDescInput?.value || "").trim(),
            from_template: true,
          }),
        });
        st.selectedLocation = locName || "";
        st.selectedStructureId = created.id;
        st.viewMode = "detail";
        closeCreateModal();
        await refreshAfterSave("structure", created.id);
      } catch (err) {
        if (createStatus) createStatus.textContent = `Ошибка: ${err.message || err}`;
      } finally {
        existingSubmitBtn.disabled = false;
      }
    });

    genSubmitBtn?.addEventListener("click", async () => {
      const chatId = getChatId();
      if (!chatId) return;
      const typeName = (genTypeNameInput?.value || "").trim();
      if (!typeName) {
        if (createStatus) createStatus.textContent = "Укажите название нового типа структуры.";
        return;
      }
      const instName = (genInstanceNameInput?.value || "").trim() || typeName;
      const locName = (genLocInput?.value || "").trim();
      genSubmitBtn.disabled = true;
      if (createStatus) createStatus.textContent = "ИИ генерирует формальный шаблон, зоны и проходы…";
      try {
        const res = await api(`/api/chats/${chatId}/structure-types/generate`, {
          method: "POST",
          body: JSON.stringify({
            type_name: typeName,
            prompt: (genPromptInput?.value || "").trim(),
            instantiate_name: instName,
            location_name: locName,
          }),
        });
        if (res?.structure?.id) {
          st.selectedLocation = locName || "";
          st.selectedStructureId = res.structure.id;
          st.viewMode = "detail";
        }
        closeCreateModal();
        await refreshAfterSave("structure", res?.structure?.id || null);
      } catch (err) {
        if (createStatus) createStatus.textContent = `Ошибка генерации: ${err.message || err}`;
      } finally {
        genSubmitBtn.disabled = false;
      }
    });

    // ---- Topbar & Canvas Controls ----
    backBtn?.addEventListener("click", () => exitToOverview());

    locFilterSelect?.addEventListener("change", () => {
      st.selectedLocation = locFilterSelect.value;
      st.selectedType = "none";
      st.selectedId = null;
      st.selectedStructureId = "";
      populateSelectors();
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    });

    structSelect?.addEventListener("change", () => {
      if (structSelect.value) {
        enterStructureDetail(structSelect.value);
      }
    });

    createStructBtn?.addEventListener("click", () => openCreateModal());

    addZoneBtn?.addEventListener("click", async () => {
      const chatId = getChatId();
      const structure = getCurrentStructure();
      if (!chatId || !structure) {
        openCreateModal();
        return;
      }
      const zoneName = prompt("Название новой зоны / комнаты:", "Новая комната");
      if (!zoneName || !zoneName.trim()) return;
      const floor = prompt("Этаж или уровень (необязательно):", "1 этаж") || "";
      const zonesCount = (structure.zones || []).length;
      const z = await api(`/api/chats/${chatId}/structures/${structure.id}/zones`, {
        method: "POST",
        body: JSON.stringify({
          name: zoneName.trim(),
          floor: floor.trim(),
          pos_x: 160 + (zonesCount % 3) * 230,
          pos_y: 120 + Math.floor(zonesCount / 3) * 150,
        }),
      });
      await refreshAfterSave("zone", z.id);
    });

    connectModeBtn?.addEventListener("click", () => {
      if (!getCurrentStructure() || st.viewMode !== "detail") return;
      setConnectMode(!st.connectMode);
    });

    structPropsBtn?.addEventListener("click", () => {
      const s = getCurrentStructure();
      if (!s) return;
      st.selectedType = "structure";
      st.selectedId = s.id;
      syncToolbarModeUI();
      renderCanvas();
      renderInspector();
    });

    autoLayoutBtn?.addEventListener("click", async () => {
      if (st.viewMode === "overview") {
        const structs = getFilteredStructures();
        const cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(1, structs.length))));
        structs.forEach((s, i) => {
          st.overviewPositions.set(s.id, {
            x: 165 + (i % cols) * 265,
            y: 120 + Math.floor(i / cols) * 170,
          });
        });
        saveOverviewPositions();
        st.panX = 0;
        st.panY = 0;
        st.scale = 1;
        renderCanvas();
        return;
      }
      const chatId = getChatId();
      const structure = getCurrentStructure();
      if (!chatId || !structure) return;
      const zones = Array.isArray(structure.zones) ? structure.zones : [];
      const cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(1, zones.length))));
      for (let i = 0; i < zones.length; i++) {
        const z = zones[i];
        const nx = 140 + (i % cols) * 240;
        const ny = 110 + Math.floor(i / cols) * 155;
        await api(`/api/chats/${chatId}/structures/${structure.id}/zones`, {
          method: "POST",
          body: JSON.stringify({
            zone_id: z.id,
            name: z.name,
            floor: z.floor || "",
            description: z.description || "",
            features: z.features || "",
            pos_x: nx,
            pos_y: ny,
          }),
        });
      }
      st.panX = 0;
      st.panY = 0;
      st.scale = 1;
      await refreshAfterSave("none", null);
    });

    zoomInBtn?.addEventListener("click", () => {
      st.scale = Math.min(2.2, st.scale * 1.18);
      renderCanvas();
    });
    zoomOutBtn?.addEventListener("click", () => {
      st.scale = Math.max(0.4, st.scale / 1.18);
      renderCanvas();
    });
    zoomResetBtn?.addEventListener("click", () => {
      st.panX = 0;
      st.panY = 0;
      st.scale = 1;
      renderCanvas();
    });

    // ---- Mouse Pan, Drag & Background Deselect ----
    canvasSvg.addEventListener("mousedown", (e) => {
      if (e.target.closest(".ss-node") || e.target.closest(".ss-struct-node") || e.target.closest(".ss-edge")) return;
      st.panning = {
        startClientX: e.clientX,
        startClientY: e.clientY,
        origPanX: st.panX,
        origPanY: st.panY,
        moved: false,
      };
      canvasWrap?.classList.add("is-panning");
    });

    window.addEventListener("mousemove", (e) => {
      if (st.draggingNode) {
        const dx = (e.clientX - st.draggingNode.startClientX) / st.scale;
        const dy = (e.clientY - st.draggingNode.startClientY) / st.scale;
        if (Math.hypot(dx, dy) > 4) st.draggingNode.moved = true;
        if (st.draggingNode.kind === "structure") {
          st.overviewPositions.set(st.draggingNode.id, {
            x: Math.round(st.draggingNode.origX + dx),
            y: Math.round(st.draggingNode.origY + dy),
          });
          renderCanvas();
        } else {
          const structure = getCurrentStructure();
          const z = structure?.zones?.find((x) => x.id === st.draggingNode.id);
          if (z) {
            z.pos_x = Math.round(st.draggingNode.origX + dx);
            z.pos_y = Math.round(st.draggingNode.origY + dy);
            renderCanvas();
          }
        }
      } else if (st.panning) {
        const dx = e.clientX - st.panning.startClientX;
        const dy = e.clientY - st.panning.startClientY;
        if (Math.hypot(dx, dy) > 4) st.panning.moved = true;
        st.panX = st.panning.origPanX + dx;
        st.panY = st.panning.origPanY + dy;
        renderCanvas();
      }
    });

    window.addEventListener("mouseup", () => {
      if (st.draggingNode) {
        const drag = st.draggingNode;
        st.draggingNode = null;
        if (drag.moved) {
          if (drag.kind === "structure") {
            saveOverviewPositions();
          } else {
            const structure = getCurrentStructure();
            const z = structure?.zones?.find((x) => x.id === drag.id);
            if (structure && z) {
              st.dirtyPositions.set(z.id, { structureId: structure.id, zone: z });
              setDirty(true);
            }
          }
        }
      }
      if (st.panning) {
        const pan = st.panning;
        st.panning = null;
        canvasWrap?.classList.remove("is-panning");
        if (!pan.moved && st.selectedType !== "none") {
          deselectAll();
        }
      }
    });

    // ---- Touch Pan, Pinch-Zoom, Node Drag & Tap Deselect (Mobile) ----
    canvasSvg.addEventListener(
      "touchstart",
      (e) => {
        if (!st.isOpen) return;
        if (e.target.closest(".ss-struct-drill-btn")) return;

        if (e.touches.length === 2) {
          e.preventDefault();
          st.draggingNode = null;
          st.panning = null;
          const t1 = e.touches[0];
          const t2 = e.touches[1];
          st.pinching = {
            startDist: Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY) || 1,
            startScale: st.scale,
            startMidX: (t1.clientX + t2.clientX) / 2,
            startMidY: (t1.clientY + t2.clientY) / 2,
            origPanX: st.panX,
            origPanY: st.panY,
          };
          return;
        }

        if (e.touches.length !== 1) return;
        const t = e.touches[0];
        const structNode = e.target.closest(".ss-struct-node");
        const zoneNode = e.target.closest(".ss-node");
        const edgeEl = e.target.closest(".ss-edge");

        if (edgeEl) {
          e.preventDefault();
          const eId = edgeEl.getAttribute("data-edge-id");
          st.selectedType = "edge";
          st.selectedId = eId;
          syncToolbarModeUI();
          renderCanvas();
          renderInspector();
          return;
        }

        if (structNode && st.viewMode === "overview") {
          e.preventDefault();
          const sId = structNode.getAttribute("data-struct-id");
          const pos = st.overviewPositions.get(sId) || { x: 200, y: 140 };
          st.draggingNode = {
            kind: "structure",
            id: sId,
            startClientX: t.clientX,
            startClientY: t.clientY,
            origX: pos.x,
            origY: pos.y,
            moved: false,
          };
          return;
        }

        if (zoneNode && st.viewMode === "detail") {
          e.preventDefault();
          const zId = zoneNode.getAttribute("data-zone-id");
          const zName = zoneNode.getAttribute("data-zone-name");
          if (st.connectMode) {
            handleConnectClick(zName);
            return;
          }
          const structure = getCurrentStructure();
          const posMap = getZonePositions(structure);
          const pos = posMap.get(zId) || { x: 200, y: 150 };
          st.draggingNode = {
            kind: "zone",
            id: zId,
            startClientX: t.clientX,
            startClientY: t.clientY,
            origX: pos.x,
            origY: pos.y,
            moved: false,
          };
          return;
        }

        // Empty canvas -> 1-finger pan
        e.preventDefault();
        st.panning = {
          startClientX: t.clientX,
          startClientY: t.clientY,
          origPanX: st.panX,
          origPanY: st.panY,
          moved: false,
        };
      },
      { passive: false }
    );

    canvasSvg.addEventListener(
      "touchmove",
      (e) => {
        if (!st.isOpen) return;
        if (st.pinching && e.touches.length === 2) {
          e.preventDefault();
          const t1 = e.touches[0];
          const t2 = e.touches[1];
          const curDist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY) || 1;
          const curMidX = (t1.clientX + t2.clientX) / 2;
          const curMidY = (t1.clientY + t2.clientY) / 2;
          const newScale = Math.max(0.4, Math.min(2.2, st.pinching.startScale * (curDist / st.pinching.startDist)));
          const rect = canvasSvg.getBoundingClientRect();
          const localMidX = st.pinching.startMidX - rect.left;
          const localMidY = st.pinching.startMidY - rect.top;
          const worldX = (localMidX - st.pinching.origPanX) / st.pinching.startScale;
          const worldY = (localMidY - st.pinching.origPanY) / st.pinching.startScale;
          st.scale = newScale;
          st.panX = (curMidX - rect.left) - worldX * newScale;
          st.panY = (curMidY - rect.top) - worldY * newScale;
          renderCanvas();
          return;
        }

        if (e.touches.length !== 1) return;
        const t = e.touches[0];

        if (st.draggingNode) {
          e.preventDefault();
          const dx = (t.clientX - st.draggingNode.startClientX) / st.scale;
          const dy = (t.clientY - st.draggingNode.startClientY) / st.scale;
          if (Math.hypot(dx, dy) > 6) st.draggingNode.moved = true;
          if (!st.draggingNode.moved) return;
          if (st.draggingNode.kind === "structure") {
            st.overviewPositions.set(st.draggingNode.id, {
              x: Math.round(st.draggingNode.origX + dx),
              y: Math.round(st.draggingNode.origY + dy),
            });
            renderCanvas();
          } else {
            const structure = getCurrentStructure();
            const z = structure?.zones?.find((x) => x.id === st.draggingNode.id);
            if (z) {
              z.pos_x = Math.round(st.draggingNode.origX + dx);
              z.pos_y = Math.round(st.draggingNode.origY + dy);
              renderCanvas();
            }
          }
          return;
        }

        if (st.panning) {
          e.preventDefault();
          const dx = t.clientX - st.panning.startClientX;
          const dy = t.clientY - st.panning.startClientY;
          if (Math.hypot(dx, dy) > 5) st.panning.moved = true;
          st.panX = st.panning.origPanX + dx;
          st.panY = st.panning.origPanY + dy;
          renderCanvas();
        }
      },
      { passive: false }
    );

    const finishTouch = () => {
      if (st.pinching) {
        st.pinching = null;
      }
      if (st.draggingNode) {
        const drag = st.draggingNode;
        st.draggingNode = null;
        if (drag.moved) {
          if (drag.kind === "structure") {
            saveOverviewPositions();
          } else {
            const structure = getCurrentStructure();
            const z = structure?.zones?.find((x) => x.id === drag.id);
            if (structure && z) {
              st.dirtyPositions.set(z.id, { structureId: structure.id, zone: z });
              setDirty(true);
            }
          }
        } else {
          // Tap on node -> select (or double-tap structure to drill in)
          const now = Date.now();
          if (drag.kind === "structure") {
            if (st.lastTapInfo.id === drag.id && now - st.lastTapInfo.time < 340) {
              st.lastTapInfo = { id: "", time: 0 };
              enterStructureDetail(drag.id);
            } else {
              st.lastTapInfo = { id: drag.id, time: now };
              st.selectedStructureId = drag.id;
              st.selectedType = "structure";
              st.selectedId = drag.id;
              syncToolbarModeUI();
              renderCanvas();
              renderInspector();
            }
          } else {
            st.selectedType = "zone";
            st.selectedId = drag.id;
            syncToolbarModeUI();
            renderCanvas();
            renderInspector();
          }
        }
      }
      if (st.panning) {
        const pan = st.panning;
        st.panning = null;
        if (!pan.moved && st.selectedType !== "none") {
          deselectAll();
        }
      }
    };

    canvasSvg.addEventListener("touchend", finishTouch);
    canvasSvg.addEventListener("touchcancel", finishTouch);

    canvasWrap?.addEventListener(
      "wheel",
      (e) => {
        if (!st.isOpen) return;
        e.preventDefault();
        const factor = e.deltaY > 0 ? 0.92 : 1.09;
        st.scale = Math.max(0.4, Math.min(2.2, st.scale * factor));
        renderCanvas();
      },
      { passive: false }
    );

    async function savePendingChanges() {
      const chatId = getChatId();
      const structure = getCurrentStructure();
      if (!chatId) return;

      // 1. Save dragged zone positions
      for (const { structureId, zone } of st.dirtyPositions.values()) {
        await api(`/api/chats/${chatId}/structures/${structureId}/zones`, {
          method: "POST",
          body: JSON.stringify({
            zone_id: zone.id,
            name: zone.name,
            floor: zone.floor || "",
            description: zone.description || "",
            features: zone.features || "",
            pos_x: zone.pos_x,
            pos_y: zone.pos_y,
          }),
        });
      }
      st.dirtyPositions.clear();

      // 2. Save currently edited inspector form if dirty
      if (st.dirty && structure) {
        if (st.selectedType === "zone") {
          const z = (structure.zones || []).find((x) => x.id === st.selectedId);
          const nameEl = document.getElementById("ssZoneName");
          if (z && nameEl && nameEl.value.trim()) {
            await api(`/api/chats/${chatId}/structures/${structure.id}/zones`, {
              method: "POST",
              body: JSON.stringify({
                zone_id: z.id,
                name: nameEl.value.trim(),
                floor: (document.getElementById("ssZoneFloor")?.value || "").trim(),
                description: (document.getElementById("ssZoneDesc")?.value || "").trim(),
                features: (document.getElementById("ssZoneFeatures")?.value || "").trim(),
                pos_x: z.pos_x,
                pos_y: z.pos_y,
              }),
            });
          }
        } else if (st.selectedType === "edge") {
          const e = (structure.zone_edges || []).find((x) => x.id === st.selectedId);
          const fromEl = document.getElementById("ssEdgeFrom");
          if (e && fromEl) {
            await api(`/api/chats/${chatId}/structures/${structure.id}/edges`, {
              method: "POST",
              body: JSON.stringify({
                edge_id: e.id,
                from_zone: fromEl.value || e.from_zone,
                to_zone: document.getElementById("ssEdgeTo")?.value || e.to_zone,
                connection_type: document.getElementById("ssEdgeType")?.value || "проход",
                is_locked: Boolean(document.getElementById("ssEdgeLocked")?.checked),
                is_one_way: Boolean(document.getElementById("ssEdgeOneWay")?.checked),
                note: (document.getElementById("ssEdgeNote")?.value || "").trim(),
              }),
            });
          }
        } else if (st.selectedType === "structure") {
          const nameEl = document.getElementById("ssStructName");
          if (nameEl && nameEl.value.trim()) {
            await api(`/api/chats/${chatId}/structures/${structure.id}`, {
              method: "PATCH",
              body: JSON.stringify({
                name: nameEl.value.trim(),
                location_name: (document.getElementById("ssStructLoc")?.value || "").trim(),
                type_key: structure.type_key || "",
                type_name: structure.type_name || "",
                description: (document.getElementById("ssStructDesc")?.value || "").trim(),
                properties: parsePropsText(document.getElementById("ssStructProps")?.value || ""),
              }),
            });
          }
        }
      }
      setDirty(false);
      if (typeof onSaved === "function") {
        await onSaved();
      }
    }

    async function requestClose() {
      if (st.dirty || st.dirtyPositions.size > 0) {
        const msg = "В Студии структур есть несохранённые изменения. Закрыть без сохранения?";
        const ok = typeof confirmDiscard === "function" ? await confirmDiscard(msg) : window.confirm(msg);
        if (!ok) return;
        setDirty(false);
        st.dirtyPositions.clear();
        if (typeof onSaved === "function") {
          try { await onSaved(); } catch (_) {}
        }
      }
      close();
    }

    saveCloseBtn?.addEventListener("click", async () => {
      if (saveCloseBtn) saveCloseBtn.disabled = true;
      try {
        if (st.dirty || st.dirtyPositions.size > 0) {
          await savePendingChanges();
        }
        close();
      } catch (err) {
        notifyToast(`Не удалось сохранить изменения: ${err.message || err}`, "error");
      } finally {
        if (saveCloseBtn) saveCloseBtn.disabled = false;
      }
    });

    closeBtn?.addEventListener("click", () => { requestClose(); });
    modal.addEventListener("click", (e) => {
      if (e.target === modal) requestClose();
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && st.isOpen && createModal?.classList.contains("hidden")) {
        e.preventDefault();
        if (st.selectedType !== "none") {
          deselectAll();
        } else {
          requestClose();
        }
      }
    });

    function open(options) {
      const opts = options || {};
      st.isOpen = true;
      st.panX = 0;
      st.panY = 0;
      st.scale = 1;
      setDirty(false);
      st.dirtyPositions.clear();
      loadOverviewPositions();

      st.selectedLocation = opts.locationName || "";
      if (opts.structureId) {
        st.selectedStructureId = opts.structureId;
        st.viewMode = "detail";
        st.selectedType = "none";
        st.selectedId = null;
      } else {
        st.selectedStructureId = "";
        st.viewMode = "overview";
        st.selectedType = "none";
        st.selectedId = null;
      }

      populateSelectors();
      setConnectMode(false, true);
      syncToolbarModeUI();
      modal.classList.remove("hidden");
      renderCanvas();
      renderInspector();
    }

    function close() {
      st.isOpen = false;
      setConnectMode(false, true);
      modal.classList.add("hidden");
    }

    return { open, close, openCreateModal };
  };
})();
