// Интерактивный полноэкранный редактор графов отношений и локаций (Lust & Love Master v3.3.0)
// Поддерживает: pan/zoom, выделение, множественное выделение (Shift/Ctrl/рамка),
// ПКМ-меню добавления/редактирования, множественное редактирование, Undo/Redo и сохранение в БД.

(function () {
  const TAG_COLORS = {
    protagonist: "#a78bfa",
    love_interest: "#f472b6",
    spouse: "#fb7185",
    enemy: "#f87171",
    family: "#fbbf24",
    friend: "#34d399",
    other: "#94a3b8",
  };

  const TAG_LABELS = {
    protagonist: "ГГ",
    love_interest: "Любовный интерес",
    spouse: "Муж / Жених",
    enemy: "Враг / Соперник",
    family: "Семья",
    friend: "Друг / Союзник",
    other: "Персонаж",
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function tempId(prefix) {
    return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
  }

  function splitNameLines(fullName) {
    const words = String(fullName || "").trim().split(/\s+/).filter(Boolean);
    if (words.length <= 1) return [words[0] || ""];
    if (words.length === 2) return words;
    const mid = Math.ceil(words.length / 2);
    return [words.slice(0, mid).join(" "), words.slice(mid).join(" ")];
  }

  function computeNodeMetrics(node, mode) {
    if (mode === "relationships") {
      const lines = splitNameLines(node.name || "");
      const maxChars = Math.max(...lines.map((l) => l.length), 3);
      const fontSize = maxChars > 14 ? 9.5 : maxChars > 10 ? 10.5 : 11.5;
      const charW = fontSize * 0.62;
      const baseR = node.tag === "protagonist" ? 30 : 25;
      const r = Math.max(baseR, Math.min(58, Math.ceil((maxChars * charW) / 2) + 12));
      return { lines, fontSize, r, halfW: r + 14, halfH: r + 24 };
    }
    const locName = String(node.name || "").trim();
    const fontSize = locName.length > 22 ? 10 : 11.5;
    const boxW = Math.max(104, Math.min(220, Math.ceil(locName.length * (fontSize * 0.64)) + 24));
    return { lines: [locName], fontSize, r: boxW / 2, boxW, halfW: boxW / 2 + 12, halfH: 36 };
  }

  function resolveNodeCollisions(nodes, mode, iterations = 36) {
    const metrics = nodes.map((n) => computeNodeMetrics(n, mode));
    for (let iter = 0; iter < iterations; iter++) {
      let moved = false;
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i];
          const b = nodes[j];
          const ma = metrics[i];
          const mb = metrics[j];
          const minDistX = ma.halfW + mb.halfW + 18;
          const minDistY = ma.halfH + mb.halfH + 18;
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          if (Math.abs(dx) < 0.1 && Math.abs(dy) < 0.1) {
            dx = 1;
            dy = 0.5;
          }
          const nx = dx / minDistX;
          const ny = dy / minDistY;
          const ellDist = Math.hypot(nx, ny);
          if (ellDist < 1) {
            const push = (1 - ellDist) * 0.52;
            const px = (dx / (ellDist || 1)) * push;
            const py = (dy / (ellDist || 1)) * push;
            a.x -= px;
            a.y -= py;
            b.x += px;
            b.y += py;
            moved = true;
          }
        }
      }
      if (!moved) break;
    }
  }

  function computeCurvedEdge(n1, n2, allNodes, centroid, edgeIndex) {
    const dx = n2.x - n1.x;
    const dy = n2.y - n1.y;
    const dist = Math.hypot(dx, dy) || 1;
    const mx = (n1.x + n2.x) / 2;
    const my = (n1.y + n2.y) / 2;
    // Unit perpendicular
    let nx = -dy / dist;
    let ny = dx / dist;

    // Orient bend away from graph centroid (or away from any blocking third node)
    const toCenterX = mx - centroid.x;
    const toCenterY = my - centroid.y;
    let sign = toCenterX * nx + toCenterY * ny >= 0 ? 1 : -1;

    // Check if another node is close to the straight segment; if so, curve away from it
    let extraBend = 0;
    for (const other of allNodes) {
      if (other._key === n1._key || other._key === n2._key) continue;
      const t = ((other.x - n1.x) * dx + (other.y - n1.y) * dy) / (dist * dist);
      if (t > 0.15 && t < 0.85) {
        const projX = n1.x + t * dx;
        const projY = n1.y + t * dy;
        const od = Math.hypot(other.x - projX, other.y - projY);
        if (od < 72) {
          const side = (other.x - projX) * nx + (other.y - projY) * ny;
          sign = side >= 0 ? -1 : 1;
          extraBend = Math.max(extraBend, 78 - od);
        }
      }
    }

    const baseBend = Math.max(24, Math.min(72, dist * 0.18)) + extraBend + (edgeIndex % 2 === 0 ? 6 : -4);
    const cx = mx + nx * baseBend * sign;
    const cy = my + ny * baseBend * sign;
    // Exact midpoint on quadratic Bezier at t = 0.5
    const lx = 0.25 * n1.x + 0.5 * cx + 0.25 * n2.x;
    const ly = 0.25 * n1.y + 0.5 * cy + 0.25 * n2.y;
    return { cx, cy, lx, ly };
  }

  function nudgeOverlappingLabels(labelBoxes) {
    for (let iter = 0; iter < 16; iter++) {
      let moved = false;
      for (let i = 0; i < labelBoxes.length; i++) {
        for (let j = i + 1; j < labelBoxes.length; j++) {
          const a = labelBoxes[i];
          const b = labelBoxes[j];
          const minX = (a.w + b.w) / 2 + 6;
          const minY = (a.h + b.h) / 2 + 6;
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          if (Math.abs(dx) < minX && Math.abs(dy) < minY) {
            const pushY = (minY - Math.abs(dy)) / 2 + 1;
            const dir = dy >= 0 ? 1 : -1;
            a.y -= pushY * dir;
            b.y += pushY * dir;
            moved = true;
          }
        }
      }
      if (!moved) break;
    }
  }

  window.createGraphStudio = function createGraphStudio(opts) {
    const { api, getChatId, getCharacters, getWorldGraph, onSaved, confirmDiscard } = opts;

    const modal = document.getElementById("graphStudioModal");
    if (!modal) return { open: () => {} };

    const titleEl = document.getElementById("graphStudioTitle");
    const dirtyBadge = document.getElementById("graphStudioDirty");
    const undoBtn = document.getElementById("gsUndoBtn");
    const redoBtn = document.getElementById("gsRedoBtn");
    const zoomInBtn = document.getElementById("gsZoomInBtn");
    const zoomOutBtn = document.getElementById("gsZoomOutBtn");
    const zoomResetBtn = document.getElementById("gsZoomResetBtn");
    const marqueeBtn = document.getElementById("gsMarqueeBtn");
    const saveBtn = document.getElementById("gsSaveBtn");
    const closeBtn = document.getElementById("gsCloseBtn");
    const canvasWrap = document.getElementById("gsCanvasWrap");
    const svg = document.getElementById("gsSvg");
    const inspector = document.getElementById("gsInspector");
    const ctxMenu = document.getElementById("gsContextMenu");
    const workspaceEl = document.getElementById("gsWorkspace");
    const splitterEl = document.getElementById("gsSplitter");
    const narrateToggle = document.getElementById("gsNarrateToggle");

    // Resizable right inspector panel (mouse + touch, persisted in localStorage)
    const INSP_STORAGE_KEY = "gs_inspector_width_v1";
    const DEFAULT_INSP_W = 430;
    function setInspectorWidth(px, persist = false) {
      if (!inspector) return;
      const maxW = Math.min(760, Math.floor(window.innerWidth * 0.68));
      const clamped = Math.max(320, Math.min(maxW, Math.round(px)));
      inspector.style.setProperty("--gs-insp-w", `${clamped}px`);
      if (persist) {
        try { localStorage.setItem(INSP_STORAGE_KEY, String(clamped)); } catch (_) {}
      }
    }
    try {
      const savedW = parseInt(localStorage.getItem(INSP_STORAGE_KEY) || "", 10);
      if (Number.isFinite(savedW) && savedW >= 320) setInspectorWidth(savedW, false);
    } catch (_) {}

    if (splitterEl && workspaceEl && inspector) {
      let resizing = false;
      const onMove = (clientX) => {
        if (!resizing) return;
        const rect = workspaceEl.getBoundingClientRect();
        setInspectorWidth(rect.right - clientX, false);
      };
      const onEnd = () => {
        if (!resizing) return;
        resizing = false;
        splitterEl.classList.remove("dragging");
        document.body.style.userSelect = "";
        document.body.style.cursor = "";
        const curW = parseInt(getComputedStyle(inspector).width, 10);
        if (Number.isFinite(curW)) setInspectorWidth(curW, true);
      };
      splitterEl.addEventListener("mousedown", (e) => {
        e.preventDefault();
        resizing = true;
        splitterEl.classList.add("dragging");
        document.body.style.userSelect = "none";
        document.body.style.cursor = "col-resize";
      });
      splitterEl.addEventListener("touchstart", (e) => {
        if (!e.touches.length) return;
        resizing = true;
        splitterEl.classList.add("dragging");
      }, { passive: true });
      window.addEventListener("mousemove", (e) => onMove(e.clientX));
      window.addEventListener("touchmove", (e) => {
        if (resizing && e.touches.length) onMove(e.touches[0].clientX);
      }, { passive: true });
      window.addEventListener("mouseup", onEnd);
      window.addEventListener("touchend", onEnd);
      splitterEl.addEventListener("dblclick", () => setInspectorWidth(DEFAULT_INSP_W, true));
    }

    const st = {
      mode: "relationships", // "relationships" | "locations"
      initial: null,
      draft: null,
      history: [],
      historyIdx: -1,
      selectedNodes: new Set(),
      selectedEdgeId: null,
      connectFromId: null,
      marqueeMode: false,
      pan: { x: 0, y: 0 },
      zoom: 1,
      drag: null, // { type: 'pan'|'node'|'marquee', startX, startY, ... }
      ctxWorldPos: { x: 400, y: 280 },
      inspectorEdited: false,
    };

    const LAYOUT_STORAGE_PREFIX = "llm_chat_graph_layout_v1:";

    function loadSavedLayout(chatId, mode) {
      if (!chatId) return { byId: {}, byName: {} };
      try {
        const raw = localStorage.getItem(`${LAYOUT_STORAGE_PREFIX}${chatId}:${mode}`);
        if (!raw) return { byId: {}, byName: {} };
        const parsed = JSON.parse(raw);
        return {
          byId: parsed && typeof parsed.byId === "object" && parsed.byId ? parsed.byId : {},
          byName: parsed && typeof parsed.byName === "object" && parsed.byName ? parsed.byName : {},
        };
      } catch (_) {
        return { byId: {}, byName: {} };
      }
    }

    function saveCurrentLayout(chatId, mode, nodes) {
      if (!chatId || !Array.isArray(nodes)) return;
      const byId = {};
      const byName = {};
      nodes.forEach((n) => {
        if (!Number.isFinite(n.x) || !Number.isFinite(n.y)) return;
        const pos = { x: Math.round(n.x * 10) / 10, y: Math.round(n.y * 10) / 10 };
        if (n.id) byId[String(n.id)] = pos;
        const nameKey = (n.name || "").trim().toLowerCase();
        if (nameKey) byName[nameKey] = pos;
      });
      try {
        localStorage.setItem(`${LAYOUT_STORAGE_PREFIX}${chatId}:${mode}`, JSON.stringify({ byId, byName }));
      } catch (_) {}
    }

    function lookupSavedPos(layout, item) {
      if (!layout || !item) return null;
      const byId = item.id ? layout.byId[String(item.id)] : null;
      if (byId && Number.isFinite(byId.x) && Number.isFinite(byId.y)) return byId;
      const nameKey = (item.name || "").trim().toLowerCase();
      const byName = nameKey ? layout.byName[nameKey] : null;
      if (byName && Number.isFinite(byName.x) && Number.isFinite(byName.y)) return byName;
      return null;
    }

    function nudgeUnsavedNodes(nodes, mode) {
      const unsaved = nodes.filter((n) => !n._hasSavedPos);
      if (!unsaved.length) return;
      for (let iter = 0; iter < 30; iter++) {
        let moved = false;
        for (const a of unsaved) {
          for (const b of nodes) {
            if (a === b) continue;
            const minX = mode === "relationships" ? 132 : 164;
            const minY = mode === "relationships" ? 112 : 92;
            let dx = a.x - b.x;
            let dy = a.y - b.y;
            if (Math.abs(dx) < 0.01 && Math.abs(dy) < 0.01) {
              dx = 1;
              dy = 0.5;
            }
            const d = Math.hypot(dx / minX, dy / minY);
            if (d < 1) {
              const push = (1 - d) * 0.65;
              a.x += (dx / d) * push;
              a.y += (dy / d) * push;
              moved = true;
            }
          }
        }
        if (!moved) break;
      }
    }

    function buildInitialDraft(mode) {
      const wg = getWorldGraph() || { character_edges: [], locations: [], location_edges: [] };
      const chars = deepClone(getCharacters() || []);
      const savedLayout = loadSavedLayout(getChatId(), mode);
      const cx = 420;
      const cy = 280;

      if (mode === "relationships") {
        let anySaved = false;
        const nodes = chars.map((ch, i) => {
          const angle = (2 * Math.PI * i) / Math.max(1, chars.length) - Math.PI / 2;
          const r = chars.length <= 1 ? 0 : Math.min(200, 110 + chars.length * 14);
          const saved = lookupSavedPos(savedLayout, ch);
          if (saved) anySaved = true;
          return {
            ...ch,
            _key: ch.id || tempId("char"),
            _hasSavedPos: Boolean(saved),
            is_alive: ch.tag === "protagonist" ? true : ch.is_alive !== false,
            x: saved ? saved.x : cx + r * Math.cos(angle),
            y: saved ? saved.y : cy + r * Math.sin(angle),
          };
        });
        const nodeNamesLower = new Set(nodes.map((n) => (n.name || "").trim().toLowerCase()).filter(Boolean));
        const edges = (wg.character_edges || [])
          .filter((e) => {
            const s = (e.source_name || "").trim().toLowerCase();
            const t = (e.target_name || "").trim().toLowerCase();
            return s && t && s !== t && nodeNamesLower.has(s) && nodeNamesLower.has(t);
          })
          .map((e) => ({
            ...deepClone(e),
            _key: e.id || tempId("cedge"),
          }));
        const protagN = nodes.find((n) => n.tag === "protagonist");
        if (protagN) {
          const pLow = (protagN.name || "").trim().toLowerCase();
          const hasPair = new Set(
            edges.map((e) => [e.source_name.toLowerCase(), e.target_name.toLowerCase()].sort().join("|"))
          );
          nodes.forEach((n) => {
            if (n.tag === "protagonist" || n.is_alive === false) return;
            const pair = [pLow, (n.name || "").trim().toLowerCase()].sort().join("|");
            if (!hasPair.has(pair)) {
              edges.push({
                _key: tempId("cedge"),
                id: "",
                source_name: protagN.name,
                target_name: n.name,
                weight: Number(n.relationship ?? 50),
                relation_label: n.relationship_label || "",
                notes: "",
              });
              hasPair.add(pair);
            }
          });
        }
        if (!anySaved) {
          resolveNodeCollisions(nodes, mode);
        } else {
          nudgeUnsavedNodes(nodes, mode);
        }
        return { nodes, edges };
      } else {
        const locs = deepClone(wg.locations || []);
        let anySaved = false;
        const nodes = locs.map((loc, i) => {
          const angle = (2 * Math.PI * i) / Math.max(1, locs.length) - Math.PI / 2;
          const r = locs.length <= 1 ? 0 : Math.min(210, 120 + locs.length * 14);
          const saved = lookupSavedPos(savedLayout, loc);
          if (saved) anySaved = true;
          return {
            ...loc,
            _key: loc.id || tempId("loc"),
            _hasSavedPos: Boolean(saved),
            x: saved ? saved.x : cx + r * Math.cos(angle),
            y: saved ? saved.y : cy + r * Math.sin(angle),
          };
        });
        const locNamesLower = new Set(nodes.map((n) => (n.name || "").trim().toLowerCase()).filter(Boolean));
        const edges = (wg.location_edges || [])
          .filter((le) => {
            const a = (le.from_location || "").trim().toLowerCase();
            const b = (le.to_location || "").trim().toLowerCase();
            return a && b && a !== b && locNamesLower.has(a) && locNamesLower.has(b);
          })
          .map((le) => ({
            ...deepClone(le),
            _key: le.id || tempId("ledge"),
          }));
        if (!anySaved) {
          resolveNodeCollisions(nodes, mode);
        } else {
          nudgeUnsavedNodes(nodes, mode);
        }
        return { nodes, edges };
      }
    }

    function pushHistory() {
      st.history = st.history.slice(0, st.historyIdx + 1);
      st.history.push(deepClone(st.draft));
      if (st.history.length > 50) st.history.shift();
      st.historyIdx = st.history.length - 1;
      syncToolbar();
    }

    function isDirty() {
      return st.historyIdx > 0 || st.inspectorEdited;
    }

    function syncToolbar() {
      if (undoBtn) undoBtn.disabled = st.historyIdx <= 0;
      if (redoBtn) redoBtn.disabled = st.historyIdx >= st.history.length - 1;
      if (dirtyBadge) dirtyBadge.classList.toggle("hidden", !isDirty());
      if (marqueeBtn) marqueeBtn.classList.toggle("active", st.marqueeMode);
    }

    function screenToWorld(clientX, clientY) {
      const rect = svg.getBoundingClientRect();
      const sx = clientX - rect.left;
      const sy = clientY - rect.top;
      return {
        x: (sx - st.pan.x) / st.zoom,
        y: (sy - st.pan.y) / st.zoom,
      };
    }

    function hideCtxMenu() {
      if (ctxMenu) ctxMenu.classList.add("hidden");
    }

    function showCtxMenu(clientX, clientY, items) {
      if (!ctxMenu) return;
      ctxMenu.innerHTML = "";
      items.forEach((it) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `gs-ctx-item${it.danger ? " danger" : ""}`;
        btn.textContent = it.label;
        btn.addEventListener("click", () => {
          hideCtxMenu();
          it.action();
        });
        ctxMenu.appendChild(btn);
      });
      const wrapRect = canvasWrap.getBoundingClientRect();
      const left = Math.min(wrapRect.width - 190, Math.max(8, clientX - wrapRect.left));
      const top = Math.min(wrapRect.height - items.length * 36 - 12, Math.max(8, clientY - wrapRect.top));
      ctxMenu.style.left = `${left}px`;
      ctxMenu.style.top = `${top}px`;
      ctxMenu.classList.remove("hidden");
    }

    function findNodeByName(name) {
      const low = (name || "").trim().toLowerCase();
      return st.draft.nodes.find((n) => (n.name || "").trim().toLowerCase() === low);
    }

    function addNodeAt(worldPos) {
      if (st.mode === "relationships") {
        const idx = st.draft.nodes.length + 1;
        const node = {
          _key: tempId("newchar"),
          id: "",
          name: `Новый герой ${idx}`,
          tag: "other",
          role: "",
          mood: "спокойное",
          relationship: 50,
          traits: [],
          notes: "",
          is_alive: true,
          location_name: "",
          appearance: "",
          outfit: "",
          hairstyle: "",
          physical_state: "",
          x: worldPos.x,
          y: worldPos.y,
        };
        st.draft.nodes.push(node);
        st.selectedNodes = new Set([node._key]);
        st.selectedEdgeId = null;
      } else {
        const idx = st.draft.nodes.length + 1;
        const node = {
          _key: tempId("newloc"),
          id: "",
          name: `Новая локация ${idx}`,
          description: "",
          atmosphere: "",
          x: worldPos.x,
          y: worldPos.y,
        };
        st.draft.nodes.push(node);
        st.selectedNodes = new Set([node._key]);
        st.selectedEdgeId = null;
      }
      pushHistory();
      renderAll();
    }

    function deleteNodesByKeys(keysSet) {
      const removedNames = new Set(
        st.draft.nodes
          .filter((n) => keysSet.has(n._key))
          .map((n) => (n.name || "").trim().toLowerCase())
      );
      st.draft.nodes = st.draft.nodes.filter((n) => !keysSet.has(n._key));
      if (st.mode === "relationships") {
        st.draft.edges = st.draft.edges.filter(
          (e) =>
            !removedNames.has((e.source_name || "").trim().toLowerCase()) &&
            !removedNames.has((e.target_name || "").trim().toLowerCase())
        );
      } else {
        st.draft.edges = st.draft.edges.filter(
          (e) =>
            !removedNames.has((e.from_location || "").trim().toLowerCase()) &&
            !removedNames.has((e.to_location || "").trim().toLowerCase())
        );
      }
      st.selectedNodes.clear();
      st.selectedEdgeId = null;
      pushHistory();
      renderAll();
    }

    function upsertDraftEdge(nameA, nameB, weight = 50, label = "") {
      const a = (nameA || "").trim();
      const b = (nameB || "").trim();
      if (!a || !b || a.toLowerCase() === b.toLowerCase()) return;
      const pair = [a.toLowerCase(), b.toLowerCase()].sort().join("|");

      if (st.mode === "relationships") {
        const existing = st.draft.edges.find(
          (e) => [e.source_name.toLowerCase(), e.target_name.toLowerCase()].sort().join("|") === pair
        );
        if (existing) {
          existing.weight = weight;
          if (label !== undefined) existing.relation_label = label;
          st.selectedEdgeId = existing._key;
        } else {
          const edge = {
            _key: tempId("newcedge"),
            id: "",
            source_name: a,
            target_name: b,
            weight,
            relation_label: label,
            notes: "",
          };
          st.draft.edges.push(edge);
          st.selectedEdgeId = edge._key;
        }
      } else {
        const existing = st.draft.edges.find(
          (e) => [e.from_location.toLowerCase(), e.to_location.toLowerCase()].sort().join("|") === pair
        );
        if (existing) {
          existing.travel_note = label;
          st.selectedEdgeId = existing._key;
        } else {
          const edge = {
            _key: tempId("newledge"),
            id: "",
            from_location: a,
            to_location: b,
            travel_note: label,
          };
          st.draft.edges.push(edge);
          st.selectedEdgeId = edge._key;
        }
      }
      st.selectedNodes.clear();
    }

    function deleteEdgeByKey(edgeKey) {
      st.draft.edges = st.draft.edges.filter((e) => e._key !== edgeKey);
      if (st.selectedEdgeId === edgeKey) st.selectedEdgeId = null;
      pushHistory();
      renderAll();
    }

    function renderCanvas() {
      const parts = [];
      parts.push(`<g transform="translate(${st.pan.x.toFixed(1)}, ${st.pan.y.toFixed(1)}) scale(${st.zoom.toFixed(3)})">`);

      // Compute centroid for outward curved Bezier edges
      const centroid = st.draft.nodes.length
        ? {
            x: st.draft.nodes.reduce((s, n) => s + n.x, 0) / st.draft.nodes.length,
            y: st.draft.nodes.reduce((s, n) => s + n.y, 0) / st.draft.nodes.length,
          }
        : { x: 420, y: 280 };

      // Precompute curved edge geometries & de-overlap their label pills
      const edgeGeoms = [];
      const labelBoxes = [];
      st.draft.edges.forEach((edge, idx) => {
        const n1 =
          st.mode === "relationships"
            ? findNodeByName(edge.source_name)
            : findNodeByName(edge.from_location);
        const n2 =
          st.mode === "relationships"
            ? findNodeByName(edge.target_name)
            : findNodeByName(edge.to_location);
        if (!n1 || !n2) return;
        const g = computeCurvedEdge(n1, n2, st.draft.nodes, centroid, idx);
        const box = { x: g.lx, y: g.ly, w: st.mode === "relationships" ? 72 : 96, h: edge.relation_label ? 38 : 22 };
        labelBoxes.push(box);
        edgeGeoms.push({ edge, n1, n2, g, box });
      });
      nudgeOverlappingLabels(labelBoxes);

      // Curved Bezier Edges
      edgeGeoms.forEach(({ edge, n1, n2, g, box }) => {
        const isSel = st.selectedEdgeId === edge._key;
        const dPath = `M ${n1.x.toFixed(1)} ${n1.y.toFixed(1)} Q ${g.cx.toFixed(1)} ${g.cy.toFixed(1)} ${n2.x.toFixed(1)} ${n2.y.toFixed(1)}`;
        const lx = box.x;
        const ly = box.y;

        if (st.mode === "relationships") {
          const w = Math.max(0, Math.min(100, Number(edge.weight ?? 50)));
          const stroke = isSel ? "#ffffff" : w >= 65 ? "#4ade80" : w < 35 ? "#f87171" : "#818cf8";
          const sw = (isSel ? 3.4 : 1.8) + (w / 100) * 1.8;
          parts.push(
            `<g class="gs-edge" data-edge-key="${esc(edge._key)}">` +
              `<path d="${dPath}" fill="none" stroke="transparent" stroke-width="16" />` +
              `<path d="${dPath}" fill="none" stroke="${stroke}" stroke-opacity="${isSel ? 1 : 0.82}" stroke-width="${sw.toFixed(1)}" stroke-linecap="round" />` +
              `<rect x="${(lx - 18).toFixed(1)}" y="${(ly - 10).toFixed(1)}" width="36" height="20" rx="10" fill="#0d1018" fill-opacity="0.96" stroke="${stroke}" stroke-width="${isSel ? 2 : 1.3}" />` +
              `<text x="${lx.toFixed(1)}" y="${(ly + 3.5).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="600" fill="${stroke}">${w}</text>` +
              (edge.relation_label
                ? (() => {
                    const lbl = edge.relation_label.slice(0, 24);
                    const lw = Math.max(52, Math.ceil(lbl.length * 6.2) + 14);
                    return (
                      `<rect x="${(lx - lw / 2).toFixed(1)}" y="${(ly + 12).toFixed(1)}" width="${lw}" height="17" rx="8" fill="#0d1018" fill-opacity="0.94" stroke="rgba(148,163,184,0.38)" stroke-width="1" />` +
                      `<text x="${lx.toFixed(1)}" y="${(ly + 23.5).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="500" fill="#f1f5f9">${esc(lbl)}</text>`
                    );
                  })()
                : "") +
            `</g>`
          );
        } else {
          const stroke = isSel ? "#ffffff" : "#60a5fa";
          const note = (edge.travel_note || "").trim().slice(0, 20);
          const nw = Math.max(60, Math.ceil(note.length * 6.2) + 16);
          parts.push(
            `<g class="gs-edge" data-edge-key="${esc(edge._key)}">` +
              `<path d="${dPath}" fill="none" stroke="transparent" stroke-width="16" />` +
              `<path d="${dPath}" fill="none" stroke="${stroke}" stroke-dasharray="${isSel ? "" : "6 4"}" stroke-width="${isSel ? 3 : 2.1}" stroke-linecap="round" />` +
              (note
                ? `<rect x="${(lx - nw / 2).toFixed(1)}" y="${(ly - 10).toFixed(1)}" width="${nw}" height="20" rx="9" fill="#0d1018" fill-opacity="0.95" stroke="${stroke}" stroke-width="1" />` +
                  `<text x="${lx.toFixed(1)}" y="${(ly + 3.5).toFixed(1)}" text-anchor="middle" font-size="10" font-weight="500" fill="#e2e8f0">${esc(note)}</text>`
                : "") +
            `</g>`
          );
        }
      });

      // Nodes
      const allChars = getCharacters() || [];
      st.draft.nodes.forEach((node) => {
        const isSel = st.selectedNodes.has(node._key);
        const isConnSrc = st.connectFromId === node._key;
        if (st.mode === "relationships") {
          const isDead = node.tag !== "protagonist" && node.is_alive === false;
          const color = isDead ? "#64748b" : TAG_COLORS[node.tag] || TAG_COLORS.other;
          const lines = splitNameLines(node.name || "");
          const maxChars = Math.max(...lines.map((l) => l.length), 4);
          const baseR = node.tag === "protagonist" ? 32 : 26;
          const r = Math.max(baseR, Math.min(62, Math.ceil(maxChars * 3.9) + 14));
          const textHtml =
            lines.length === 1
              ? `<text x="${node.x.toFixed(1)}" y="${(node.y + 4).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#eef1f8">${esc(lines[0])}</text>`
              : `<text x="${node.x.toFixed(1)}" y="${(node.y - 3).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="600" fill="#eef1f8">${esc(lines[0])}<tspan x="${node.x.toFixed(1)}" dy="14">${esc(lines[1])}</tspan></text>`;
          parts.push(
            `<g class="gs-node${isSel ? " selected" : ""}" data-node-key="${esc(node._key)}" opacity="${isDead ? 0.55 : 1}">` +
              (isSel || isConnSrc
                ? `<circle cx="${node.x.toFixed(1)}" cy="${node.y.toFixed(1)}" r="${r + 6}" fill="none" stroke="${isConnSrc ? "#38bdf8" : "#a78bfa"}" stroke-width="2" stroke-dasharray="${isConnSrc ? "4 3" : ""}" />`
                : "") +
              `<circle cx="${node.x.toFixed(1)}" cy="${node.y.toFixed(1)}" r="${r}" fill="#171a26" stroke="${color}" stroke-width="${node.tag === "protagonist" ? 3 : 2.2}" />` +
              textHtml +
              (() => {
                const roleLabel = isDead
                  ? "Погиб"
                  : (TAG_LABELS[node.tag] || "Персонаж").trim();
                const pillW = Math.max(54, Math.min(180, Math.ceil(roleLabel.length * 6.5) + 18));
                const py = node.y + r + 5;
                const borderCol = isDead ? "rgba(248,113,113,0.6)" : "rgba(148,163,184,0.38)";
                const textCol = isDead ? "#fca5a5" : "#f1f5f9";
                return (
                  `<rect x="${(node.x - pillW / 2).toFixed(1)}" y="${py.toFixed(1)}" width="${pillW}" height="19" rx="9.5" fill="#0d1018" fill-opacity="0.94" stroke="${borderCol}" stroke-width="1" />` +
                  `<text x="${node.x.toFixed(1)}" y="${(py + 13).toFixed(1)}" text-anchor="middle" font-size="10.5" font-weight="500" fill="${textCol}">${esc(roleLabel)}</text>`
                );
              })() +
            `</g>`
          );
        } else {
          const occ = allChars
            .filter((c) => c.is_alive !== false && (c.location_name || "").trim().toLowerCase() === (node.name || "").trim().toLowerCase())
            .map((c) => c.name);
          const stroke = isSel ? "#a78bfa" : "#38bdf8";
          const locName = String(node.name || "").trim();
          const boxW = Math.max(104, Math.min(220, Math.ceil(locName.length * 7.2) + 24));
          const halfW = boxW / 2;
          parts.push(
            `<g class="gs-node${isSel ? " selected" : ""}" data-node-key="${esc(node._key)}">` +
              (isSel || isConnSrc
                ? `<rect x="${(node.x - halfW - 6).toFixed(1)}" y="${(node.y - 25).toFixed(1)}" width="${(boxW + 12).toFixed(1)}" height="50" rx="14" fill="none" stroke="${isConnSrc ? "#38bdf8" : "#a78bfa"}" stroke-width="2" stroke-dasharray="${isConnSrc ? "4 3" : ""}" />`
                : "") +
              `<rect x="${(node.x - halfW).toFixed(1)}" y="${(node.y - 20).toFixed(1)}" width="${boxW.toFixed(1)}" height="40" rx="11" fill="#171a26" stroke="${stroke}" stroke-width="${isSel ? 2.5 : 1.8}" />` +
              `<text x="${node.x.toFixed(1)}" y="${(node.y + 4).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#eef1f8">${esc(locName)}</text>` +
              (occ.length
                ? `<text x="${node.x.toFixed(1)}" y="${(node.y + 34).toFixed(1)}" text-anchor="middle" font-size="10" fill="#c4b5fd">${esc(occ.join(", ").slice(0, 32))}</text>`
                : "") +
            `</g>`
          );
        }
      });

      // Marquee selection box
      if (st.drag && st.drag.type === "marquee") {
        const x = Math.min(st.drag.wStartX, st.drag.wCurX);
        const y = Math.min(st.drag.wStartY, st.drag.wCurY);
        const w = Math.abs(st.drag.wCurX - st.drag.wStartX);
        const h = Math.abs(st.drag.wCurY - st.drag.wStartY);
        parts.push(
          `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="rgba(124,92,255,0.16)" stroke="#a78bfa" stroke-width="1.5" stroke-dasharray="4 3" />`
        );
      }

      parts.push("</g>");
      svg.innerHTML = parts.join("");
    }

    function renderInspector() {
      if (!inspector) return;
      st.inspectorEdited = false;
      inspector.classList.remove("gs-empty-collapsed");
      inspector.innerHTML = "";

      if (st.connectFromId) {
        const srcNode = st.draft.nodes.find((n) => n._key === st.connectFromId);
        inspector.innerHTML = `
          <div class="gs-insp-banner">
            <strong>Режим создания связи</strong>
            <p>Кликните по второму узлу на графе, чтобы соединить с «${esc(srcNode?.name || "")}».</p>
            <button type="button" class="btn-small" id="gsCancelConnectBtn">Отмена</button>
          </div>
        `;
        inspector.querySelector("#gsCancelConnectBtn")?.addEventListener("click", () => {
          st.connectFromId = null;
          renderAll();
        });
        return;
      }

      // Helper for logical group icons
      const ICO = {
        user: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
        pin: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>',
        eye: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
        note: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>',
        link: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
        layers: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
      };

      // Edge inspector
      if (st.selectedEdgeId) {
        const edge = st.draft.edges.find((e) => e._key === st.selectedEdgeId);
        if (!edge) {
          st.selectedEdgeId = null;
        } else if (st.mode === "relationships") {
          inspector.innerHTML = `
            <div class="gs-insp-head-row"><div class="gs-insp-title">Связь между персонажами</div><button type="button" class="icon-btn icon-only gs-icon-sq gs-insp-close-mobile" id="gsInspDeselectBtn" aria-label="Свернуть панель"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>
            <div class="gs-insp-sub">${esc(edge.source_name)} ↔ ${esc(edge.target_name)}</div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.link}<span>Сила и характер связи</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Сила связи: <strong id="gsEdgeWVal">${edge.weight ?? 50}</strong>/100</span>
                  <input type="range" id="gsEdgeWRange" min="0" max="100" value="${edge.weight ?? 50}" />
                </label>
                <label class="field">
                  <span>Подпись / статус связи</span>
                  <input type="text" id="gsEdgeLabelIn" value="${esc(edge.relation_label || "")}" placeholder="например, тайное притяжение, давний конфликт" />
                </label>
              </div>
            </div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.note}<span>Детали взаимоотношений</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Заметки о связи</span>
                  <textarea id="gsEdgeNotesIn" rows="3" placeholder="Почему между ними сложились такие отношения, общие тайны...">${esc(edge.notes || "")}</textarea>
                </label>
              </div>
            </div>
            <div class="gs-insp-actions-sticky">
              <button type="button" class="btn-primary" id="gsApplyEdgeBtn">Применить</button>
              <button type="button" class="btn-danger-outline" id="gsDelEdgeBtn">Удалить связь</button>
            </div>
          `;
          const range = inspector.querySelector("#gsEdgeWRange");
          const valEl = inspector.querySelector("#gsEdgeWVal");
          range.addEventListener("input", () => {
            valEl.textContent = range.value;
          });
          inspector.querySelector("#gsApplyEdgeBtn").addEventListener("click", () => {
            edge.weight = Math.max(0, Math.min(100, parseInt(range.value, 10) || 50));
            edge.relation_label = inspector.querySelector("#gsEdgeLabelIn").value.trim();
            edge.notes = inspector.querySelector("#gsEdgeNotesIn").value.trim();
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsDelEdgeBtn").addEventListener("click", () => deleteEdgeByKey(edge._key));
          return;
        } else {
          inspector.innerHTML = `
            <div class="gs-insp-head-row"><div class="gs-insp-title">Переход между локациями</div><button type="button" class="icon-btn icon-only gs-icon-sq gs-insp-close-mobile" id="gsInspDeselectBtn" aria-label="Свернуть панель"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>
            <div class="gs-insp-sub">${esc(edge.from_location)} ↔ ${esc(edge.to_location)}</div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.link}<span>Описание маршрута</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Как пройти / заметка о переходе</span>
                  <textarea id="gsLocEdgeNoteIn" rows="3" placeholder="например, 5 минут пешком по аллее / потайная дверь за шкафом">${esc(edge.travel_note || "")}</textarea>
                </label>
              </div>
            </div>
            <div class="gs-insp-actions-sticky">
              <button type="button" class="btn-primary" id="gsApplyLocEdgeBtn">Применить</button>
              <button type="button" class="btn-danger-outline" id="gsDelLocEdgeBtn">Удалить переход</button>
            </div>
          `;
          inspector.querySelector("#gsApplyLocEdgeBtn").addEventListener("click", () => {
            edge.travel_note = inspector.querySelector("#gsLocEdgeNoteIn").value.trim();
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsDelLocEdgeBtn").addEventListener("click", () => deleteEdgeByKey(edge._key));
          return;
        }
      }

      // Multi-node inspector
      const selArr = st.draft.nodes.filter((n) => st.selectedNodes.has(n._key));
      if (selArr.length > 1) {
        if (st.mode === "relationships") {
          inspector.innerHTML = `
            <div class="gs-insp-title">Выбрано персонажей: ${selArr.length}</div>
            <div class="gs-occ-chips">${selArr.map((n) => `<span class="gs-occ-chip">${esc(n.name)}</span>`).join("")}</div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.link}<span>Массовая связь между выбранными</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Сила связи (0–100)</span>
                  <input type="number" id="gsMultiW" min="0" max="100" value="60" />
                </label>
                <label class="field">
                  <span>Подпись связи</span>
                  <input type="text" id="gsMultiLbl" placeholder="например, союзники, заговорщики" />
                </label>
                <button type="button" class="btn-primary" id="gsMultiConnectBtn">Связать всех выбранных</button>
              </div>
            </div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.layers}<span>Массовое редактирование атрибутов</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Общая локация</span>
                  <input type="text" id="gsMultiLoc" placeholder="Оставить пустым, чтобы не менять" />
                </label>
                <label class="field">
                  <span>Общее настроение</span>
                  <input type="text" id="gsMultiMood" placeholder="Оставить пустым, чтобы не менять" />
                </label>
                <button type="button" class="btn-small" id="gsMultiAttrBtn">Применить к выбранным</button>
              </div>
            </div>
            <button type="button" class="btn-danger-outline" id="gsMultiDelBtn">Удалить выбранных (${selArr.length})</button>
          `;
          inspector.querySelector("#gsMultiConnectBtn").addEventListener("click", () => {
            const w = Math.max(0, Math.min(100, parseInt(inspector.querySelector("#gsMultiW").value, 10) || 50));
            const lbl = inspector.querySelector("#gsMultiLbl").value.trim();
            for (let i = 0; i < selArr.length; i++) {
              for (let j = i + 1; j < selArr.length; j++) {
                upsertDraftEdge(selArr[i].name, selArr[j].name, w, lbl);
              }
            }
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsMultiAttrBtn").addEventListener("click", () => {
            const loc = inspector.querySelector("#gsMultiLoc").value.trim();
            const mood = inspector.querySelector("#gsMultiMood").value.trim();
            selArr.forEach((n) => {
              if (loc) n.location_name = loc;
              if (mood) n.mood = mood;
            });
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsMultiDelBtn").addEventListener("click", () => deleteNodesByKeys(new Set(st.selectedNodes)));
          return;
        } else {
          inspector.innerHTML = `
            <div class="gs-insp-title">Выбрано локаций: ${selArr.length}</div>
            <div class="gs-occ-chips">${selArr.map((n) => `<span class="gs-occ-chip">${esc(n.name)}</span>`).join("")}</div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.link}<span>Связать выбранные локации</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Описание перехода</span>
                  <input type="text" id="gsMultiLocNote" placeholder="например, коридор / лесная тропа" />
                </label>
                <button type="button" class="btn-primary" id="gsMultiLocConnectBtn">Соединить цепочкой</button>
              </div>
            </div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.layers}<span>Общая атмосфера</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Атмосфера для всех выбранных</span>
                  <input type="text" id="gsMultiAtm" placeholder="например, мрачная, торжественная" />
                </label>
                <button type="button" class="btn-small" id="gsMultiAtmBtn">Применить ко всем</button>
              </div>
            </div>
            <button type="button" class="btn-danger-outline" id="gsMultiDelBtn">Удалить выбранные (${selArr.length})</button>
          `;
          inspector.querySelector("#gsMultiLocConnectBtn").addEventListener("click", () => {
            const note = inspector.querySelector("#gsMultiLocNote").value.trim();
            for (let i = 0; i < selArr.length - 1; i++) {
              upsertDraftEdge(selArr[i].name, selArr[i + 1].name, 0, note);
            }
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsMultiAtmBtn").addEventListener("click", () => {
            const atm = inspector.querySelector("#gsMultiAtm").value.trim();
            if (!atm) return;
            selArr.forEach((n) => {
              n.atmosphere = atm;
            });
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsMultiDelBtn").addEventListener("click", () => deleteNodesByKeys(new Set(st.selectedNodes)));
          return;
        }
      }

      // Single node inspector (Detailed Dossier with logical groups)
      if (selArr.length === 1) {
        const node = selArr[0];
        if (st.mode === "relationships") {
          const isProtag = node.tag === "protagonist";
          const relatedEdges = st.draft.edges.filter(
            (e) =>
              e.source_name.toLowerCase() === (node.name || "").toLowerCase() ||
              e.target_name.toLowerCase() === (node.name || "").toLowerCase()
          );
          const tagOpts = Object.entries(TAG_LABELS)
            .map(([k, v]) => `<option value="${k}"${node.tag === k ? " selected" : ""}>${esc(v)}</option>`)
            .join("");
          const knownLocs = ((getWorldGraph() || {}).locations || []).map((l) => l.name).filter(Boolean);
          const locDatalist = knownLocs.length
            ? `<datalist id="gsKnownLocationsList">${knownLocs.map((n) => `<option value="${esc(n)}"></option>`).join("")}</datalist>`
            : "";

          inspector.innerHTML = `
            <div class="gs-insp-head-row"><div class="gs-insp-title">Досье персонажа</div><button type="button" class="icon-btn icon-only gs-icon-sq gs-insp-close-mobile" id="gsInspDeselectBtn" aria-label="Свернуть панель"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>
            ${locDatalist}
            <div class="gs-group">
              <div class="gs-group-head">${ICO.user}<span>Личность и статус</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Имя</span>
                  <input type="text" id="gsNodeName" value="${esc(node.name || "")}" placeholder="Имя персонажа" />
                </label>
                <label class="field">
                  <span>Роль в истории</span>
                  <input type="text" id="gsNodeRole" value="${esc(node.role || "")}" placeholder="например, наставник, герцог, соперница" />
                </label>
                <label class="field">
                  <span>Категория (тег)</span>
                  <select id="gsNodeTag">${tagOpts}</select>
                </label>
                ${
                  isProtag
                    ? ""
                    : `<label class="gs-pill-switch gs-alive-switch" title="Персонаж жив (снятие переключателя обыграет гибель персонажа в мире)"><input type="checkbox" id="gsNodeAlive"${node.is_alive !== false ? " checked" : ""} /><span class="gs-switch-track" aria-hidden="true"><span class="gs-switch-thumb"></span></span><svg class="gs-switch-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/><path d="M7.5 11h2l1.2-2.5 2 5 1.3-2.5h2.5"/></svg><span class="gs-switch-label">Персонаж жив</span></label>`
                }
              </div>
            </div>

            <div class="gs-group">
              <div class="gs-group-head">${ICO.pin}<span>Положение и состояние</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Текущая локация</span>
                  <input type="text" id="gsNodeLoc" list="gsKnownLocationsList" value="${esc(node.location_name || "")}" placeholder="Где сейчас находится персонаж" />
                </label>
                <label class="field">
                  <span>Настроение / эмоции</span>
                  <input type="text" id="gsNodeMood" value="${esc(node.mood || "")}" placeholder="например, насторожен, влюблён, подавлен" />
                </label>
                <label class="field">
                  <span>Физическое состояние</span>
                  <textarea id="gsNodePhys" rows="2" placeholder="ранения, усталость, бодрость, особенности состояния...">${esc(node.physical_state || "")}</textarea>
                </label>
              </div>
            </div>

            <div class="gs-group">
              <div class="gs-group-head">${ICO.eye}<span>Внешность и образ</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Внешность</span>
                  <textarea id="gsNodeApp" rows="2" placeholder="черты лица, глаза, телосложение, особые приметы...">${esc(node.appearance || "")}</textarea>
                </label>
                <label class="field">
                  <span>Одежда</span>
                  <input type="text" id="gsNodeOutfit" value="${esc(node.outfit || "")}" placeholder="во что одет сейчас" />
                </label>
                <label class="field">
                  <span>Причёска</span>
                  <input type="text" id="gsNodeHair" value="${esc(node.hairstyle || "")}" placeholder="цвет и укладка волос" />
                </label>
              </div>
            </div>

            <div class="gs-group">
              <div class="gs-group-head">${ICO.note}<span>Сюжетные заметки и секреты</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Заметки, цели и тайны</span>
                  <textarea id="gsNodeNotes" rows="3" placeholder="ключевые факты, мотивы, скрытые намерения...">${esc(node.notes || "")}</textarea>
                </label>
              </div>
            </div>

            <div class="gs-insp-actions-sticky">
              <button type="button" class="btn-primary" id="gsApplyNodeBtn">Применить</button>
              <button type="button" class="btn-small" id="gsStartConnBtn">Связать с…</button>
              ${isProtag ? "" : '<button type="button" class="btn-danger-outline" id="gsDelNodeBtn">Удалить</button>'}
            </div>

            ${
              relatedEdges.length
                ? `<div class="gs-group"><div class="gs-group-head">${ICO.link}<span>Связи персонажа (${relatedEdges.length})</span></div><div class="gs-group-body" id="gsNodeEdgesBox"></div></div>`
                : ""
            }
          `;

          inspector.querySelector("#gsApplyNodeBtn").addEventListener("click", () => {
            const oldLow = (node.name || "").trim().toLowerCase();
            const nextName = inspector.querySelector("#gsNodeName").value.trim() || node.name;
            if (oldLow !== nextName.toLowerCase()) {
              st.draft.edges.forEach((e) => {
                if (e.source_name.toLowerCase() === oldLow) e.source_name = nextName;
                if (e.target_name.toLowerCase() === oldLow) e.target_name = nextName;
              });
            }
            node.name = nextName;
            node.tag = inspector.querySelector("#gsNodeTag").value;
            node.role = inspector.querySelector("#gsNodeRole").value.trim();
            node.mood = inspector.querySelector("#gsNodeMood").value.trim();
            node.location_name = inspector.querySelector("#gsNodeLoc").value.trim();
            node.outfit = inspector.querySelector("#gsNodeOutfit").value.trim();
            node.hairstyle = inspector.querySelector("#gsNodeHair").value.trim();
            node.appearance = inspector.querySelector("#gsNodeApp").value.trim();
            node.physical_state = inspector.querySelector("#gsNodePhys").value.trim();
            node.notes = inspector.querySelector("#gsNodeNotes").value.trim();
            const aliveEl = inspector.querySelector("#gsNodeAlive");
            if (aliveEl) node.is_alive = aliveEl.checked;
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsStartConnBtn").addEventListener("click", () => {
            st.connectFromId = node._key;
            renderAll();
          });
          inspector.querySelector("#gsDelNodeBtn")?.addEventListener("click", () => deleteNodesByKeys(new Set([node._key])));

          const edgesBox = inspector.querySelector("#gsNodeEdgesBox");
          if (edgesBox) {
            relatedEdges.forEach((edge) => {
              const other = edge.source_name.toLowerCase() === node.name.toLowerCase() ? edge.target_name : edge.source_name;
              const row = document.createElement("div");
              row.className = "graph-list-item";
              row.innerHTML = `<span class="graph-list-title">${esc(other)}${edge.relation_label ? ` · ${esc(edge.relation_label)}` : ""}</span><span class="graph-weight-pill">${edge.weight}/100</span>`;
              row.style.cursor = "pointer";
              row.addEventListener("click", () => {
                st.selectedNodes.clear();
                st.selectedEdgeId = edge._key;
                renderAll();
              });
              edgesBox.appendChild(row);
            });
          }
          return;
        } else {
          const allChars = getCharacters() || [];
          const occ = allChars.filter(
            (c) => c.is_alive !== false && (c.location_name || "").trim().toLowerCase() === (node.name || "").trim().toLowerCase()
          );
          const relatedRoutes = st.draft.edges.filter(
            (e) =>
              e.from_location.toLowerCase() === (node.name || "").toLowerCase() ||
              e.to_location.toLowerCase() === (node.name || "").toLowerCase()
          );
          inspector.innerHTML = `
            <div class="gs-insp-head-row"><div class="gs-insp-title">Досье локации</div><button type="button" class="icon-btn icon-only gs-icon-sq gs-insp-close-mobile" id="gsInspDeselectBtn" aria-label="Свернуть панель"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>
            <div class="gs-group">
              <div class="gs-group-head">${ICO.pin}<span>Основное</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Название локации</span>
                  <input type="text" id="gsLocName" value="${esc(node.name || "")}" placeholder="Название места" />
                </label>
                <label class="field">
                  <span>Атмосфера</span>
                  <input type="text" id="gsLocAtm" value="${esc(node.atmosphere || "")}" placeholder="тихая, напряжённая, уютная, мистическая..." />
                </label>
              </div>
            </div>

            <div class="gs-group">
              <div class="gs-group-head">${ICO.note}<span>Описание локации</span></div>
              <div class="gs-group-body">
                <label class="field">
                  <span>Интерьер, окружение и особенности</span>
                  <textarea id="gsLocDesc" rows="4" placeholder="Подробное описание места, ключевые детали...">${esc(node.description || "")}</textarea>
                </label>
              </div>
            </div>

            <div class="gs-group">
              <div class="gs-group-head">${ICO.user}<span>Персонажи здесь (${occ.length})</span></div>
              <div class="gs-group-body">
                ${
                  occ.length
                    ? `<div class="gs-occ-chips">${occ.map((c) => `<span class="gs-occ-chip">${esc(c.name)}</span>`).join("")}</div>`
                    : `<div class="gs-insp-sub">Сейчас здесь никого нет</div>`
                }
              </div>
            </div>

            <div class="gs-insp-actions-sticky">
              <button type="button" class="btn-primary" id="gsApplyLocBtn">Применить</button>
              <button type="button" class="btn-small" id="gsStartConnBtn">Соединить с…</button>
              <button type="button" class="btn-danger-outline" id="gsDelLocBtn">Удалить</button>
            </div>

            ${
              relatedRoutes.length
                ? `<div class="gs-group"><div class="gs-group-head">${ICO.link}<span>Переходы (${relatedRoutes.length})</span></div><div class="gs-group-body" id="gsLocRoutesBox"></div></div>`
                : ""
            }
          `;
          inspector.querySelector("#gsApplyLocBtn").addEventListener("click", () => {
            const oldLow = (node.name || "").trim().toLowerCase();
            const nextName = inspector.querySelector("#gsLocName").value.trim() || node.name;
            if (node.name !== nextName) {
              st.draft.edges.forEach((e) => {
                if (e.from_location.toLowerCase() === oldLow) e.from_location = nextName;
                if (e.to_location.toLowerCase() === oldLow) e.to_location = nextName;
              });
            }
            node.name = nextName;
            node.description = inspector.querySelector("#gsLocDesc").value.trim();
            node.atmosphere = inspector.querySelector("#gsLocAtm").value.trim();
            pushHistory();
            renderAll();
          });
          inspector.querySelector("#gsStartConnBtn").addEventListener("click", () => {
            st.connectFromId = node._key;
            renderAll();
          });
          inspector.querySelector("#gsDelLocBtn").addEventListener("click", () => deleteNodesByKeys(new Set([node._key])));
          const routesBox = inspector.querySelector("#gsLocRoutesBox");
          if (routesBox) {
            relatedRoutes.forEach((edge) => {
              const other = edge.from_location.toLowerCase() === node.name.toLowerCase() ? edge.to_location : edge.from_location;
              const row = document.createElement("div");
              row.className = "graph-list-item";
              row.innerHTML = `<span class="graph-list-title">${esc(other)}</span><span class="graph-weight-pill">${esc(edge.travel_note || "переход")}</span>`;
              row.style.cursor = "pointer";
              row.addEventListener("click", () => {
                st.selectedNodes.clear();
                st.selectedEdgeId = edge._key;
                renderAll();
              });
              routesBox.appendChild(row);
            });
          }
          return;
        }
      }

      // Empty selection — compact state on desktop, collapsed on mobile so canvas takes full height
      inspector.classList.add("gs-empty-collapsed");
      inspector.innerHTML = `
        <div class="gs-insp-empty-minimal">
          <div class="gs-insp-title">${st.mode === "relationships" ? "Граф отношений" : "Граф локаций"}</div>
          <div>Нажмите на узел или связь, чтобы открыть досье и редактирование.</div>
          <button type="button" class="btn-small" id="gsEmptyHelpBtn">Подсказки по управлению (?)</button>
        </div>
      `;
      inspector.querySelector("#gsEmptyHelpBtn")?.addEventListener("click", () => {
        document.getElementById("gsTutorialBtn")?.click();
      });
    }

    inspector?.addEventListener("input", () => {
      st.inspectorEdited = true;
      syncToolbar();
    });
    inspector?.addEventListener("change", () => {
      st.inspectorEdited = true;
      syncToolbar();
    });
    inspector?.addEventListener("click", (e) => {
      if (e.target.closest("#gsInspDeselectBtn")) {
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.connectFromId = null;
        renderAll();
      }
    });

    function renderAll() {
      syncToolbar();
      renderCanvas();
      renderInspector();
    }

    // Canvas mouse & wheel events
    svg.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        hideCtxMenu();
        const rect = svg.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const factor = e.deltaY < 0 ? 1.12 : 0.89;
        const nextZoom = Math.max(0.35, Math.min(2.6, st.zoom * factor));
        st.pan.x = mx - ((mx - st.pan.x) / st.zoom) * nextZoom;
        st.pan.y = my - ((my - st.pan.y) / st.zoom) * nextZoom;
        st.zoom = nextZoom;
        renderCanvas();
      },
      { passive: false }
    );

    svg.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      const nodeEl = e.target.closest(".gs-node");
      const edgeEl = e.target.closest(".gs-edge");
      st.ctxWorldPos = screenToWorld(e.clientX, e.clientY);

      if (nodeEl) {
        const key = nodeEl.getAttribute("data-node-key");
        const node = st.draft.nodes.find((n) => n._key === key);
        if (!node) return;
        st.selectedNodes = new Set([key]);
        st.selectedEdgeId = null;
        renderAll();
        const items = [
          {
            label: st.mode === "relationships" ? "Связать с другим персонажем…" : "Соединить с другой локацией…",
            action: () => {
              st.connectFromId = key;
              renderAll();
            },
          },
        ];
        if (!(st.mode === "relationships" && node.tag === "protagonist")) {
          items.push({
            label: st.mode === "relationships" ? "Удалить персонажа" : "Удалить локацию",
            danger: true,
            action: () => deleteNodesByKeys(new Set([key])),
          });
        }
        showCtxMenu(e.clientX, e.clientY, items);
      } else if (edgeEl) {
        const key = edgeEl.getAttribute("data-edge-key");
        st.selectedNodes.clear();
        st.selectedEdgeId = key;
        renderAll();
        showCtxMenu(e.clientX, e.clientY, [
          {
            label: st.mode === "relationships" ? "Удалить связь" : "Удалить переход",
            danger: true,
            action: () => deleteEdgeByKey(key),
          },
        ]);
      } else {
        showCtxMenu(e.clientX, e.clientY, [
          {
            label: st.mode === "relationships" ? "Добавить персонажа" : "Добавить локацию",
            action: () => addNodeAt(st.ctxWorldPos),
          },
          {
            label: st.mode === "relationships" ? "Сгенерировать персонажа (ИИ)…" : "Сгенерировать локацию (ИИ)…",
            action: () => openGeneratorModal(st.ctxWorldPos),
          },
        ]);
      }
    });

    svg.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      hideCtxMenu();
      const nodeEl = e.target.closest(".gs-node");
      const edgeEl = e.target.closest(".gs-edge");

      if (nodeEl) {
        const key = nodeEl.getAttribute("data-node-key");
        if (st.connectFromId && st.connectFromId !== key) {
          const srcNode = st.draft.nodes.find((n) => n._key === st.connectFromId);
          const dstNode = st.draft.nodes.find((n) => n._key === key);
          if (srcNode && dstNode) {
            upsertDraftEdge(srcNode.name, dstNode.name, 50, "");
            st.connectFromId = null;
            pushHistory();
            renderAll();
          }
          return;
        }
        st.selectedEdgeId = null;
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          if (st.selectedNodes.has(key)) st.selectedNodes.delete(key);
          else st.selectedNodes.add(key);
        } else if (!st.selectedNodes.has(key)) {
          st.selectedNodes = new Set([key]);
        }
        const wPos = screenToWorld(e.clientX, e.clientY);
        const origins = new Map();
        st.draft.nodes.forEach((n) => {
          if (st.selectedNodes.has(n._key)) origins.set(n._key, { x: n.x, y: n.y });
        });
        st.drag = { type: "node", wStartX: wPos.x, wStartY: wPos.y, origins, moved: false };
        renderAll();
        return;
      }

      if (edgeEl) {
        const key = edgeEl.getAttribute("data-edge-key");
        st.selectedNodes.clear();
        st.selectedEdgeId = key;
        renderAll();
        return;
      }

      // Empty background click
      if (st.marqueeMode || e.shiftKey) {
        const wPos = screenToWorld(e.clientX, e.clientY);
        st.drag = { type: "marquee", wStartX: wPos.x, wStartY: wPos.y, wCurX: wPos.x, wCurY: wPos.y };
      } else {
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.connectFromId = null;
        st.drag = { type: "pan", startX: e.clientX, startY: e.clientY, origPanX: st.pan.x, origPanY: st.pan.y };
        renderAll();
      }
    });

    window.addEventListener("mousemove", (e) => {
      if (!st.drag || modal.classList.contains("hidden")) return;
      if (st.drag.type === "pan") {
        st.pan.x = st.drag.origPanX + (e.clientX - st.drag.startX);
        st.pan.y = st.drag.origPanY + (e.clientY - st.drag.startY);
        renderCanvas();
      } else if (st.drag.type === "node") {
        const wPos = screenToWorld(e.clientX, e.clientY);
        const dx = wPos.x - st.drag.wStartX;
        const dy = wPos.y - st.drag.wStartY;
        if (Math.abs(dx) > 2 || Math.abs(dy) > 2) st.drag.moved = true;
        st.draft.nodes.forEach((n) => {
          const orig = st.drag.origins.get(n._key);
          if (orig) {
            n.x = orig.x + dx;
            n.y = orig.y + dy;
          }
        });
        renderCanvas();
      } else if (st.drag.type === "marquee") {
        const wPos = screenToWorld(e.clientX, e.clientY);
        st.drag.wCurX = wPos.x;
        st.drag.wCurY = wPos.y;
        renderCanvas();
      }
    });

    window.addEventListener("mouseup", () => {
      if (!st.drag || modal.classList.contains("hidden")) return;
      const d = st.drag;
      st.drag = null;
      if (d.type === "node" && d.moved) {
        pushHistory();
      } else if (d.type === "marquee") {
        const x1 = Math.min(d.wStartX, d.wCurX);
        const x2 = Math.max(d.wStartX, d.wCurX);
        const y1 = Math.min(d.wStartY, d.wCurY);
        const y2 = Math.max(d.wStartY, d.wCurY);
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.draft.nodes.forEach((n) => {
          if (n.x >= x1 && n.x <= x2 && n.y >= y1 && n.y <= y2) {
            st.selectedNodes.add(n._key);
          }
        });
        renderAll();
      }
    });

    // Touch gestures on canvas: 1-finger pan/node-drag/tap/long-press + 2-finger pinch-to-zoom
    // Note: renderCanvas() replaces svg.innerHTML, which detaches child SVG nodes.
    // Binding move/end directly to the original touchstart target guarantees smooth node dragging on iOS/Android.
    let touchState = null;
    let longPressTimer = null;
    let activeTouchTargets = [];

    function clearLongPress() {
      if (longPressTimer) {
        clearTimeout(longPressTimer);
        longPressTimer = null;
      }
    }

    function detachTouchTargets() {
      activeTouchTargets.forEach((el) => {
        el.removeEventListener("touchmove", handleTouchMove);
        el.removeEventListener("touchend", handleTouchEnd);
        el.removeEventListener("touchcancel", handleTouchCancel);
      });
      activeTouchTargets = [];
    }

    function bindTouchTarget(el) {
      if (!el || el === svg || activeTouchTargets.includes(el)) return;
      el.addEventListener("touchmove", handleTouchMove, { passive: false });
      el.addEventListener("touchend", handleTouchEnd);
      el.addEventListener("touchcancel", handleTouchCancel);
      activeTouchTargets.push(el);
    }

    function getTouchDistAndMid(t1, t2) {
      const dx = t2.clientX - t1.clientX;
      const dy = t2.clientY - t1.clientY;
      return {
        dist: Math.max(1, Math.hypot(dx, dy)),
        midX: (t1.clientX + t2.clientX) / 2,
        midY: (t1.clientY + t2.clientY) / 2,
      };
    }

    function findNodeAtWorldPos(wPos) {
      for (let i = st.draft.nodes.length - 1; i >= 0; i--) {
        const n = st.draft.nodes[i];
        const m = computeNodeMetrics(n, st.mode);
        if (st.mode === "relationships") {
          if (Math.hypot(wPos.x - n.x, wPos.y - n.y) <= m.r + 10) return n;
        } else {
          if (Math.abs(wPos.x - n.x) <= m.halfW + 6 && Math.abs(wPos.y - n.y) <= 34) return n;
        }
      }
      return null;
    }

    function handleTouchMove(e) {
      if (e._gsHandled) return;
      e._gsHandled = true;
      if (!touchState || modal.classList.contains("hidden")) return;
      e.preventDefault();

      if (e.touches.length === 2) {
        clearLongPress();
        const { dist, midX, midY } = getTouchDistAndMid(e.touches[0], e.touches[1]);
        const rect = svg.getBoundingClientRect();
        const curMidX = midX - rect.left;
        const curMidY = midY - rect.top;
        if (touchState.type !== "pinch") {
          touchState = {
            type: "pinch",
            startDist: dist,
            startZoom: st.zoom,
            startPanX: st.pan.x,
            startPanY: st.pan.y,
            startMidLocalX: curMidX,
            startMidLocalY: curMidY,
          };
          return;
        }
        const nextZoom = Math.max(0.35, Math.min(2.6, touchState.startZoom * (dist / touchState.startDist)));
        const worldMidX = (touchState.startMidLocalX - touchState.startPanX) / touchState.startZoom;
        const worldMidY = (touchState.startMidLocalY - touchState.startPanY) / touchState.startZoom;
        st.zoom = nextZoom;
        st.pan.x = curMidX - worldMidX * nextZoom;
        st.pan.y = curMidY - worldMidY * nextZoom;
        renderCanvas();
        return;
      }

      if (e.touches.length !== 1) return;
      const t = e.touches[0];

      if (touchState.type === "pan" || touchState.type === "edge") {
        const dx = t.clientX - touchState.startX;
        const dy = t.clientY - touchState.startY;
        if (!touchState.moved && Math.hypot(dx, dy) > 6) {
          touchState.moved = true;
          clearLongPress();
        }
        if (touchState.moved) {
          st.pan.x = touchState.origPanX + dx;
          st.pan.y = touchState.origPanY + dy;
          renderCanvas();
        }
      } else if (touchState.type === "node") {
        const dxPx = t.clientX - touchState.startX;
        const dyPx = t.clientY - touchState.startY;
        if (!touchState.moved && Math.hypot(dxPx, dyPx) > 5) {
          touchState.moved = true;
          clearLongPress();
        }
        if (touchState.moved) {
          const wPos = screenToWorld(t.clientX, t.clientY);
          const dx = wPos.x - touchState.wStartX;
          const dy = wPos.y - touchState.wStartY;
          st.draft.nodes.forEach((n) => {
            const orig = touchState.origins.get(n._key);
            if (orig) {
              n.x = orig.x + dx;
              n.y = orig.y + dy;
            }
          });
          renderCanvas();
        }
      } else if (touchState.type === "marquee" && st.drag && st.drag.type === "marquee") {
        const wPos = screenToWorld(t.clientX, t.clientY);
        st.drag.wCurX = wPos.x;
        st.drag.wCurY = wPos.y;
        renderCanvas();
      }
    }

    function handleTouchEnd(e) {
      if (e._gsHandled) return;
      e._gsHandled = true;
      clearLongPress();
      if (!touchState) {
        detachTouchTargets();
        return;
      }
      const ts = touchState;
      if (e.touches.length > 0) {
        if (ts.type === "pinch" && e.touches.length === 1) {
          const t = e.touches[0];
          touchState = {
            type: "pan",
            startX: t.clientX,
            startY: t.clientY,
            origPanX: st.pan.x,
            origPanY: st.pan.y,
            moved: true,
          };
        }
        return;
      }
      touchState = null;
      detachTouchTargets();
      if (ts.longPressed) return;

      if (ts.type === "node") {
        if (ts.moved) {
          pushHistory();
        } else {
          if (st.connectFromId && st.connectFromId !== ts.key) {
            const srcNode = st.draft.nodes.find((n) => n._key === st.connectFromId);
            const dstNode = st.draft.nodes.find((n) => n._key === ts.key);
            if (srcNode && dstNode) {
              upsertDraftEdge(srcNode.name, dstNode.name, 50, "");
              st.connectFromId = null;
              pushHistory();
              renderAll();
            }
          } else {
            st.selectedEdgeId = null;
            st.selectedNodes = new Set([ts.key]);
            renderAll();
          }
        }
      } else if (ts.type === "edge" && !ts.moved) {
        st.selectedNodes.clear();
        st.selectedEdgeId = ts.key;
        renderAll();
      } else if (ts.type === "pan" && !ts.moved) {
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.connectFromId = null;
        renderAll();
      } else if (ts.type === "marquee" && st.drag && st.drag.type === "marquee") {
        const d = st.drag;
        st.drag = null;
        const x1 = Math.min(d.wStartX, d.wCurX);
        const x2 = Math.max(d.wStartX, d.wCurX);
        const y1 = Math.min(d.wStartY, d.wCurY);
        const y2 = Math.max(d.wStartY, d.wCurY);
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.draft.nodes.forEach((n) => {
          if (n.x >= x1 && n.x <= x2 && n.y >= y1 && n.y <= y2) {
            st.selectedNodes.add(n._key);
          }
        });
        renderAll();
      }
    }

    function handleTouchCancel(e) {
      if (e._gsHandled) return;
      e._gsHandled = true;
      clearLongPress();
      touchState = null;
      detachTouchTargets();
      if (st.drag && st.drag.type === "marquee") st.drag = null;
    }

    svg.addEventListener(
      "touchstart",
      (e) => {
        if (modal.classList.contains("hidden")) return;
        e.preventDefault();
        hideCtxMenu();
        clearLongPress();
        bindTouchTarget(e.target);

        if (e.touches.length === 2) {
          const { dist, midX, midY } = getTouchDistAndMid(e.touches[0], e.touches[1]);
          const rect = svg.getBoundingClientRect();
          touchState = {
            type: "pinch",
            startDist: dist,
            startZoom: st.zoom,
            startPanX: st.pan.x,
            startPanY: st.pan.y,
            startMidLocalX: midX - rect.left,
            startMidLocalY: midY - rect.top,
          };
          return;
        }

        if (e.touches.length !== 1) return;
        const t = e.touches[0];
        const wPos = screenToWorld(t.clientX, t.clientY);
        const targetEl = e.target || document.elementFromPoint(t.clientX, t.clientY);
        const nodeEl = targetEl && targetEl.closest ? targetEl.closest(".gs-node") : null;
        const edgeEl = targetEl && targetEl.closest ? targetEl.closest(".gs-edge") : null;
        const hitNode = nodeEl
          ? st.draft.nodes.find((n) => n._key === nodeEl.getAttribute("data-node-key"))
          : findNodeAtWorldPos(wPos);

        if (hitNode) {
          const key = hitNode._key;
          const origins = new Map();
          const dragKeys = st.selectedNodes.has(key) ? st.selectedNodes : new Set([key]);
          st.draft.nodes.forEach((n) => {
            if (dragKeys.has(n._key)) origins.set(n._key, { x: n.x, y: n.y });
          });
          touchState = {
            type: "node",
            key,
            startX: t.clientX,
            startY: t.clientY,
            wStartX: wPos.x,
            wStartY: wPos.y,
            origins,
            moved: false,
          };
          longPressTimer = setTimeout(() => {
            if (!touchState || touchState.moved) return;
            touchState.longPressed = true;
            st.selectedNodes = new Set([key]);
            st.selectedEdgeId = null;
            renderAll();
            const items = [
              {
                label: st.mode === "relationships" ? "Связать с другим персонажем…" : "Соединить с другой локацией…",
                action: () => {
                  st.connectFromId = key;
                  renderAll();
                },
              },
            ];
            if (!(st.mode === "relationships" && hitNode.tag === "protagonist")) {
              items.push({
                label: st.mode === "relationships" ? "Удалить персонажа" : "Удалить локацию",
                danger: true,
                action: () => deleteNodesByKeys(new Set([key])),
              });
            }
            showCtxMenu(t.clientX, t.clientY, items);
          }, 550);
          return;
        }

        if (edgeEl) {
          const key = edgeEl.getAttribute("data-edge-key");
          touchState = {
            type: "edge",
            key,
            startX: t.clientX,
            startY: t.clientY,
            origPanX: st.pan.x,
            origPanY: st.pan.y,
            moved: false,
          };
          return;
        }

        if (st.marqueeMode) {
          st.drag = { type: "marquee", wStartX: wPos.x, wStartY: wPos.y, wCurX: wPos.x, wCurY: wPos.y };
          touchState = { type: "marquee" };
        } else {
          touchState = {
            type: "pan",
            startX: t.clientX,
            startY: t.clientY,
            origPanX: st.pan.x,
            origPanY: st.pan.y,
            moved: false,
          };
          longPressTimer = setTimeout(() => {
            if (!touchState || touchState.moved) return;
            touchState.longPressed = true;
            st.ctxWorldPos = wPos;
            showCtxMenu(t.clientX, t.clientY, [
              {
                label: st.mode === "relationships" ? "Добавить персонажа" : "Добавить локацию",
                action: () => addNodeAt(st.ctxWorldPos),
              },
              {
                label: st.mode === "relationships" ? "Сгенерировать персонажа (ИИ)…" : "Сгенерировать локацию (ИИ)…",
                action: () => openGeneratorModal(st.ctxWorldPos),
              },
            ]);
          }, 550);
        }
      },
      { passive: false }
    );

    svg.addEventListener("touchmove", handleTouchMove, { passive: false });
    svg.addEventListener("touchend", handleTouchEnd);
    svg.addEventListener("touchcancel", handleTouchCancel);

    // ---------- AI Character / Location Generator Wizard ----------
    const genBtn = document.getElementById("gsGenerateBtn");
    const genBtnLabel = document.getElementById("gsGenerateBtnLabel");
    const genModal = document.getElementById("gsGeneratorModal");
    const genTitle = document.getElementById("gsGenTitle");
    const genSubtitle = document.getElementById("gsGenSubtitle");
    const genChips = document.getElementById("gsGenChips");
    const genPromptInput = document.getElementById("gsGenPromptInput");
    const genError = document.getElementById("gsGenError");
    const genPreview = document.getElementById("gsGenPreview");
    const genCloseBtn = document.getElementById("gsGenCloseBtn");
    const genCancelBtn = document.getElementById("gsGenCancelBtn");
    const genRunBtn = document.getElementById("gsGenRunBtn");
    const genApplyBtn = document.getElementById("gsGenApplyBtn");

    const GEN_CHIPS = {
      relationships: [
        { label: "Тайный союзник", prompt: "Тайный союзник с доступом к важной информации, который помогает ГГ не бескорыстно" },
        { label: "Опасный соперник", prompt: "Харизматичный и опасный соперник, создающий интригу и ревность в текущем конфликте" },
        { label: "Загадочный незнакомец", prompt: "Загадочный незнакомец, чьё появление неожиданно меняет расклад сил" },
        { label: "Человек из прошлого", prompt: "Близкий человек или родственник из прошлого, знающий старую тайну" },
      ],
      locations: [
        { label: "Тайное место встречи", prompt: "Уединённое и атмосферное место, идеально подходящее для тайных свиданий и разговоров" },
        { label: "Закрытый клуб / резиденция", prompt: "Роскошное закрытое место для элиты, где пересекаются интересы влиятельных людей" },
        { label: "Опасный район", prompt: "Мрачное и напряжённое место на окраине, где происходят теневые сделки" },
        { label: "Тихое убежище", prompt: "Уютное безопасное место, где можно перевести дух и раскрыть душу" },
      ],
    };

    let genResult = null;
    let genTargetPos = null;
    let genBusy = false;

    function syncGeneratorButton() {
      if (!genBtn) return;
      const isRel = st.mode === "relationships";
      genBtn.title = isRel ? "Мастер-генератор персонажа (ИИ)" : "Мастер-генератор локации (ИИ)";
      if (genBtnLabel) genBtnLabel.textContent = isRel ? "ИИ-герой" : "ИИ-локация";
    }

    function closeGeneratorModal() {
      if (!genModal) return;
      genModal.classList.add("hidden");
    }

    function renderGeneratorPreview(data) {
      if (!genPreview || !data || !data.entity) return;
      const ent = data.entity;
      const edges = Array.isArray(data.suggested_edges) ? data.suggested_edges : [];
      if (data.entity_type === "character") {
        const tagLbl = TAG_LABELS[ent.tag] || "Персонаж";
        const tagCol = TAG_COLORS[ent.tag] || "#94a3b8";
        const traitsHtml = (ent.traits || []).length
          ? `<div class="gs-gen-traits">${ent.traits.map((t) => `<span class="gs-gen-trait">${esc(t)}</span>`).join("")}</div>`
          : "";
        const edgesHtml = edges.length
          ? `<div class="gs-gen-edges">
              <div class="gs-gen-edges-title">Предложенные связи (добавятся на граф):</div>
              ${edges
                .map(
                  (e) =>
                    `<div class="gs-gen-edge-row">
                      <span><strong>${esc(e.target_name)}</strong> — ${esc(e.relation_label || "")}</span>
                      <span class="gs-gen-edge-weight">${Number(e.weight ?? 50)}/100</span>
                    </div>`
                )
                .join("")}
            </div>`
          : "";
        genPreview.innerHTML = `
          <div class="gs-gen-card-head">
            <div class="gs-gen-card-name">${esc(ent.name)}</div>
            <span class="gs-gen-tag" style="border-color:${tagCol};color:${tagCol}">${esc(tagLbl)}</span>
          </div>
          ${ent.role ? `<div class="gs-gen-meta"><strong>Роль:</strong> ${esc(ent.role)}</div>` : ""}
          <div class="gs-gen-meta">
            <strong>Настроение:</strong> ${esc(ent.mood || "спокойное")} · <strong>Отношение к ГГ:</strong> ${Number(ent.relationship ?? 50)}/100${ent.location_name ? ` · <strong>Локация:</strong> ${esc(ent.location_name)}` : ""}
          </div>
          ${traitsHtml}
          ${ent.appearance ? `<div class="gs-gen-meta"><strong>Внешность:</strong> ${esc(ent.appearance)}</div>` : ""}
          ${ent.outfit ? `<div class="gs-gen-meta"><strong>Образ:</strong> ${esc(ent.outfit)}${ent.hairstyle ? `, ${esc(ent.hairstyle)}` : ""}</div>` : ""}
          ${ent.notes ? `<div class="gs-gen-notes">${esc(ent.notes)}</div>` : ""}
          ${edgesHtml}
        `;
      } else {
        const edgesHtml = edges.length
          ? `<div class="gs-gen-edges">
              <div class="gs-gen-edges-title">Предложенные маршруты (добавятся на карту):</div>
              ${edges
                .map(
                  (e) =>
                    `<div class="gs-gen-edge-row">
                      <span><strong>↔ ${esc(e.target_location)}</strong></span>
                      <span class="gs-gen-edge-note">${esc(e.travel_note || "переход")}</span>
                    </div>`
                )
                .join("")}
            </div>`
          : "";
        genPreview.innerHTML = `
          <div class="gs-gen-card-head">
            <div class="gs-gen-card-name">${esc(ent.name)}</div>
            <span class="gs-gen-tag">Локация</span>
          </div>
          ${ent.atmosphere ? `<div class="gs-gen-meta"><strong>Атмосфера:</strong> ${esc(ent.atmosphere)}</div>` : ""}
          ${ent.description ? `<div class="gs-gen-notes">${esc(ent.description)}</div>` : ""}
          ${edgesHtml}
        `;
      }
      genPreview.classList.remove("hidden");
    }

    function openGeneratorModal(worldPos = null) {
      if (!genModal) return;
      genResult = null;
      genTargetPos = worldPos;
      const isRel = st.mode === "relationships";
      if (genTitle) genTitle.textContent = isRel ? "Мастер-генератор персонажа" : "Мастер-генератор локации";
      if (genSubtitle) {
        genSubtitle.textContent = isRel
          ? "Опишите идею — ИИ учтёт сеттинг, хронологию и текущих героев, чтобы органично вписать нового персонажа и его связи."
          : "Опишите идею — ИИ учтёт сеттинг, атмосферу и существующую карту, чтобы органично вписать новую локацию и маршруты.";
      }
      if (genPromptInput) {
        genPromptInput.value = "";
        genPromptInput.placeholder = isRel
          ? "Например: тайный информатор, который знает слабость главного врага..."
          : "Например: заброшенная оранжерея на краю поместья, где можно встречаться тайно...";
      }
      if (genChips) {
        genChips.innerHTML = "";
        (GEN_CHIPS[st.mode] || []).forEach((chip) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "gs-gen-chip";
          b.textContent = chip.label;
          b.addEventListener("click", () => {
            if (genPromptInput) {
              genPromptInput.value = chip.prompt;
              genPromptInput.focus();
            }
          });
          genChips.appendChild(b);
        });
      }
      if (genError) {
        genError.textContent = "";
        genError.classList.add("hidden");
      }
      if (genPreview) {
        genPreview.innerHTML = "";
        genPreview.classList.add("hidden");
      }
      if (genRunBtn) {
        genRunBtn.textContent = "Сгенерировать";
        genRunBtn.disabled = false;
      }
      if (genApplyBtn) genApplyBtn.classList.add("hidden");
      genModal.classList.remove("hidden");
      setTimeout(() => genPromptInput?.focus(), 60);
    }

    async function runGraphGenerator() {
      const chatId = getChatId();
      if (!chatId || genBusy) return;
      genBusy = true;
      if (genError) genError.classList.add("hidden");
      if (genRunBtn) {
        genRunBtn.disabled = true;
        genRunBtn.textContent = "Генерируем…";
      }
      if (genApplyBtn) genApplyBtn.disabled = true;
      try {
        const res = await api(`/api/chats/${chatId}/graph-generate`, {
          method: "POST",
          body: JSON.stringify({
            entity_type: st.mode === "locations" ? "location" : "character",
            prompt: (genPromptInput?.value || "").trim(),
          }),
        });
        genResult = res;
        renderGeneratorPreview(res);
        if (genRunBtn) genRunBtn.textContent = "Перегенерировать";
        if (genApplyBtn) {
          genApplyBtn.disabled = false;
          genApplyBtn.classList.remove("hidden");
        }
      } catch (err) {
        if (genError) {
          genError.textContent = err?.message || "Не удалось сгенерировать. Проверьте, запущена ли модель.";
          genError.classList.remove("hidden");
        }
        if (genRunBtn) genRunBtn.textContent = genResult ? "Перегенерировать" : "Сгенерировать";
      } finally {
        genBusy = false;
        if (genRunBtn) genRunBtn.disabled = false;
      }
    }

    function applyGeneratedEntity() {
      if (!genResult || !genResult.entity || !st.draft) return;
      const ent = genResult.entity;
      const edges = Array.isArray(genResult.suggested_edges) ? genResult.suggested_edges : [];
      const cx = genTargetPos && Number.isFinite(genTargetPos.x) ? genTargetPos.x : 420;
      const cy = genTargetPos && Number.isFinite(genTargetPos.y) ? genTargetPos.y : 280;

      if (genResult.entity_type === "character" && st.mode === "relationships") {
        const node = {
          _key: tempId("genchar"),
          _hasSavedPos: false,
          id: "",
          name: ent.name || "Новый герой",
          tag: ent.tag || "other",
          role: ent.role || "",
          mood: ent.mood || "спокойное",
          relationship: Number(ent.relationship ?? 50),
          traits: Array.isArray(ent.traits) ? ent.traits : [],
          location_name: ent.location_name || "",
          appearance: ent.appearance || "",
          outfit: ent.outfit || "",
          hairstyle: ent.hairstyle || "",
          physical_state: ent.physical_state || "",
          notes: ent.notes || "",
          is_alive: true,
          x: cx,
          y: cy,
        };
        st.draft.nodes.push(node);
        nudgeUnsavedNodes(st.draft.nodes, st.mode);
        node._hasSavedPos = true;

        const existingPairs = new Set(
          st.draft.edges.map((e) =>
            [(e.source_name || "").trim().toLowerCase(), (e.target_name || "").trim().toLowerCase()].sort().join("|")
          )
        );
        const nodeLow = node.name.trim().toLowerCase();

        edges.forEach((se) => {
          const targetNode = findNodeByName(se.target_name);
          if (!targetNode) return;
          const pair = [nodeLow, targetNode.name.trim().toLowerCase()].sort().join("|");
          if (existingPairs.has(pair)) return;
          st.draft.edges.push({
            _key: tempId("cedge"),
            id: "",
            source_name: node.name,
            target_name: targetNode.name,
            weight: Number(se.weight ?? node.relationship ?? 50),
            relation_label: se.relation_label || "",
            notes: se.notes || "",
          });
          existingPairs.add(pair);
        });

        const protag = st.draft.nodes.find((n) => n.tag === "protagonist");
        if (protag) {
          const pPair = [nodeLow, protag.name.trim().toLowerCase()].sort().join("|");
          if (!existingPairs.has(pPair)) {
            st.draft.edges.push({
              _key: tempId("cedge"),
              id: "",
              source_name: protag.name,
              target_name: node.name,
              weight: Number(node.relationship ?? 50),
              relation_label: "",
              notes: "",
            });
          }
        }

        st.selectedNodes = new Set([node._key]);
        st.selectedEdgeId = null;
        pushHistory();
        renderAll();
      } else if (genResult.entity_type === "location" && st.mode === "locations") {
        const node = {
          _key: tempId("genloc"),
          _hasSavedPos: false,
          id: "",
          name: ent.name || "Новая локация",
          atmosphere: ent.atmosphere || "",
          description: ent.description || "",
          x: cx,
          y: cy,
        };
        st.draft.nodes.push(node);
        nudgeUnsavedNodes(st.draft.nodes, st.mode);
        node._hasSavedPos = true;

        const existingPairs = new Set(
          st.draft.edges.map((e) =>
            [(e.from_location || "").trim().toLowerCase(), (e.to_location || "").trim().toLowerCase()].sort().join("|")
          )
        );
        const nodeLow = node.name.trim().toLowerCase();

        edges.forEach((se) => {
          const targetNode = findNodeByName(se.target_location);
          if (!targetNode) return;
          const pair = [nodeLow, targetNode.name.trim().toLowerCase()].sort().join("|");
          if (existingPairs.has(pair)) return;
          st.draft.edges.push({
            _key: tempId("ledge"),
            id: "",
            from_location: node.name,
            to_location: targetNode.name,
            travel_note: se.travel_note || "",
          });
          existingPairs.add(pair);
        });

        st.selectedNodes = new Set([node._key]);
        st.selectedEdgeId = null;
        pushHistory();
        renderAll();
      }

      closeGeneratorModal();
    }

    genBtn?.addEventListener("click", () => openGeneratorModal(null));
    genCloseBtn?.addEventListener("click", closeGeneratorModal);
    genCancelBtn?.addEventListener("click", closeGeneratorModal);
    genModal?.addEventListener("click", (e) => {
      if (e.target === genModal) closeGeneratorModal();
    });
    genRunBtn?.addEventListener("click", runGraphGenerator);
    genApplyBtn?.addEventListener("click", applyGeneratedEntity);
    genPromptInput?.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        runGraphGenerator();
      }
    });

    // Toolbar actions
    undoBtn?.addEventListener("click", () => {
      if (st.historyIdx > 0) {
        st.historyIdx -= 1;
        st.draft = deepClone(st.history[st.historyIdx]);
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        renderAll();
      }
    });

    redoBtn?.addEventListener("click", () => {
      if (st.historyIdx < st.history.length - 1) {
        st.historyIdx += 1;
        st.draft = deepClone(st.history[st.historyIdx]);
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        renderAll();
      }
    });

    zoomInBtn?.addEventListener("click", () => {
      st.zoom = Math.min(2.6, st.zoom * 1.2);
      renderCanvas();
    });
    zoomOutBtn?.addEventListener("click", () => {
      st.zoom = Math.max(0.35, st.zoom * 0.82);
      renderCanvas();
    });
    function fitToView() {
      if (!st.draft?.nodes?.length) {
        st.pan = { x: 0, y: 0 };
        st.zoom = 1;
        return;
      }
      const rect = svg.getBoundingClientRect();
      const vw = rect.width || 860;
      const vh = rect.height || 580;
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      st.draft.nodes.forEach((n) => {
        const m = computeNodeMetrics(n, st.mode);
        minX = Math.min(minX, n.x - m.halfW - 24);
        maxX = Math.max(maxX, n.x + m.halfW + 24);
        minY = Math.min(minY, n.y - m.halfH - 24);
        maxY = Math.max(maxY, n.y + m.halfH + 34);
      });
      const gw = Math.max(120, maxX - minX);
      const gh = Math.max(120, maxY - minY);
      const z = Math.max(0.45, Math.min(1.25, Math.min((vw - 48) / gw, (vh - 48) / gh)));
      st.zoom = z;
      st.pan.x = vw / 2 - ((minX + maxX) / 2) * z;
      st.pan.y = vh / 2 - ((minY + maxY) / 2) * z;
    }

    zoomResetBtn?.addEventListener("click", () => {
      resolveNodeCollisions(st.draft.nodes, st.mode);
      fitToView();
      renderCanvas();
    });
    marqueeBtn?.addEventListener("click", () => {
      st.marqueeMode = !st.marqueeMode;
      syncToolbar();
    });

    function computeGraphChanges(mode, initial, draft) {
      const changes = [];
      if (!initial || !draft) return changes;
      const norm = (v) => String(v ?? "").trim();

      if (mode === "relationships") {
        const initById = new Map(initial.nodes.filter((n) => n.id).map((n) => [n.id, n]));
        const curById = new Map(draft.nodes.filter((n) => n.id).map((n) => [n.id, n]));

        // Deleted characters
        initById.forEach((orig, id) => {
          if (!curById.has(id)) {
            changes.push(`Персонаж «${orig.name}»${orig.role ? ` (${orig.role})` : ""} исчез / удалён из истории.`);
          }
        });

        // Added & edited characters
        draft.nodes.forEach((cur) => {
          if (!cur.id || !initById.has(cur.id)) {
            const parts = [];
            if (cur.role) parts.push(`роль: ${cur.role}`);
            if (TAG_LABELS[cur.tag]) parts.push(`статус: ${TAG_LABELS[cur.tag]}`);
            if (cur.location_name) parts.push(`локация: ${cur.location_name}`);
            if (cur.is_alive === false) parts.push("погиб(ла)");
            changes.push(`Появился новый персонаж «${cur.name}»${parts.length ? ` (${parts.join(", ")})` : ""}.`);
            return;
          }
          const orig = initById.get(cur.id);
          if (norm(orig.name) !== norm(cur.name)) {
            changes.push(`Персонаж «${orig.name}» теперь известен под именем «${cur.name}».`);
          }
          const wasAlive = orig.tag === "protagonist" ? true : orig.is_alive !== false;
          const nowAlive = cur.tag === "protagonist" ? true : cur.is_alive !== false;
          if (wasAlive && !nowAlive) {
            changes.push(`Персонаж «${cur.name}» погиб(ла) — нужно объяснить, как и почему это произошло.`);
          } else if (!wasAlive && nowAlive) {
            changes.push(`Персонаж «${cur.name}» оказался жив / вернулся к жизни — нужно объяснить это чудо или обман.`);
          }
          if (norm(orig.role) !== norm(cur.role)) {
            changes.push(`Роль персонажа «${cur.name}» изменилась: «${norm(orig.role) || "не указана"}» → «${norm(cur.role) || "не указана"}».`);
          }
          if (norm(orig.tag) !== norm(cur.tag)) {
            changes.push(`Статус персонажа «${cur.name}» изменился: «${TAG_LABELS[orig.tag] || orig.tag}» → «${TAG_LABELS[cur.tag] || cur.tag}».`);
          }
          if (norm(orig.location_name) !== norm(cur.location_name)) {
            changes.push(`Персонаж «${cur.name}» переместился: «${norm(orig.location_name) || "неизвестно"}» → «${norm(cur.location_name) || "неизвестно"}».`);
          }
          if (norm(orig.mood) !== norm(cur.mood)) {
            changes.push(`Настроение персонажа «${cur.name}» изменилось на «${norm(cur.mood)}».`);
          }
          if (norm(orig.physical_state) !== norm(cur.physical_state)) {
            changes.push(`Физическое состояние персонажа «${cur.name}» изменилось: «${norm(cur.physical_state)}».`);
          }
          if (norm(orig.outfit) !== norm(cur.outfit)) {
            changes.push(`Одежда персонажа «${cur.name}» сменилась на «${norm(cur.outfit)}».`);
          }
          if (norm(orig.hairstyle) !== norm(cur.hairstyle)) {
            changes.push(`Причёска персонажа «${cur.name}» изменилась: «${norm(cur.hairstyle)}».`);
          }
          if (norm(orig.appearance) !== norm(cur.appearance)) {
            changes.push(`Внешность персонажа «${cur.name}» изменилась: «${norm(cur.appearance)}».`);
          }
          if (norm(orig.notes) !== norm(cur.notes) && norm(cur.notes)) {
            changes.push(`О персонаже «${cur.name}» стали актуальны новые обстоятельства: «${norm(cur.notes)}».`);
          }
        });

        // Edges diff
        const edgeKey = (e) => [norm(e.source_name).toLowerCase(), norm(e.target_name).toLowerCase()].sort().join("|");
        const initEdges = new Map(initial.edges.map((e) => [edgeKey(e), e]));
        const curEdges = new Map(draft.edges.map((e) => [edgeKey(e), e]));

        initEdges.forEach((oe, k) => {
          if (!curEdges.has(k)) {
            changes.push(`Разорвана связь между «${oe.source_name}» и «${oe.target_name}».`);
          }
        });
        curEdges.forEach((ce, k) => {
          const oe = initEdges.get(k);
          if (!oe) {
            changes.push(`Между «${ce.source_name}» и «${ce.target_name}» возникла новая связь (сила ${ce.weight ?? 50}/100${ce.relation_label ? `, «${ce.relation_label}»` : ""}).`);
          } else {
            const wChanged = Number(oe.weight ?? 50) !== Number(ce.weight ?? 50);
            const lChanged = norm(oe.relation_label) !== norm(ce.relation_label);
            const nChanged = norm(oe.notes) !== norm(ce.notes);
            if (wChanged || lChanged || nChanged) {
              const bits = [];
              if (wChanged) bits.push(`сила ${oe.weight ?? 50} → ${ce.weight ?? 50}/100`);
              if (lChanged) bits.push(`статус «${norm(ce.relation_label) || "без подписи"}»`);
              if (nChanged && norm(ce.notes)) bits.push(`детали: «${norm(ce.notes)}»`);
              changes.push(`Отношения между «${ce.source_name}» и «${ce.target_name}» изменились (${bits.join(", ")}).`);
            }
          }
        });
      } else {
        const initLocById = new Map(initial.nodes.filter((n) => n.id).map((n) => [n.id, n]));
        const curLocById = new Map(draft.nodes.filter((n) => n.id).map((n) => [n.id, n]));

        initLocById.forEach((orig, id) => {
          if (!curLocById.has(id)) {
            changes.push(`Локация «${orig.name}» пропала, разрушена или стала недоступна — нужно объяснить причину.`);
          }
        });

        draft.nodes.forEach((cur) => {
          if (!cur.id || !initLocById.has(cur.id)) {
            const parts = [];
            if (cur.atmosphere) parts.push(`атмосфера: ${cur.atmosphere}`);
            if (cur.description) parts.push(cur.description);
            changes.push(`В мире открылась или появилась новая локация «${cur.name}»${parts.length ? ` (${parts.join("; ")})` : ""}.`);
            return;
          }
          const orig = initLocById.get(cur.id);
          if (norm(orig.name) !== norm(cur.name)) {
            changes.push(`Локация «${orig.name}» теперь называется «${cur.name}».`);
          }
          if (norm(orig.atmosphere) !== norm(cur.atmosphere)) {
            changes.push(`Атмосфера в локации «${cur.name}» изменилась на «${norm(cur.atmosphere)}».`);
          }
          if (norm(orig.description) !== norm(cur.description)) {
            changes.push(`Обстановка локации «${cur.name}» изменилась: «${norm(cur.description)}».`);
          }
        });

        const leKey = (e) => [norm(e.from_location).toLowerCase(), norm(e.to_location).toLowerCase()].sort().join("|");
        const initLE = new Map(initial.edges.map((e) => [leKey(e), e]));
        const curLE = new Map(draft.edges.map((e) => [leKey(e), e]));

        initLE.forEach((oe, k) => {
          if (!curLE.has(k)) {
            changes.push(`Переход между локациями «${oe.from_location}» и «${oe.to_location}» исчез или оказался перекрыт.`);
          }
        });
        curLE.forEach((ce, k) => {
          const oe = initLE.get(k);
          if (!oe) {
            changes.push(`Открылся новый переход между «${ce.from_location}» и «${ce.to_location}»${ce.travel_note ? ` (${ce.travel_note})` : ""}.`);
          } else if (norm(oe.travel_note) !== norm(ce.travel_note)) {
            changes.push(`Изменился маршрут между «${ce.from_location}» и «${ce.to_location}»: «${norm(ce.travel_note)}».`);
          }
        });
      }

      return changes;
    }

    // Save changes to backend
    saveBtn?.addEventListener("click", async () => {
      const chatId = getChatId();
      if (!chatId) return;
      const detectedChanges = computeGraphChanges(st.mode, st.initial, st.draft);
      const shouldNarrate = detectedChanges.length > 0 && (!narrateToggle || narrateToggle.checked);
      saveBtn.disabled = true;
      const oldText = saveBtn.textContent;
      saveBtn.textContent = "Сохранение…";
      try {
        if (st.mode === "relationships") {
          const origIds = new Set(st.initial.nodes.filter((n) => n.id).map((n) => n.id));
          const curIds = new Set(st.draft.nodes.filter((n) => n.id).map((n) => n.id));
          for (const oid of origIds) {
            if (!curIds.has(oid)) {
              await api(`/api/chats/${chatId}/characters/${oid}`, { method: "DELETE" });
            }
          }
          for (const n of st.draft.nodes) {
            const payload = {
              name: n.name,
              tag: n.tag || "other",
              role: n.role || "",
              mood: n.mood || "",
              relationship: Number(n.relationship ?? 50),
              traits: n.traits || [],
              notes: n.notes || "",
              is_alive: n.tag === "protagonist" ? true : n.is_alive !== false,
              location_name: n.location_name || "",
              appearance: n.appearance || "",
              outfit: n.outfit || "",
              hairstyle: n.hairstyle || "",
              physical_state: n.physical_state || "",
            };
            if (n.id) {
              await api(`/api/chats/${chatId}/characters/${n.id}`, { method: "PATCH", body: JSON.stringify(payload) });
            } else {
              await api(`/api/chats/${chatId}/characters`, { method: "POST", body: JSON.stringify(payload) });
            }
          }
          const origEdgeIds = new Set(st.initial.edges.filter((e) => e.id).map((e) => e.id));
          const curEdgeIds = new Set(st.draft.edges.filter((e) => e.id).map((e) => e.id));
          for (const eid of origEdgeIds) {
            if (!curEdgeIds.has(eid)) {
              await api(`/api/chats/${chatId}/character-edges/${eid}`, { method: "DELETE" });
            }
          }
          for (const e of st.draft.edges) {
            await api(`/api/chats/${chatId}/character-edges`, {
              method: "POST",
              body: JSON.stringify({
                source_name: e.source_name,
                target_name: e.target_name,
                weight: Number(e.weight ?? 50),
                relation_label: e.relation_label || "",
                notes: e.notes || "",
              }),
            });
          }
        } else {
          const names = new Set(st.draft.nodes.map((n) => n.name.trim().toLowerCase()));
          if (names.size !== st.draft.nodes.length) {
            throw new Error("Укажите разные названия локаций.");
          }
          // Удаление локации уже удаляет её переходы на сервере.
          // Сначала удаляем рёбра, чтобы не получить повторный DELETE и 404.
          const curLEIds = new Set(st.draft.edges.filter((e) => e.id).map((e) => e.id));
          for (const e of st.initial.edges) {
            if (e.id && !curLEIds.has(e.id)) {
              await api(`/api/chats/${chatId}/location-edges/${e.id}`, { method: "DELETE" });
            }
          }
          const origLocIds = new Set(st.initial.nodes.filter((n) => n.id).map((n) => n.id));
          const curLocIds = new Set(st.draft.nodes.filter((n) => n.id).map((n) => n.id));
          for (const lid of origLocIds) {
            if (!curLocIds.has(lid)) {
              await api(`/api/chats/${chatId}/locations/${lid}`, { method: "DELETE" });
            }
          }
          for (const n of st.draft.nodes) {
            const path = `/api/chats/${chatId}/locations`;
            await api(n.id ? `${path}/${n.id}` : path, {
              method: n.id ? "PUT" : "POST",
              body: JSON.stringify({
                name: n.name,
                description: n.description || "",
                atmosphere: n.atmosphere || "",
              }),
            });
          }
          for (const e of st.draft.edges) {
            await api(`/api/chats/${chatId}/location-edges`, {
              method: "POST",
              body: JSON.stringify({
                from_location: e.from_location,
                to_location: e.to_location,
                travel_note: e.travel_note || "",
              }),
            });
          }
        }

        let narrated = false;
        let narrative = "";
        let narrativeError = "";
        if (shouldNarrate) {
          saveBtn.textContent = "Вписываем в мир…";
          try {
            const res = await api(`/api/chats/${chatId}/graph-narrative`, {
              method: "POST",
              body: JSON.stringify({
                graph_type: st.mode,
                changes: detectedChanges,
              }),
            });
            if (res && res.narrative) {
              narrated = true;
              narrative = res.narrative;
            }
          } catch (err) {
            narrativeError = err?.message || String(err);
          }
        }

        saveCurrentLayout(chatId, st.mode, st.draft.nodes);
        await onSaved({ narrated, narrative, narrativeError, changes: detectedChanges });
        close(true);
      } catch (err) {
        window.showAppToast?.(err?.message || "Не удалось сохранить граф.", "error");
      } finally {
        saveBtn.disabled = false;
        saveBtn.textContent = oldText;
      }
    });

    let closingConfirmOpen = false;
    function close(force = false) {
      if (!force && isDirty()) {
        if (closingConfirmOpen) return;
        closingConfirmOpen = true;
        const ask =
          typeof confirmDiscard === "function"
            ? confirmDiscard("В редакторе графа есть несохранённые изменения. Закрыть окно и отменить их?")
            : Promise.resolve(window.confirm("В редакторе графа есть несохранённые изменения. Закрыть без сохранения?"));
        Promise.resolve(ask)
          .then((ok) => {
            if (ok) {
              st.inspectorEdited = false;
              hideCtxMenu();
              modal.classList.add("hidden");
            }
          })
          .finally(() => {
            closingConfirmOpen = false;
          });
        return;
      }
      st.inspectorEdited = false;
      hideCtxMenu();
      modal.classList.add("hidden");
    }

    closeBtn?.addEventListener("click", () => close(false));
    modal.addEventListener("click", (e) => {
      if (e.target === modal) close(false);
    });
    document.addEventListener("keydown", (e) => {
      if (modal.classList.contains("hidden")) return;
      if (document.getElementById("appDialogModal") && !document.getElementById("appDialogModal").classList.contains("hidden")) return;
      if (e.key === "Escape") close(false);
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        e.preventDefault();
        undoBtn?.click();
      } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
        e.preventDefault();
        redoBtn?.click();
      }
    });

    return {
      open(mode) {
        st.mode = mode === "locations" ? "locations" : "relationships";
        st.initial = buildInitialDraft(st.mode);
        st.draft = deepClone(st.initial);
        st.history = [deepClone(st.draft)];
        st.historyIdx = 0;
        st.selectedNodes.clear();
        st.selectedEdgeId = null;
        st.connectFromId = null;
        st.marqueeMode = false;
        st.pan = { x: 0, y: 0 };
        st.zoom = 1;
        if (titleEl) {
          titleEl.textContent =
            st.mode === "relationships"
              ? "Интерактивный граф отношений"
              : "Интерактивный граф локаций";
        }
        syncGeneratorButton();
        modal.classList.remove("hidden");
        requestAnimationFrame(() => {
          renderInspector();
          fitToView();
          renderAll();
        });
      },
    };
  };
})();
