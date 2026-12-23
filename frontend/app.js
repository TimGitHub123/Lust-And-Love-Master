import { showAppToast, hideAppToast } from "./js/ui/toast.js?v=5.17.25";
import {
  sleepMs,
  showTransitionLoader,
  hideTransitionLoader,
  withTransitionLoader,
} from "./js/ui/splash.js?v=5.17.25";
import { clearPopoverInlinePos, positionMobilePopover } from "./js/ui/viewport.js?v=5.17.25";
import {
  escapeHtml,
  splitThinking,
  renderAssistantContent,
  renderMarkdown,
  renderSources,
} from "./js/ui/markdown.js?v=5.17.25";
import {
  setDialogAutoResizeHandler,
  openAppDialog,
  showConfirmDialog,
  showPromptDialog,
  serializeModalFields,
  snapshotModalFields,
  isModalDirty,
  confirmDiscardUnsaved,
} from "./js/ui/dialogs.js?v=5.17.25";
import {
  openStoryImageLightbox,
  closeStoryImageLightbox,
  initStoryImageLightbox,
} from "./js/ui/lightbox.js?v=5.17.25";
import {
  getAppChangelog,
  markLatestChangelogSeen,
  openChangelogModal,
  closeChangelogModal,
  maybeShowWhatsNewModal,
  initChangelogUI,
} from "./js/ui/changelog_modal.js?v=5.17.25";

(() => {
  const API_BASE = "";
  const STORAGE_KEY = "local_llm_settings_v1";

  function loadSavedSettings() {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    } catch {
      return {};
    }
  }

  function saveLocalSettings(patch) {
    const merged = { ...loadSavedSettings(), ...patch };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
  }

  const savedPrefs = loadSavedSettings();

  const state = {
    user: null,
    authMode: "login",
    allowRegistration: true,
    chats: [],
    currentChatId: null,
    currentChat: null,
    characters: [],
    worldGraph: { character_edges: [], locations: [], location_edges: [] },
    storyPanelOpen: false,
    storyTab: "characters",
    storyMessageType: "action",
    globalSystemPrompt: "",
    imageGenEnabled: false,
    imageGenStatus: null,
    pendingImageMsgIds: new Set(),
    pendingImageJobs: new Map(),
    videoGenEnabled: false,
    videoGenStatus: null,
    pendingVideoMsgIds: new Set(),
    pendingVideoJobs: new Map(),
    chatImageMode: false,
    chatVideoMode: false,
    chatImageCount: 1,
    composerAttachments: [],
    pendingChatSettings: {
      systemPrompt: null,
      temperature: null,
      maxTokens: null,
    },
    isStreaming: false,
    streamingChatId: null,
    activeStreams: new Map(),
    unreadChatIds: new Set(),
    isSwitchingModel: false,
    abortController: null,
    settings: {
      temperature: Number.isFinite(Number(savedPrefs.temperature)) ? Math.min(2, Math.max(0, Number(savedPrefs.temperature))) : 0.7,
      maxTokens: Number.isFinite(Number(savedPrefs.maxTokens)) ? Math.min(16384, Math.max(64, Math.round(Number(savedPrefs.maxTokens)))) : 2048,
      enableThinking: false,
      webSearch: ["off", "auto", "always"].includes(savedPrefs.webSearch) ? savedPrefs.webSearch : "off",
      defaultSystemPrompt: "",
    },
  };

  // Auth DOM
  const authScreen = document.getElementById("authScreen");
  const appShell = document.getElementById("appShell");
  const tabLogin = document.getElementById("tabLogin");
  const tabRegister = document.getElementById("tabRegister");
  const authMainView = document.getElementById("authMainView");
  const authRecoveryView = document.getElementById("authRecoveryView");
  const authForm = document.getElementById("authForm");
  const authEmailField = document.getElementById("authEmailField");
  const authEmail = document.getElementById("authEmail");
  const authEmailError = document.getElementById("authEmailError");
  const regSendCodeBtn = document.getElementById("regSendCodeBtn");
  const regCodeInfo = document.getElementById("regCodeInfo");
  const regCodeField = document.getElementById("regCodeField");
  const regCodeInput = document.getElementById("regCodeInput");
  const regCodeError = document.getElementById("regCodeError");
  const authPasswordField = document.getElementById("authPasswordField");
  const authPassword = document.getElementById("authPassword");
  const authPasswordError = document.getElementById("authPasswordError");
  const regConfirmField = document.getElementById("regConfirmField");
  const authPasswordConfirm = document.getElementById("authPasswordConfirm");
  const authPasswordConfirmError = document.getElementById("authPasswordConfirmError");
  const forgotPasswordRow = document.getElementById("forgotPasswordRow");
  const forgotPasswordBtn = document.getElementById("forgotPasswordBtn");
  const authError = document.getElementById("authError");
  const authSubmitBtn = document.getElementById("authSubmitBtn");

  // Recovery DOM
  const backToLoginBtn = document.getElementById("backToLoginBtn");
  const recoveryStep1 = document.getElementById("recoveryStep1");
  const recoveryStep2 = document.getElementById("recoveryStep2");
  const recoveryEmailField = document.getElementById("recoveryEmailField");
  const recoveryEmailInput = document.getElementById("recoveryEmailInput");
  const recoveryEmailError = document.getElementById("recoveryEmailError");
  const recoverySendCodeBtn = document.getElementById("recoverySendCodeBtn");
  const recoveryCodeInfo = document.getElementById("recoveryCodeInfo");
  const recoveryCodeField = document.getElementById("recoveryCodeField");
  const recoveryCodeInput = document.getElementById("recoveryCodeInput");
  const recoveryCodeError = document.getElementById("recoveryCodeError");
  const recoveryVerifyBtn = document.getElementById("recoveryVerifyBtn");
  const recoveryVerifiedEmail = document.getElementById("recoveryVerifiedEmail");
  const recoveryNewPasswordField = document.getElementById("recoveryNewPasswordField");
  const recoveryNewPassword = document.getElementById("recoveryNewPassword");
  const recoveryNewPasswordError = document.getElementById("recoveryNewPasswordError");
  const recoveryConfirmPasswordField = document.getElementById("recoveryConfirmPasswordField");
  const recoveryConfirmPassword = document.getElementById("recoveryConfirmPassword");
  const recoveryConfirmPasswordError = document.getElementById("recoveryConfirmPasswordError");
  const recoveryConfirmBtn = document.getElementById("recoveryConfirmBtn");
  const recoveryError = document.getElementById("recoveryError");
  const userAvatar = document.getElementById("userAvatar");
  const userName = document.getElementById("userName");
  const logoutBtn = document.getElementById("logoutBtn");

  // App DOM
  const sidebar = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const menuBtn = document.getElementById("menuBtn");
  const closeSidebarBtn = document.getElementById("closeSidebarBtn");
  const newChatBtn = document.getElementById("newChatBtn");
  const newStoryBtn = document.getElementById("newStoryBtn");
  const chatList = document.getElementById("chatList");
  const chatTitle = document.getElementById("chatTitle");
  const storyBadge = document.getElementById("storyBadge");
  const messagesContainer = document.getElementById("messagesContainer");
  const messagesList = document.getElementById("messagesList");
  const emptyState = document.getElementById("emptyState");
  const storySetupEmptyCta = document.getElementById("storySetupEmptyCta");
  const emptyOpenWizardBtn = document.getElementById("emptyOpenWizardBtn");
  const emptyBadge = document.getElementById("emptyBadge");
  const emptyHeading = document.getElementById("emptyHeading");
  const emptyDesc = document.getElementById("emptyDesc");
  const starterGrid = document.getElementById("starterGrid");
  const chatMainArea = document.getElementById("chatMainArea");
  const chatDropOverlay = document.getElementById("chatDropOverlay");
  const chatDropTitle = document.getElementById("chatDropTitle");
  const chatDropSub = document.getElementById("chatDropSub");
  const composerForm = document.getElementById("composerForm");
  const composerSlashMenu = document.getElementById("composerSlashMenu");
  const slashCmdImageItem = document.getElementById("slashCmdImageItem");
  const slashCmdVideoItem = document.getElementById("slashCmdVideoItem");
  const slashCmdVideoDesc = document.getElementById("slashCmdVideoDesc");
  const composerMain = document.getElementById("composerMain");
  const messageHighlightBackdrop = document.getElementById("messageHighlightBackdrop");
  const storySyntaxBar = document.getElementById("storySyntaxBar");
  const messageInput = document.getElementById("messageInput");
  const sendMenuWrap = document.getElementById("sendMenuWrap");
  const storySendMenu = document.getElementById("storySendMenu");
  const composerPlusWrap = document.getElementById("composerPlusWrap");
  const composerPlusBtn = document.getElementById("composerPlusBtn");
  const composerPlusMenu = document.getElementById("composerPlusMenu");
  const webSearchSubmenuWrap = document.getElementById("webSearchSubmenuWrap");
  const webSearchTriggerBtn = document.getElementById("webSearchTriggerBtn");
  const webSearchFlyout = document.getElementById("webSearchFlyout");
  const webSearchCurrentLabel = document.getElementById("webSearchCurrentLabel");
  const webSearchOptionBtns = document.querySelectorAll('.plus-search-option[data-web-search]');
  const localTempInput = document.getElementById("localTempInput");
  const localTempValue = document.getElementById("localTempValue");
  const localMaxTokensInput = document.getElementById("localMaxTokensInput");
  const chatThinkingToggle = document.getElementById("chatThinkingToggle");
  const chatImageModeBtn = document.getElementById("chatImageModeBtn");
  const composerCommandPill = document.getElementById("composerCommandPill");
  const chatImageCountWrap = document.getElementById("chatImageCountWrap");
  const chatImageModeBarLabel = document.getElementById("chatImageModeBarLabel");
  const chatImageCountInput = document.getElementById("chatImageCountInput");
  const chatImageCountDecBtn = document.getElementById("chatImageCountDecBtn");
  const chatImageCountIncBtn = document.getElementById("chatImageCountIncBtn");
  const ciResolution = document.getElementById("ciResolution");
  const ciSteps = document.getElementById("ciSteps");
  const ciCfg = document.getElementById("ciCfg");
  const ciStyle = document.getElementById("ciStyle");
  const ciDenoise = document.getElementById("ciDenoise");
  const ciAdvToggleBtn = document.getElementById("ciAdvToggleBtn");
  const chatImageParamsAdv = document.getElementById("chatImageParamsAdv");
  const ciSampler = document.getElementById("ciSampler");
  const ciSeed = document.getElementById("ciSeed");
  const ciNegPrompt = document.getElementById("ciNegPrompt");
  const chatImageModeCloseBtn = document.getElementById("chatImageModeCloseBtn");
  const chatVideoModeCloseBtn = document.getElementById("chatVideoModeCloseBtn");
  let chatImageParamsInitialized = false;
  const chatAttachBtn = document.getElementById("chatAttachBtn");
  const chatAttachInput = document.getElementById("chatAttachInput");
  const composerAttachmentsBar = document.getElementById("composerAttachmentsBar");
  const composerModelsWrap = document.getElementById("composerModelsWrap");
  const composerModelsBtn = document.getElementById("composerModelsBtn");
  const composerModelsLabel = document.getElementById("composerModelsLabel");
  const composerModelsMenu = document.getElementById("composerModelsMenu");
  const quickLocalDot = document.getElementById("quickLocalDot");
  const quickImageDot = document.getElementById("quickImageDot");
  const quickImageMenu = document.getElementById("quickImageMenu");
  const quickVideoDot = document.getElementById("quickVideoDot");
  const quickVideoMenu = document.getElementById("quickVideoMenu");
  const quickModelWrap = composerModelsWrap;
  const quickModelBtn = composerModelsBtn;
  const quickModelLabel = null;
  const quickModelMenu = document.getElementById("quickModelMenu");
  const continueSceneBtn = document.getElementById("continueSceneBtn");
  const sendBtn = document.getElementById("sendBtn");
  const stopBtn = document.getElementById("stopBtn");
  const statusDot = document.getElementById("statusDot");
  const engineModel = document.getElementById("engineModel");
  const engineSub = document.getElementById("engineSub");

  // Story Panel DOM
  const storyPanel = document.getElementById("storyPanel");
  const storyBackdrop = document.getElementById("storyBackdrop");
  const themeColorMeta = document.getElementById("themeColorMeta");
  const storyPanelToggleBtn = document.getElementById("storyPanelToggleBtn");
  const closeStoryPanelBtn = document.getElementById("closeStoryPanelBtn");
  const tabCharacters = document.getElementById("tabCharacters");
  const tabWorld = document.getElementById("tabWorld");
  const tabGraph = document.getElementById("tabGraph");
  const charactersTabBody = document.getElementById("charactersTabBody");
  const worldTabBody = document.getElementById("worldTabBody");
  const graphTabBody = document.getElementById("graphTabBody");
  const relGraphSvg = document.getElementById("relGraphSvg");
  const relGraphEmpty = document.getElementById("relGraphEmpty");
  const relGraphStats = document.getElementById("relGraphStats");
  const deadCharsList = document.getElementById("deadCharsList");
  const relEdgesList = document.getElementById("relEdgesList");
  const edgeSourceSelect = document.getElementById("edgeSourceSelect");
  const edgeTargetSelect = document.getElementById("edgeTargetSelect");
  const edgeWeightInput = document.getElementById("edgeWeightInput");
  const edgeLabelInput = document.getElementById("edgeLabelInput");
  const addEdgeBtn = document.getElementById("addEdgeBtn");
  const locGraphSvg = document.getElementById("locGraphSvg");
  const locGraphEmpty = document.getElementById("locGraphEmpty");
  const locGraphStats = document.getElementById("locGraphStats");
  const locNodesList = document.getElementById("locNodesList");
  const structGraphWrap = document.getElementById("structGraphWrap");
  const structGraphSvg = document.getElementById("structGraphSvg");
  const structGraphEmpty = document.getElementById("structGraphEmpty");
  const structGraphStats = document.getElementById("structGraphStats");
  const structNodesList = document.getElementById("structNodesList");
  const locEdgesList = document.getElementById("locEdgesList");
  const newLocNameInput = document.getElementById("newLocNameInput");
  const newLocDescInput = document.getElementById("newLocDescInput");
  const addLocBtn = document.getElementById("addLocBtn");
  const locEdgeFromSelect = document.getElementById("locEdgeFromSelect");
  const locEdgeToSelect = document.getElementById("locEdgeToSelect");
  const locEdgeNoteInput = document.getElementById("locEdgeNoteInput");
  const addLocEdgeBtn = document.getElementById("addLocEdgeBtn");
  const clockSummaryBadge = document.getElementById("clockSummaryBadge");
  const clockDayInput = document.getElementById("clockDayInput");
  const clockWeekdayInput = document.getElementById("clockWeekdayInput");
  const clockTodInput = document.getElementById("clockTodInput");
  const clockTimeInput = document.getElementById("clockTimeInput");
  const clockWeatherInput = document.getElementById("clockWeatherInput");
  const clockSeasonInput = document.getElementById("clockSeasonInput");
  const saveClockBtn = document.getElementById("saveClockBtn");
  const clockDayPrevBtn = document.getElementById("clockDayPrevBtn");
  const clockDayNextBtn = document.getElementById("clockDayNextBtn");
  const clockWeekdayPills = document.getElementById("clockWeekdayPills");
  const clockRewindGroup = document.getElementById("clockRewindGroup");
  const clockTodPills = document.getElementById("clockTodPills");
  const clockWeatherPills = document.getElementById("clockWeatherPills");
  const clockSeasonPills = document.getElementById("clockSeasonPills");
  const secretsStats = document.getElementById("secretsStats");
  const secretsList = document.getElementById("secretsList");
  const secretFactInput = document.getElementById("secretFactInput");
  const secretCharPicker = document.getElementById("secretCharPicker");
  const addSecretBtn = document.getElementById("addSecretBtn");
  const relGraphWrap = document.getElementById("relGraphWrap");
  const locGraphWrap = document.getElementById("locGraphWrap");
  const clockHourDrum = document.getElementById("clockHourDrum");
  const clockMinDrum = document.getElementById("clockMinDrum");
  const clockHourVal = document.getElementById("clockHourVal");
  const clockMinVal = document.getElementById("clockMinVal");
  const clockTodReadout = document.getElementById("clockTodReadout");
  const clockWeatherWheel = document.getElementById("clockWeatherWheel");
  const clockWeatherRange = document.getElementById("clockWeatherRange");
  const clockWeatherReadout = document.getElementById("clockWeatherReadout");
  const clockSeasonWheel = document.getElementById("clockSeasonWheel");
  const clockSeasonRange = document.getElementById("clockSeasonRange");
  const clockSeasonReadout = document.getElementById("clockSeasonReadout");
  const threadsStats = document.getElementById("threadsStats");
  const threadsList = document.getElementById("threadsList");
  const threadTitleInput = document.getElementById("threadTitleInput");
  const threadDeadlineInput = document.getElementById("threadDeadlineInput");
  const threadBeatInput = document.getElementById("threadBeatInput");
  const addThreadBtn = document.getElementById("addThreadBtn");
  const itemsStats = document.getElementById("itemsStats");
  const itemsList = document.getElementById("itemsList");
  const itemNameInput = document.getElementById("itemNameInput");
  const itemOwnerTypeSelect = document.getElementById("itemOwnerTypeSelect");
  const itemOwnerNameSelect = document.getElementById("itemOwnerNameSelect");
  const itemStateInput = document.getElementById("itemStateInput");
  const addItemBtn = document.getElementById("addItemBtn");
  const episodesStats = document.getElementById("episodesStats");
  const episodesList = document.getElementById("episodesList");
  const snapshotsStats = document.getElementById("snapshotsStats");
  const snapshotsList = document.getElementById("snapshotsList");
  const storyStatusBar = document.getElementById("storyStatusBar");
  const statusClockText = document.getElementById("statusClockText");
  const statusLocationText = document.getElementById("statusLocationText");
  const statusNearbyText = document.getElementById("statusNearbyText");
  const statusNearbyPill = document.getElementById("statusNearbyPill");
  const statusNearbyPopover = document.getElementById("statusNearbyPopover");
  let lastNearbyCharacters = [];

  function closeNearbyPopover() {
    if (!statusNearbyPopover) return;
    statusNearbyPopover.classList.add("hidden");
    if (statusNearbyPill) {
      statusNearbyPill.classList.remove("is-popover-open");
      statusNearbyPill.setAttribute("aria-expanded", "false");
    }
  }

  function positionNearbyPopover() {
    if (!statusNearbyPopover || !statusNearbyPill) return;
    const rect = statusNearbyPill.getBoundingClientRect();
    const top = Math.round(rect.bottom + 6);
    const right = Math.max(8, Math.round(window.innerWidth - rect.right));
    statusNearbyPopover.style.top = `${top}px`;
    statusNearbyPopover.style.right = `${right}px`;
  }

  function renderNearbyPopover() {
    if (!statusNearbyPopover) return;
    const list = Array.isArray(lastNearbyCharacters) ? lastNearbyCharacters : [];
    const countBadge = `<span class="status-nearby-popover-count">${list.length}</span>`;
    if (!list.length) {
      statusNearbyPopover.innerHTML =
        `<div class="status-nearby-popover-head"><span>Персонажи рядом</span>${countBadge}</div>` +
        `<div class="status-nearby-popover-empty">Сейчас рядом никого нет</div>`;
      return;
    }
    const itemsHtml = list
      .map((c) => {
        const meta = [c.role, c.activity].filter(Boolean).join(" · ");
        const metaHtml = meta
          ? `<span class="status-nearby-popover-meta">${escapeHtml(meta)}</span>`
          : "";
        return (
          `<div class="status-nearby-popover-item">` +
          `<span class="status-nearby-popover-dot" aria-hidden="true"></span>` +
          `<div class="status-nearby-popover-info">` +
          `<span class="status-nearby-popover-name">${escapeHtml(c.name)}</span>` +
          metaHtml +
          `</div></div>`
        );
      })
      .join("");
    statusNearbyPopover.innerHTML =
      `<div class="status-nearby-popover-head"><span>Персонажи рядом</span>${countBadge}</div>` +
      `<div class="status-nearby-popover-list">${itemsHtml}</div>`;
  }

  function toggleNearbyPopover() {
    if (!statusNearbyPopover) return;
    const isOpen = !statusNearbyPopover.classList.contains("hidden");
    if (isOpen) {
      closeNearbyPopover();
      return;
    }
    renderNearbyPopover();
    statusNearbyPopover.classList.remove("hidden");
    positionNearbyPopover();
    if (statusNearbyPill) {
      statusNearbyPill.classList.add("is-popover-open");
      statusNearbyPill.setAttribute("aria-expanded", "true");
    }
  }

  const exportBackupBtn = document.getElementById("exportBackupBtn");
  const importBackupBtn = document.getElementById("importBackupBtn");
  const importBackupFileInput = document.getElementById("importBackupFileInput");
  const charactersList = document.getElementById("charactersList");
  const addCharacterBtn = document.getElementById("addCharacterBtn");
  const worldSettingInput = document.getElementById("worldSettingInput");
  const protagonistInput = document.getElementById("protagonistInput");
  const currentSceneInput = document.getElementById("currentSceneInput");
  const storySummaryInput = document.getElementById("storySummaryInput");
  const summarizeBtn = document.getElementById("summarizeBtn");
  const saveWorldBtn = document.getElementById("saveWorldBtn");

  // Turn frequency & Story engine mode DOM
  const turnFrequencyRadios = document.querySelectorAll('input[name="turnFrequency"]');
  const turnFrequencyHint = document.getElementById("turnFrequencyHint");
  const storyEngineModeRadios = document.querySelectorAll('input[name="storyEngineMode"]');
  const storyEngineModeHint = document.getElementById("storyEngineModeHint");
  const chatAutoIllustrateToggle = document.getElementById("chatAutoIllustrateToggle");
  const chatAutoIllustrateHint = document.getElementById("chatAutoIllustrateHint");

  // Settings Modal DOM
  const settingsModal = document.getElementById("settingsModal");
  const closeSettingsBtn = document.getElementById("closeSettingsBtn");
  const settingsDirtyBadge = document.getElementById("settingsDirtyBadge");
  let settingsHasUserEdits = false;
  function setSettingsDirty(flag) {
    settingsHasUserEdits = Boolean(flag);
    if (settingsDirtyBadge) settingsDirtyBadge.classList.toggle("hidden", !settingsHasUserEdits);
  }
  const saveSettingsBtn = document.getElementById("saveSettingsBtn");
  const globalSystemPromptInput = document.getElementById("globalSystemPromptInput");
  const globalSettingsFeedback = document.getElementById("globalSettingsFeedback");

  // Character Modal DOM
  const characterModal = document.getElementById("characterModal");
  const characterModalTitle = document.getElementById("characterModalTitle");
  const closeCharModalBtn = document.getElementById("closeCharModalBtn");
  const cancelCharModalBtn = document.getElementById("cancelCharModalBtn");
  const saveCharModalBtn = document.getElementById("saveCharModalBtn");
  const charEditId = document.getElementById("charEditId");
  const charNameInput = document.getElementById("charNameInput");
  const charRoleInput = document.getElementById("charRoleInput");
  const charTagInput = document.getElementById("charTagInput");
  const charRelField = document.getElementById("charRelField");
  const charRelInput = document.getElementById("charRelInput");
  const charRelValue = document.getElementById("charRelValue");
  const charMoodInput = document.getElementById("charMoodInput");
  const charLocationInput = document.getElementById("charLocationInput");
  const charPhysicalStateInput = document.getElementById("charPhysicalStateInput");
  const charOutfitInput = document.getElementById("charOutfitInput");
  const charHairstyleInput = document.getElementById("charHairstyleInput");
  const charAppearanceInput = document.getElementById("charAppearanceInput");
  const charTraitsInput = document.getElementById("charTraitsInput");
  const charNotesInput = document.getElementById("charNotesInput");
  const charIsAliveRow = document.getElementById("charIsAliveRow");
  const charIsAliveInput = document.getElementById("charIsAliveInput");

  const TURN_FREQ_HINTS = {
    auto: "Авто: модель сама подстраивает ритм — чаще передаёт ход в диалогах и флирте, плавнее в описаниях.",
    frequent: "Короткие шаги (1–2 абзаца) — модель быстро передаёт ход вам.",
    balanced: "Средние сцены (2–3 абзаца) с естественной паузой для вашего ответа.",
    rare: "Развёрнутые эпизоды (4–6 абзацев) перед передачей хода вам.",
  };

  const STORY_ENGINE_MODE_HINTS = {
    auto: "Авто: облачный API пишет обычные сцены, а 18+ контекст или отказ API автоматически передаются локальной модели.",
    local_director: "Гибрид: Gemini строит короткий план по графу мира, а локальная модель пишет художественный текст на вашем ПК.",
    local_only: "Только локальная: все сцены и диалоги пишет локальная модель без обращений к облачному API за текстом.",
  };

  const STORY_TYPE_BADGES = {
    action: "Действие",
    speech: "Реплика",
    director: "Подстраивание",
  };

  const WEB_SEARCH_LABELS = {
    off: "Офлайн",
    auto: "Авто",
    always: "Всегда",
  };

  function getEffectiveChatTemp() {
    return state.settings.temperature;
  }

  function getEffectiveChatMaxTokens() {
    return state.settings.maxTokens;
  }

  function syncPlusBtnIndicator() {
    if (!composerPlusBtn) return;
    const hasActive =
      !state.currentChat?.story_mode &&
      (Boolean(state.chatImageMode) || Boolean(state.chatVideoMode) || state.settings.webSearch !== "off");
    composerPlusBtn.classList.toggle("has-active-tool", hasActive);
  }

  function syncSearchBadge() {
    const mode = ["off", "auto", "always"].includes(state.settings.webSearch) ? state.settings.webSearch : "off";
    if (webSearchCurrentLabel) {
      webSearchCurrentLabel.textContent = WEB_SEARCH_LABELS[mode] || "Офлайн";
    }
    if (webSearchTriggerBtn) {
      webSearchTriggerBtn.classList.toggle("active", mode !== "off");
    }
    webSearchOptionBtns.forEach((btn) => {
      const active = btn.dataset.webSearch === mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", active ? "true" : "false");
    });
    syncPlusBtnIndicator();
  }

  function syncLocalGenParamsUI() {
    const t = state.settings.temperature;
    const m = state.settings.maxTokens;
    if (localTempInput) localTempInput.value = String(t);
    if (localTempValue) localTempValue.textContent = String(t);
    if (localMaxTokensInput) localMaxTokensInput.value = String(m);
  }

  function syncPlusChatSettingsUI() {
    syncLocalGenParamsUI();
    syncSearchBadge();
  }

  function setWebSearchFlyoutOpen(open) {
    if (!webSearchFlyout || !webSearchTriggerBtn) return;
    if (open) {
      const menuRect = composerPlusMenu ? composerPlusMenu.getBoundingClientRect() : null;
      const spaceRight = menuRect ? (window.innerWidth - menuRect.right) : 0;
      const useInline = window.innerWidth <= 768 || spaceRight < 164;
      webSearchFlyout.classList.toggle("flyout-inline", Boolean(useInline));
      webSearchTriggerBtn.classList.toggle("is-inline", Boolean(useInline));
      webSearchFlyout.classList.remove("hidden");
      webSearchTriggerBtn.classList.add("open");
      webSearchTriggerBtn.setAttribute("aria-expanded", "true");
      if (useInline && composerPlusMenu && composerPlusBtn) {
        requestAnimationFrame(() => positionMobilePopover(composerPlusMenu, composerPlusBtn, "compact"));
      }
    } else {
      webSearchFlyout.classList.add("hidden");
      webSearchTriggerBtn.classList.remove("open");
      webSearchTriggerBtn.classList.remove("is-inline");
      webSearchTriggerBtn.setAttribute("aria-expanded", "false");
      if (composerPlusMenu && composerPlusBtn && !composerPlusMenu.classList.contains("hidden")) {
        requestAnimationFrame(() => positionMobilePopover(composerPlusMenu, composerPlusBtn, "compact"));
      }
    }
  }

  function setPlusMenuOpen(open) {
    if (!composerPlusMenu || !composerPlusBtn) return;
    if (open) {
      syncPlusChatSettingsUI();
      setWebSearchFlyoutOpen(false);
      composerPlusMenu.classList.remove("hidden");
      composerPlusBtn.classList.add("open");
      composerPlusBtn.setAttribute("aria-expanded", "true");
      positionMobilePopover(composerPlusMenu, composerPlusBtn, "compact");
    } else {
      setWebSearchFlyoutOpen(false);
      composerPlusMenu.classList.add("hidden");
      composerPlusBtn.classList.remove("open");
      composerPlusBtn.setAttribute("aria-expanded", "false");
      clearPopoverInlinePos(composerPlusMenu);
    }
  }

  if (composerPlusBtn) {
    composerPlusBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = !composerPlusMenu.classList.contains("hidden");
      setPlusMenuOpen(!isOpen);
    });
  }

  if (webSearchTriggerBtn) {
    webSearchTriggerBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = webSearchFlyout && !webSearchFlyout.classList.contains("hidden");
      setWebSearchFlyoutOpen(!isOpen);
    });
  }

  webSearchOptionBtns.forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const val = btn.dataset.webSearch;
      if (!["off", "auto", "always"].includes(val)) return;
      state.settings.webSearch = val;
      saveLocalSettings({ webSearch: val });
      syncSearchBadge();
      setWebSearchFlyoutOpen(false);
      setPlusMenuOpen(false);
    });
  });

  document.addEventListener("click", (e) => {
    if (
      composerPlusMenu &&
      !composerPlusMenu.classList.contains("hidden") &&
      composerPlusWrap &&
      !composerPlusWrap.contains(e.target)
    ) {
      setPlusMenuOpen(false);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && composerPlusMenu && !composerPlusMenu.classList.contains("hidden")) {
      if (webSearchFlyout && !webSearchFlyout.classList.contains("hidden")) {
        setWebSearchFlyoutOpen(false);
      } else {
        setPlusMenuOpen(false);
      }
    }
  });

  if (localTempInput && localTempValue) {
    localTempInput.addEventListener("input", () => {
      localTempValue.textContent = localTempInput.value;
      if (typeof setSettingsDirty === "function") setSettingsDirty(true);
    });
  }
  if (localMaxTokensInput) {
    localMaxTokensInput.addEventListener("input", () => {
      if (typeof setSettingsDirty === "function") setSettingsDirty(true);
    });
  }

  if (chatImageModeCloseBtn) {
    chatImageModeCloseBtn.addEventListener("click", () => {
      state.chatImageMode = false;
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
    });
  }
  if (chatVideoModeCloseBtn) {
    chatVideoModeCloseBtn.addEventListener("click", () => {
      state.chatVideoMode = false;
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
    });
  }

  syncLocalGenParamsUI();
  syncSearchBadge();

  function positionComposerModelsMenuMobile() {
    if (typeof composerModelsMenu === "undefined" || !composerModelsMenu) return;
    if (window.innerWidth > 720) {
      clearPopoverInlinePos(composerModelsMenu);
      composerModelsMenu.style.height = "";
      return;
    }
    if (typeof composerModelsBtn === "undefined" || !composerModelsBtn) return;
    positionMobilePopover(composerModelsMenu, composerModelsBtn, "sheet");
    composerModelsMenu.style.height = composerModelsMenu.style.maxHeight;
  }

  function positionStorySendMenuMobile() {
    if (!storySendMenu) return;
    // Меню 3 действий вложено в .send-menu-wrap и привязано через CSS position: absolute
    // прямо над #sendBtn, поэтому плавно двигается вместе с клавиатурой без рывков и съезжаний.
    clearPopoverInlinePos(storySendMenu);
  }

  function repositionOpenMobilePopovers() {
    if (composerPlusMenu && !composerPlusMenu.classList.contains("hidden")) {
      positionMobilePopover(composerPlusMenu, composerPlusBtn, "compact");
    }
    if (typeof composerModelsMenu !== "undefined" && composerModelsMenu && composerModelsMenu.classList.contains("is-open")) {
      positionComposerModelsMenuMobile();
    }
  }

  function setStorySendMenuOpen(open) {
    if (!storySendMenu) return;
    clearPopoverInlinePos(storySendMenu);
    storySendMenu.classList.toggle("hidden", !open);
    if (sendBtn) {
      sendBtn.classList.toggle("menu-open", Boolean(open));
      sendBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
  }

  const STORY_INLINE_SEGMENT_RE = /(\([^()]*\S[^()]*\))|(\*[^*]*\S[^*]*\*)|("[^"]*\S[^"]*"|«[^»]*\S[^»]*»|“[^”]*\S[^”]*”)/g;

  function renderStoryHighlightedHtml(rawText, mode = "input") {
    const src = String(rawText || "");
    if (!src) return "";
    let out = "";
    let lastIdx = 0;
    STORY_INLINE_SEGMENT_RE.lastIndex = 0;
    let m;
    while ((m = STORY_INLINE_SEGMENT_RE.exec(src)) !== null) {
      if (m.index > lastIdx) {
        out += escapeHtml(src.slice(lastIdx, m.index));
      }
      let cls = "pill-action";
      const full = m[0];
      if (m[1] !== undefined) cls = "pill-director";
      else if (m[2] !== undefined) cls = "pill-action";
      else if (m[3] !== undefined) cls = "pill-speech";
      if (mode === "bubble") {
        out += `<span class="msg-story-pill ${cls}">${escapeHtml(full)}</span>`;
      } else {
        out += `<mark class="story-inline-pill ${cls}">${escapeHtml(full)}</mark>`;
      }
      lastIdx = m.index + full.length;
    }
    if (lastIdx < src.length) {
      out += escapeHtml(src.slice(lastIdx));
    }
    if (mode === "input" && src.endsWith("\n")) {
      out += " ";
    }
    return out;
  }

  function updateComposerHighlight() {
    if (!composerMain || !messageHighlightBackdrop || !messageInput) return;
    const isStory = Boolean(state.currentChat?.story_mode);
    composerMain.classList.toggle("story-rich-active", isStory);
    if (storySyntaxBar) {
      storySyntaxBar.classList.toggle("hidden", !isStory || isStoryAwaitingSetup());
    }
    if (!isStory) {
      messageHighlightBackdrop.innerHTML = "";
      return;
    }
    messageHighlightBackdrop.innerHTML = renderStoryHighlightedHtml(messageInput.value, "input");
    messageHighlightBackdrop.scrollTop = messageInput.scrollTop;
    messageHighlightBackdrop.scrollLeft = messageInput.scrollLeft;
  }

  function insertStorySyntaxWrap(wrapType) {
    if (!messageInput || messageInput.disabled) return;
    const start = messageInput.selectionStart ?? messageInput.value.length;
    const end = messageInput.selectionEnd ?? messageInput.value.length;
    const val = messageInput.value;
    const selected = val.slice(start, end);
    const openCh = wrapType === "()" ? "(" : wrapType;
    const closeCh = wrapType === "()" ? ")" : wrapType;
    const needsLeadingSpace = start > 0 && !/\s/.test(val[start - 1]);
    const prefix = needsLeadingSpace ? " " : "";
    const inserted = `${prefix}${openCh}${selected}${closeCh}`;
    messageInput.value = val.slice(0, start) + inserted + val.slice(end);
    const caretPos = selected
      ? start + inserted.length
      : start + prefix.length + openCh.length;
    messageInput.focus({ preventScroll: true });
    messageInput.setSelectionRange(caretPos, caretPos);
    autoResizeTextarea();
  }

  if (storySyntaxBar) {
    const toolbar = composerMain.parentElement.querySelector(".composer-toolbar");
    const compact = window.matchMedia("(max-width: 960px)");
    const placeSyntaxBar = () => {
      if (compact.matches) toolbar.prepend(storySyntaxBar);
      else composerMain.before(storySyntaxBar);
    };
    placeSyntaxBar();
    compact.addEventListener("change", placeSyntaxBar);
    storySyntaxBar.querySelectorAll(".story-syntax-chip").forEach((chip) => {
      chip.addEventListener("mousedown", (event) => {
        if (document.activeElement === messageInput) event.preventDefault();
      });
      chip.addEventListener("click", () => {
        insertStorySyntaxWrap(chip.dataset.wrap || "*");
      });
    });
  }

  function getStoryInputPlaceholder(awaitingSetup = false) {
    const isMobile = window.innerWidth <= 960;
    if (awaitingSetup) {
      return isMobile ? "Сначала создайте историю…" : "Сначала создайте историю в окне настройки…";
    }
    return isMobile
      ? "*действие/мысли* \"реплика\" (модели)…"
      : "*действие или мысли*  \"реплика\"  (указание модели)…";
  }

  function syncStoryMessageTypeUI() {
    const isStory = Boolean(state.currentChat?.story_mode);
    setStorySendMenuOpen(false);
    if (isStory) {
      messageInput.placeholder = getStoryInputPlaceholder(isStoryAwaitingSetup());
      if (sendBtn) sendBtn.title = "Отправить ход (Enter)";
    } else {
      messageInput.placeholder = "Напишите сообщение…";
      if (sendBtn) sendBtn.title = "Отправить сообщение (Enter)";
    }
    updateComposerHighlight();
  }

  if (storySendMenu) {
    storySendMenu.querySelectorAll(".story-send-option").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const chosenType = btn.dataset.sendType || "action";
        state.storyMessageType = chosenType;
        setStorySendMenuOpen(false);
        const text = messageInput.value.trim();
        if (!text) {
          messageInput.focus();
          return;
        }
        sendTurn({ content: text, messageType: chosenType });
      });
    });
  }

  document.addEventListener("click", (e) => {
    if (
      storySendMenu &&
      !storySendMenu.classList.contains("hidden") &&
      sendMenuWrap &&
      !sendMenuWrap.contains(e.target)
    ) {
      setStorySendMenuOpen(false);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && storySendMenu && !storySendMenu.classList.contains("hidden")) {
      setStorySendMenuOpen(false);
    }
  });

  function syncTurnFrequencyUI() {
    const freq = state.currentChat?.turn_frequency || "auto";
    turnFrequencyRadios.forEach((r) => {
      r.checked = r.value === freq;
    });
    if (turnFrequencyHint) {
      turnFrequencyHint.textContent = TURN_FREQ_HINTS[freq] || TURN_FREQ_HINTS.auto;
    }
  }

  turnFrequencyRadios.forEach((radio) => {
    radio.addEventListener("change", async () => {
      if (!radio.checked) return;
      const nextFreq = radio.value;
      if (turnFrequencyHint) {
        turnFrequencyHint.textContent = TURN_FREQ_HINTS[nextFreq] || TURN_FREQ_HINTS.auto;
      }
      if (!state.currentChatId) return;
      try {
        const updated = await api(`/api/chats/${state.currentChatId}`, {
          method: "PATCH",
          body: JSON.stringify({ turn_frequency: nextFreq }),
        });
        if (state.currentChat) {
          state.currentChat.turn_frequency = updated.turn_frequency;
        }
      } catch (err) {
        console.error("Failed to save turn_frequency:", err);
      }
    });
  });

  function syncStoryEngineModeUI() {
    const mode = state.currentChat?.story_engine_mode || "auto";
    storyEngineModeRadios.forEach((r) => {
      r.checked = r.value === mode;
    });
    if (storyEngineModeHint) {
      storyEngineModeHint.textContent = STORY_ENGINE_MODE_HINTS[mode] || STORY_ENGINE_MODE_HINTS.auto;
    }
  }

  storyEngineModeRadios.forEach((radio) => {
    radio.addEventListener("change", async () => {
      if (!radio.checked) return;
      const nextMode = radio.value;
      if (storyEngineModeHint) {
        storyEngineModeHint.textContent = STORY_ENGINE_MODE_HINTS[nextMode] || STORY_ENGINE_MODE_HINTS.auto;
      }
      if (!state.currentChatId) return;
      try {
        const updated = await api(`/api/chats/${state.currentChatId}`, {
          method: "PATCH",
          body: JSON.stringify({ story_engine_mode: nextMode }),
        });
        if (state.currentChat) {
          state.currentChat.story_engine_mode = updated.story_engine_mode;
        }
      } catch (err) {
        console.error("Failed to save story_engine_mode:", err);
      }
    });
  });

  const CHAT_AUTO_ILLUSTRATE_HINTS = {
    on: "Вкл: ключевые сцены в этой истории иллюстрируются автоматически (если генерация включена в настройках). Ручная кнопка на сообщениях доступна всегда.",
    off: "Выкл: автоматическая генерация иллюстраций в этой истории отключена. Вы по-прежнему можете сгенерировать картинку вручную на любом сообщении.",
  };

  function syncAutoIllustrateUI() {
    const enabled = state.currentChat?.auto_illustrate !== false;
    if (chatAutoIllustrateToggle) {
      chatAutoIllustrateToggle.checked = enabled;
    }
    if (chatAutoIllustrateHint) {
      chatAutoIllustrateHint.textContent = enabled ? CHAT_AUTO_ILLUSTRATE_HINTS.on : CHAT_AUTO_ILLUSTRATE_HINTS.off;
    }
  }

  if (chatAutoIllustrateToggle) {
    chatAutoIllustrateToggle.addEventListener("change", async () => {
      const nextVal = Boolean(chatAutoIllustrateToggle.checked);
      if (chatAutoIllustrateHint) {
        chatAutoIllustrateHint.textContent = nextVal ? CHAT_AUTO_ILLUSTRATE_HINTS.on : CHAT_AUTO_ILLUSTRATE_HINTS.off;
      }
      if (!state.currentChatId) return;
      try {
        const updated = await api(`/api/chats/${state.currentChatId}`, {
          method: "PATCH",
          body: JSON.stringify({ auto_illustrate: nextVal }),
        });
        if (state.currentChat) {
          state.currentChat.auto_illustrate = updated.auto_illustrate !== false;
        }
      } catch (err) {
        console.error("Failed to save auto_illustrate:", err);
        syncAutoIllustrateUI();
      }
    });
  }


  setDialogAutoResizeHandler(scheduleAutoResizeAll);

  function showQuickModelToast(text, isError = false) {
    showAppToast(text, isError ? "error" : "success");
  }
  window.showAppToast = showAppToast;

  // Keep the last message visible as the composer grows, unless reading older turns.
  let followComposer = true;
  messagesContainer.addEventListener("scroll", () => {
    const remaining = messagesContainer.scrollHeight - messagesContainer.clientHeight - messagesContainer.scrollTop;
    const bottomInset = parseFloat(getComputedStyle(messagesContainer).paddingBottom) || 0;
    followComposer = remaining <= bottomInset + 6;
  }, { passive: true });

  function scrollToBottom() {
    followComposer = true;
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
  }

  function applyDesktopSidebarState() {
    const collapsed = localStorage.getItem("local_llm_sidebar_collapsed") === "1";
    appShell.classList.toggle("sidebar-collapsed", collapsed);
  }
  applyDesktopSidebarState();

  function closeMobileSidebar() {
    if (window.innerWidth <= 960) {
      sidebar.classList.remove("open");
      sidebarBackdrop.classList.remove("open");
    }
  }

  function toggleMobileSidebar(force) {
    if (window.innerWidth > 960) {
      const nextCollapsed =
        typeof force === "boolean" ? !force : !appShell.classList.contains("sidebar-collapsed");
      appShell.classList.toggle("sidebar-collapsed", nextCollapsed);
      localStorage.setItem("local_llm_sidebar_collapsed", nextCollapsed ? "1" : "0");
      return;
    }
    const isOpen = typeof force === "boolean" ? force : !sidebar.classList.contains("open");
    if (isOpen && state.storyPanelOpen) {
      setStoryPanelOpen(false);
    }
    sidebar.classList.toggle("open", isOpen);
    sidebarBackdrop.classList.toggle("open", isOpen);
  }

  function setStoryPanelOpen(open) {
    const isStory = Boolean(state.currentChat?.story_mode);
    const shouldOpen = Boolean(open) && isStory;
    if (shouldOpen && window.innerWidth <= 960) {
      closeMobileSidebar();
    }
    state.storyPanelOpen = shouldOpen;
    storyPanelToggleBtn.setAttribute("aria-expanded", String(shouldOpen));
    storyPanel.classList.remove("hidden");
    storyPanel.classList.toggle("open", shouldOpen);
    storyPanelToggleBtn.classList.toggle("active-btn", shouldOpen);
    if (storyBackdrop) {
      storyBackdrop.classList.toggle("open", shouldOpen && window.innerWidth <= 960);
    }
  }

  function setStoryTab(tab) {
    state.storyTab = tab;
    tabCharacters.classList.toggle("active", tab === "characters");
    tabWorld.classList.toggle("active", tab === "world");
    if (tabGraph) tabGraph.classList.toggle("active", tab === "graph");
    charactersTabBody.classList.toggle("hidden", tab !== "characters");
    worldTabBody.classList.toggle("hidden", tab !== "world");
    if (graphTabBody) graphTabBody.classList.toggle("hidden", tab !== "graph");
    if (tab === "world") scheduleAutoResizeAll();
    if (tab === "graph") renderWorldGraphs();
  }

  function getCurrentChatThinking() {
    if (state.currentChat) {
      return Boolean(state.currentChat.enable_thinking);
    }
    return Boolean(state.pendingThinking);
  }

  function syncThinkingUI() {
    const mediaModeActive = Boolean(!state.currentChat?.story_mode && (state.chatImageMode || state.chatVideoMode));
    const enabled = !mediaModeActive && getCurrentChatThinking();
    if (chatThinkingToggle) chatThinkingToggle.checked = enabled;
    if (composerForm) composerForm.classList.toggle("thinking-active", enabled);
  }

  function isStoryConfigured(chat) {
    if (!chat || !chat.story_mode) return false;
    const hasWorld = Boolean((chat.world_setting || "").trim());
    const hasProtag = Boolean((chat.protagonist_profile || "").trim());
    const hasMsgs =
      (Array.isArray(chat.messages) && chat.messages.length > 0) ||
      Number(chat.message_count || 0) > 0;
    return hasWorld || hasProtag || hasMsgs;
  }

  function syncStoryUI() {
    syncThinkingUI();
    syncSearchBadge();
    if (typeof syncModelSwitchLockUI === "function") syncModelSwitchLockUI();
    syncPlusChatSettingsUI();
    const isStory = Boolean(state.currentChat?.story_mode);
    const composerToolbarLeftEl = document.getElementById("composerToolbarLeft");
    if (composerToolbarLeftEl) {
      composerToolbarLeftEl.classList.toggle("hidden", isStory);
      const toolbarEl = composerToolbarLeftEl.closest(".composer-toolbar");
      if (toolbarEl) toolbarEl.classList.toggle("is-story-mode", isStory);
    }
    if (isStory && typeof setPlusMenuOpen === "function") {
      setPlusMenuOpen(false);
    }
    storyBadge.classList.toggle("hidden", !isStory);
    storyPanelToggleBtn.classList.toggle("hidden", !isStory);
    const configured = isStoryConfigured(state.currentChat);
    const awaitingSetup = Boolean(isStory && state.currentChat && !configured);
    storyPanelToggleBtn.disabled = awaitingSetup;
    storyPanelToggleBtn.title = awaitingSetup
      ? "Сначала создайте историю в мастере"
      : "Сюжет: персонажи, отношения и мир";
    const wizBtn = document.getElementById("storyWizardOpenBtn");
    if (wizBtn) {
      wizBtn.classList.toggle("hidden", !isStory || configured);
      wizBtn.classList.toggle("wizard-attention", awaitingSetup);
    }
    if (storySetupEmptyCta) storySetupEmptyCta.classList.toggle("hidden", !awaitingSetup);
    if (emptyBadge) emptyBadge.classList.toggle("hidden", true);
    if (emptyHeading) emptyHeading.classList.toggle("hidden", awaitingSetup);
    if (emptyDesc) emptyDesc.classList.toggle("hidden", awaitingSetup);
    if (typeof syncComposerSuggestionsVisibility === "function") syncComposerSuggestionsVisibility();
    continueSceneBtn.classList.toggle("hidden", !isStory);
    if (!isStory || awaitingSetup) setStoryPanelOpen(false);
    worldSettingInput.value = state.currentChat?.world_setting || "";
    protagonistInput.value = state.currentChat?.protagonist_profile || "";
    if (currentSceneInput) currentSceneInput.value = state.currentChat?.current_scene || "";
    storySummaryInput.value = state.currentChat?.story_summary || "";
    syncTurnFrequencyUI();
    syncStoryEngineModeUI();
    syncAutoIllustrateUI();
    syncStoryMessageTypeUI();
    if (typeof syncModelSwitchLockUI === "function") syncModelSwitchLockUI();
    autoResizeTextarea();
    autoResizeWorldFields();
    renderCharacters();
    renderWorldGraphs();
  }

  function relTierClass(score) {
    if (score < 35) return "low";
    if (score < 65) return "mid";
    return "high";
  }

  function loadSavedGraphLayout(chatId, mode) {
    if (!chatId) return { byId: {}, byName: {} };
    try {
      const raw = localStorage.getItem(`llm_chat_graph_layout_v1:${chatId}:${mode}`);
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

  function lookupSavedGraphPos(layout, item) {
    if (!layout || !item) return null;
    const byId = item.id ? layout.byId[String(item.id)] : null;
    if (byId && Number.isFinite(byId.x) && Number.isFinite(byId.y)) return byId;
    const nameKey = (item.name || "").trim().toLowerCase();
    const byName = nameKey ? layout.byName[nameKey] : null;
    if (byName && Number.isFinite(byName.x) && Number.isFinite(byName.y)) return byName;
    return null;
  }

  const CHAR_TAG_LABELS = {
    protagonist: "ГГ",
    love_interest: "Любовный интерес",
    spouse: "Муж / Жених",
    enemy: "Враг / Соперник",
    family: "Семья",
    friend: "Друг / Союзник",
    other: "Персонаж",
  };

  function getCharTagKey(ch) {
    const raw = (ch?.tag || "other").trim();
    return CHAR_TAG_LABELS[raw] ? raw : "other";
  }

  function renderCharTagBadgeHtml(ch) {
    const key = getCharTagKey(ch);
    const label = CHAR_TAG_LABELS[key];
    return `<span class="char-tag-badge tag-${key}">${escapeHtml(label)}</span>`;
  }

  function sortCharactersProtagonistFirst(chars) {
    return [...(chars || [])].sort((a, b) => {
      const aP = getCharTagKey(a) === "protagonist" ? 0 : (a.is_alive === false ? 2 : 1);
      const bP = getCharTagKey(b) === "protagonist" ? 0 : (b.is_alive === false ? 2 : 1);
      return aP - bP;
    });
  }

  function renderCharAttributesHtml(ch) {
    const rows = [
      ["Локация", ch.location_name],
      ["Одежда", ch.outfit],
      ["Причёска", ch.hairstyle],
      ["Внешность", ch.appearance],
      ["Состояние", ch.physical_state],
    ].filter(([, val]) => Boolean(val && String(val).trim()));
    if (!rows.length) return "";
    return `<div class="char-attr-grid">${rows
      .map(
        ([k, v]) =>
          `<div class="char-attr-row"><span class="char-attr-key">${escapeHtml(k)}</span><span class="char-attr-val">${escapeHtml(v)}</span></div>`
      )
      .join("")}</div>`;
  }

  function renderCharacters(highlightUpdated = false) {
    charactersList.innerHTML = "";
    if (!state.characters.length) {
      const empty = document.createElement("div");
      empty.className = "char-empty";
      empty.textContent = state.currentChat?.story_mode
        ? "Персонажи появятся здесь автоматически по мере их входа в сюжет. Можно также добавить вручную."
        : "Создайте историю, чтобы персонажи, их теги, атрибуты и шкалы отношений отслеживались автоматически.";
      charactersList.appendChild(empty);
      return;
    }

    sortCharactersProtagonistFirst(state.characters).forEach((ch) => {
      const tagKey = getCharTagKey(ch);
      const isProtag = tagKey === "protagonist";
      const isDead = !isProtag && ch.is_alive === false;
      const card = document.createElement("div");
      card.className = `char-card${isProtag ? " is-protagonist" : ""}${isDead ? " is-dead" : ""}${highlightUpdated && !isProtag && ch.last_delta !== 0 ? " updated-flash" : ""}`;

      const deltaHtml =
        ch.last_delta > 0
          ? `<span class="rel-delta pos">+${ch.last_delta}</span>`
          : ch.last_delta < 0
            ? `<span class="rel-delta neg">${ch.last_delta}</span>`
            : "";

      const traitsHtml = (ch.traits || [])
        .map((t) => `<span class="trait-pill">${escapeHtml(t)}</span>`)
        .join("");

      const relBlockHtml = isProtag
        ? ""
        : `
        <div class="rel-block">
          <div class="rel-header">
            <span class="rel-label">${escapeHtml(ch.relationship_label || "Отношения")}</span>
            <span class="rel-score-wrap">${ch.relationship}/100 ${deltaHtml}</span>
          </div>
          <div class="rel-bar-track">
            <div class="rel-bar-fill ${relTierClass(ch.relationship)}" style="width: ${ch.relationship}%"></div>
          </div>
        </div>`;

      card.innerHTML = `
        <div class="char-card-head">
          <div class="char-card-identity">
            <div class="char-name-row">
              <div class="char-name">${escapeHtml(ch.name)}</div>
              ${renderCharTagBadgeHtml(ch)}
              ${isDead ? '<span class="char-dead-badge">Погиб</span>' : ""}
            </div>
            ${ch.role ? `<div class="char-role">${escapeHtml(ch.role)}</div>` : ""}
          </div>
          <div class="char-card-actions">
            <button type="button" class="chat-item-btn edit-char-btn" title="Редактировать"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg></button>
            <button type="button" class="chat-item-btn danger del-char-btn" title="Удалить"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg></button>
          </div>
        </div>
        ${ch.mood ? `<span class="char-mood">Настроение: ${escapeHtml(ch.mood)}</span>` : ""}
        ${relBlockHtml}
        ${renderCharAttributesHtml(ch)}
        ${traitsHtml ? `<div class="trait-list">${traitsHtml}</div>` : ""}
        ${ch.notes ? `<div class="char-notes">${escapeHtml(ch.notes)}</div>` : ""}
      `;

      card.querySelector(".edit-char-btn").addEventListener("click", () => openCharacterModal(ch));
      card.querySelector(".del-char-btn").addEventListener("click", async () => {
        const okDelChar = await showConfirmDialog({
          title: "Удалить персонажа",
          message: `Персонаж «${ch.name}» и его история отношений будут удалены из этого чата.`,
          confirmText: "Удалить",
          danger: true,
        });
        if (!okDelChar) return;
        await api(`/api/chats/${state.currentChatId}/characters/${ch.id}`, { method: "DELETE" });
        state.characters = await api(`/api/chats/${state.currentChatId}/characters`);
        state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
        renderCharacters();
        renderWorldGraphs();
      });

      charactersList.appendChild(card);
    });
  }

  const TAG_NODE_COLORS = {
    protagonist: "#a78bfa",
    love_interest: "#f472b6",
    spouse: "#fb7185",
    enemy: "#f87171",
    family: "#fbbf24",
    friend: "#34d399",
    other: "#94a3b8",
  };

  function shortLabel(str, maxLen = 14) {
    const s = String(str || "").trim();
    return s.length > maxLen ? s.slice(0, maxLen - 1) + "…" : s;
  }

  function pluralRu(n, one, few, many) {
    const abs = Math.abs(Number(n) || 0) % 100;
    const mod10 = abs % 10;
    if (abs >= 11 && abs <= 19) return `${n} ${many}`;
    if (mod10 === 1) return `${n} ${one}`;
    if (mod10 >= 2 && mod10 <= 4) return `${n} ${few}`;
    return `${n} ${many}`;
  }

  const WEEKDAYS_RU = [
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
  ];

  function inferTimeOfDay(hh) {
    if (hh >= 5 && hh < 12) return "утро";
    if (hh >= 12 && hh < 17) return "день";
    if (hh >= 17 && hh < 23) return "вечер";
    return "ночь";
  }

  const WEATHER_PRESETS = [
    "ясно",
    "малооблачно",
    "облачно",
    "туман",
    "ветер",
    "мелкий дождь",
    "ливень",
    "гроза",
    "снег",
    "метель",
  ];
  const SEASON_PRESETS = ["весна", "лето", "осень", "зима"];
  const secretPickerState = new Map();

  function syncClockPillsUI() {
    const curWday = (clockWeekdayInput?.value || "").trim().toLowerCase();
    const curTod = (clockTodInput?.value || "").trim().toLowerCase();
    const curWthr = (clockWeatherInput?.value || "").trim().toLowerCase();
    const curSeas = (clockSeasonInput?.value || "").trim().toLowerCase();

    const mTime = String(clockTimeInput?.value || "12:00").match(/(\d{1,2}):(\d{2})/);
    if (clockHourVal) clockHourVal.textContent = mTime ? mTime[1].padStart(2, "0") : "12";
    if (clockMinVal) clockMinVal.textContent = mTime ? mTime[2] : "00";
    if (clockTodReadout) clockTodReadout.textContent = curTod || inferTimeOfDay(mTime ? parseInt(mTime[1], 10) : 12);

    clockWeekdayPills?.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.classList.toggle("active", (btn.dataset.weekday || "") === curWday);
    });
    clockTodPills?.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.classList.toggle("active", (btn.dataset.tod || "") === curTod);
    });

    const wIdx = WEATHER_PRESETS.indexOf(curWthr);
    if (clockWeatherRange && wIdx >= 0) clockWeatherRange.value = String(wIdx);
    if (clockWeatherReadout) {
      const disp = curWthr ? curWthr.charAt(0).toUpperCase() + curWthr.slice(1) : "Ясно";
      clockWeatherReadout.textContent = disp;
    }

    const sIdx = SEASON_PRESETS.indexOf(curSeas);
    if (clockSeasonRange && sIdx >= 0) clockSeasonRange.value = String(sIdx);
    if (clockSeasonReadout) {
      const dispS = curSeas ? curSeas.charAt(0).toUpperCase() + curSeas.slice(1) : "Весна";
      clockSeasonReadout.textContent = dispS;
    }
  }

  function renderSecretCharPicker() {
    if (!secretCharPicker) return;
    const alive = sortCharactersProtagonistFirst(state.characters || []).filter(
      (c) => getCharTagKey(c) === "protagonist" || c.is_alive !== false
    );
    secretCharPicker.innerHTML = "";
    if (!alive.length) {
      secretCharPicker.innerHTML = '<div class="graph-list-sub">Сначала появятся персонажи истории.</div>';
      return;
    }
    alive.forEach((ch) => {
      const curState = secretPickerState.get(ch.name) || "none";
      const tagLbl = CHAR_TAG_LABELS[getCharTagKey(ch)] || "Персонаж";
      const metaSub = [tagLbl, ch.role, ch.location_name].filter(Boolean).join(" · ");
      const row = document.createElement("div");
      row.className = "secret-char-row";
      row.innerHTML = `
        <div class="secret-char-meta">
          <span class="secret-char-name">${escapeHtml(ch.name)}</span>
          <span class="secret-char-sub">${escapeHtml(metaSub)}</span>
        </div>
        <div class="secret-char-seg">
          <button type="button" data-st="known" class="${curState === "known" ? "active-known" : ""}">Знает</button>
          <button type="button" data-st="none" class="${curState === "none" ? "active-none" : ""}">—</button>
          <button type="button" data-st="hidden" class="${curState === "hidden" ? "active-hidden" : ""}">Не знает</button>
        </div>
      `;
      row.querySelectorAll("button[data-st]").forEach((btn) => {
        btn.addEventListener("click", () => {
          secretPickerState.set(ch.name, btn.dataset.st);
          renderSecretCharPicker();
        });
      });
      secretCharPicker.appendChild(row);
    });
  }

  function renderItemOwnerOptions() {
    if (!itemOwnerNameSelect) return;
    const otype = itemOwnerTypeSelect?.value || "character";
    const prev = itemOwnerNameSelect.value;
    if (otype === "location") {
      const locs = state.worldGraph?.locations || [];
      itemOwnerNameSelect.innerHTML = locs.length
        ? locs.map((l) => `<option value="${escapeHtml(l.name)}">${escapeHtml(l.name)}</option>`).join("")
        : '<option value="">Нет локаций</option>';
    } else {
      const alive = sortCharactersProtagonistFirst(state.characters || []).filter(
        (c) => getCharTagKey(c) === "protagonist" || c.is_alive !== false
      );
      itemOwnerNameSelect.innerHTML = alive.length
        ? alive
            .map((c) => {
              const loc = c.location_name ? ` (${c.location_name})` : "";
              return `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name + loc)}</option>`;
            })
            .join("")
        : '<option value="">Нет персонажей</option>';
    }
    if (prev && [...itemOwnerNameSelect.options].some((o) => o.value === prev)) {
      itemOwnerNameSelect.value = prev;
    }
  }

  function renderWorldGraphs() {
    const wg = state.worldGraph || { character_edges: [], locations: [], location_edges: [] };
    const allChars = state.characters || [];
    const aliveChars = sortCharactersProtagonistFirst(allChars).filter(
      (c) => getCharTagKey(c) === "protagonist" || c.is_alive !== false
    );
    const deadChars = allChars.filter(
      (c) => getCharTagKey(c) !== "protagonist" && c.is_alive === false
    );
    const aliveNamesLower = new Set(aliveChars.map((c) => (c.name || "").trim().toLowerCase()));
    const activeEdges = (wg.character_edges || []).filter(
      (e) =>
        aliveNamesLower.has((e.source_name || "").trim().toLowerCase()) &&
        aliveNamesLower.has((e.target_name || "").trim().toLowerCase())
    );
    const previewProtag = aliveChars.find((c) => getCharTagKey(c) === "protagonist");
    if (previewProtag) {
      const pLow = (previewProtag.name || "").trim().toLowerCase();
      const pairSet = new Set(
        activeEdges.map((e) =>
          [(e.source_name || "").trim().toLowerCase(), (e.target_name || "").trim().toLowerCase()].sort().join("|")
        )
      );
      aliveChars.forEach((c) => {
        if (getCharTagKey(c) === "protagonist") return;
        const cLow = (c.name || "").trim().toLowerCase();
        const pk = [pLow, cLow].sort().join("|");
        if (!pairSet.has(pk)) {
          activeEdges.push({
            id: "",
            source_name: previewProtag.name,
            target_name: c.name,
            weight: Number(c.relationship ?? 50),
            relation_label: c.relationship_label || "",
          });
          pairSet.add(pk);
        }
      });
    }

    // 1. Relationship Graph SVG
    if (relGraphStats) {
      relGraphStats.textContent = `${pluralRu(aliveChars.length, "герой", "героя", "героев")} · ${pluralRu(activeEdges.length, "связь", "связи", "связей")}`;
    }
    if (relGraphSvg && relGraphEmpty) {
      if (!aliveChars.length) {
        relGraphSvg.classList.add("hidden");
        relGraphEmpty.classList.remove("hidden");
      } else {
        relGraphSvg.classList.remove("hidden");
        relGraphEmpty.classList.add("hidden");
        const cx = 180;
        const cy = 130;
        const orbitR = Math.max(76, 54 + aliveChars.length * 16);
        const savedRelLayout = loadSavedGraphLayout(state.currentChatId, "relationships");
        let anyRelSaved = false;
        const nodesMeta = aliveChars.map((ch, idx) => {
          const tagKey = getCharTagKey(ch);
          const isProtag = tagKey === "protagonist";
          const words = String(ch.name || "").trim().split(/\s+/).filter(Boolean);
          const lines = words.length <= 1 ? [words[0] || ""] : [words[0], words.slice(1).join(" ")];
          const maxLen = Math.max(...lines.map((l) => l.length), 3);
          const fSize = maxLen > 12 ? 8.2 : 9.2;
          const rad = Math.max(isProtag ? 23 : 19, Math.min(38, Math.ceil(maxLen * fSize * 0.31) + 9));
          const roleText = (CHAR_TAG_LABELS[tagKey] || "Персонаж").trim();
          const roleW = Math.max(44, Math.min(118, Math.ceil(roleText.length * 5.2) + 12));
          let x = cx;
          let y = cy;
          const saved = lookupSavedGraphPos(savedRelLayout, ch);
          if (saved) {
            anyRelSaved = true;
            x = cx + (saved.x - 420) * 0.78;
            y = cy + (saved.y - 280) * 0.78;
          } else if (aliveChars.length > 1) {
            const angle = (2 * Math.PI * idx) / aliveChars.length - Math.PI / 2;
            x = cx + orbitR * Math.cos(angle);
            y = cy + orbitR * Math.sin(angle);
          }
          return { ch, tagKey, isProtag, lines, fSize, rad, roleText, roleW, x, y, _saved: Boolean(saved), halfW: Math.max(rad, roleW / 2) + 10, halfH: rad + 22 };
        });

        // Collision resolution only when no custom saved layout is active
        if (!anyRelSaved) for (let iter = 0; iter < 28; iter++) {
          let moved = false;
          for (let i = 0; i < nodesMeta.length; i++) {
            for (let j = i + 1; j < nodesMeta.length; j++) {
              const a = nodesMeta[i], b = nodesMeta[j];
              const minX = a.halfW + b.halfW + 10;
              const minY = a.halfH + b.halfH + 10;
              let dx = b.x - a.x || 1, dy = b.y - a.y || 0.5;
              const d = Math.hypot(dx / minX, dy / minY);
              if (d < 1) {
                const push = (1 - d) * 0.5;
                a.x -= (dx / d) * push; a.y -= (dy / d) * push;
                b.x += (dx / d) * push; b.y += (dy / d) * push;
                moved = true;
              }
            }
          }
          if (!moved) break;
        }

        const posByLower = new Map();
        nodesMeta.forEach((m) => posByLower.set((m.ch.name || "").trim().toLowerCase(), m));
        const gCenter = {
          x: nodesMeta.reduce((s, m) => s + m.x, 0) / Math.max(1, nodesMeta.length),
          y: nodesMeta.reduce((s, m) => s + m.y, 0) / Math.max(1, nodesMeta.length),
        };

        let svgParts = [];
        const edgeLabels = [];
        activeEdges.forEach((edge, eIdx) => {
          const p1 = posByLower.get((edge.source_name || "").trim().toLowerCase());
          const p2 = posByLower.get((edge.target_name || "").trim().toLowerCase());
          if (!p1 || !p2) return;
          const dx = p2.x - p1.x, dy = p2.y - p1.y;
          const dist = Math.hypot(dx, dy) || 1;
          const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
          const nx = -dy / dist, ny = dx / dist;
          const sign = (mx - gCenter.x) * nx + (my - gCenter.y) * ny >= 0 ? 1 : -1;
          const bend = Math.max(16, Math.min(46, dist * 0.18)) + (eIdx % 2 === 0 ? 5 : -3);
          const qx = mx + nx * bend * sign;
          const qy = my + ny * bend * sign;
          const lx = 0.25 * p1.x + 0.5 * qx + 0.25 * p2.x;
          const ly = 0.25 * p1.y + 0.5 * qy + 0.25 * p2.y;
          const w = Number(edge.weight ?? 50);
          const stroke = w >= 65 ? "#4ade80" : w < 35 ? "#f87171" : "#818cf8";
          const sw = 1.4 + (w / 100) * 1.8;
          svgParts.push(
            `<path d="M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}" fill="none" stroke="${stroke}" stroke-opacity="0.78" stroke-width="${sw.toFixed(1)}" stroke-linecap="round" />`
          );
          edgeLabels.push({ x: lx, y: ly, w, stroke });
        });

        // De-overlap edge weight pills
        for (let iter = 0; iter < 12; iter++) {
          for (let i = 0; i < edgeLabels.length; i++) {
            for (let j = i + 1; j < edgeLabels.length; j++) {
              const a = edgeLabels[i], b = edgeLabels[j];
              if (Math.abs(b.x - a.x) < 28 && Math.abs(b.y - a.y) < 18) {
                a.y -= 6; b.y += 6;
              }
            }
          }
        }
        edgeLabels.forEach((el) => {
          svgParts.push(
            `<rect x="${(el.x - 13).toFixed(1)}" y="${(el.y - 8).toFixed(1)}" width="26" height="16" rx="8" fill="#0d1018" fill-opacity="0.96" stroke="${el.stroke}" stroke-width="1.1" />` +
              `<text x="${el.x.toFixed(1)}" y="${(el.y + 3.2).toFixed(1)}" text-anchor="middle" font-size="9" font-weight="600" fill="${el.stroke}">${el.w}</text>`
          );
        });

        let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
        nodesMeta.forEach((p) => {
          const color = TAG_NODE_COLORS[p.tagKey] || TAG_NODE_COLORS.other;
          const txt =
            p.lines.length === 1
              ? `<text x="${p.x.toFixed(1)}" y="${(p.y + 3.2).toFixed(1)}" text-anchor="middle" font-size="${p.fSize}" font-weight="600" fill="#eef1f8">${escapeHtml(p.lines[0])}</text>`
              : `<text x="${p.x.toFixed(1)}" y="${(p.y - 2).toFixed(1)}" text-anchor="middle" font-size="${Math.max(8, p.fSize - 0.5)}" font-weight="600" fill="#eef1f8">${escapeHtml(p.lines[0])}<tspan x="${p.x.toFixed(1)}" dy="10.5">${escapeHtml(p.lines[1])}</tspan></text>`;
          const roleY = p.y + p.rad + 3;
          svgParts.push(
            `<g class="graph-node">` +
              `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${p.rad}" fill="#171a26" stroke="${color}" stroke-width="${p.isProtag ? 2.5 : 1.8}" />` +
              txt +
              `<rect x="${(p.x - p.roleW / 2).toFixed(1)}" y="${roleY.toFixed(1)}" width="${p.roleW}" height="15" rx="7.5" fill="#0d1018" fill-opacity="0.94" stroke="rgba(148,163,184,0.42)" stroke-width="0.9" />` +
              `<text x="${p.x.toFixed(1)}" y="${(roleY + 10.5).toFixed(1)}" text-anchor="middle" font-size="8.5" font-weight="500" fill="#f1f5f9">${escapeHtml(p.roleText)}</text>` +
            `</g>`
          );
          minX = Math.min(minX, p.x - p.halfW - 14);
          maxX = Math.max(maxX, p.x + p.halfW + 14);
          minY = Math.min(minY, p.y - p.rad - 18);
          maxY = Math.max(maxY, roleY + 24);
        });
        const vbW = Math.max(320, maxX - minX);
        const vbH = Math.max(220, maxY - minY);
        relGraphSvg.setAttribute("viewBox", `${minX.toFixed(0)} ${minY.toFixed(0)} ${vbW.toFixed(0)} ${vbH.toFixed(0)}`);
        relGraphSvg.innerHTML = svgParts.join("");
      }
    }

    // Dead characters archive
    if (deadCharsList) {
      if (deadChars.length) {
        deadCharsList.classList.remove("hidden");
        deadCharsList.innerHTML = `<strong>Погибшие (выведены из графа):</strong> ${deadChars
          .map((c) => escapeHtml(c.name))
          .join(", ")}`;
      } else {
        deadCharsList.classList.add("hidden");
        deadCharsList.innerHTML = "";
      }
    }

    // Active edges list
    if (relEdgesList) {
      relEdgesList.innerHTML = "";
      activeEdges.forEach((edge) => {
        const w = Number(edge.weight ?? 50);
        const tier = relTierClass(w);
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(edge.source_name)} ↔ ${escapeHtml(edge.target_name)}</span>
            ${edge.relation_label ? `<span class="graph-list-sub">${escapeHtml(edge.relation_label)}</span>` : ""}
          </div>
          <div class="graph-list-right">
            <span class="graph-weight-pill ${tier}">${w}/100</span>
          </div>
        `;
        relEdgesList.appendChild(row);
      });
    }

    // Populate character edge selects
    if (edgeSourceSelect && edgeTargetSelect) {
      const prevS = edgeSourceSelect.value;
      const prevT = edgeTargetSelect.value;
      const opts = aliveChars
        .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`)
        .join("");
      edgeSourceSelect.innerHTML = opts || '<option value="">Нет персонажей</option>';
      edgeTargetSelect.innerHTML = opts || '<option value="">Нет персонажей</option>';
      if (prevS && aliveChars.some((c) => c.name === prevS)) edgeSourceSelect.value = prevS;
      if (prevT && aliveChars.some((c) => c.name === prevT)) {
        edgeTargetSelect.value = prevT;
      } else if (aliveChars.length > 1) {
        edgeTargetSelect.value = aliveChars[1].name;
      }
    }

    // 2. Location Graph SVG
    const locations = wg.locations || [];
    const locEdges = wg.location_edges || [];
    const protagChar = aliveChars.find((c) => getCharTagKey(c) === "protagonist");
    const protagLocLower = (protagChar?.location_name || "").trim().toLowerCase();

    const occupantsByLoc = new Map();
    aliveChars.forEach((c) => {
      const lk = (c.location_name || "").trim().toLowerCase();
      if (!lk) return;
      if (!occupantsByLoc.has(lk)) occupantsByLoc.set(lk, []);
      occupantsByLoc.get(lk).push(c.name);
    });

    if (locGraphStats) {
      locGraphStats.textContent = `${pluralRu(locations.length, "локация", "локации", "локаций")} · ${pluralRu(locEdges.length, "переход", "перехода", "переходов")}`;
    }
    if (locGraphSvg && locGraphEmpty) {
      if (!locations.length) {
        locGraphSvg.classList.add("hidden");
        locGraphEmpty.classList.remove("hidden");
      } else {
        locGraphSvg.classList.remove("hidden");
        locGraphEmpty.classList.add("hidden");
        const cx = 180;
        const cy = 130;
        const orbitR = Math.max(82, 58 + locations.length * 16);
        const savedLocLayout = loadSavedGraphLayout(state.currentChatId, "locations");
        let anyLocSaved = false;
        const locNodes = locations.map((loc, idx) => {
          const halfW = Math.max(46, Math.min(88, Math.ceil(loc.name.length * 3.1) + 12));
          let x = cx, y = cy;
          const saved = lookupSavedGraphPos(savedLocLayout, loc);
          if (saved) {
            anyLocSaved = true;
            x = cx + (saved.x - 420) * 0.78;
            y = cy + (saved.y - 280) * 0.78;
          } else if (locations.length > 1) {
            const angle = (2 * Math.PI * idx) / locations.length - Math.PI / 2;
            x = cx + orbitR * Math.cos(angle);
            y = cy + orbitR * Math.sin(angle);
          }
          return { loc, x, y, _saved: Boolean(saved), halfW, halfH: 26 };
        });

        if (!anyLocSaved) for (let iter = 0; iter < 28; iter++) {
          let moved = false;
          for (let i = 0; i < locNodes.length; i++) {
            for (let j = i + 1; j < locNodes.length; j++) {
              const a = locNodes[i], b = locNodes[j];
              const minX = a.halfW + b.halfW + 14;
              const minY = a.halfH + b.halfH + 14;
              let dx = b.x - a.x || 1, dy = b.y - a.y || 0.5;
              const d = Math.hypot(dx / minX, dy / minY);
              if (d < 1) {
                const push = (1 - d) * 0.5;
                a.x -= (dx / d) * push; a.y -= (dy / d) * push;
                b.x += (dx / d) * push; b.y += (dy / d) * push;
                moved = true;
              }
            }
          }
          if (!moved) break;
        }

        const locPos = new Map();
        locNodes.forEach((ln) => locPos.set((ln.loc.name || "").trim().toLowerCase(), ln));
        const lCenter = {
          x: locNodes.reduce((s, n) => s + n.x, 0) / Math.max(1, locNodes.length),
          y: locNodes.reduce((s, n) => s + n.y, 0) / Math.max(1, locNodes.length),
        };

        let svgParts = [];
        locEdges.forEach((le, eIdx) => {
          const p1 = locPos.get((le.from_location || "").trim().toLowerCase());
          const p2 = locPos.get((le.to_location || "").trim().toLowerCase());
          if (!p1 || !p2) return;
          const dx = p2.x - p1.x, dy = p2.y - p1.y;
          const dist = Math.hypot(dx, dy) || 1;
          const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
          const nx = -dy / dist, ny = dx / dist;
          const sign = (mx - lCenter.x) * nx + (my - lCenter.y) * ny >= 0 ? 1 : -1;
          const bend = Math.max(18, Math.min(44, dist * 0.18)) + (eIdx % 2 === 0 ? 4 : -4);
          const qx = mx + nx * bend * sign, qy = my + ny * bend * sign;
          svgParts.push(
            `<path d="M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}" fill="none" stroke="#60a5fa" stroke-dasharray="5 3" stroke-width="2" stroke-linecap="round" />`
          );
        });

        let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
        locNodes.forEach((p) => {
          const loc = p.loc;
          const lk = (loc.name || "").trim().toLowerCase();
          const isHere = Boolean(protagLocLower && lk === protagLocLower);
          const occ = occupantsByLoc.get(lk) || [];
          const stroke = isHere ? "#a78bfa" : "#38bdf8";
          const occTxt = occ.length ? shortLabel(occ.join(", "), 22) : "";
          const occW = occTxt ? Math.max(46, Math.ceil(occTxt.length * 4.9) + 12) : 0;
          svgParts.push(
            `<g class="graph-node${isHere ? "" : " loc-clickable"}" data-loc-name="${escapeHtml(loc.name)}" data-is-here="${isHere ? "1" : "0"}">` +
              `<title>${escapeHtml(loc.name)}${isHere ? " (вы сейчас здесь)" : " — кликните, чтобы перейти сюда"}</title>` +
              `<rect x="${(p.x - p.halfW).toFixed(1)}" y="${(p.y - 13).toFixed(1)}" width="${(p.halfW * 2).toFixed(1)}" height="26" rx="8" fill="${isHere ? "#241f3d" : "#171a26"}" stroke="${stroke}" stroke-width="${isHere ? 2.2 : 1.5}" />` +
              `<text x="${p.x.toFixed(1)}" y="${(p.y + 3).toFixed(1)}" text-anchor="middle" font-size="9" font-weight="600" fill="#eef1f8">${escapeHtml(loc.name)}</text>` +
              (occTxt
                ? `<rect x="${(p.x - occW / 2).toFixed(1)}" y="${(p.y + 16).toFixed(1)}" width="${occW}" height="14" rx="7" fill="#0d1018" fill-opacity="0.92" stroke="rgba(148,163,184,0.35)" stroke-width="0.8" />` +
                  `<text x="${p.x.toFixed(1)}" y="${(p.y + 25.5).toFixed(1)}" text-anchor="middle" font-size="8" font-weight="500" fill="${isHere ? "#d8b4fe" : "#e2e8f0"}">${escapeHtml(occTxt)}</text>`
                : "") +
            `</g>`
          );
          minX = Math.min(minX, p.x - p.halfW - 14);
          maxX = Math.max(maxX, p.x + p.halfW + 14);
          minY = Math.min(minY, p.y - 24);
          maxY = Math.max(maxY, p.y + (occTxt ? 38 : 24));
        });
        const lvbW = Math.max(320, maxX - minX);
        const lvbH = Math.max(220, maxY - minY);
        locGraphSvg.setAttribute("viewBox", `${minX.toFixed(0)} ${minY.toFixed(0)} ${lvbW.toFixed(0)} ${lvbH.toFixed(0)}`);
        locGraphSvg.innerHTML = svgParts.join("");
        locGraphSvg.querySelectorAll(".graph-node.loc-clickable").forEach((nodeEl) => {
          nodeEl.addEventListener("click", () => {
            const targetLoc = nodeEl.getAttribute("data-loc-name") || "";
            if (!targetLoc) return;
            messageInput.value = `Направляюсь в локацию «${targetLoc}».`;
            state.storyMessageType = "action";
            syncStoryMessageTypeUI();
            autoResizeTextarea();
            if (window.innerWidth <= 960) setStoryPanelOpen(false);
            messageInput.focus();
          });
        });
      }
    }

    // Location nodes list
    if (locNodesList) {
      locNodesList.innerHTML = "";
      locations.forEach((loc) => {
        const lk = (loc.name || "").trim().toLowerCase();
        const occ = occupantsByLoc.get(lk) || [];
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(loc.name)}${occ.length ? ` (${occ.length})` : ""}</span>
            ${loc.description ? `<span class="graph-list-sub">${escapeHtml(loc.description)}</span>` : ""}
            ${occ.length ? `<span class="graph-list-sub">Здесь: ${escapeHtml(occ.join(", "))}</span>` : ""}
          </div>
        `;
        locNodesList.appendChild(row);
      });
    }

    // Location edges list
    if (locEdgesList) {
      locEdgesList.innerHTML = "";
      locEdges.forEach((le) => {
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(le.from_location)} ↔ ${escapeHtml(le.to_location)}</span>
            ${le.travel_note ? `<span class="graph-list-sub">${escapeHtml(le.travel_note)}</span>` : ""}
          </div>
        `;
        locEdgesList.appendChild(row);
      });
    }

    // Populate location edge selects
    if (locEdgeFromSelect && locEdgeToSelect) {
      const prevF = locEdgeFromSelect.value;
      const prevTo = locEdgeToSelect.value;
      const opts = locations
        .map((l) => `<option value="${escapeHtml(l.name)}">${escapeHtml(l.name)}</option>`)
        .join("");
      locEdgeFromSelect.innerHTML = opts || '<option value="">Нет локаций</option>';
      locEdgeToSelect.innerHTML = opts || '<option value="">Нет локаций</option>';
      if (prevF && locations.some((l) => l.name === prevF)) locEdgeFromSelect.value = prevF;
      if (prevTo && locations.some((l) => l.name === prevTo)) {
        locEdgeToSelect.value = prevTo;
      } else if (locations.length > 1) {
        locEdgeToSelect.value = locations[1].name;
      }
    }

    // 2b. Внутренние структуры локаций (v4.5.0)
    const structures = Array.isArray(wg.structures) ? wg.structures : [];
    const totalZones = structures.reduce((acc, s) => acc + (Array.isArray(s.zones) ? s.zones.length : 0), 0);
    if (structGraphStats) {
      structGraphStats.textContent = `${structures.length} структур · ${totalZones} зон`;
    }
    if (structGraphSvg && structGraphEmpty) {
      if (!structures.length) {
        structGraphSvg.classList.add("hidden");
        structGraphEmpty.classList.remove("hidden");
      } else {
        structGraphSvg.classList.remove("hidden");
        structGraphEmpty.classList.add("hidden");
        // Show mini-preview of first active structure (prefer protagonist's current structure)
        const protagChar = (state.characters || []).find((c) => c.tag === "protagonist");
        const pStructLow = (protagChar?.structure_name || "").trim().toLowerCase();
        const activeStruct =
          structures.find((s) => (s.name || "").trim().toLowerCase() === pStructLow) || structures[0];
        const sZones = Array.isArray(activeStruct.zones) ? activeStruct.zones : [];
        const sEdges = Array.isArray(activeStruct.zone_edges) ? activeStruct.zone_edges : [];
        const zPos = new Map();
        const cols = Math.max(2, Math.ceil(Math.sqrt(Math.max(1, sZones.length))));
        sZones.forEach((z, idx) => {
          const col = idx % cols;
          const row = Math.floor(idx / cols);
          zPos.set((z.name || "").trim().toLowerCase(), {
            x: 68 + col * (220 / Math.max(1, cols - 1 || 1)),
            y: 44 + row * 56,
            z,
          });
        });
        const parts = [];
        parts.push(
          `<text x="10" y="16" fill="#94a3b8" font-size="10" font-weight="600">${escapeHtml(
            `${activeStruct.name}${activeStruct.location_name ? ` (${activeStruct.location_name})` : ""}`
          )}</text>`
        );
        sEdges.forEach((e) => {
          const p1 = zPos.get((e.from_zone || "").trim().toLowerCase());
          const p2 = zPos.get((e.to_zone || "").trim().toLowerCase());
          if (!p1 || !p2) return;
          const stroke = e.is_locked ? "#f87171" : e.is_one_way ? "#f59e0b" : "#64748b";
          const dash = e.is_locked || e.is_one_way ? 'stroke-dasharray="4,3"' : "";
          parts.push(
            `<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="${stroke}" stroke-width="1.5" ${dash}></line>`
          );
        });
        sZones.forEach((z) => {
          const entry = zPos.get((z.name || "").trim().toLowerCase());
          if (!entry) return;
          const hasProtag =
            protagChar &&
            (protagChar.structure_name || "").trim().toLowerCase() === (activeStruct.name || "").trim().toLowerCase() &&
            (protagChar.zone_name || "").trim().toLowerCase() === (z.name || "").trim().toLowerCase();
          const stroke = hasProtag ? "#a855f7" : "#475569";
          const fill = hasProtag ? "#2e1065" : "#111827";
          const label = (z.name || "").length > 14 ? (z.name || "").slice(0, 13) + "…" : z.name || "";
          parts.push(
            `<rect x="${(entry.x - 46).toFixed(1)}" y="${(entry.y - 13).toFixed(1)}" width="92" height="26" rx="6" fill="${fill}" stroke="${stroke}" stroke-width="${hasProtag ? 1.8 : 1.1}"></rect>`
          );
          parts.push(
            `<text x="${entry.x.toFixed(1)}" y="${(entry.y + 3.5).toFixed(1)}" text-anchor="middle" fill="#f1f5f9" font-size="9.5">${escapeHtml(label)}</text>`
          );
        });
        const maxH = Math.max(160, 50 + Math.ceil(sZones.length / cols) * 58);
        structGraphSvg.setAttribute("viewBox", `0 0 320 ${maxH}`);
        structGraphSvg.innerHTML = parts.join("");
      }
    }
    if (structNodesList) {
      structNodesList.innerHTML = "";
      structures.forEach((stItem) => {
        const zCount = Array.isArray(stItem.zones) ? stItem.zones.length : 0;
        const eCount = Array.isArray(stItem.zone_edges) ? stItem.zone_edges.length : 0;
        const row = document.createElement("div");
        row.className = "graph-list-item struct-list-clickable";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(stItem.name)}${stItem.type_name ? ` · ${escapeHtml(stItem.type_name)}` : ""}</span>
            <span class="graph-list-sub">${escapeHtml(stItem.location_name || "Без локации")} · ${zCount} зон · ${eCount} проходов</span>
          </div>
        `;
        row.addEventListener("click", () => {
          structureStudio?.open({ structureId: stItem.id, locationName: stItem.location_name || "" });
        });
        structNodesList.appendChild(row);
      });
    }

    // 3. Story Clock
    const clk = wg.clock || { day_number: 1, weekday: "", time_of_day: "", exact_time: "", weather: "", season: "" };
    if (clockSummaryBadge) {
      const parts = [`День ${clk.day_number || 1}`];
      if (clk.weekday) parts.push(clk.weekday);
      if (clk.time_of_day) parts.push(clk.time_of_day);
      if (clk.exact_time) parts.push(clk.exact_time);
      clockSummaryBadge.textContent = parts.join(" · ");
    }
    if (clockDayInput && document.activeElement !== clockDayInput) clockDayInput.value = String(clk.day_number || 1);
    if (clockWeekdayInput && document.activeElement !== clockWeekdayInput) clockWeekdayInput.value = clk.weekday || "";
    if (clockTodInput && document.activeElement !== clockTodInput) clockTodInput.value = clk.time_of_day || "";
    if (clockTimeInput && document.activeElement !== clockTimeInput) {
      const mTime = String(clk.exact_time || "").match(/(\d{1,2}):(\d{2})/);
      clockTimeInput.value = mTime ? `${mTime[1].padStart(2, "0")}:${mTime[2]}` : "";
    }
    if (clockWeatherInput && document.activeElement !== clockWeatherInput) clockWeatherInput.value = clk.weather || "";
    if (clockSeasonInput && document.activeElement !== clockSeasonInput) clockSeasonInput.value = clk.season || "";
    syncClockPillsUI();

    renderSecretCharPicker();
    renderItemOwnerOptions();

    // 4. Secrets Matrix
    const secrets = wg.secrets || [];
    if (secretsStats) secretsStats.textContent = pluralRu(secrets.length, "секрет", "секрета", "секретов");
    if (secretsList) {
      secretsList.innerHTML = "";
      secrets.forEach((sec) => {
        const row = document.createElement("div");
        row.className = "graph-list-item";
        const kb = (sec.known_by || []).join(", ");
        const hf = (sec.hidden_from || []).join(", ");
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(sec.fact)}</span>
            <div class="secret-tags-row">
              ${kb ? `<span class="secret-pill known">Знают: ${escapeHtml(kb)}</span>` : ""}
              ${hf ? `<span class="secret-pill hidden-from">Не знают: ${escapeHtml(hf)}</span>` : ""}
            </div>
          </div>
          <div class="graph-list-right">
            <button type="button" class="chat-item-btn danger del-sec-btn" title="Удалить секрет"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>
          </div>
        `;
        row.querySelector(".del-sec-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          await api(`/api/chats/${state.currentChatId}/secrets/${sec.id}`, { method: "DELETE" });
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderWorldGraphs();
        });
        secretsList.appendChild(row);
      });
    }

    // 5. Plot Threads
    const threads = wg.plot_threads || [];
    const activeCount = threads.filter((t) => (t.status || "active") === "active").length;
    if (threadsStats) threadsStats.textContent = pluralRu(activeCount, "активная линия", "активные линии", "активных линий");
    if (threadsList) {
      threadsList.innerHTML = "";
      threads.forEach((th) => {
        const st = th.status || "active";
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(th.title)}</span>
            ${th.deadline_day || th.next_beat ? `<span class="graph-list-sub">${escapeHtml([th.deadline_day, th.next_beat].filter(Boolean).join(" · "))}</span>` : ""}
          </div>
          <div class="graph-list-right">
            <button type="button" class="thread-status-btn ${st}" title="Переключить статус">${st === "active" ? "Активна" : st === "resolved" ? "Закрыта" : "Провал"}</button>
            <button type="button" class="chat-item-btn danger del-th-btn" title="Удалить линию"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>
          </div>
        `;
        row.querySelector(".thread-status-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          const nextStatus = st === "active" ? "resolved" : "active";
          await api(`/api/chats/${state.currentChatId}/plot-threads`, {
            method: "POST",
            body: JSON.stringify({
              title: th.title,
              status: nextStatus,
              deadline_day: th.deadline_day || "",
              involved_characters: th.involved_characters || [],
              next_beat: th.next_beat || "",
            }),
          });
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderWorldGraphs();
        });
        row.querySelector(".del-th-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          await api(`/api/chats/${state.currentChatId}/plot-threads/${th.id}`, { method: "DELETE" });
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderWorldGraphs();
        });
        threadsList.appendChild(row);
      });
    }

    // 6. Story Items (Single Owner)
    const items = wg.items || [];
    if (itemsStats) itemsStats.textContent = pluralRu(items.length, "предмет", "предмета", "предметов");
    if (itemsList) {
      itemsList.innerHTML = "";
      items.forEach((it) => {
        const ownerPrefix = it.owner_type === "location" ? "Локация:" : "У:";
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(it.name)}</span>
            <span class="graph-list-sub">${ownerPrefix} ${escapeHtml(it.owner_name || "неизвестно")}${it.state ? ` · ${escapeHtml(it.state)}` : ""}</span>
          </div>
          <div class="graph-list-right">
            <button type="button" class="chat-item-btn danger del-item-btn" title="Удалить предмет"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>
          </div>
        `;
        row.querySelector(".del-item-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          await api(`/api/chats/${state.currentChatId}/items/${it.id}`, { method: "DELETE" });
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderWorldGraphs();
        });
        itemsList.appendChild(row);
      });
    }

    // 7. Episodic Memory (RAG)
    const episodes = wg.episodes || [];
    if (episodesStats) episodesStats.textContent = `${pluralRu(episodes.length, "сцена", "сцены", "сцен")} в памяти`;
    if (episodesList) {
      episodesList.innerHTML = "";
      episodes.forEach((ep) => {
        const meta = [`День ${ep.day_number || 1}`, ep.location_name, (ep.participants || []).join(", ")].filter(Boolean).join(" · ");
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-sub">${escapeHtml(meta)}</span>
            <span class="graph-list-title">${escapeHtml(ep.summary)}</span>
          </div>
          <div class="graph-list-right">
            <button type="button" class="chat-item-btn danger del-ep-btn" title="Удалить эпизод"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>
          </div>
        `;
        row.querySelector(".del-ep-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          await api(`/api/chats/${state.currentChatId}/episodes/${ep.id}`, { method: "DELETE" });
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderWorldGraphs();
        });
        episodesList.appendChild(row);
      });
    }

    // 8. Checkpoints / Snapshots & Branching (v3.2.0)
    const snapshots = wg.snapshots || [];
    if (snapshotsStats) snapshotsStats.textContent = pluralRu(snapshots.length, "снимок", "снимка", "снимков");
    if (snapshotsList) {
      snapshotsList.innerHTML = "";
      snapshots.forEach((snap) => {
        const dt = snap.created_at ? new Date(snap.created_at).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" }) : "";
        const row = document.createElement("div");
        row.className = "graph-list-item";
        row.innerHTML = `
          <div class="graph-list-main">
            <span class="graph-list-title">${escapeHtml(snap.label || "Точка сохранения")}</span>
            <span class="graph-list-sub">${dt ? `Сохранено в ${dt}` : ""}</span>
          </div>
          <div class="graph-list-right">
            <button type="button" class="snapshot-btn branch-snap-btn" title="Создать новую ветку сюжета с этого момента">Развилка</button>
            <button type="button" class="snapshot-btn danger restore-snap-btn" title="Откатить текущую историю и графы к этому моменту">Откатить</button>
          </div>
        `;
        row.querySelector(".branch-snap-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          const branched = await api(`/api/chats/${state.currentChatId}/snapshots/${snap.id}/branch`, { method: "POST" });
          await loadChats();
          if (branched?.id) await selectChat(branched.id);
        });
        row.querySelector(".restore-snap-btn").addEventListener("click", async () => {
          if (!state.currentChatId) return;
          const ok = await showConfirmDialog({
            title: "Откатить историю к снимку",
            message: `История, персонажи, графы, часы и предметы вернутся к точке «${snap.label || "Снимок"}». Все последующие сообщения будут удалены.`,
            confirmText: "Откатить",
            danger: true,
          });
          if (!ok) return;
          await api(`/api/chats/${state.currentChatId}/snapshots/${snap.id}/restore`, { method: "POST" });
          await selectChat(state.currentChatId);
        });
        snapshotsList.appendChild(row);
      });
      if (!snapshots.length) {
        snapshotsList.innerHTML = '<div class="graph-empty-inline">Снимки состояния появятся автоматически по ходу истории.</div>';
      }
    }
    if (secretsList && !secrets.length) {
      secretsList.innerHTML = '<div class="graph-empty-inline">Секретов пока нет — они появятся в сюжете или вы можете добавить их ниже.</div>';
    }
    if (threadsList && !threads.length) {
      threadsList.innerHTML = '<div class="graph-empty-inline">Активных сюжетных линий пока нет.</div>';
    }
    if (itemsList && !items.length) {
      itemsList.innerHTML = '<div class="graph-empty-inline">Значимых предметов пока нет.</div>';
    }
    if (episodesList && !episodes.length) {
      episodesList.innerHTML = '<div class="graph-empty-inline">Эпизодическая память начнёт заполняться по мере развития сцен.</div>';
    }

    // Update grouped accordion summary badges (v4.6.7)
    const graphsGroupBadge = document.getElementById("graphsGroupBadge");
    if (graphsGroupBadge) {
      graphsGroupBadge.textContent = `${pluralRu(aliveChars.length, "герой", "героя", "героев")} · ${locations.length} лок. · ${structures.length} стр.`;
    }
    const storyObjectsGroupBadge = document.getElementById("storyObjectsGroupBadge");
    if (storyObjectsGroupBadge) {
      storyObjectsGroupBadge.textContent = `${secrets.length} секр. · ${activeCount} лин. · ${items.length} предм.`;
    }
    const memoryGroupBadge = document.getElementById("memoryGroupBadge");
    if (memoryGroupBadge) {
      memoryGroupBadge.textContent = `${episodes.length} сцен · ${snapshots.length} снимков`;
    }

    // 9. Header Story Status Strip (v3.2.0)
    if (storyStatusBar) {
      const showStatusBar = isStoryConfigured(state.currentChat);
      storyStatusBar.classList.toggle("hidden", !showStatusBar);
      if (!showStatusBar) closeNearbyPopover();
      if (showStatusBar) requestAnimationFrame(() => positionFloatingStatusBar(false));
      if (showStatusBar) {
        const isCompactStatus = window.innerWidth <= 960;
        if (statusClockText) {
          const dayNum = clk.day_number || 1;
          if (isCompactStatus) {
            const shortClock = [`Д${dayNum}`];
            if (clk.exact_time) shortClock.push(clk.exact_time);
            else if (clk.time_of_day) shortClock.push(clk.time_of_day);
            statusClockText.textContent = shortClock.join(" · ");
          } else {
            const cp = [`День ${dayNum}`];
            if (clk.exact_time) {
              cp.push(clk.exact_time);
            } else if (clk.time_of_day) {
              cp.push(clk.time_of_day);
            }
            if (clk.weather) cp.push(clk.weather);
            statusClockText.textContent = cp.join(" · ");
          }
          const fullClockParts = [
            `День ${dayNum}${clk.weekday ? ` (${clk.weekday})` : ""}`,
            clk.exact_time || "",
            clk.time_of_day || "",
            clk.weather || "",
            clk.season || "",
          ].filter(Boolean);
          if (statusClockPill) {
            statusClockPill.title = fullClockParts.join(" · ") + " — нажмите, чтобы изменить время и погоду";
          }
        }
        if (statusLocationText) {
          const locName = protagChar?.location_name?.trim() || (isCompactStatus ? "Нет локации" : "Локация не указана");
          statusLocationText.textContent = locName;
          const locPill = statusLocationText.closest(".story-status-pill");
          if (locPill) locPill.title = `Локация: ${protagChar?.location_name?.trim() || "не указана"} — нажмите, чтобы открыть карту`;
        }
        if (statusNearbyText) {
          const nearbyObjs = aliveChars
            .filter((c) => getCharTagKey(c) !== "protagonist" && protagLocLower && (c.location_name || "").trim().toLowerCase() === protagLocLower)
            .map((c) => ({
              name: (c.name || "").trim(),
              role: (c.role || "").trim(),
              activity: (c.current_activity || "").trim(),
            }))
            .filter((c) => c.name);
          lastNearbyCharacters = nearbyObjs;
          const nearby = nearbyObjs.map((c) => c.name);
          if (isCompactStatus) {
            if (!nearby.length) {
              statusNearbyText.textContent = "Никого";
            } else if (nearby.length === 1) {
              statusNearbyText.textContent = nearby[0];
            } else {
              statusNearbyText.textContent = `${nearby[0]} +${nearby.length - 1}`;
            }
          } else {
            statusNearbyText.textContent = nearby.length ? `Рядом: ${nearby.join(", ")}` : "Рядом: никого";
          }
          const nearbyPill = statusNearbyText.closest(".story-status-pill");
          if (nearbyPill) {
            nearbyPill.title = isCompactStatus
              ? (nearby.length ? `Рядом: ${nearby.join(", ")} — нажмите, чтобы раскрыть список` : "Рядом: никого")
              : (nearby.length ? `Рядом: ${nearby.join(", ")}` : "Рядом: никого");
          }
          if (statusNearbyPopover && !statusNearbyPopover.classList.contains("hidden")) {
            renderNearbyPopover();
          }
        }
      }
    }
  }

  const EMAIL_REGEX = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;
  const cooldownTimers = new WeakMap();

  function isValidEmail(val) {
    const s = (val || "").trim().toLowerCase();
    return s.length <= 120 && EMAIL_REGEX.test(s);
  }

  function cleanCode(val) {
    return (val || "").replace(/\D+/g, "").slice(0, 6);
  }

  function setFieldError(fieldEl, errorEl, message) {
    if (fieldEl) fieldEl.classList.toggle("has-error", Boolean(message));
    if (errorEl) {
      errorEl.textContent = message || "";
      errorEl.classList.toggle("hidden", !message);
    }
  }

  function clearFieldErrors(pairs) {
    pairs.forEach(([f, e]) => setFieldError(f, e, ""));
  }

  function startCooldown(btn, seconds, baseText) {
    if (!btn) return;
    const prev = cooldownTimers.get(btn);
    if (prev) clearInterval(prev);
    let left = seconds;
    btn.disabled = true;
    btn.textContent = `Повторно (${left}с)`;
    const id = setInterval(() => {
      left -= 1;
      if (left <= 0) {
        clearInterval(id);
        cooldownTimers.delete(btn);
        btn.disabled = false;
        btn.textContent = baseText;
      } else {
        btn.textContent = `Повторно (${left}с)`;
      }
    }, 1000);
    cooldownTimers.set(btn, id);
  }

  function formatCodeSentText(email, res) {
    if (res && res.dev_mode) {
      return `SMTP не настроен в .env — код для ${email} выведен в консоль сервера.`;
    }
    return `Код подтверждения отправлен на ${email}. Проверьте входящие и папку «Спам».`;
  }

  const appTransitionLoader = document.getElementById("appTransitionLoader");
  const transitionLoaderText = document.getElementById("transitionLoaderText");
  const auth2faView = document.getElementById("auth2faView");
  const backFrom2faBtn = document.getElementById("backFrom2faBtn");
  const login2faForm = document.getElementById("login2faForm");
  const login2faEmailDisplay = document.getElementById("login2faEmailDisplay");
  const login2faInfo = document.getElementById("login2faInfo");
  const login2faCodeField = document.getElementById("login2faCodeField");
  const login2faCodeInput = document.getElementById("login2faCodeInput");
  const login2faCodeError = document.getElementById("login2faCodeError");
  const login2faError = document.getElementById("login2faError");
  const login2faVerifyBtn = document.getElementById("login2faVerifyBtn");
  const login2faResendBtn = document.getElementById("login2faResendBtn");

  let pending2faCredentials = null;

  function showAuthView(view) {
    const isRecovery = view === "recovery";
    const is2fa = view === "2fa";
    const isMain = !isRecovery && !is2fa;
    if (authMainView) authMainView.classList.toggle("hidden", !isMain);
    if (authRecoveryView) authRecoveryView.classList.toggle("hidden", !isRecovery);
    if (auth2faView) auth2faView.classList.toggle("hidden", !is2fa);
    if (authError) authError.classList.add("hidden");
    if (recoveryError) recoveryError.classList.add("hidden");
    if (login2faError) login2faError.classList.add("hidden");
    if (isRecovery) {
      recoveryStep1.classList.remove("hidden");
      recoveryStep2.classList.add("hidden");
      recoveryCodeInfo.classList.add("hidden");
      clearFieldErrors([
        [recoveryEmailField, recoveryEmailError],
        [recoveryCodeField, recoveryCodeError],
        [recoveryNewPasswordField, recoveryNewPasswordError],
        [recoveryConfirmPasswordField, recoveryConfirmPasswordError],
      ]);
      if (!recoveryEmailInput.value && authEmail.value) {
        recoveryEmailInput.value = authEmail.value.trim();
      }
      recoveryEmailInput.focus();
    } else if (is2fa) {
      clearFieldErrors([[login2faCodeField, login2faCodeError]]);
      if (login2faCodeInput) {
        login2faCodeInput.value = "";
        login2faCodeInput.focus();
      }
    } else {
      pending2faCredentials = null;
      authEmail.focus();
    }
  }

  function showAuthScreen(forceReset = false) {
    state.user = null;
    state.chats = [];
    state.currentChatId = null;
    state.currentChat = null;
    state.characters = [];
    if (typeof geminiStatusPollTimer !== "undefined" && geminiStatusPollTimer) {
      clearInterval(geminiStatusPollTimer);
      geminiStatusPollTimer = null;
    }
    if (typeof stopLlamaLivePolling === "function") {
      stopLlamaLivePolling(true);
    }
    const alreadyOnAuth = !authScreen.classList.contains("hidden");
    const inSubView =
      (auth2faView && !auth2faView.classList.contains("hidden")) ||
      (authRecoveryView && !authRecoveryView.classList.contains("hidden"));
    appShell.classList.add("hidden");
    authScreen.classList.remove("hidden");
    if (!forceReset && alreadyOnAuth && inSubView) {
      return;
    }
    authError.classList.add("hidden");
    tabRegister.classList.toggle("hidden", !state.allowRegistration);
    showAuthView("main");
    setAuthMode(state.allowRegistration ? state.authMode : "login");
    authEmail.focus();
  }

  function renderUserAvatar(el, user) {
    if (!el || !user) return;
    if (user.avatar_url) {
      el.innerHTML = `<img src="${escapeHtml(user.avatar_url)}" alt="" />`;
    } else {
      el.textContent = (user.username || "U").slice(0, 1).toUpperCase();
    }
  }

  function applyUserUI(user) {
    state.user = user;
    userName.textContent = user.username;
    renderUserAvatar(userAvatar, user);
    const preview = document.getElementById("accountAvatarPreview");
    if (preview) renderUserAvatar(preview, user);
    const curEmailEl = document.getElementById("accountCurrentEmail");
    if (curEmailEl) curEmailEl.textContent = user.username || "—";
  }

  function showAppScreen(user) {
    applyUserUI(user);
    authScreen.classList.add("hidden");
    appShell.classList.remove("hidden");
    // Подгружаем запомненную модель этого аккаунта в фоне
    api("/api/llama/activate-user-model", { method: "POST" })
      .then((res) => {
        if (res && res.switched) {
          setTimeout(loadHealth, 600);
        }
      })
      .catch(() => {});
  }

  async function enterAppWithUser(user, loaderMessage = "Загружаем ваши чаты и истории…") {
    await withTransitionLoader(loaderMessage, 380, async () => {
      showAppScreen(user);
      await loadChats();
      if (state.chats.length) {
        await selectChat(state.chats[0].id);
      } else {
        renderMessages([]);
        chatTitle.textContent = "Новый чат"; chatTitle.title = chatTitle.textContent;
        syncStoryUI();
      }
    });
    if (!maybeShowLegalConsentModal(user)) {
      maybeShowWhatsNewModal();
    }
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    const isReg = mode === "register";
    tabLogin.classList.toggle("active", !isReg);
    tabRegister.classList.toggle("active", isReg);
    regSendCodeBtn.classList.toggle("hidden", !isReg);
    regCodeField.classList.toggle("hidden", !isReg);
    regConfirmField.classList.toggle("hidden", !isReg);
    const regLegalRow = document.getElementById("regLegalConsentRow");
    const regLegalErr = document.getElementById("regLegalConsentError");
    if (regLegalRow) regLegalRow.classList.toggle("hidden", !isReg);
    if (regLegalErr) {
      regLegalErr.textContent = "";
      regLegalErr.classList.add("hidden");
    }
    forgotPasswordRow.classList.toggle("hidden", isReg);
    if (!isReg) regCodeInfo.classList.add("hidden");
    authSubmitBtn.textContent = isReg ? "Подтвердить и создать аккаунт" : "Войти";
    authPassword.setAttribute(
      "autocomplete",
      isReg ? "new-password" : "current-password"
    );
    clearFieldErrors([
      [authEmailField, authEmailError],
      [regCodeField, regCodeError],
      [authPasswordField, authPasswordError],
      [regConfirmField, authPasswordConfirmError],
    ]);
    authError.classList.add("hidden");
  }

  // ---------- Global & Contextual Progress Bars (v3.8.0) ----------
  const globalProgressBar = document.getElementById("globalProgressBar");
  const globalProgressFill = document.getElementById("globalProgressFill");
  const chatStreamProgress = document.getElementById("chatStreamProgress");
  const wizardProgressBar = document.getElementById("wizardProgressBar");
  const wizardProgressText = document.getElementById("wizardProgressText");
  const importProgressBar = document.getElementById("importProgressBar");
  const importProgressText = document.getElementById("importProgressText");
  const gsGenProgressBar = document.getElementById("gsGenProgressBar");
  const gsGenProgressText = document.getElementById("gsGenProgressText");
  const gsSaveProgressBar = document.getElementById("gsSaveProgressBar");
  const gsSaveProgressText = document.getElementById("gsSaveProgressText");

  const appProgress = (() => {
    let active = 0;
    let value = 0;
    let trickleTimer = null;
    let hideTimer = null;

    function setWidth(pct) {
      value = pct;
      if (globalProgressFill) globalProgressFill.style.width = `${pct}%`;
    }

    function start() {
      active += 1;
      if (hideTimer) {
        clearTimeout(hideTimer);
        hideTimer = null;
      }
      if (active === 1) {
        if (globalProgressBar) {
          globalProgressBar.classList.remove("done");
          globalProgressBar.classList.add("active");
        }
        setWidth(14);
        if (trickleTimer) clearInterval(trickleTimer);
        trickleTimer = setInterval(() => {
          if (value < 88) {
            const step = value < 45 ? 7 : value < 70 ? 3.5 : 1.2;
            setWidth(Math.min(88, value + step));
          }
        }, 280);
      }
    }

    function done() {
      active = Math.max(0, active - 1);
      if (active > 0) return;
      if (trickleTimer) {
        clearInterval(trickleTimer);
        trickleTimer = null;
      }
      setWidth(100);
      if (globalProgressBar) globalProgressBar.classList.add("done");
      hideTimer = setTimeout(() => {
        if (active === 0 && globalProgressBar) {
          globalProgressBar.classList.remove("active", "done");
          setWidth(0);
        }
      }, 260);
    }

    return { start, done };
  })();
  window.appProgress = appProgress;

  const inlineProgressCounts = new Map();
  function acquireInlineProgress(barEl, textEl, label) {
    if (!barEl) return () => {};
    const prev = inlineProgressCounts.get(barEl) || 0;
    inlineProgressCounts.set(barEl, prev + 1);
    if (textEl && label) textEl.textContent = label;
    barEl.classList.remove("hidden");
    return () => {
      const cur = Math.max(0, (inlineProgressCounts.get(barEl) || 1) - 1);
      inlineProgressCounts.set(barEl, cur);
      if (cur === 0) barEl.classList.add("hidden");
    };
  }

  function resolveContextualProgress(path, method) {
    const p = String(path || "");
    const m = String(method || "GET").toUpperCase();
    if (p.includes("/enhance-story")) {
      return acquireInlineProgress(wizardProgressBar, wizardProgressText, "Модель создаёт мир, персонажей и первую сцену…");
    }
    if (p.includes("/regenerate-characters") || p.includes("/refresh-story-details")) {
      return acquireInlineProgress(wizardProgressBar, wizardProgressText, "Обновляем персонажей и первую сцену…");
    }
    if (p.includes("/wizard-suggestions") || p.includes("/wizard-options")) {
      return acquireInlineProgress(wizardProgressBar, wizardProgressText, "Подбираем свежие идеи сюжета…");
    }
    if (p.includes("/import")) {
      return acquireInlineProgress(importProgressBar, importProgressText, "Анализируем и восстанавливаем историю…");
    }
    if (p.includes("/graph-generate")) {
      return acquireInlineProgress(gsGenProgressBar, gsGenProgressText, "ИИ создаёт элемент и вписывает его в сюжет…");
    }
    if (p.includes("/graph-narrative")) {
      return acquireInlineProgress(gsSaveProgressBar, gsSaveProgressText, "Вписываем изменения в хронологию мира…");
    }
    const gsModalEl = document.getElementById("graphStudioModal");
    if (
      m !== "GET" &&
      gsModalEl &&
      !gsModalEl.classList.contains("hidden") &&
      (p.includes("/characters") || p.includes("/locations") || p.includes("/character-edges") || p.includes("/location-edges"))
    ) {
      return acquireInlineProgress(gsSaveProgressBar, gsSaveProgressText, "Сохраняем граф…");
    }
    return () => {};
  }

  async function api(path, options = {}) {
    const pathStr = String(path || "");
    const isBgStatus =
      pathStr.startsWith("/api/health") ||
      pathStr.startsWith("/api/llama/status") ||
      pathStr.startsWith("/api/gemini-cli/status") ||
      pathStr.startsWith("/api/image-gen/status");
    const silent = Boolean(options.silentProgress || options.silent) || isBgStatus;
    const releaseInline = silent ? () => {} : resolveContextualProgress(path, options.method);
    if (!silent) appProgress.start();
    try {
      const res = await fetch(`${API_BASE}${path}`, {
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options,
      });
      syncServerClockFromResponse(res);
      if (res.status === 401 && !path.startsWith("/api/auth/")) {
        showAuthScreen();
        throw new Error("Требуется авторизация");
      }
      if (!res.ok) {
        let message = `HTTP ${res.status}`;
        const rawText = await res.text().catch(() => "");
        if (rawText) {
          try {
            const errData = JSON.parse(rawText);
            if (Array.isArray(errData.detail)) {
              message = errData.detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
            } else if (errData.detail && typeof errData.detail === "object") {
              message = errData.detail.message || JSON.stringify(errData.detail);
            } else if (errData.detail) {
              message = String(errData.detail);
            } else {
              message = rawText;
            }
          } catch {
            message = rawText;
          }
        }
        throw new Error(message);
      }
      if (res.status === 204) return null;
      return res.json();
    } finally {
      releaseInline();
      if (!silent) appProgress.done();
    }
  }

  async function loadHealth() {
    try {
      const data = await api("/api/health");
      const eng = data.engine || {};
      const q = data.queue || {};
      const llama = data.llama || {};
      if (data.image_gen && typeof data.image_gen.enabled === "boolean") {
        state.imageGenEnabled = data.image_gen.enabled;
      }
      if (llama.status === "starting") {
        statusDot.className = "status-indicator loading";
        engineModel.textContent = eng.model || "Загрузка модели…";
        engineSub.textContent = "llama-server загружает модель в VRAM…";
        setTimeout(loadHealth, 2000);
      } else if (llama.status === "error") {
        statusDot.className = "status-indicator error";
        engineModel.textContent = eng.model || "Ошибка llama-server";
        engineSub.textContent = "Нажмите, чтобы открыть лог и настройки";
      } else if (llama.status === "stopped" && llama.available) {
        statusDot.className = "status-indicator";
        engineModel.textContent = "llama-server остановлен";
        engineSub.textContent = "Нажмите, чтобы выбрать модель";
      } else {
        statusDot.className = "status-indicator online";
        engineModel.textContent = eng.model || "Локальная модель";
        const queueLabel = q.queued > 0 ? ` • очередь: ${q.queued}` : "";
        engineSub.textContent = `${eng.backend || "local"} • ${eng.device || "auto"}${queueLabel}`;
      }
      if (data.auth) state.allowRegistration = Boolean(data.auth.allow_registration);
      if (data.defaults) {
        const savedNow = loadSavedSettings();
        if (savedNow.temperature == null) {
          state.settings.temperature = data.defaults.temperature ?? 0.7;
        }
        if (savedNow.maxTokens == null) {
          state.settings.maxTokens = data.defaults.max_tokens ?? 2048;
        }
        state.settings.defaultSystemPrompt = data.defaults.system_prompt ?? "";
        syncPlusChatSettingsUI();
      }
    } catch {
      statusDot.className = "status-indicator error";
      engineModel.textContent = "Сервер недоступен";
      engineSub.textContent = "Запустите python run.py";
    } finally {
      if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();
    }
  }

  function getChatOrderStorageKey() {
    const uid = state.user?.id || state.currentUser?.id || "default";
    return `local_llm_chat_order_v1:${uid}`;
  }

  function loadSavedChatOrder() {
    try {
      const raw = localStorage.getItem(getChatOrderStorageKey());
      const parsed = JSON.parse(raw || "[]");
      return Array.isArray(parsed) ? parsed.map(String) : [];
    } catch {
      return [];
    }
  }

  function saveChatOrder(chats) {
    try {
      const ids = (Array.isArray(chats) ? chats : []).map((c) => String(c.id));
      localStorage.setItem(getChatOrderStorageKey(), JSON.stringify(ids));
    } catch {
      // ignore storage quota errors
    }
  }

  function applySavedChatOrder(chats) {
    const list = Array.isArray(chats) ? [...chats] : [];
    const saved = loadSavedChatOrder();
    if (!saved.length || list.length <= 1) return list;
    const rank = new Map(saved.map((id, idx) => [id, idx]));
    const newChats = list.filter((c) => !rank.has(String(c.id)));
    const knownChats = list
      .filter((c) => rank.has(String(c.id)))
      .sort((a, b) => rank.get(String(a.id)) - rank.get(String(b.id)));
    return [...newChats, ...knownChats];
  }

  let _suppressChatClickUntil = 0;

  async function loadChats() {
    const fetched = await api("/api/chats");
    state.chats = applySavedChatOrder(fetched);
    renderChatList();
  }

  function getActiveStream(chatId = state.currentChatId) {
    if (!chatId) return null;
    return state.activeStreams.get(String(chatId)) || null;
  }

  function isChatStreaming(chatId = state.currentChatId) {
    return Boolean(getActiveStream(chatId));
  }

  function isAnyChatStreaming() {
    return state.activeStreams.size > 0;
  }

  function isChatBusy(chatId) {
    if (!chatId) return false;
    const cid = String(chatId);
    if (state.activeStreams.has(cid)) {
      return true;
    }
    for (const job of state.pendingImageJobs.values()) {
      if (job && String(job.chatId) === cid) return true;
    }
    for (const job of state.pendingVideoJobs.values()) {
      if (job && String(job.chatId) === cid) return true;
    }
    return false;
  }

  function markChatUnread(chatId) {
    if (!chatId) return;
    const cid = String(chatId);
    if (state.currentChatId && String(state.currentChatId) === cid) return;
    state.unreadChatIds.add(cid);
    syncChatListIndicators();
  }

  function syncChatListIndicators() {
    if (!chatList) return;
    chatList.querySelectorAll(".chat-item[data-chat-id]").forEach((item) => {
      const cid = String(item.dataset.chatId || "");
      const busy = isChatBusy(cid);
      const unread = !busy && state.unreadChatIds.has(cid);
      item.classList.toggle("is-busy", busy);
      item.classList.toggle("has-unread", unread);

      const titleSpan = item.querySelector(".chat-item-title");
      if (titleSpan) {
        let busyDot = titleSpan.querySelector(".chat-busy-dot");
        if (busy && !busyDot) {
          busyDot = document.createElement("span");
          busyDot.className = "chat-busy-dot";
          busyDot.title = "В чате выполняется генерация…";
          titleSpan.prepend(busyDot);
        } else if (!busy && busyDot) {
          busyDot.remove();
        }
      }

      let unreadDot = item.querySelector(".chat-unread-dot");
      if (unread && !unreadDot) {
        unreadDot = document.createElement("span");
        unreadDot.className = "chat-unread-dot";
        unreadDot.title = "Есть непрочитанные изменения";
        item.appendChild(unreadDot);
      } else if (!unread && unreadDot) {
        unreadDot.remove();
      }
    });
  }

  function isChatInitializedForList(chat) {
    if (!chat) return false;
    const cid = String(chat.id || "");
    if (cid && isChatBusy(cid)) return true;
    if (Number(chat.message_count || 0) > 0) return true;
    if (chat.story_mode && isStoryConfigured(chat)) return true;
    return false;
  }

  function renderChatList() {
    chatList.innerHTML = "";
    const visibleChats = (state.chats || []).filter(isChatInitializedForList);
    if (!visibleChats.length) {
      const empty = document.createElement("div");
      empty.style.padding = "12px";
      empty.style.fontSize = "13px";
      empty.style.color = "var(--text-muted)";
      empty.textContent = "Чатов пока нет. Нажмите «Чат» или «История».";
      chatList.appendChild(empty);
      return;
    }

    visibleChats.forEach((chat) => {
      const cid = String(chat.id);
      const busy = isChatBusy(cid);
      const unread = !busy && state.unreadChatIds.has(cid);
      const item = document.createElement("div");
      item.className = `chat-item${chat.story_mode ? " is-story" : ""}${chat.id === state.currentChatId ? " active" : ""}${busy ? " is-busy" : ""}${unread ? " has-unread" : ""}`;
      item.dataset.chatId = cid;
      item.setAttribute("role", "listitem");

      const titleSpan = document.createElement("span");
      titleSpan.className = "chat-item-title";
      if (busy) {
        const busyDot = document.createElement("span");
        busyDot.className = "chat-busy-dot";
        busyDot.title = "В чате выполняется генерация…";
        titleSpan.appendChild(busyDot);
      }
      const titleText = document.createElement("span");
      titleText.className = "chat-item-title-text";
      titleText.textContent = chat.title;
      titleSpan.appendChild(titleText);
      item.appendChild(titleSpan);

      const actions = document.createElement("div");
      actions.className = "chat-item-actions";

      const renameBtn = document.createElement("button");
      renameBtn.className = "chat-item-btn";
      renameBtn.title = "Переименовать";
      renameBtn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>';
      renameBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const nextTitle = await showPromptDialog({
          title: "Переименовать чат",
          label: "Название",
          value: chat.title,
          confirmText: "Сохранить",
        });
        if (nextTitle && nextTitle.trim()) {
          await api(`/api/chats/${chat.id}`, {
            method: "PATCH",
            body: JSON.stringify({ title: nextTitle.trim() }),
          });
          await loadChats();
          if (state.currentChatId === chat.id) chatTitle.textContent = nextTitle.trim(); chatTitle.title = chatTitle.textContent;
        }
      });

      const deleteBtn = document.createElement("button");
      deleteBtn.className = "chat-item-btn danger";
      deleteBtn.title = "Удалить";
      deleteBtn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>';
      deleteBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const okDelChat = await showConfirmDialog({
          title: "Удалить чат",
          message: `Чат «${chat.title}» и вся его переписка будут удалены безвозвратно.`,
          confirmText: "Удалить",
          danger: true,
        });
        if (!okDelChat) return;
        await api(`/api/chats/${chat.id}`, { method: "DELETE" });
        state.unreadChatIds.delete(cid);
        if (state.currentChatId === chat.id) {
          state.currentChatId = null;
          state.currentChat = null;
          state.characters = [];
        }
        await loadChats();
        if (state.chats.length) {
          await selectChat(state.chats[0].id);
        } else {
          renderMessages([]);
          chatTitle.textContent = "Новый чат"; chatTitle.title = chatTitle.textContent;
          syncStoryUI();
        }
      });

      actions.appendChild(renameBtn);
      actions.appendChild(deleteBtn);
      item.appendChild(actions);
      if (unread) {
        const unreadDot = document.createElement("span");
        unreadDot.className = "chat-unread-dot";
        unreadDot.title = "Есть непрочитанные изменения";
        item.appendChild(unreadDot);
      }

      item.addEventListener("click", (e) => {
        if (Date.now() < _suppressChatClickUntil) {
          e.preventDefault();
          e.stopPropagation();
          return;
        }
        selectChat(chat.id);
        closeMobileSidebar();
      });

      chatList.appendChild(item);
    });
  }

  (function initChatListDragReorder() {
    if (!chatList) return;
    let dragChatId = null;
    let dragEl = null;
    let isDragging = false;
    let startX = 0;
    let startY = 0;
    let dropTargetId = null;
    let dropPosition = "after";
    let touchHoldTimer = null;
    let touchPendingEl = null;

    const clearDropMarkers = () => {
      chatList.querySelectorAll(".drag-over-before, .drag-over-after").forEach((el) => {
        el.classList.remove("drag-over-before", "drag-over-after");
      });
    };

    const cancelTouchTimer = () => {
      if (touchHoldTimer) {
        clearTimeout(touchHoldTimer);
        touchHoldTimer = null;
      }
      touchPendingEl = null;
    };

    const beginDrag = (el) => {
      if (!el || !el.dataset.chatId) return;
      isDragging = true;
      dragEl = el;
      dragChatId = String(el.dataset.chatId);
      dragEl.classList.add("is-dragging");
      chatList.classList.add("is-reordering");
      document.body.classList.add("chat-reordering-active");
    };

    const updateDropTarget = (clientY) => {
      if (!isDragging || !dragChatId) return;
      const rect = chatList.getBoundingClientRect();
      if (clientY < rect.top + 36) chatList.scrollTop -= 8;
      else if (clientY > rect.bottom - 36) chatList.scrollTop += 8;

      clearDropMarkers();
      const items = Array.from(chatList.querySelectorAll(".chat-item[data-chat-id]")).filter(
        (el) => el.dataset.chatId !== dragChatId
      );
      if (!items.length) {
        dropTargetId = null;
        return;
      }
      let bestEl = null;
      let bestPos = "after";
      for (const el of items) {
        const r = el.getBoundingClientRect();
        const mid = r.top + r.height / 2;
        if (clientY < mid) {
          bestEl = el;
          bestPos = "before";
          break;
        }
        bestEl = el;
        bestPos = "after";
      }
      if (bestEl) {
        dropTargetId = String(bestEl.dataset.chatId);
        dropPosition = bestPos;
        bestEl.classList.add(bestPos === "before" ? "drag-over-before" : "drag-over-after");
      }
    };

    const finishDrag = (commit = true) => {
      cancelTouchTimer();
      clearDropMarkers();
      if (dragEl) dragEl.classList.remove("is-dragging");
      chatList.classList.remove("is-reordering");
      document.body.classList.remove("chat-reordering-active");
      if (isDragging && commit && dragChatId && dropTargetId && dragChatId !== dropTargetId) {
        const prevTops = new Map();
        chatList.querySelectorAll(".chat-item[data-chat-id]").forEach((el) => {
          prevTops.set(String(el.dataset.chatId), el.getBoundingClientRect().top);
        });
        const fromIdx = state.chats.findIndex((c) => String(c.id) === dragChatId);
        if (fromIdx !== -1) {
          const [moved] = state.chats.splice(fromIdx, 1);
          let toIdx = state.chats.findIndex((c) => String(c.id) === dropTargetId);
          if (toIdx !== -1) {
            if (dropPosition === "after") toIdx += 1;
            state.chats.splice(toIdx, 0, moved);
            saveChatOrder(state.chats);
            renderChatList();
            chatList.querySelectorAll(".chat-item[data-chat-id]").forEach((el) => {
              const prevTop = prevTops.get(String(el.dataset.chatId));
              if (prevTop === undefined) return;
              const dy = prevTop - el.getBoundingClientRect().top;
              if (Math.abs(dy) < 1) return;
              el.style.transition = "none";
              el.style.transform = `translate3d(0, ${dy}px, 0)`;
              el.getBoundingClientRect();
              requestAnimationFrame(() => {
                el.style.transition = "transform 0.26s cubic-bezier(0.22, 1, 0.36, 1)";
                el.style.transform = "";
                setTimeout(() => { el.style.transition = ""; }, 280);
              });
            });
          }
        }
      }
      if (isDragging) {
        _suppressChatClickUntil = Date.now() + 350;
      }
      isDragging = false;
      dragChatId = null;
      dragEl = null;
      dropTargetId = null;
    };

    // Desktop: зажатие ЛКМ и перетаскивание
    chatList.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || state.chats.length < 2) return;
      if (e.target.closest(".chat-item-btn, .chat-item-actions")) return;
      const item = e.target.closest(".chat-item[data-chat-id]");
      if (!item) return;
      startX = e.clientX;
      startY = e.clientY;
      dragEl = item;
      dragChatId = String(item.dataset.chatId);
    });

    window.addEventListener("mousemove", (e) => {
      if (!dragEl || touchPendingEl) return;
      if (!isDragging) {
        if (Math.hypot(e.clientX - startX, e.clientY - startY) < 6) return;
        beginDrag(dragEl);
      }
      e.preventDefault();
      updateDropTarget(e.clientY);
    });

    window.addEventListener("mouseup", () => {
      if (isDragging || dragEl) finishDrag(true);
    });

    // Mobile / Touch: зажатие пальцем (~300мс) и перетаскивание
    chatList.addEventListener(
      "touchstart",
      (e) => {
        if (e.touches.length !== 1 || state.chats.length < 2) return;
        if (e.target.closest(".chat-item-btn, .chat-item-actions")) return;
        const item = e.target.closest(".chat-item[data-chat-id]");
        if (!item) return;
        const t = e.touches[0];
        startX = t.clientX;
        startY = t.clientY;
        touchPendingEl = item;
        touchHoldTimer = setTimeout(() => {
          if (!touchPendingEl) return;
          if (typeof navigator.vibrate === "function") navigator.vibrate(18);
          beginDrag(touchPendingEl);
          updateDropTarget(startY);
        }, 300);
      },
      { passive: true }
    );

    chatList.addEventListener(
      "touchmove",
      (e) => {
        if (!touchPendingEl && !isDragging) return;
        const t = e.touches[0];
        if (!t) return;
        if (!isDragging) {
          if (Math.hypot(t.clientX - startX, t.clientY - startY) > 8) {
            cancelTouchTimer();
          }
          return;
        }
        e.preventDefault();
        updateDropTarget(t.clientY);
      },
      { passive: false }
    );

    chatList.addEventListener("touchend", () => {
      if (isDragging) finishDrag(true);
      else cancelTouchTimer();
    });
    chatList.addEventListener("touchcancel", () => {
      if (isDragging) finishDrag(false);
      else cancelTouchTimer();
    });
  })();

  function isCurrentChatUntouched() {
    const c = state.currentChat;
    if (!c) return false;
    const msgCount = messagesList ? messagesList.children.length : (c.messages?.length || 0);
    if (msgCount > 0 || (c.message_count || 0) > 0) return false;
    if (state.characters && state.characters.length > 0) return false;
    if ((c.world_setting || "").trim()) return false;
    if ((c.protagonist_profile || "").trim()) return false;
    if ((c.story_summary || "").trim()) return false;
    if (c.title !== "Новый чат" && c.title !== "Новая история") return false;
    return true;
  }

  async function cleanupUntouchedCurrentChat(nextChatId = null) {
    if (!state.currentChat || !isCurrentChatUntouched()) return;
    const staleId = state.currentChat.id;
    if (nextChatId && staleId === nextChatId) return;
    state.currentChat = null;
    if (state.currentChatId === staleId) state.currentChatId = null;
    try {
      await api(`/api/chats/${staleId}`, { method: "DELETE" });
      state.chats = state.chats.filter((ch) => ch.id !== staleId);
      renderChatList();
    } catch {
      // Игнорируем ошибку, если чат уже удалён
    }
  }

  window.addEventListener("pagehide", () => {
    if (!isChatStreaming(state.currentChat?.id) && isCurrentChatUntouched() && state.currentChat?.id) {
      fetch(`/api/chats/${state.currentChat.id}`, {
        method: "DELETE",
        credentials: "same-origin",
        keepalive: true,
      }).catch(() => {});
    }
  });

  function attachActiveStreamToDOM(chatId) {
    const stream = getActiveStream(chatId);
    if (!stream || String(state.currentChatId || "") !== String(chatId)) return;
    emptyState.classList.add("hidden");
    if (stream.regenerate) {
      const lastEl = messagesList.lastElementChild;
      if (lastEl && lastEl.classList.contains("assistant")) {
        lastEl.remove();
      }
    } else if (stream.userMsg) {
      const msgs = state.currentChat?.messages || [];
      const lastSaved = msgs[msgs.length - 1];
      const alreadySaved = Boolean(
        lastSaved &&
        lastSaved.role === "user" &&
        String(lastSaved.content || "").trim() === String(stream.userMsg.rawContent || "").trim()
      );
      if (!alreadySaved) {
        const { wrapper: userEl } = createMessageElement(stream.userMsg, false, true);
        messagesList.appendChild(userEl);
      }
    }
    const { wrapper: assistantEl, bubble: assistantBubble } = createMessageElement(
      { role: "assistant", content: "" },
      false,
      true
    );
    stream.assistantEl = assistantEl;
    stream.assistantBubble = assistantBubble;
    if (stream.assistantText) {
      renderAssistantContent(assistantEl, assistantBubble, stream.assistantText);
    } else if (stream.queuePayload) {
      renderQueueProgressCard(assistantBubble, stream.queuePayload, Boolean(stream.queueStarted));
    } else {
      renderBubbleProgress(assistantBubble, stream.statusText || "Модель обдумывает ответ…");
    }
    if (Array.isArray(stream.sources) && stream.sources.length) {
      renderSources(assistantEl, stream.sources);
    }
    messagesList.appendChild(assistantEl);
    scrollToBottom();
  }

  let composerSuggestionsDismissed = false;
  function syncComposerSuggestionsVisibility() {
    const bar = document.getElementById("composerSuggestionsBar");
    if (!bar) return;
    const isStory = Boolean(state.currentChat?.story_mode);
    const hasMessages = Boolean(messagesList && messagesList.children.length > 0);
    const hasDraft = Boolean(messageInput.value.trim() || state.composerAttachments.length);
    const busy = state.isSwitchingModel || isChatBusy(state.currentChatId);
    const show = !isStory && !hasMessages && !hasDraft && !composerSuggestionsDismissed &&
      !busy && !state.chatImageMode && !state.chatVideoMode;
    bar.classList.toggle("hidden", !show);
  }

  function getCurrentActiveModelDisplayName() {
    try {
      if (geminiStatusCache && geminiStatusCache.active && geminiStatusCache.runtime_engine !== "local") {
        return String(geminiStatusCache.effective_short || geminiStatusCache.last_used_short || geminiStatusCache.model_short || "").trim();
      }
      if (llamaLastStatus) {
        const raw = String(llamaLastStatus.active_model_name || llamaLastStatus.model_name || "").trim();
        if (raw) return raw.replace(/\.gguf$/i, "");
      }
    } catch (_) {}
    return "";
  }

  async function openDraftNewChat(focusInput = false) {
    closeMobileSidebar();
    if (!isChatStreaming(state.currentChat?.id)) {
      await cleanupUntouchedCurrentChat();
    }
    if (typeof clearComposerAttachments === "function") clearComposerAttachments(true);
    state.chatImageMode = false;
    state.chatVideoMode = false;
    state.currentChatId = null;
    state.currentChat = { id: null, title: "Новый чат", story_mode: false, messages: [] };
    state.characters = [];
    state.worldGraph = { character_edges: [], locations: [], location_edges: [] };
    composerSuggestionsDismissed = false;
    chatTitle.textContent = "Новый чат";
    chatTitle.title = "Новый чат";
    renderChatList();
    renderMessages([]);
    syncStoryUI();
    syncCurrentChatStreamingState();
    syncComposerSuggestionsVisibility();
    if (focusInput && messageInput) messageInput.focus();
  }

  async function createNewChat(isStory = false) {
    if (!isStory) {
      await openDraftNewChat(true);
      return;
    }
    closeMobileSidebar();
    if (!isChatStreaming(state.currentChat?.id)) {
      await cleanupUntouchedCurrentChat();
    }
    const chat = await api("/api/chats", {
      method: "POST",
      body: JSON.stringify({
        title: "Новая история",
        story_mode: true,
      }),
    });
    await loadChats();
    await selectChat(chat.id);
    closeMobileSidebar();
    setStoryPanelOpen(false);
    openStoryWizard();
  }

  async function selectChat(chatId) {
    if (typeof clearComposerAttachments === "function") clearComposerAttachments(true);
    if (state.currentChatId && String(state.currentChatId) !== String(chatId) && !isChatStreaming(state.currentChatId)) {
      await cleanupUntouchedCurrentChat(chatId);
    }
    const data = await api(`/api/chats/${chatId}`);
    state.currentChatId = chatId;
    state.unreadChatIds.delete(String(chatId));
    state.currentChat = data;
    state.characters = data.characters || [];
    state.worldGraph = data.world_graph || { character_edges: [], locations: [], location_edges: [] };
    chatTitle.textContent = data.title; chatTitle.title = chatTitle.textContent;
    hydratePendingImageJobs(chatId, data.pending_image_jobs);
    if (typeof hydratePendingVideoJobs === "function") hydratePendingVideoJobs(chatId, data.pending_video_jobs);
    renderChatList();
    renderMessages(data.messages || []);
    attachActiveStreamToDOM(chatId);
    syncStoryUI();
    syncCurrentChatStreamingState();
  }

  let serverClockOffsetMs = 0;
  let serverClockSynced = false;

  function syncServerClockFromResponse(res) {
    if (!res || !res.headers) return;
    let serverMs = 0;
    const xServerTime = res.headers.get("x-server-time");
    if (xServerTime) {
      const parsed = Number(xServerTime);
      if (Number.isFinite(parsed) && parsed > 1577836800000) serverMs = parsed;
    }
    if (!serverMs) {
      const dateHeader = res.headers.get("date");
      if (dateHeader) {
        const parsed = Date.parse(dateHeader);
        if (Number.isFinite(parsed) && parsed > 1577836800000) serverMs = parsed;
      }
    }
    if (!serverMs) return;
    const nextOffset = Date.now() - serverMs;
    const changedSignificantly = !serverClockSynced || Math.abs(nextOffset - serverClockOffsetMs) > 5000;
    serverClockOffsetMs = nextOffset;
    serverClockSynced = true;
    if (changedSignificantly) {
      refreshMessageTimestamps(true);
      resyncPendingJobTimers();
    }
  }

  function serverEpochSecToClientMs(epochSec) {
    const num = Number(epochSec);
    if (!Number.isFinite(num) || num <= 0) return 0;
    return Math.round(num * 1000) + serverClockOffsetMs;
  }

  function resyncPendingJobTimers() {
    if (!serverClockSynced) return;
    if (state.pendingImageJobs) {
      for (const [mId, job] of state.pendingImageJobs.entries()) {
        if (!job || !job.startedAtServerSec) continue;
        job.startedAt = serverEpochSecToClientMs(job.startedAtServerSec);
        if (String(job.chatId) === String(state.currentChatId)) {
          const timerEl = messagesList?.querySelector(
            `.message[data-msg-id="${mId}"] .msg-story-image-box .msg-img-progress-timer`
          );
          if (timerEl) timerEl.textContent = formatImageElapsed(job.startedAt);
        }
      }
    }
    if (state.pendingVideoJobs) {
      for (const [mId, job] of state.pendingVideoJobs.entries()) {
        if (!job || !job.startedAtServerSec) continue;
        job.startedAt = serverEpochSecToClientMs(job.startedAtServerSec);
        if (String(job.chatId) === String(state.currentChatId)) {
          const timerEl = messagesList?.querySelector(
            `.message[data-msg-id="${mId}"] .msg-story-video-box .msg-img-progress-timer`
          );
          if (timerEl) timerEl.textContent = formatImageElapsed(job.startedAt);
        }
      }
    }
  }

  function parseRawServerTimestampMs(isoStr) {
    if (!isoStr) return 0;
    const raw = String(isoStr).trim();
    if (!raw) return 0;
    const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw);
    const normalized = hasTz ? raw : raw.replace(" ", "T") + "Z";
    const ms = Date.parse(normalized);
    return Number.isFinite(ms) ? ms : 0;
  }

  function parseMessageTimestampMs(isoStr) {
    const rawMs = parseRawServerTimestampMs(isoStr);
    return rawMs ? rawMs + serverClockOffsetMs : 0;
  }

  function formatFullMessageDateTime(ms) {
    if (!ms) return "";
    try {
      return new Date(ms).toLocaleString("ru-RU", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return new Date(ms).toISOString().slice(0, 16).replace("T", " ");
    }
  }

  function formatMessageTimestamp(ms) {
    if (!ms) return "";
    const diffMs = Date.now() - ms;
    if (diffMs < 60 * 1000) return "только что";
    const mins = Math.floor(diffMs / (60 * 1000));
    if (mins < 60) return `${mins} мин. назад`;
    const hours = Math.floor(diffMs / (60 * 60 * 1000));
    if (hours < 24) return `${hours} ч. назад`;
    return formatFullMessageDateTime(ms);
  }

  function refreshMessageTimestamps(force = false) {
    if (!messagesList) return;
    const now = Date.now();
    messagesList.querySelectorAll(".msg-timestamp[data-msg-ts]").forEach((el) => {
      const rawMs = Number(el.dataset.msgRawTs || 0);
      const ms = rawMs ? rawMs + serverClockOffsetMs : Number(el.dataset.msgTs || 0);
      if (!ms) return;
      if (force || now - ms < 25 * 60 * 60 * 1000) {
        el.dataset.msgTs = String(ms);
        el.dateTime = new Date(ms).toISOString();
        el.title = formatFullMessageDateTime(ms);
        const nextText = formatMessageTimestamp(ms);
        if (el.textContent !== nextText) el.textContent = nextText;
      }
    });
  }

  setInterval(() => {
    if (document.hidden || !messagesList) return;
    refreshMessageTimestamps(false);
  }, 60000);

  // Синхронизируем нижний отступ ленты сообщений с фактической высотой плавающего поля ввода
  if (typeof ResizeObserver !== "undefined") {
    const chatMainEl = document.getElementById("chatMainArea");
    const composerWrapEl = document.querySelector(".composer-wrap");
    if (chatMainEl && composerWrapEl) {
      let lastInputWidth = 0;
      const updateComposerOverlayHeight = () => {
        if (!composerWrapEl.offsetHeight) return;
        const width = messageInput.clientWidth;
        if (width && width !== lastInputWidth) {
          lastInputWidth = width;
          autoResizeElement(messageInput, 170);
          updateComposerHighlight();
        }
        const inset = `${composerWrapEl.offsetHeight + 16}px`;
        if (chatMainEl.style.getPropertyValue("--composer-overlay-h") !== inset) {
          chatMainEl.style.setProperty("--composer-overlay-h", inset);
        }
        if (followComposer) scrollToBottom();
      };
      const composerRo = new ResizeObserver(updateComposerOverlayHeight);
      composerRo.observe(composerWrapEl);
      composerRo.observe(messagesContainer);
    }
  }

  if (messagesList) {
    messagesList.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "touch") return;
      if (e.target.closest("a, button, img, video, input, textarea, select")) return;
      const bubble = e.target.closest(".message-bubble");
      if (!bubble) return;
      bubble.classList.add("is-mobile-tap");
      setTimeout(() => bubble.classList.remove("is-mobile-tap"), 180);
    }, { passive: true });
  }

  function createMessageElement(msg, isLastAssistant = false, isStreaming = false) {
    const role = msg.role;
    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;
    if (msg.id) wrapper.dataset.msgId = String(msg.id);

    const headerRow = document.createElement("div");
    headerRow.className = "message-header-row";

    const roleLabel = document.createElement("div");
    roleLabel.className = "message-role";
    if (role === "user") {
      roleLabel.textContent = state.currentChat?.story_mode ? "Главная героиня" : "Вы";
    } else if (state.currentChat?.story_mode) {
      const explicitModel = (msg && typeof msg.model_name === "string" && msg.model_name.trim())
        ? msg.model_name.trim()
        : "";
      const fallbackModel = isStreaming ? getCurrentActiveModelDisplayName() : "";
      roleLabel.textContent = explicitModel
        ? `Сюжет · ${explicitModel}`
        : (fallbackModel ? `Сюжет · ${fallbackModel}` : "Сюжет");
    } else {
      const explicitModel = (msg && typeof msg.model_name === "string" && msg.model_name.trim()) ? msg.model_name.trim() : "";
      const fallbackModel = isStreaming ? getCurrentActiveModelDisplayName() : "";
      roleLabel.textContent = explicitModel || fallbackModel || "Модель";
    }

    headerRow.appendChild(roleLabel);

    if (
      role === "user" &&
      state.currentChat?.story_mode &&
      msg.message_type &&
      STORY_TYPE_BADGES[msg.message_type]
    ) {
      const typeBadge = document.createElement("span");
      typeBadge.className = `msg-type-badge type-${msg.message_type}`;
      typeBadge.textContent = STORY_TYPE_BADGES[msg.message_type];
      headerRow.appendChild(typeBadge);
    }

    if (!isStreaming && msg.id) {
      const actions = document.createElement("div");
      actions.className = "message-actions";

      if (isLastAssistant) {
        const regenBtn = document.createElement("button");
        regenBtn.type = "button";
        regenBtn.className = "msg-act-btn msg-act-icon";
        regenBtn.title = "Сгенерировать ответ заново";
        regenBtn.setAttribute("aria-label", "Заново");
        regenBtn.innerHTML =
          '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>';
        regenBtn.addEventListener("click", () => sendTurn({ regenerate: true }));
        actions.appendChild(regenBtn);
      }

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "msg-act-btn msg-act-icon";
      editBtn.title = "Редактировать сообщение";
      editBtn.setAttribute("aria-label", "Править");
      editBtn.innerHTML =
        '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>';
      editBtn.addEventListener("click", async () => {
        if (state.isStreaming) return;
        const edited = await showPromptDialog({
          title: "Редактировать сообщение",
          label: "Текст сообщения (Ctrl+Enter — сохранить)",
          value: msg.content,
          multiline: true,
          confirmText: "Сохранить",
        });
        if (edited !== null && edited.trim()) {
          await api(`/api/chats/${state.currentChatId}/messages/${msg.id}`, {
            method: "PATCH",
            body: JSON.stringify({ content: edited.trim() }),
          });
          await selectChat(state.currentChatId);
        }
      });
      if (role === "assistant" && state.currentChat?.story_mode && state.imageGenEnabled && msg.id) {
        const illBtn = document.createElement("button");
        illBtn.type = "button";
        illBtn.className = "msg-act-btn msg-act-icon";
        illBtn.title = msg.image_url ? "Перерисовать иллюстрацию сцены" : "Нарисовать иллюстрацию сцены";
        illBtn.setAttribute("aria-label", "Иллюстрировать сцену");
        illBtn.innerHTML =
          '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>';
        illBtn.addEventListener("click", async () => {
          if (state.isStreaming || !state.currentChatId) return;
          await triggerManualIllustration(state.currentChatId, msg.id, wrapper);
        });
        actions.appendChild(illBtn);
      }
      if (role === "assistant" && state.currentChat?.story_mode && state.videoGenEnabled && msg.id) {
        const animSceneBtn = document.createElement("button");
        animSceneBtn.type = "button";
        animSceneBtn.className = "msg-act-btn msg-act-icon";
        animSceneBtn.title = msg.video_url ? "Перегенерировать видео сцены" : "Анимировать сцену";
        animSceneBtn.setAttribute("aria-label", "Анимировать сцену");
        animSceneBtn.innerHTML =
          '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="6" width="15" height="12" rx="2.5"/><path d="M17 10l5-3v10l-5-3z"/></svg>';
        animSceneBtn.addEventListener("click", async () => {
          if (state.isStreaming || !state.currentChatId) return;
          await triggerManualAnimateMessage(state.currentChatId, msg.id, wrapper, { optimalScene: true });
        });
        actions.appendChild(animSceneBtn);
      }

      actions.appendChild(editBtn);

      if (!state.currentChat?.story_mode) {
        const rollbackBtn = document.createElement("button");
        rollbackBtn.type = "button";
        rollbackBtn.className = "msg-act-btn msg-act-icon danger";
        rollbackBtn.title = "Откатить (удалить это и все последующие сообщения)";
        rollbackBtn.setAttribute("aria-label", "Откатить");
        rollbackBtn.innerHTML =
          '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>';
        rollbackBtn.addEventListener("click", async () => {
          if (state.isStreaming) return;
          const okRollback = await showConfirmDialog({
            title: "Откатить до этого момента",
            message: "Это сообщение и все последующие реплики после него будут удалены.",
            confirmText: "Откатить",
            danger: true,
          });
          if (!okRollback) return;
          await api(`/api/chats/${state.currentChatId}/messages/${msg.id}`, {
            method: "DELETE",
          });
          await selectChat(state.currentChatId);
        });
        actions.appendChild(rollbackBtn);
      }

      headerRow.appendChild(actions);
    }

    const bubble = document.createElement("div");
    bubble.className = `message-bubble${isStreaming ? " streaming-cursor" : ""}`;

    wrapper.appendChild(headerRow);
    wrapper.appendChild(bubble);
    if (role === "assistant") {
      const hasTextContent = Boolean((msg.content || "").trim());
      if (hasTextContent) {
        renderAssistantContent(wrapper, bubble, msg.content);
      } else if (
        msg.image_url ||
        msg.video_url ||
        (msg.id && state.pendingImageMsgIds.has(Number(msg.id))) ||
        (msg.id && state.pendingVideoMsgIds.has(Number(msg.id)))
      ) {
        bubble.classList.add("is-image-only");
      } else if (!isStreaming) {
        bubble.innerHTML = "<p><em>Генерация была прервана до завершения.</em></p>";
      } else {
        renderAssistantContent(wrapper, bubble, msg.content);
      }
      const allowImageRender = state.currentChat?.story_mode
        ? Boolean(state.imageGenEnabled)
        : true;
      if (allowImageRender && msg.id) {
        if (state.pendingImageMsgIds.has(Number(msg.id))) {
          renderStoryImagePending(wrapper, state.currentChatId, msg.id);
        } else if (msg.image_url) {
          renderStoryImageResult(wrapper, state.currentChatId, msg.id, msg.image_url);
        }
      }
      if (msg.id) {
        if (state.pendingVideoMsgIds.has(Number(msg.id))) {
          renderStoryVideoPending(wrapper, state.currentChatId, msg.id);
        } else if (msg.video_url) {
          renderStoryVideoResult(wrapper, state.currentChatId, msg.id, msg.video_url, msg.video_prompt || "");
        }
      }
    } else {
      const rawAtts = String(msg.image_url || "")
        .split("|")
        .map((u) => u.trim())
        .filter(Boolean);
      if (rawAtts.length > 0) {
        const attRow = document.createElement("div");
        attRow.className = "msg-user-attachments";
        rawAtts.forEach((src) => {
          const img = document.createElement("img");
          img.className = "msg-user-att-thumb";
          img.src = src;
          img.alt = "Прикреплённое изображение";
          img.loading = "lazy";
          img.addEventListener("click", () => openStoryImageLightbox(src));
          attRow.appendChild(img);
        });
        bubble.appendChild(attRow);
      }
      const textWrap = document.createElement("div");
      if (state.currentChat?.story_mode && STORY_INLINE_SEGMENT_RE.test(String(msg.content || ""))) {
        STORY_INLINE_SEGMENT_RE.lastIndex = 0;
        textWrap.className = "msg-story-composite";
        textWrap.innerHTML = renderStoryHighlightedHtml(msg.content, "bubble").replace(/\n/g, "<br>");
      } else {
        STORY_INLINE_SEGMENT_RE.lastIndex = 0;
        textWrap.innerHTML = renderMarkdown(msg.content);
      }
      bubble.appendChild(textWrap);
    }

    const copyableText = String(msg.content || "").trim();
    const msgRawTsMs = parseRawServerTimestampMs(msg.created_at);
    const msgTsMs = msgRawTsMs ? msgRawTsMs + serverClockOffsetMs : 0;
    if (!isStreaming && (copyableText || msgTsMs)) {
      const footerActions = document.createElement("div");
      footerActions.className = "message-footer-actions";

      let copyBtn = null;
      if (copyableText) {
        copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "msg-copy-btn";
        copyBtn.title = "Скопировать сообщение";
        copyBtn.setAttribute("aria-label", "Скопировать сообщение");
        const COPY_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
        const CHECK_SVG = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';
        copyBtn.innerHTML = COPY_SVG;
        copyBtn.addEventListener("click", async () => {
          const raw = String(msg.content || "");
          let copied = false;
          try {
            if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
              await navigator.clipboard.writeText(raw);
              copied = true;
            }
          } catch {
            copied = false;
          }
          if (!copied) {
            try {
              const ta = document.createElement("textarea");
              ta.value = raw;
              ta.setAttribute("readonly", "");
              ta.style.position = "fixed";
              ta.style.opacity = "0";
              document.body.appendChild(ta);
              ta.select();
              copied = document.execCommand("copy");
              document.body.removeChild(ta);
            } catch {
              copied = false;
            }
          }
          if (copied) {
            copyBtn.classList.add("is-copied");
            copyBtn.title = "Скопировано";
            copyBtn.innerHTML = CHECK_SVG;
            setTimeout(() => {
              copyBtn.classList.remove("is-copied");
              copyBtn.title = "Скопировать сообщение";
              copyBtn.innerHTML = COPY_SVG;
            }, 1500);
          } else {
            showAppToast("Не удалось скопировать текст", "error");
          }
        });
      }

      let timeEl = null;
      if (msgTsMs) {
        timeEl = document.createElement("time");
        timeEl.className = "msg-timestamp";
        timeEl.dataset.msgRawTs = String(msgRawTsMs);
        timeEl.dataset.msgTs = String(msgTsMs);
        timeEl.dateTime = new Date(msgTsMs).toISOString();
        timeEl.title = formatFullMessageDateTime(msgTsMs);
        timeEl.textContent = formatMessageTimestamp(msgTsMs);
      }

      if (role === "user") {
        if (timeEl) footerActions.appendChild(timeEl);
        if (copyBtn) footerActions.appendChild(copyBtn);
      } else {
        if (copyBtn) footerActions.appendChild(copyBtn);
        if (timeEl) footerActions.appendChild(timeEl);
      }
      wrapper.appendChild(footerActions);
    }
    return { wrapper, bubble };
  }

  let messagesRenderSeq = 0;

  function renderMessages(messages) {
    const renderSeq = ++messagesRenderSeq;
    messagesList.innerHTML = "";
    const hasMessages = messages.length > 0;
    emptyState.classList.toggle("hidden", hasMessages);
    messages.forEach((m, idx) => {
      const isLastAssistant = idx === messages.length - 1 && m.role === "assistant";
      const { wrapper } = createMessageElement(m, isLastAssistant, false);
      messagesList.appendChild(wrapper);
    });
    if (typeof syncComposerSuggestionsVisibility === "function") syncComposerSuggestionsVisibility();
    scrollToBottom();
    if (!hasMessages) return;

    let userInteracted = false;
    const markUserInteracted = () => {
      userInteracted = true;
    };
    const cleanupInteractionListeners = () => {
      messagesContainer.removeEventListener("wheel", markUserInteracted);
      messagesContainer.removeEventListener("touchstart", markUserInteracted);
      messagesContainer.removeEventListener("pointerdown", markUserInteracted);
    };
    messagesContainer.addEventListener("wheel", markUserInteracted, { passive: true, once: true });
    messagesContainer.addEventListener("touchstart", markUserInteracted, { passive: true, once: true });
    messagesContainer.addEventListener("pointerdown", markUserInteracted, { passive: true, once: true });

    const pinToBottomIfActive = () => {
      if (renderSeq !== messagesRenderSeq || userInteracted) return;
      scrollToBottom();
    };

    requestAnimationFrame(() => {
      pinToBottomIfActive();
      requestAnimationFrame(pinToBottomIfActive);
    });

    // Последние сообщения с картинками грузим немедленно и докручиваем вниз после загрузки каждого <img>
    const allWrappers = messagesList.querySelectorAll(".message");
    const tailStart = Math.max(0, allWrappers.length - 3);
    allWrappers.forEach((w, i) => {
      w.querySelectorAll("img").forEach((img) => {
        if (i >= tailStart) {
          img.loading = "eager";
        }
        if (!img.complete) {
          img.addEventListener("load", pinToBottomIfActive, { once: true });
          img.addEventListener("error", pinToBottomIfActive, { once: true });
        }
      });
    });

    setTimeout(() => {
      if (renderSeq === messagesRenderSeq) {
        cleanupInteractionListeners();
      }
    }, 4000);
  }

  function isStoryAwaitingSetup() {
    return Boolean(state.currentChat?.story_mode && !isStoryConfigured(state.currentChat));
  }

  function getPendingImageJobsCount(chatId = state.currentChatId) {
    if (!chatId || !state.pendingImageJobs) return 0;
    let count = 0;
    for (const job of state.pendingImageJobs.values()) {
      if (job && String(job.chatId) === String(chatId)) count += 1;
    }
    return count;
  }

  function isCurrentChatImageGenerating() {
    return getPendingImageJobsCount(state.currentChatId) > 0;
  }

  function syncModelSwitchLockUI() {
    const awaitingSetup = isStoryAwaitingSetup();
    const imgGenCount = getPendingImageJobsCount(state.currentChatId);
    const imgGenBusy = imgGenCount > 0;
    const vidGenBusy = typeof isCurrentChatVideoGenerating === "function" && isCurrentChatVideoGenerating();
    const mediaGenBusy = Boolean(imgGenBusy || vidGenBusy);
    const busy = Boolean(state.isStreaming || state.isSwitchingModel || mediaGenBusy);
    const hasText = Boolean(messageInput && messageInput.value.trim().length > 0);
    if (imgGenBusy && state.chatVideoMode) {
      state.chatVideoMode = false;
    }
    if (vidGenBusy && state.chatImageMode) {
      state.chatImageMode = false;
    }
    if (composerForm) {
      composerForm.classList.toggle("composer-locked", awaitingSetup || mediaGenBusy);
      composerForm.classList.toggle("is-image-generating", mediaGenBusy);
    }
    if (messageInput) {
      messageInput.disabled = awaitingSetup || mediaGenBusy;
      if (awaitingSetup) {
        messageInput.placeholder = getStoryInputPlaceholder(true);
      } else if (vidGenBusy) {
        messageInput.placeholder = "Идёт генерация видео — дождитесь завершения…";
      } else if (imgGenBusy) {
        messageInput.placeholder =
          imgGenCount > 1
            ? `Идёт генерация изображений (${imgGenCount}) — дождитесь завершения…`
            : "Идёт генерация изображения — дождитесь завершения…";
      } else if (state.currentChat?.story_mode) {
        messageInput.placeholder = getStoryInputPlaceholder(false);
      } else if (state.chatImageMode && state.composerAttachments.length > 0) {
        messageInput.placeholder = "Опишите, как изменить прикреплённое изображение (I2I)…";
      } else if (state.chatImageMode) {
        messageInput.placeholder = "Опишите изображение для генерации (T2I)…";
      } else {
        messageInput.placeholder = "Напишите сообщение или /image, /video…";
      }
    }
    if (composerForm) {
      composerForm.classList.toggle("is-image-mode", Boolean(state.chatImageMode && !state.currentChat?.story_mode));
    }
    const mediaModeActive = Boolean(!state.currentChat?.story_mode && (state.chatImageMode || state.chatVideoMode));
    if (composerPlusBtn) composerPlusBtn.disabled = awaitingSetup || mediaGenBusy;
    if (chatThinkingToggle) {
      chatThinkingToggle.disabled = awaitingSetup || mediaGenBusy || mediaModeActive;
      const thinkingWrap = chatThinkingToggle.closest("label");
      if (thinkingWrap) {
        thinkingWrap.classList.toggle("is-disabled", chatThinkingToggle.disabled);
        thinkingWrap.title = mediaModeActive
          ? "Режим рассуждения недоступен при генерации фото и видео"
          : "Режим рассуждения (Thinking)";
      }
    }
    syncThinkingUI();
    if (chatImageModeBtn) {
      chatImageModeBtn.disabled = busy || awaitingSetup;
      chatImageModeBtn.classList.toggle("active", Boolean(state.chatImageMode));
      chatImageModeBtn.setAttribute("aria-pressed", state.chatImageMode ? "true" : "false");
      chatImageModeBtn.setAttribute("aria-checked", state.chatImageMode ? "true" : "false");
    }
    if (typeof syncChatVideoModeUI === "function") syncChatVideoModeUI(busy || awaitingSetup);
    if (typeof syncPlusBtnIndicator === "function") syncPlusBtnIndicator();
    if (typeof syncComposerCommandPill === "function") syncComposerCommandPill();
    syncComposerSuggestionsVisibility();
    const showImgCount = Boolean(state.chatImageMode && !state.currentChat?.story_mode);
    if (chatImageCountWrap) {
      chatImageCountWrap.classList.toggle("hidden", !showImgCount);
    }
    if ((!showImgCount || mediaGenBusy) && typeof setImageAdvPopoverOpen === "function") {
      setImageAdvPopoverOpen(false);
    }
    if (mediaGenBusy && typeof setVideoAdvPopoverOpen === "function") {
      setVideoAdvPopoverOpen(false);
    }
    if (chatImageModeBarLabel) {
      const hasRefImgs = Boolean(state.composerAttachments && state.composerAttachments.length > 0);
      chatImageModeBarLabel.textContent = hasRefImgs ? "I2I" : "T2I";
      chatImageModeBarLabel.title = hasRefImgs
        ? "Image-to-Image: изменение или стилизация прикреплённого изображения"
        : "Text-to-Image: создание изображения по тексту";
    }
    const imgControlsDisabled = busy || awaitingSetup;
    if (chatImageCountInput) {
      chatImageCountInput.disabled = imgControlsDisabled;
      if (document.activeElement !== chatImageCountInput) {
        chatImageCountInput.value = String(state.chatImageCount || 1);
      }
    }
    if (chatImageCountDecBtn) {
      chatImageCountDecBtn.disabled = imgControlsDisabled || (state.chatImageCount || 1) <= 1;
    }
    if (chatImageCountIncBtn) {
      chatImageCountIncBtn.disabled = imgControlsDisabled || (state.chatImageCount || 1) >= 8;
    }
    [
      ciResolution, ciSteps, ciCfg, ciStyle, ciDenoise, ciSampler, ciSeed, ciNegPrompt,
      ciAdvToggleBtn, document.getElementById("chatImageModeCloseBtn"),
      cvAdvToggleBtn, document.getElementById("chatVideoModeCloseBtn"),
    ].forEach((el) => {
      if (el) el.disabled = imgControlsDisabled;
    });
    const storySyntaxEl = document.getElementById("storySyntaxBar");
    if (storySyntaxEl) {
      storySyntaxEl.querySelectorAll("button").forEach((btn) => {
        btn.disabled = awaitingSetup || mediaGenBusy;
      });
    }
    const hasAtts = Boolean(!state.currentChat?.story_mode && state.composerAttachments && state.composerAttachments.length > 0);
    const canCancel = Boolean(state.isStreaming || imgGenBusy || vidGenBusy);
    if (chatAttachBtn) chatAttachBtn.disabled = busy || awaitingSetup;
    if (typeof syncComposerAttachmentPolicyUI === "function") syncComposerAttachmentPolicyUI(false);
    if (sendBtn) {
      sendBtn.classList.toggle("hidden", canCancel);
      sendBtn.disabled = busy || awaitingSetup || (!hasText && (state.chatImageMode || state.chatVideoMode || !hasAtts));
    }
    if (stopBtn) {
      stopBtn.classList.toggle("hidden", !canCancel);
      if (!canCancel) stopBtn.disabled = false;
      stopBtn.title = vidGenBusy && !state.isStreaming
        ? "Остановить генерацию видео"
        : imgGenBusy && !state.isStreaming
        ? "Остановить генерацию изображения"
        : "Остановить генерацию";
    }
    if (continueSceneBtn) continueSceneBtn.disabled = busy || awaitingSetup;
    if (composerModelsBtn) composerModelsBtn.disabled = busy || awaitingSetup;
    if (awaitingSetup || canCancel) {
      if (typeof setPlusMenuOpen === "function") setPlusMenuOpen(false);
      if (typeof setQuickModelMenuOpen === "function") setQuickModelMenuOpen(false);
      if (typeof setStorySendMenuOpen === "function") setStorySendMenuOpen(false);
    } else if (!hasText && typeof setStorySendMenuOpen === "function") {
      setStorySendMenuOpen(false);
    }
  }

  let streamProgressActive = false;
  function syncCurrentChatStreamingState() {
    const currentStream = getActiveStream(state.currentChatId);
    state.isStreaming = Boolean(currentStream);
    state.streamingChatId = currentStream ? currentStream.chatId : null;
    state.abortController = currentStream ? currentStream.controller : null;
    syncChatListIndicators();
    syncModelSwitchLockUI();

    const anyActive = state.activeStreams.size > 0;
    if (anyActive && !streamProgressActive) {
      streamProgressActive = true;
      appProgress.start();
    } else if (!anyActive && streamProgressActive) {
      streamProgressActive = false;
      appProgress.done();
    }
  }

  function setStreamingUI(active) {
    syncCurrentChatStreamingState();
  }

  function buildStoryWaitingPhrases(userText, messageType, continueScene, regenerate) {
    if (!state.currentChat?.story_mode) {
      return ["Модель обдумывает ответ…"];
    }
    const chars = Array.isArray(state.characters) ? state.characters : [];
    const alive = chars.filter((c) => c && c.is_alive !== false);
    const protag = alive.find((c) => getCharTagKey(c) === "protagonist");
    const protagLoc = (protag?.location_name || "").trim();
    const protagLocLow = protagLoc.toLowerCase();
    const npcs = alive.filter((c) => getCharTagKey(c) !== "protagonist");
    const nearby = protagLocLow
      ? npcs.filter((c) => (c.location_name || "").trim().toLowerCase() === protagLocLow)
      : [];

    const textLow = (userText || "").toLowerCase();
    // Match character mentioned by name or role keywords in user message
    let mentioned = null;
    if (textLow) {
      mentioned = npcs.find((c) => {
        const nm = (c.name || "").trim().toLowerCase();
        if (!nm) return false;
        const firstWord = nm.split(/\s+/)[0];
        const stem = firstWord.length >= 4 ? firstWord.slice(0, -1) : firstWord;
        return stem.length >= 3 && textLow.includes(stem);
      });
      if (!mentioned) {
        const roleHints = ["отец", "отцу", "отца", "папа", "мать", "маме", "мама", "муж", "мужу", "мужа", "жених", "брат", "сестра", "подруг", "друг", "король", "князь", "герцог", "босс", "директор", "начальник", "врач", "учитель", "охран"];
        const matchedHint = roleHints.find((h) => textLow.includes(h));
        if (matchedHint) {
          const hintStem = matchedHint.slice(0, 3);
          mentioned = npcs.find((c) => (`${c.role || ""} ${c.notes || ""}`).toLowerCase().includes(hintStem)) || null;
        }
      }
    }

    const activeChar = mentioned || nearby[0] || npcs[0] || null;
    const phrases = [];

    if (messageType === "director") {
      phrases.push("Сюжет перестраивается под твоё указание…");
      if (protagLoc) phrases.push(`Обстановка в «${protagLoc}» меняется…`);
      phrases.push("История принимает новый поворот…");
      return phrases;
    }

    if (regenerate) {
      if (activeChar?.name) {
        phrases.push(`${activeChar.name} реагирует иначе…`);
      }
      phrases.push("Сцена разворачивается по-другому…");
      if (protagLoc) phrases.push(`В «${protagLoc}» возникает иной поворот событий…`);
      return phrases;
    }

    if (continueScene) {
      if (activeChar?.name) {
        phrases.push(`${activeChar.name} продолжает действовать…`);
      }
      if (protagLoc) phrases.push(`События в «${protagLoc}» развиваются дальше…`);
      phrases.push("История движется вперёд…");
      return phrases;
    }

    if (activeChar?.name) {
      const actor = activeChar.name;
      if (messageType === "speech") {
        phrases.push(`${actor} обдумывает твои слова…`);
        phrases.push(`${actor} внимательно слушает и подбирает ответ…`);
      } else {
        phrases.push(`${actor} раздумывает, как отреагировать…`);
        phrases.push(`${actor} оценивает твой шаг…`);
      }
      if (nearby.length >= 2) {
        phrases.push(`${nearby[0].name} и ${nearby[1].name} обмениваются взглядами…`);
      }
      if (protagLoc) {
        phrases.push(`В «${protagLoc}» повисает напряжённая пауза…`);
      } else {
        phrases.push(`${actor} готовится ответить…`);
      }
      return phrases;
    }

    if (protagLoc) {
      phrases.push(`В «${protagLoc}» наступает напряжённая пауза…`);
      phrases.push(`События в «${protagLoc}» начинают разворачиваться…`);
      phrases.push("Мир откликается на твой шаг…");
      return phrases;
    }

    return [
      "Сюжет разворачивается…",
      "Мир откликается на твой выбор…",
      "Сцена обретает очертания…",
    ];
  }

  function renderBubbleProgress(bubbleEl, text) {
    if (!bubbleEl) return;
    const existingText = bubbleEl.querySelector(".chat-bubble-progress .app-inline-progress-text");
    if (existingText) {
      existingText.textContent = text;
      return;
    }
    bubbleEl.innerHTML = `
      <div class="chat-bubble-progress" role="status" aria-live="polite">
        <div class="app-inline-progress-head">
          <span class="app-inline-progress-dot" aria-hidden="true"></span>
          <span class="app-inline-progress-text">${escapeHtml(text)}</span>
        </div>
        <div class="app-inline-progress-track"><div class="app-inline-progress-bar"></div></div>
      </div>
    `;
  }

  function formatQueueElapsed(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function renderQueueProgressCard(bubbleEl, payload = {}, ready = false) {
    if (!bubbleEl) return;
    const pos = Math.max(1, Number(payload.position) || 1);
    const activeTask = String(payload.active_task || "").trim();
    const elapsed = formatQueueElapsed(payload.elapsed_sec || 0);
    const titleText = ready
      ? "Очередь свободна — модель готовит ответ"
      : "Модель ждёт освобождения очереди";
    const detailText = ready
      ? "Слот видеокарты получен, запускаю генерацию ответа…"
      : (activeTask
        ? `Сейчас видеокарта занята ${activeTask}. Ответ начнётся автоматически, как только очередь подойдёт.`
        : "Сейчас видеокарта занята другой задачей. Ответ начнётся автоматически, как только очередь подойдёт.");
    const pillText = ready ? "Готово" : `В очереди #${pos}`;
    const existing = bubbleEl.querySelector(".msg-queue-card");
    if (existing) {
      existing.classList.toggle("is-ready", Boolean(ready));
      const titleEl = existing.querySelector(".msg-queue-title");
      const detailEl = existing.querySelector(".msg-queue-detail");
      const pillEl = existing.querySelector(".msg-queue-pill");
      const timerEl = existing.querySelector(".msg-queue-timer");
      if (titleEl) titleEl.textContent = titleText;
      if (detailEl) detailEl.textContent = detailText;
      if (pillEl) pillEl.textContent = pillText;
      if (timerEl && !ready) timerEl.textContent = elapsed;
      return;
    }
    bubbleEl.innerHTML = `
      <div class="msg-queue-card${ready ? " is-ready" : ""}" role="status" aria-live="polite">
        <div class="msg-queue-head">
          <span class="msg-queue-title-wrap">
            <span class="msg-queue-dot" aria-hidden="true"></span>
            <span class="msg-queue-title">${escapeHtml(titleText)}</span>
          </span>
          <span class="msg-queue-meta">
            <span class="msg-queue-pill">${escapeHtml(pillText)}</span>
            <span class="msg-queue-timer">${escapeHtml(elapsed)}</span>
          </span>
        </div>
        <div class="msg-queue-detail">${escapeHtml(detailText)}</div>
        <div class="msg-queue-bar-track">
          <div class="msg-queue-bar-fill"></div>
        </div>
      </div>
    `;
  }

  function formatFriendlyStreamError(rawDetail) {
    const text = String(rawDetail || "").trim();
    const low = text.toLowerCase();
    if (low.includes("loading model") || low.includes("loading_model") || (low.includes("503") && low.includes("unavailable_error"))) {
      return "Локальная модель ещё загружается в видеопамять. Подождите несколько секунд и повторите отправку.";
    }
    if (low.includes("connecterror") || low.includes("all connection attempts failed") || low.includes("connection refused")) {
      return "Не удалось подключиться к локальной модели. Проверьте, запущен ли сервер моделей в Настройках.";
    }
    return text || "Не удалось получить ответ от модели. Попробуйте ещё раз.";
  }

  async function sendTurn({ content = "", regenerate = false, continueScene = false, forceStory = false, messageType = null } = {}) {
    const clean = content.trim();
    const pendingAtts = (!regenerate && !continueScene && !state.currentChat?.story_mode)
      ? [...(state.composerAttachments || [])]
      : [];
    if (!regenerate && !continueScene && !clean && !pendingAtts.length) return;
    if (state.isStreaming || state.isSwitchingModel) return;

    if (!state.currentChatId) {
      closeMobileSidebar();
      const chat = await api("/api/chats", {
        method: "POST",
        body: JSON.stringify({
          title: forceStory ? "Новая история" : "Новый чат",
          story_mode: forceStory,
        }),
      });
      state.currentChatId = chat.id;
      state.currentChat = { ...chat, messages: [], characters: [] };
      state.characters = [];
      await loadChats();
      syncStoryUI();
      closeMobileSidebar();
    }

    const streamChatId = String(state.currentChatId);
    const streamIsStory = Boolean(state.currentChat?.story_mode);
    emptyState.classList.add("hidden");

    let optimisticUserMsg = null;
    if (regenerate) {
      const lastEl = messagesList.lastElementChild;
      if (lastEl && lastEl.classList.contains("assistant")) {
        lastEl.remove();
      }
    } else if (!continueScene) {
      const msgType = streamIsStory ? (messageType || state.storyMessageType || "action") : "normal";
      const previewImgUrls = pendingAtts
        .filter((a) => a.kind === "image" && a.previewUrl)
        .map((a) => a.previewUrl)
        .join("|");
      const nonImgNames = pendingAtts
        .filter((a) => a.kind !== "image")
        .map((a) => a.filename);
      let displayUserText = clean || (pendingAtts.length ? "Проанализируй прикреплённые файлы." : "");
      if (nonImgNames.length) {
        const badgeLine = "Файлы: " + nonImgNames.map((n) => `\`${n}\``).join(", ");
        displayUserText = `${badgeLine}\n\n${displayUserText}`;
      }
      optimisticUserMsg = {
        role: "user",
        content: displayUserText,
        rawContent: clean,
        message_type: msgType,
        image_url: previewImgUrls,
      };
      const { wrapper: userEl } = createMessageElement(optimisticUserMsg, false, true);
      messagesList.appendChild(userEl);
      messageInput.value = "";
      autoResizeTextarea();
      if (pendingAtts.length) clearComposerAttachments(false);
    }

    const effectiveMsgType = streamIsStory ? (messageType || state.storyMessageType || "action") : "normal";
    const { wrapper: assistantEl, bubble: assistantBubble } = createMessageElement(
      { role: "assistant", content: "" },
      false,
      true
    );
    const waitPhrases = buildStoryWaitingPhrases(clean, effectiveMsgType, continueScene, regenerate);
    let waitPhraseIdx = 0;
    renderBubbleProgress(assistantBubble, waitPhrases[0]);
    messagesList.appendChild(assistantEl);
    scrollToBottom();

    const controller = new AbortController();
    const streamEntry = {
      chatId: streamChatId,
      controller,
      userMsg: optimisticUserMsg,
      regenerate: Boolean(regenerate),
      assistantText: "",
      statusText: waitPhrases[0],
      queuePayload: null,
      queueStarted: false,
      sources: null,
      hadError: false,
      assistantEl,
      assistantBubble,
      validationWarnings: null,
    };
    const isViewingStream = () => String(state.currentChatId || "") === streamChatId;
    const hasConnectedDOM = () => isViewingStream() && Boolean(streamEntry.assistantEl?.isConnected && streamEntry.assistantBubble?.isConnected);

    let waitPhraseTimer = null;
    if (waitPhrases.length > 1) {
      waitPhraseTimer = setInterval(() => {
        if (streamEntry.assistantText) {
          clearInterval(waitPhraseTimer);
          waitPhraseTimer = null;
          return;
        }
        waitPhraseIdx = (waitPhraseIdx + 1) % waitPhrases.length;
        streamEntry.statusText = waitPhrases[waitPhraseIdx];
        if (!hasConnectedDOM()) return;
        const txtEl = streamEntry.assistantBubble.querySelector(".chat-bubble-progress .app-inline-progress-text");
        if (txtEl) {
          txtEl.classList.add("is-fading");
          setTimeout(() => {
            if (!streamEntry.assistantText && txtEl.isConnected) {
              txtEl.textContent = waitPhrases[waitPhraseIdx];
              txtEl.classList.remove("is-fading");
            }
          }, 160);
        }
      }, 3200);
    }
    const stopWaitPhraseTimer = () => {
      if (waitPhraseTimer) {
        clearInterval(waitPhraseTimer);
        waitPhraseTimer = null;
      }
    };

    state.activeStreams.set(streamChatId, streamEntry);
    syncCurrentChatStreamingState();

    try {
      const response = await fetch(
        `${API_BASE}/api/chats/${streamChatId}/messages`,
        {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            content: clean,
            temperature: getEffectiveChatTemp(),
            max_tokens: getEffectiveChatMaxTokens(),
            enable_thinking: getCurrentChatThinking(),
            web_search: streamIsStory ? "off" : state.settings.webSearch,
            message_type: streamIsStory ? (messageType || state.storyMessageType || "action") : "normal",
            regenerate,
            continue_scene: continueScene,
            attachments: pendingAtts.map((a) => ({
              filename: a.filename,
              mime_type: a.mime_type,
              data_base64: a.kind === "text" ? "" : (a.data_base64 || ""),
              text_content: a.kind === "text" ? (a.text_content || "") : "",
            })),
          }),
          signal: controller.signal,
        }
      );

      if (response.status === 401) {
        showAuthScreen();
        return;
      }

      if (!response.ok || !response.body) {
        let detail = `Ошибка сервера: HTTP ${response.status}`;
        try {
          const errJson = await response.json();
          if (Array.isArray(errJson.detail)) {
            detail = errJson.detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
          } else if (errJson.detail) {
            detail = String(errJson.detail);
          }
        } catch {
          // ignore
        }
        throw new Error(detail);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let streamDone = false;

      while (!streamDone) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data:")) continue;
          const payload = JSON.parse(line.slice(5).trim());

          if (payload.type === "meta" && payload.chat_title) {
            if (isViewingStream()) {
              chatTitle.textContent = payload.chat_title;
              chatTitle.title = chatTitle.textContent;
            }
            loadChats();
          } else if (payload.type === "model_used" && payload.model_name) {
            if (streamEntry.assistantEl) {
              const rl = streamEntry.assistantEl.querySelector(".message-role");
              if (rl) {
                rl.textContent = streamIsStory
                  ? `Сюжет · ${String(payload.model_name)}`
                  : String(payload.model_name);
              }
            }
          } else if (payload.type === "queue") {
            stopWaitPhraseTimer();
            streamEntry.queuePayload = payload;
            streamEntry.queueStarted = false;
            if (!streamEntry.assistantText && hasConnectedDOM()) {
              renderQueueProgressCard(streamEntry.assistantBubble, payload, false);
              scrollToBottom();
            }
          } else if (payload.type === "status") {
            streamEntry.statusText = payload.text;
            if (!streamEntry.assistantText && hasConnectedDOM()) {
              renderBubbleProgress(streamEntry.assistantBubble, payload.text);
              scrollToBottom();
            }
          } else if (payload.type === "sources") {
            streamEntry.sources = payload.sources;
            if (hasConnectedDOM()) {
              renderSources(streamEntry.assistantEl, payload.sources);
              scrollToBottom();
            }
          } else if (payload.type === "generating") {
            if (!streamEntry.assistantText && (payload.after_queue || streamEntry.queuePayload)) {
              streamEntry.queuePayload = payload;
              streamEntry.queueStarted = true;
              if (hasConnectedDOM()) {
                renderQueueProgressCard(streamEntry.assistantBubble, payload, true);
                scrollToBottom();
              }
            }
          } else if (payload.type === "token") {
            stopWaitPhraseTimer();
            streamEntry.assistantText += payload.content;
            if (hasConnectedDOM()) {
              renderAssistantContent(streamEntry.assistantEl, streamEntry.assistantBubble, streamEntry.assistantText);
              scrollToBottom();
            }
          } else if (payload.type === "story_validation" && Array.isArray(payload.warnings) && payload.warnings.length) {
            streamEntry.validationWarnings = payload.warnings;
          } else if (payload.type === "story_update") {
            if (isViewingStream()) {
              state.characters = payload.characters || [];
              if (payload.world_graph) {
                state.worldGraph = payload.world_graph;
              }
              if (state.currentChat) {
                if (typeof payload.current_scene === "string") {
                  state.currentChat.current_scene = payload.current_scene;
                  if (currentSceneInput) currentSceneInput.value = payload.current_scene;
                }
                if (typeof payload.story_summary === "string") {
                  state.currentChat.story_summary = payload.story_summary;
                  storySummaryInput.value = payload.story_summary;
                }
                if (typeof payload.world_setting === "string") {
                  state.currentChat.world_setting = payload.world_setting;
                  worldSettingInput.value = payload.world_setting;
                }
                if (typeof payload.protagonist_profile === "string") {
                  state.currentChat.protagonist_profile = payload.protagonist_profile;
                  protagonistInput.value = payload.protagonist_profile;
                }
                scheduleAutoResizeAll();
              }
              renderCharacters(true);
              renderWorldGraphs();
            }
          } else if (payload.type === "image_pending" && payload.message_id) {
            const imgMsgId = Number(payload.message_id);
            if (state.imageGenEnabled) {
              registerPendingImageJob(streamChatId, imgMsgId, {
                mode: "story",
                stage: "queued",
                stage_label: "Подготовка очереди",
                detail: "Задача поставлена в очередь рендера ComfyUI…",
                progress: 4,
              });
              if (hasConnectedDOM()) {
                renderStoryImagePending(streamEntry.assistantEl, streamChatId, imgMsgId);
              }
              pollStoryMessageImage(streamChatId, imgMsgId);
            }
          } else if (payload.type === "error") {
            stopWaitPhraseTimer();
            streamEntry.hadError = true;
            const friendlyErr = formatFriendlyStreamError(payload.detail);
            streamEntry.assistantText += (streamEntry.assistantText ? "\n\n" : "") + `**Ошибка модели:** ${friendlyErr}`;
            if (hasConnectedDOM()) {
              renderAssistantContent(streamEntry.assistantEl, streamEntry.assistantBubble, streamEntry.assistantText);
              scrollToBottom();
            }
          } else if (payload.type === "done") {
            streamDone = true;
            break;
          }
        }
        if (streamDone) {
          reader.cancel().catch(() => {});
          break;
        }
      }
      if (!streamDone && !streamEntry.hadError) {
        streamEntry.hadError = true;
        streamEntry.assistantText += (streamEntry.assistantText ? "\n\n" : "") + "**Генерация прервана:** соединение с сервером закрылось до завершения ответа.";
        if (hasConnectedDOM()) {
          renderAssistantContent(streamEntry.assistantEl, streamEntry.assistantBubble, streamEntry.assistantText);
          scrollToBottom();
        }
      }
    } catch (err) {
      if (err.name === "AbortError") {
        if (!streamEntry.assistantText && hasConnectedDOM()) {
          streamEntry.assistantBubble.innerHTML = "<p><em>Генерация остановлена пользователем.</em></p>";
        }
      } else {
        streamEntry.hadError = true;
        const friendlyErr = formatFriendlyStreamError(err.message);
        streamEntry.assistantText += (streamEntry.assistantText ? "\n\n" : "") + `**Генерация прервана:** ${friendlyErr}`;
        if (hasConnectedDOM()) {
          renderAssistantContent(streamEntry.assistantEl, streamEntry.assistantBubble, streamEntry.assistantText);
          scrollToBottom();
        }
      }
    } finally {
      stopWaitPhraseTimer();
      if (streamEntry.assistantBubble?.isConnected) {
        streamEntry.assistantBubble.classList.remove("streaming-cursor");
      }
      state.activeStreams.delete(streamChatId);
      if (!isViewingStream()) {
        markChatUnread(streamChatId);
      }
      syncCurrentChatStreamingState();
      if (typeof loadGeminiCliStatus === "function") loadGeminiCliStatus();
      try {
        await loadChats();
      } catch {
        // ignore transient refresh error
      }
      if (isViewingStream()) {
        const fresh = await api(`/api/chats/${streamChatId}`);
        if (String(state.currentChatId || "") !== streamChatId) return;
        state.currentChat = fresh;
        state.characters = fresh.characters || [];
        state.worldGraph = fresh.world_graph || { character_edges: [], locations: [], location_edges: [] };
        hydratePendingImageJobs(streamChatId, fresh.pending_image_jobs);
        if (!streamEntry.hadError) {
          renderMessages(fresh.messages || []);
          if (Array.isArray(streamEntry.validationWarnings) && streamEntry.validationWarnings.length) {
            const warnings = streamEntry.validationWarnings;
            const lastAssistantEl = messagesList.querySelector(".message.assistant:last-of-type");
            if (lastAssistantEl) {
              const banner = document.createElement("div");
              banner.className = "story-validation-banner";
              banner.innerHTML = `
                <div class="story-validation-head">
                  <span>Валидатор сцены заметил нарушение правил</span>
                </div>
                <ul class="story-validation-list">${warnings.map((w) => `<li>${escapeHtml(w.message || "")}</li>`).join("")}</ul>
                <button type="button" class="story-validation-retry">Перегенерировать с усиленным запретом</button>
              `;
              banner.querySelector(".story-validation-retry").addEventListener("click", () => {
                banner.remove();
                const regenBtn = lastAssistantEl.querySelector(".msg-regen-btn");
                if (regenBtn) {
                  regenBtn.click();
                } else {
                  messageInput.value = "Перепиши последнюю сцену строго БЕЗ слов и действий от лица главной героини и без погибших персонажей.";
                  state.storyMessageType = "director";
                  syncStoryMessageTypeUI();
                  sendMessage();
                }
              });
              lastAssistantEl.appendChild(banner);
              scrollToBottom();
            }
          }
        }
        syncStoryUI();
      }
    }
  }

  const TEXTAREA_MAX_HEIGHTS = {
    messageInput: 170,
    chatSystemPromptInput: 160,
    worldSettingInput: 240,
    protagonistInput: 200,
    currentSceneInput: 180,
    storySummaryInput: 240,
    globalSystemPromptInput: 240,
    charNotesInput: 180,
    appDialogTextarea: 260,
    wizardExtraWishesInput: 180,
    wizardWorldInput: 240,
    wizardProtagInput: 200,
    wizardOpeningInput: 200,
    importPasteTextarea: 280,
  };

  function autoResizeElement(el, maxH) {
    if (!el || el.tagName !== "TEXTAREA") return;
    if (el.offsetParent === null && el.getBoundingClientRect().height === 0) return;
    const limit = typeof maxH === "number" ? maxH : (TEXTAREA_MAX_HEIGHTS[el.id] || 220);
    el.style.height = "auto";
    if (el.scrollHeight <= 0) return;
    const nextH = Math.min(el.scrollHeight, limit);
    el.style.height = `${nextH}px`;
    el.style.overflowY = el.scrollHeight > el.clientHeight + 1 ? "auto" : "hidden";
  }

  function autoResizeAllVisibleTextareas() {
    document.querySelectorAll("textarea").forEach((el) => autoResizeElement(el));
  }

  function scheduleAutoResizeAll() {
    requestAnimationFrame(() => autoResizeAllVisibleTextareas());
  }

  document.addEventListener("input", (e) => {
    if (e.target && e.target.tagName === "TEXTAREA") {
      autoResizeElement(e.target);
    }
  });

  document.addEventListener("focusin", (e) => {
    if (e.target && e.target.tagName === "TEXTAREA") {
      autoResizeElement(e.target);
    }
  });

  function autoResizeTextarea() {
    if (typeof syncModelSwitchLockUI === "function") syncModelSwitchLockUI();
    autoResizeElement(messageInput, 170);
    if (typeof updateComposerHighlight === "function") updateComposerHighlight();
  }

  function autoResizeWorldFields() {
    autoResizeElement(worldSettingInput, 240);
    autoResizeElement(protagonistInput, 200);
    autoResizeElement(currentSceneInput, 180);
    autoResizeElement(storySummaryInput, 240);
  }

  // Character Modal
  function syncCharModalTagUI() {
    if (!charRelField || !charTagInput) return;
    const isProtag = charTagInput.value === "protagonist";
    charRelField.classList.toggle("hidden", isProtag);
    if (charIsAliveRow) charIsAliveRow.classList.toggle("hidden", isProtag);
  }

  if (charTagInput) {
    charTagInput.addEventListener("change", syncCharModalTagUI);
  }

  function openCharacterModal(ch = null) {
    charEditId.value = ch ? ch.id : "";
    characterModalTitle.textContent = ch ? `Редактировать: ${ch.name}` : "Новый персонаж";
    charNameInput.value = ch ? ch.name : "";
    charRoleInput.value = ch ? ch.role || "" : "";
    if (charTagInput) charTagInput.value = ch ? getCharTagKey(ch) : "other";
    const rel = ch ? ch.relationship : 50;
    charRelInput.value = String(rel);
    charRelValue.textContent = String(rel);
    charMoodInput.value = ch ? ch.mood || "" : "";
    if (charLocationInput) charLocationInput.value = ch ? ch.location_name || "" : "";
    if (charPhysicalStateInput) charPhysicalStateInput.value = ch ? ch.physical_state || "" : "";
    if (charOutfitInput) charOutfitInput.value = ch ? ch.outfit || "" : "";
    if (charHairstyleInput) charHairstyleInput.value = ch ? ch.hairstyle || "" : "";
    if (charAppearanceInput) charAppearanceInput.value = ch ? ch.appearance || "" : "";
    charTraitsInput.value = ch ? (ch.traits || []).join(", ") : "";
    charNotesInput.value = ch ? ch.notes || "" : "";
    if (charIsAliveInput) charIsAliveInput.checked = ch ? ch.is_alive !== false : true;
    syncCharModalTagUI();
    characterModal.classList.remove("hidden");
    scheduleAutoResizeAll();
    snapshotModalFields(characterModal);
  }

  async function closeCharacterModal(force = false) {
    if (!force && isModalDirty(characterModal)) {
      const ok = await confirmDiscardUnsaved("В карточке персонажа есть несохранённые изменения. Закрыть без сохранения?");
      if (!ok) return;
    }
    editingWizardCharIndex = null;
    characterModal.classList.add("hidden");
    resetMobileViewport();
  }

  charRelInput.addEventListener("input", () => {
    charRelValue.textContent = charRelInput.value;
  });

  addCharacterBtn.addEventListener("click", async () => {
    if (!state.currentChatId) await createNewChat(true);
    openCharacterModal(null);
  });
  closeCharModalBtn.addEventListener("click", () => closeCharacterModal(false));
  cancelCharModalBtn.addEventListener("click", () => closeCharacterModal(false));
  characterModal.addEventListener("click", (e) => {
    if (e.target === characterModal) closeCharacterModal(false);
  });

  saveCharModalBtn.addEventListener("click", async () => {
    const name = charNameInput.value.trim();
    if (!name || !state.currentChatId) return;
    const tagVal = charTagInput ? charTagInput.value : "other";
    const payload = {
      name,
      tag: tagVal,
      role: charRoleInput.value.trim(),
      mood: charMoodInput.value.trim(),
      relationship: parseInt(charRelInput.value, 10) || 50,
      traits: charTraitsInput.value
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean),
      notes: charNotesInput.value.trim(),
      is_alive: tagVal === "protagonist" ? true : (charIsAliveInput ? charIsAliveInput.checked : true),
      location_name: charLocationInput ? charLocationInput.value.trim() : "",
      appearance: charAppearanceInput ? charAppearanceInput.value.trim() : "",
      outfit: charOutfitInput ? charOutfitInput.value.trim() : "",
      hairstyle: charHairstyleInput ? charHairstyleInput.value.trim() : "",
      physical_state: charPhysicalStateInput ? charPhysicalStateInput.value.trim() : "",
    };

    if (editingWizardCharIndex !== null && wizardGeneratedChars[editingWizardCharIndex]) {
      wizardGeneratedChars[editingWizardCharIndex] = {
        ...wizardGeneratedChars[editingWizardCharIndex],
        ...payload,
      };
      wizardGeneratedChars = sortCharactersProtagonistFirst(wizardGeneratedChars);
      renderWizardChars(wizardGeneratedChars);
      closeCharacterModal(true);
      return;
    }

    if (charEditId.value) {
      await api(`/api/chats/${state.currentChatId}/characters/${charEditId.value}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    } else {
      await api(`/api/chats/${state.currentChatId}/characters`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }
    state.characters = await api(`/api/chats/${state.currentChatId}/characters`);
    state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
    renderCharacters(true);
    renderWorldGraphs();
    closeCharacterModal(true);
  });

  // Story Panel events
  storyPanelToggleBtn.addEventListener("click", () => setStoryPanelOpen(!state.storyPanelOpen));
  closeStoryPanelBtn.addEventListener("click", () => setStoryPanelOpen(false));
  tabCharacters.addEventListener("click", () => setStoryTab("characters"));
  tabWorld.addEventListener("click", () => setStoryTab("world"));
  if (tabGraph) tabGraph.addEventListener("click", () => setStoryTab("graph"));

  if (addEdgeBtn) {
    addEdgeBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const s = edgeSourceSelect?.value?.trim();
      const t = edgeTargetSelect?.value?.trim();
      if (!s || !t || s.toLowerCase() === t.toLowerCase()) return;
      const weight = Math.max(0, Math.min(100, parseInt(edgeWeightInput?.value || "50", 10) || 50));
      const relation_label = (edgeLabelInput?.value || "").trim();
      await api(`/api/chats/${state.currentChatId}/character-edges`, {
        method: "POST",
        body: JSON.stringify({ source_name: s, target_name: t, weight, relation_label }),
      });
      if (edgeLabelInput) edgeLabelInput.value = "";
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  // v3.5.0: Плавающая адаптивная панель статуса мира (drag + прилипание к верху/бокам)
  let positionFloatingStatusBar = () => {};
  if (storyStatusBar) {
    const DOCK_KEY = "llm_status_dock_v1";
    const dockState = { dock: "right", ratio: 0.18 };
    try {
      const saved = JSON.parse(localStorage.getItem(DOCK_KEY) || "null");
      if (saved && ["top", "left", "right"].includes(saved.dock)) {
        dockState.dock = saved.dock;
        if (typeof saved.ratio === "number" && Number.isFinite(saved.ratio)) {
          dockState.ratio = Math.max(0.02, Math.min(0.95, saved.ratio));
        }
      }
    } catch (_) {}

    function getChatBounds() {
      const ref = messagesContainer || document.querySelector(".main-area");
      const r = ref ? ref.getBoundingClientRect() : null;
      if (r && r.width > 120 && r.height > 120) {
        const topbarEl = document.querySelector(".main-area > .topbar");
        const composerWrapEl = document.querySelector(".main-area > .composer-wrap");
        const topbarRect = topbarEl ? topbarEl.getBoundingClientRect() : null;
        const composerRect = composerWrapEl ? composerWrapEl.getBoundingClientRect() : null;
        const safeTop = topbarRect && topbarRect.height > 0 ? Math.max(r.top, topbarRect.bottom) : r.top;
        const safeBottom = composerRect && composerRect.height > 0 ? Math.min(r.bottom, composerRect.top) : r.bottom;
        return {
          left: r.left,
          top: safeTop,
          right: r.right,
          bottom: Math.max(safeTop + 120, safeBottom),
          width: r.width,
          height: Math.max(120, safeBottom - safeTop),
        };
      }
      return { left: 0, top: 72, right: window.innerWidth, bottom: window.innerHeight - 110, width: window.innerWidth, height: Math.max(200, window.innerHeight - 182) };
    }

    const isMobileStatus = () => window.innerWidth <= 960;

    positionFloatingStatusBar = (animate = false) => {
      if (!storyStatusBar || storyStatusBar.classList.contains("hidden")) return;
      if (isMobileStatus()) {
        storyStatusBar.setAttribute("data-dock", "top");
        storyStatusBar.classList.remove("snapping", "dragging");
        storyStatusBar.style.left = "";
        storyStatusBar.style.top = "";
        storyStatusBar.style.maxWidth = "";
        return;
      }
      const b = getChatBounds();
      const pad = 12;
      storyStatusBar.setAttribute("data-dock", dockState.dock);
      storyStatusBar.style.maxWidth = dockState.dock === "top"
        ? `${Math.max(220, Math.floor(b.width - pad * 2))}px`
        : "204px";
      if (animate) storyStatusBar.classList.add("snapping");
      else storyStatusBar.classList.remove("snapping");

      // Measure after orientation attribute is applied
      const rect = storyStatusBar.getBoundingClientRect();
      const w = rect.width || (dockState.dock === "top" ? 340 : 185);
      const h = rect.height || (dockState.dock === "top" ? 38 : 112);

      let x, y;
      if (dockState.dock === "top") {
        y = Math.max(8, b.top + pad);
        const minX = b.left + pad;
        const maxX = Math.max(minX, b.right - w - pad);
        x = minX + (maxX - minX) * dockState.ratio;
      } else if (dockState.dock === "left") {
        x = Math.max(8, b.left + pad);
        const minY = b.top + pad;
        const maxY = Math.max(minY, b.bottom - h - pad);
        y = minY + (maxY - minY) * dockState.ratio;
      } else {
        x = Math.max(8, b.right - w - pad);
        const minY = b.top + pad;
        const maxY = Math.max(minY, b.bottom - h - pad);
        y = minY + (maxY - minY) * dockState.ratio;
      }

      storyStatusBar.style.left = `${Math.round(x)}px`;
      storyStatusBar.style.top = `${Math.round(y)}px`;
      if (animate) {
        setTimeout(() => storyStatusBar.classList.remove("snapping"), 260);
      }
    };

    let dragInfo = null;
    let suppressNextClick = false;

    const startDrag = (clientX, clientY) => {
      if (isMobileStatus()) return;
      const rect = storyStatusBar.getBoundingClientRect();
      dragInfo = {
        startX: clientX,
        startY: clientY,
        offsetX: clientX - rect.left,
        offsetY: clientY - rect.top,
        moved: false,
      };
    };

    const moveDrag = (clientX, clientY) => {
      if (!dragInfo) return;
      const dx = clientX - dragInfo.startX;
      const dy = clientY - dragInfo.startY;
      if (!dragInfo.moved && Math.hypot(dx, dy) > 5) {
        dragInfo.moved = true;
        storyStatusBar.classList.remove("snapping");
        storyStatusBar.classList.add("dragging");
      }
      if (!dragInfo.moved) return;

      const b = getChatBounds();
      const nx = clientX - dragInfo.offsetX;
      const ny = clientY - dragInfo.offsetY;
      const rect = storyStatusBar.getBoundingClientRect();
      const cx = nx + rect.width / 2;
      const cy = ny + rect.height / 2;

      // Live orientation preview based on proximity to top vs left/right edges
      const distTop = Math.max(0, cy - b.top);
      const distLeft = Math.max(0, cx - b.left);
      const distRight = Math.max(0, b.right - cx);
      const previewDock = distTop < 88 && distTop <= Math.min(distLeft, distRight)
        ? "top"
        : distLeft <= distRight
          ? "left"
          : "right";
      storyStatusBar.setAttribute("data-dock", previewDock);

      const clampedX = Math.max(6, Math.min(window.innerWidth - rect.width - 6, nx));
      const clampedY = Math.max(6, Math.min(window.innerHeight - rect.height - 6, ny));
      storyStatusBar.style.left = `${Math.round(clampedX)}px`;
      storyStatusBar.style.top = `${Math.round(clampedY)}px`;
    };

    const endDrag = () => {
      if (!dragInfo) return;
      const wasMoved = dragInfo.moved;
      dragInfo = null;
      storyStatusBar.classList.remove("dragging");
      if (!wasMoved) return;

      suppressNextClick = true;
      setTimeout(() => { suppressNextClick = false; }, 120);

      const b = getChatBounds();
      const rect = storyStatusBar.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const distTop = Math.max(0, cy - b.top);
      const distLeft = Math.max(0, cx - b.left);
      const distRight = Math.max(0, b.right - cx);

      if (distTop < 110 && distTop <= Math.min(distLeft, distRight)) {
        dockState.dock = "top";
        const span = Math.max(1, b.width - rect.width - 24);
        dockState.ratio = Math.max(0, Math.min(1, (rect.left - (b.left + 12)) / span));
      } else if (distLeft <= distRight) {
        dockState.dock = "left";
        const span = Math.max(1, b.height - rect.height - 24);
        dockState.ratio = Math.max(0, Math.min(1, (rect.top - (b.top + 12)) / span));
      } else {
        dockState.dock = "right";
        const span = Math.max(1, b.height - rect.height - 24);
        dockState.ratio = Math.max(0, Math.min(1, (rect.top - (b.top + 12)) / span));
      }

      try { localStorage.setItem(DOCK_KEY, JSON.stringify(dockState)); } catch (_) {}
      positionFloatingStatusBar(true);
    };

    storyStatusBar.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      startDrag(e.clientX, e.clientY);
    });
    window.addEventListener("mousemove", (e) => moveDrag(e.clientX, e.clientY));
    window.addEventListener("mouseup", endDrag);

    storyStatusBar.addEventListener("touchstart", (e) => {
      if (!e.touches.length) return;
      startDrag(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    window.addEventListener("touchmove", (e) => {
      if (dragInfo && e.touches.length) moveDrag(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    window.addEventListener("touchend", endDrag);

    document.addEventListener("click", (e) => {
      if (!statusNearbyPopover || statusNearbyPopover.classList.contains("hidden")) return;
      const t = e.target;
      if (t && (statusNearbyPopover.contains(t) || (statusNearbyPill && statusNearbyPill.contains(t)))) {
        return;
      }
      closeNearbyPopover();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && statusNearbyPopover && !statusNearbyPopover.classList.contains("hidden")) {
        closeNearbyPopover();
      }
    });

    storyStatusBar.addEventListener("click", (e) => {
      if (suppressNextClick) return;
      const target = e.target;
      if (target && target.closest("#statusClockPill")) {
        closeNearbyPopover();
        setStoryPanelOpen(true);
        setStoryTab("graph");
        const clockCard = clockDayInput ? clockDayInput.closest(".graph-card") : null;
        setTimeout(() => {
          const scrollTarget = clockCard || clockDayInput;
          scrollTarget?.scrollIntoView({ behavior: "smooth", block: "center" });
          if (clockCard) {
            clockCard.classList.remove("clock-card-highlight");
            void clockCard.offsetWidth;
            clockCard.classList.add("clock-card-highlight");
            setTimeout(() => clockCard.classList.remove("clock-card-highlight"), 1200);
          }
        }, 120);
        return;
      }
      if (target && target.closest("#statusLocationPill")) {
        closeNearbyPopover();
        if (graphStudio) {
          graphStudio.open("locations");
        } else {
          setStoryPanelOpen(true);
          setStoryTab("graph");
        }
        return;
      }
      if (target && target.closest("#statusNearbyPill")) {
        if (window.innerWidth <= 960) {
          e.stopPropagation();
          toggleNearbyPopover();
          return;
        }
        if (graphStudio) {
          graphStudio.open("relationships");
        } else {
          setStoryPanelOpen(true);
          setStoryTab("graph");
        }
        return;
      }
      closeNearbyPopover();
      setStoryPanelOpen(true);
      setStoryTab("graph");
    });

    window.addEventListener("resize", () => {
      positionFloatingStatusBar(false);
      if (statusNearbyPopover && !statusNearbyPopover.classList.contains("hidden")) {
        if (window.innerWidth > 960) closeNearbyPopover();
        else positionNearbyPopover();
      }
    });
    if (typeof ResizeObserver === "function" && messagesContainer) {
      const ro = new ResizeObserver(() => positionFloatingStatusBar(false));
      ro.observe(messagesContainer);
    }
  }

  if (exportBackupBtn) {
    exportBackupBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const backup = await api(`/api/chats/${state.currentChatId}/export-backup`);
      const safeTitle = (state.currentChat?.title || "story").replace(/[^a-zA-Zа-яА-Я0-9_-]+/g, "_").slice(0, 40);
      const blob = new Blob([JSON.stringify(backup, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${safeTitle}_backup.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    });
  }

  if (importBackupBtn && importBackupFileInput) {
    importBackupBtn.addEventListener("click", () => importBackupFileInput.click());
    importBackupFileInput.addEventListener("change", async () => {
      const file = importBackupFileInput.files?.[0];
      importBackupFileInput.value = "";
      if (!file) return;
      try {
        const text = await file.text();
        const data = JSON.parse(text);
        const restored = await api("/api/chats/import-backup", {
          method: "POST",
          body: JSON.stringify(data),
        });
        await loadChats();
        if (restored?.id) await selectChat(restored.id);
      } catch (err) {
        await showConfirmDialog({
          title: "Ошибка восстановления бэкапа",
          message: err?.message || "Не удалось прочитать файл бэкапа (.json).",
          confirmText: "Понятно",
        });
      }
    });
  }

  async function persistClockFromInputs() {
    if (!state.currentChatId) return;
    syncClockPillsUI();
    await api(`/api/chats/${state.currentChatId}/clock`, {
      method: "PUT",
      body: JSON.stringify({
        day_number: Math.max(1, parseInt(clockDayInput?.value || "1", 10) || 1),
        weekday: (clockWeekdayInput?.value || "").trim(),
        time_of_day: (clockTodInput?.value || "").trim(),
        exact_time: (clockTimeInput?.value || "").trim(),
        weather: (clockWeatherInput?.value || "").trim(),
        season: (clockSeasonInput?.value || "").trim(),
      }),
    });
    state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
    renderWorldGraphs();
  }

  function shiftClockDay(delta) {
    const curDay = Math.max(1, parseInt(clockDayInput?.value || "1", 10) || 1);
    const nextDay = Math.max(1, curDay + delta);
    if (clockDayInput) clockDayInput.value = String(nextDay);
    if (clockWeekdayInput && nextDay !== curDay) {
      const curIdx = WEEKDAYS_RU.indexOf((clockWeekdayInput.value || "").trim().toLowerCase());
      if (curIdx >= 0) {
        clockWeekdayInput.value = WEEKDAYS_RU[(curIdx + (nextDay - curDay) + 700) % 7];
      }
    }
    persistClockFromInputs();
  }

  if (saveClockBtn) {
    saveClockBtn.addEventListener("click", persistClockFromInputs);
  }
  if (clockDayPrevBtn) {
    clockDayPrevBtn.addEventListener("click", () => shiftClockDay(-1));
  }
  if (clockDayNextBtn) {
    clockDayNextBtn.addEventListener("click", () => shiftClockDay(1));
  }
  if (clockTimeInput) {
    clockTimeInput.addEventListener("change", () => {
      const m = (clockTimeInput.value || "").match(/(\d{1,2}):(\d{2})/);
      if (m && clockTodInput) {
        clockTodInput.value = inferTimeOfDay(parseInt(m[1], 10));
      }
      persistClockFromInputs();
    });
  }
  if (clockRewindGroup) {
    clockRewindGroup.querySelectorAll("[data-minutes]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const deltaMin = parseInt(btn.dataset.minutes || "0", 10);
        const curVal = (clockTimeInput?.value || "12:00").match(/(\d{1,2}):(\d{2})/);
        const baseMin = curVal ? parseInt(curVal[1], 10) * 60 + parseInt(curVal[2], 10) : 720;
        let total = baseMin + deltaMin;
        let dayDelta = 0;
        while (total >= 1440) {
          total -= 1440;
          dayDelta += 1;
        }
        while (total < 0) {
          total += 1440;
          dayDelta -= 1;
        }
        const hh = Math.floor(total / 60);
        const mm = total % 60;
        if (clockTimeInput) {
          clockTimeInput.value = `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
        }
        if (clockTodInput) {
          clockTodInput.value = inferTimeOfDay(hh);
        }
        if (dayDelta !== 0) {
          shiftClockDay(dayDelta);
        } else {
          persistClockFromInputs();
        }
      });
    });
  }
  if (clockWeekdayPills) {
    clockWeekdayPills.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (clockWeekdayInput) clockWeekdayInput.value = btn.dataset.weekday || "";
        persistClockFromInputs();
      });
    });
  }
  if (clockTodPills) {
    const todDefaults = { утро: "08:00", день: "14:00", вечер: "20:00", ночь: "00:00" };
    clockTodPills.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tod = btn.dataset.tod || "";
        if (clockTodInput) clockTodInput.value = tod;
        if (clockTimeInput && todDefaults[tod]) {
          const m = (clockTimeInput.value || "").match(/(\d{1,2}):(\d{2})/);
          if (!m || inferTimeOfDay(parseInt(m[1], 10)) !== tod) {
            clockTimeInput.value = todDefaults[tod];
          }
        }
        persistClockFromInputs();
      });
    });
  }
  if (clockWeatherPills) {
    clockWeatherPills.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (clockWeatherInput) clockWeatherInput.value = btn.dataset.weather || "";
        persistClockFromInputs();
      });
    });
  }
  if (clockSeasonPills) {
    clockSeasonPills.querySelectorAll(".clock-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (clockSeasonInput) clockSeasonInput.value = btn.dataset.season || "";
        persistClockFromInputs();
      });
    });
  }

  if (addSecretBtn) {
    addSecretBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const fact = (secretFactInput?.value || "").trim();
      if (!fact) return;
      const known_by = [];
      const hidden_from = [];
      secretPickerState.forEach((stVal, name) => {
        if (stVal === "known") known_by.push(name);
        else if (stVal === "hidden") hidden_from.push(name);
      });
      await api(`/api/chats/${state.currentChatId}/secrets`, {
        method: "POST",
        body: JSON.stringify({ fact, known_by, hidden_from }),
      });
      if (secretFactInput) secretFactInput.value = "";
      secretPickerState.clear();
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  if (addThreadBtn) {
    addThreadBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const title = (threadTitleInput?.value || "").trim();
      if (!title) return;
      await api(`/api/chats/${state.currentChatId}/plot-threads`, {
        method: "POST",
        body: JSON.stringify({
          title,
          status: "active",
          deadline_day: (threadDeadlineInput?.value || "").trim(),
          next_beat: (threadBeatInput?.value || "").trim(),
        }),
      });
      if (threadTitleInput) threadTitleInput.value = "";
      if (threadDeadlineInput) threadDeadlineInput.value = "";
      if (threadBeatInput) threadBeatInput.value = "";
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  if (itemOwnerTypeSelect) {
    itemOwnerTypeSelect.addEventListener("change", renderItemOwnerOptions);
  }
  if (addItemBtn) {
    addItemBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const name = (itemNameInput?.value || "").trim();
      if (!name) return;
      await api(`/api/chats/${state.currentChatId}/items`, {
        method: "POST",
        body: JSON.stringify({
          name,
          owner_type: itemOwnerTypeSelect?.value || "character",
          owner_name: (itemOwnerNameSelect?.value || "").trim(),
          state: (itemStateInput?.value || "").trim(),
        }),
      });
      if (itemNameInput) itemNameInput.value = "";
      if (itemStateInput) itemStateInput.value = "";
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  // Wheel Drum Time Controls & Slider/Wheel Weather + Season + Graph Studio (v3.3.0)
  function stepClockMinutes(deltaMin) {
    const curVal = (clockTimeInput?.value || "12:00").match(/(\d{1,2}):(\d{2})/);
    const baseMin = curVal ? parseInt(curVal[1], 10) * 60 + parseInt(curVal[2], 10) : 720;
    let total = baseMin + deltaMin;
    let dayDelta = 0;
    while (total >= 1440) { total -= 1440; dayDelta += 1; }
    while (total < 0) { total += 1440; dayDelta -= 1; }
    const hh = Math.floor(total / 60);
    const mm = total % 60;
    if (clockTimeInput) {
      clockTimeInput.value = `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
    }
    if (clockTodInput) clockTodInput.value = inferTimeOfDay(hh);
    if (dayDelta !== 0) {
      shiftClockDay(dayDelta);
    } else {
      syncClockPillsUI();
    }
  }

  clockHourDrum?.addEventListener("wheel", (e) => {
    e.preventDefault();
    stepClockMinutes(e.deltaY < 0 ? 60 : -60);
  }, { passive: false });

  clockMinDrum?.addEventListener("wheel", (e) => {
    e.preventDefault();
    stepClockMinutes(e.deltaY < 0 ? 5 : -5);
  }, { passive: false });

  document.querySelectorAll(".drum-arrow").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dir = parseInt(btn.dataset.dir || "1", 10);
      stepClockMinutes(btn.dataset.drum === "hour" ? dir * 60 : dir);
    });
  });

  function applyWeatherIndex(idx) {
    const clamped = Math.max(0, Math.min(WEATHER_PRESETS.length - 1, idx));
    if (clockWeatherRange) clockWeatherRange.value = String(clamped);
    if (clockWeatherInput) clockWeatherInput.value = WEATHER_PRESETS[clamped];
    syncClockPillsUI();
  }
  clockWeatherRange?.addEventListener("input", () => applyWeatherIndex(parseInt(clockWeatherRange.value, 10) || 0));
  clockWeatherWheel?.addEventListener("wheel", (e) => {
    e.preventDefault();
    const cur = parseInt(clockWeatherRange?.value || "0", 10) || 0;
    applyWeatherIndex(cur + (e.deltaY > 0 ? 1 : -1));
  }, { passive: false });
  clockWeatherInput?.addEventListener("input", syncClockPillsUI);

  function applySeasonIndex(idx) {
    const clamped = Math.max(0, Math.min(SEASON_PRESETS.length - 1, idx));
    if (clockSeasonRange) clockSeasonRange.value = String(clamped);
    if (clockSeasonInput) clockSeasonInput.value = SEASON_PRESETS[clamped];
    syncClockPillsUI();
  }
  clockSeasonRange?.addEventListener("input", () => applySeasonIndex(parseInt(clockSeasonRange.value, 10) || 0));
  clockSeasonWheel?.addEventListener("wheel", (e) => {
    e.preventDefault();
    const cur = parseInt(clockSeasonRange?.value || "0", 10) || 0;
    applySeasonIndex(cur + (e.deltaY > 0 ? 1 : -1));
  }, { passive: false });

  const graphStudio = typeof window.createGraphStudio === "function"
    ? window.createGraphStudio({
        api,
        getChatId: () => state.currentChatId,
        getCharacters: () => state.characters,
        getWorldGraph: () => state.worldGraph,
        confirmDiscard: (msg) => confirmDiscardUnsaved(msg),
        onSaved: async (result) => {
          if (!state.currentChatId) return;
          state.characters = await api(`/api/chats/${state.currentChatId}/characters`);
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderCharacters();
          renderWorldGraphs();
          if (result && result.narrated) {
            try {
              const chatData = await api(`/api/chats/${state.currentChatId}`);
              if (chatData && Array.isArray(chatData.messages)) {
                renderMessages(chatData.messages);
                if (typeof scrollToBottom === "function") scrollToBottom(true);
                else if (messagesContainer) messagesContainer.scrollTop = messagesContainer.scrollHeight;
              }
            } catch (_) {}
          }
          if (result && result.narrativeError) {
            alert(`Изменения графа сохранены, но ИИ не смог описать их в мире: ${result.narrativeError}`);
          }
        },
      })
    : null;

  relGraphWrap?.addEventListener("click", () => graphStudio?.open("relationships"));
  locGraphWrap?.addEventListener("click", (e) => {
    // Allow direct click-to-move on a location node, or open studio when clicking background/badge
    if (e.target.closest(".graph-node.loc-clickable")) return;
    graphStudio?.open("locations");
  });

  const structureStudio = typeof window.createStructureStudio === "function"
    ? window.createStructureStudio({
        api,
        getChatId: () => state.currentChatId,
        getCharacters: () => state.characters,
        getWorldGraph: () => state.worldGraph,
        confirmDiscard: (msg) => confirmDiscardUnsaved(msg),
        onSaved: async () => {
          if (!state.currentChatId) return;
          state.characters = await api(`/api/chats/${state.currentChatId}/characters`);
          state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
          renderCharacters();
          renderWorldGraphs();
        },
      })
    : null;

  structGraphWrap?.addEventListener("click", () => structureStudio?.open());

  if (addLocBtn) {
    addLocBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const name = (newLocNameInput?.value || "").trim();
      if (!name) return;
      const description = (newLocDescInput?.value || "").trim();
      await api(`/api/chats/${state.currentChatId}/locations`, {
        method: "POST",
        body: JSON.stringify({ name, description }),
      });
      if (newLocNameInput) newLocNameInput.value = "";
      if (newLocDescInput) newLocDescInput.value = "";
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  if (addLocEdgeBtn) {
    addLocEdgeBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const f = locEdgeFromSelect?.value?.trim();
      const t = locEdgeToSelect?.value?.trim();
      if (!f || !t || f.toLowerCase() === t.toLowerCase()) return;
      const travel_note = (locEdgeNoteInput?.value || "").trim();
      await api(`/api/chats/${state.currentChatId}/location-edges`, {
        method: "POST",
        body: JSON.stringify({ from_location: f, to_location: t, travel_note }),
      });
      if (locEdgeNoteInput) locEdgeNoteInput.value = "";
      state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
      renderWorldGraphs();
    });
  }

  [worldSettingInput, protagonistInput, currentSceneInput, storySummaryInput].filter(Boolean).forEach((el) => {
    if (el) el.addEventListener("input", () => autoResizeElement(el, 220));
  });

  saveWorldBtn.addEventListener("click", async () => {
    if (!state.currentChatId) await createNewChat(true);
    const updated = await api(`/api/chats/${state.currentChatId}`, {
      method: "PATCH",
      body: JSON.stringify({
        story_mode: true,
        world_setting: worldSettingInput.value,
        protagonist_profile: protagonistInput.value,
        current_scene: currentSceneInput ? currentSceneInput.value : "",
        story_summary: storySummaryInput.value,
        turn_frequency:
          document.querySelector('input[name="turnFrequency"]:checked')?.value || "auto",
      }),
    });
    state.currentChat = { ...state.currentChat, ...updated };
    syncStoryUI();
    saveWorldBtn.textContent = "Сохранено";
    setTimeout(() => {
      saveWorldBtn.textContent = "Сохранить мир и память";
    }, 1500);
  });

  summarizeBtn.addEventListener("click", async () => {
    if (!state.currentChatId || state.isStreaming) return;
    summarizeBtn.disabled = true;
    summarizeBtn.textContent = "Сжатие…";
    try {
      const res = await api(`/api/chats/${state.currentChatId}/summarize`, { method: "POST" });
      storySummaryInput.value = res.story_summary || "";
      if (state.currentChat) state.currentChat.story_summary = res.story_summary || "";
    } finally {
      summarizeBtn.disabled = false;
      summarizeBtn.textContent = "Сжать сейчас";
    }
  });

  continueSceneBtn.addEventListener("click", () => sendTurn({ continueScene: true }));

  // Очистка нецифровых символов во всех полях 6-значных кодов
  document.querySelectorAll(".code-input").forEach((inp) => {
    inp.addEventListener("input", () => {
      const cleaned = cleanCode(inp.value);
      if (inp.value !== cleaned) inp.value = cleaned;
    });
  });

  // Автосброс ошибок полей при вводе
  [
    [authEmail, authEmailField, authEmailError],
    [regCodeInput, regCodeField, regCodeError],
    [authPassword, authPasswordField, authPasswordError],
    [authPasswordConfirm, regConfirmField, authPasswordConfirmError],
    [recoveryEmailInput, recoveryEmailField, recoveryEmailError],
    [recoveryCodeInput, recoveryCodeField, recoveryCodeError],
    [recoveryNewPassword, recoveryNewPasswordField, recoveryNewPasswordError],
    [recoveryConfirmPassword, recoveryConfirmPasswordField, recoveryConfirmPasswordError],
  ].forEach(([inp, fieldEl, errEl]) => {
    if (!inp) return;
    inp.addEventListener("input", () => setFieldError(fieldEl, errEl, ""));
  });

  // Auth listeners (с плавным экраном загрузки между окнами)
  tabLogin.addEventListener("click", async () => {
    if (state.authMode === "login") return;
    await withTransitionLoader("Переходим ко входу…", 220, async () => {
      setAuthMode("login");
    });
  });
  tabRegister.addEventListener("click", async () => {
    if (state.authMode === "register") return;
    await withTransitionLoader("Переходим к регистрации…", 220, async () => {
      setAuthMode("register");
    });
  });
  if (forgotPasswordBtn) {
    forgotPasswordBtn.addEventListener("click", async () => {
      await withTransitionLoader("Открываем восстановление пароля…", 220, async () => {
        showAuthView("recovery");
      });
    });
  }
  if (backToLoginBtn) {
    backToLoginBtn.addEventListener("click", async () => {
      await withTransitionLoader("Возвращаемся ко входу…", 220, async () => {
        showAuthView("main");
      });
    });
  }
  if (backFrom2faBtn) {
    backFrom2faBtn.addEventListener("click", async () => {
      await withTransitionLoader("Возвращаемся ко входу…", 220, async () => {
        pending2faCredentials = null;
        showAuthView("main");
      });
    });
  }
  if (login2faCodeInput) {
    login2faCodeInput.addEventListener("input", () => {
      setFieldError(login2faCodeField, login2faCodeError, "");
      if (login2faError) login2faError.classList.add("hidden");
    });
  }

  if (regSendCodeBtn) {
    regSendCodeBtn.addEventListener("click", async () => {
      authError.classList.add("hidden");
      regCodeInfo.classList.add("hidden");
      const email = authEmail.value.trim().toLowerCase();
      if (!email) {
        setFieldError(authEmailField, authEmailError, "Введите адрес электронной почты.");
        authEmail.focus();
        return;
      }
      if (!isValidEmail(email)) {
        setFieldError(authEmailField, authEmailError, "Введите корректную почту (например, name@mail.ru).");
        authEmail.focus();
        return;
      }
      setFieldError(authEmailField, authEmailError, "");
      regSendCodeBtn.disabled = true;
      regSendCodeBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/register/send-code", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        if (regCodeInfo) regCodeInfo.classList.add("hidden");
        showAppToast(formatCodeSentText(email, res), "success", 4200);
        startCooldown(regSendCodeBtn, 45, "Отправить код");
        regCodeInput.focus();
      } catch (err) {
        regSendCodeBtn.disabled = false;
        regSendCodeBtn.textContent = "Отправить код";
        authError.textContent = err.message || "Не удалось отправить код.";
        authError.classList.remove("hidden");
      }
    });
  }

  authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    clearFieldErrors([
      [authEmailField, authEmailError],
      [regCodeField, regCodeError],
      [authPasswordField, authPasswordError],
      [regConfirmField, authPasswordConfirmError],
    ]);

    const isReg = state.authMode === "register";
    const email = authEmail.value.trim().toLowerCase();
    const password = authPassword.value;
    const confirmPassword = authPasswordConfirm ? authPasswordConfirm.value : "";
    const code = cleanCode(regCodeInput ? regCodeInput.value : "");

    let hasErr = false;
    if (!email) {
      setFieldError(authEmailField, authEmailError, "Введите адрес электронной почты.");
      hasErr = true;
    } else if (!isValidEmail(email)) {
      setFieldError(authEmailField, authEmailError, "Введите корректную почту (например, name@mail.ru).");
      hasErr = true;
    }

    if (isReg && code.length !== 6) {
      setFieldError(regCodeField, regCodeError, "Введите 6-значный код, отправленный на вашу почту.");
      hasErr = true;
    }

    if (!password) {
      setFieldError(authPasswordField, authPasswordError, "Введите пароль.");
      hasErr = true;
    } else if (isReg && password.length < 6) {
      setFieldError(authPasswordField, authPasswordError, "Пароль должен содержать минимум 6 символов.");
      hasErr = true;
    }

    if (isReg) {
      if (!confirmPassword) {
        setFieldError(regConfirmField, authPasswordConfirmError, "Повторите пароль.");
        hasErr = true;
      } else if (password !== confirmPassword) {
        setFieldError(regConfirmField, authPasswordConfirmError, "Пароли не совпадают.");
        hasErr = true;
      }
      const regLegalCheck = document.getElementById("regLegalConsentCheck");
      const regLegalErr = document.getElementById("regLegalConsentError");
      if (regLegalErr) {
        regLegalErr.textContent = "";
        regLegalErr.classList.add("hidden");
      }
      if (regLegalCheck && !regLegalCheck.checked) {
        if (regLegalErr) {
          regLegalErr.textContent = "Подтвердите возраст 18+ и согласие с условиями.";
          regLegalErr.classList.remove("hidden");
        }
        hasErr = true;
      }
    }

    if (hasErr) return;

    authSubmitBtn.disabled = true;
    try {
      const endpoint = isReg ? "/api/auth/register" : "/api/auth/login";
      const payload = isReg ? { email, password, code } : { email, password };
      const loaderMsg = isReg
        ? "Создаём аккаунт…"
        : "Проверяем данные и отправляем код 2FA…";
      let data = null;
      await withTransitionLoader(loaderMsg, 320, async () => {
        data = await api(endpoint, {
          method: "POST",
          body: JSON.stringify(payload),
        });
      });

      if (!isReg && data && data.requires_2fa) {
        pending2faCredentials = { email, password };
        authPassword.value = "";
        if (login2faEmailDisplay) login2faEmailDisplay.textContent = email;
        if (login2faInfo) login2faInfo.classList.add("hidden");
        showAppToast(formatCodeSentText(email, data), "success", 4200);
        showAuthView("2fa");
        if (login2faResendBtn) startCooldown(login2faResendBtn, 45, "Отправить код повторно");
        return;
      }

      authPassword.value = "";
      if (authPasswordConfirm) authPasswordConfirm.value = "";
      if (regCodeInput) regCodeInput.value = "";
      await enterAppWithUser(data.user, isReg ? "Подготавливаем ваш аккаунт…" : "Входим в Lust & Love Master…");
    } catch (err) {
      authError.textContent = err.message || "Не удалось выполнить вход.";
      authError.classList.remove("hidden");
    } finally {
      authSubmitBtn.disabled = false;
    }
  });

  if (login2faForm) {
    login2faForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (login2faError) login2faError.classList.add("hidden");
      setFieldError(login2faCodeField, login2faCodeError, "");

      if (!pending2faCredentials) {
        showAuthView("main");
        return;
      }
      const code = cleanCode(login2faCodeInput ? login2faCodeInput.value : "");
      if (code.length !== 6) {
        setFieldError(login2faCodeField, login2faCodeError, "Введите 6-значный код с почты.");
        if (login2faCodeInput) login2faCodeInput.focus();
        return;
      }

      if (login2faVerifyBtn) login2faVerifyBtn.disabled = true;
      try {
        let data = null;
        await withTransitionLoader("Проверяем код 2FA…", 300, async () => {
          data = await api("/api/auth/login/verify-2fa", {
            method: "POST",
            body: JSON.stringify({
              email: pending2faCredentials.email,
              password: pending2faCredentials.password,
              code,
            }),
          });
        });
        pending2faCredentials = null;
        if (login2faCodeInput) login2faCodeInput.value = "";
        await enterAppWithUser(data.user, "Входим в Lust & Love Master…");
      } catch (err) {
        if (login2faError) {
          login2faError.textContent = err.message || "Неверный или просроченный код подтверждения.";
          login2faError.classList.remove("hidden");
        }
      } finally {
        if (login2faVerifyBtn) login2faVerifyBtn.disabled = false;
      }
    });
  }

  if (login2faResendBtn) {
    login2faResendBtn.addEventListener("click", async () => {
      if (!pending2faCredentials) return;
      if (login2faError) login2faError.classList.add("hidden");
      login2faResendBtn.disabled = true;
      login2faResendBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/login/resend-2fa", {
          method: "POST",
          body: JSON.stringify(pending2faCredentials),
        });
        if (login2faInfo) login2faInfo.classList.add("hidden");
        showAppToast(formatCodeSentText(pending2faCredentials.email, res), "success", 4200);
        startCooldown(login2faResendBtn, 45, "Отправить код повторно");
        if (login2faCodeInput) login2faCodeInput.focus();
      } catch (err) {
        login2faResendBtn.disabled = false;
        login2faResendBtn.textContent = "Отправить код повторно";
        if (login2faError) {
          login2faError.textContent = err.message || "Не удалось отправить код повторно.";
          login2faError.classList.remove("hidden");
        }
      }
    });
  }

  // ---------- Восстановление забытого пароля ----------
  let verifiedResetEmail = "";
  let verifiedResetCode = "";

  if (recoverySendCodeBtn) {
    recoverySendCodeBtn.addEventListener("click", async () => {
      recoveryError.classList.add("hidden");
      recoveryCodeInfo.classList.add("hidden");
      const email = recoveryEmailInput.value.trim().toLowerCase();
      if (!email) {
        setFieldError(recoveryEmailField, recoveryEmailError, "Введите почту, на которую зарегистрирован аккаунт.");
        recoveryEmailInput.focus();
        return;
      }
      if (!isValidEmail(email)) {
        setFieldError(recoveryEmailField, recoveryEmailError, "Введите корректную почту (например, name@mail.ru).");
        recoveryEmailInput.focus();
        return;
      }
      setFieldError(recoveryEmailField, recoveryEmailError, "");
      recoverySendCodeBtn.disabled = true;
      recoverySendCodeBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/reset/send-code", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        if (recoveryCodeInfo) recoveryCodeInfo.classList.add("hidden");
        showAppToast(formatCodeSentText(email, res), "success", 4200);
        recoveryCodeField.classList.remove("hidden");
        recoveryVerifyBtn.classList.remove("hidden");
        startCooldown(recoverySendCodeBtn, 45, "Отправить код");
        recoveryCodeInput.focus();
      } catch (err) {
        recoverySendCodeBtn.disabled = false;
        recoverySendCodeBtn.textContent = "Отправить код";
        recoveryError.textContent = err.message || "Не удалось отправить код.";
        recoveryError.classList.remove("hidden");
      }
    });
  }

  if (recoveryVerifyBtn) {
    recoveryVerifyBtn.addEventListener("click", async () => {
      recoveryError.classList.add("hidden");
      const email = recoveryEmailInput.value.trim().toLowerCase();
      const code = cleanCode(recoveryCodeInput.value);
      let hasErr = false;
      if (!isValidEmail(email)) {
        setFieldError(recoveryEmailField, recoveryEmailError, "Введите корректную почту.");
        hasErr = true;
      }
      if (code.length !== 6) {
        setFieldError(recoveryCodeField, recoveryCodeError, "Введите 6-значный код из письма.");
        hasErr = true;
      }
      if (hasErr) return;

      recoveryVerifyBtn.disabled = true;
      recoveryVerifyBtn.textContent = "Проверка…";
      try {
        await api("/api/auth/reset/verify-code", {
          method: "POST",
          body: JSON.stringify({ email, code }),
        });
        verifiedResetEmail = email;
        verifiedResetCode = code;
        recoveryVerifiedEmail.textContent = email;
        recoveryStep1.classList.add("hidden");
        recoveryStep2.classList.remove("hidden");
        recoveryNewPassword.value = "";
        recoveryConfirmPassword.value = "";
        recoveryNewPassword.focus();
      } catch (err) {
        recoveryError.textContent = err.message || "Неверный код подтверждения.";
        recoveryError.classList.remove("hidden");
      } finally {
        recoveryVerifyBtn.disabled = false;
        recoveryVerifyBtn.textContent = "Подтвердить код";
      }
    });
  }

  if (recoveryConfirmBtn) {
    recoveryConfirmBtn.addEventListener("click", async () => {
      recoveryError.classList.add("hidden");
      clearFieldErrors([
        [recoveryNewPasswordField, recoveryNewPasswordError],
        [recoveryConfirmPasswordField, recoveryConfirmPasswordError],
      ]);
      const nw = recoveryNewPassword.value || "";
      const conf = recoveryConfirmPassword.value || "";
      let hasErr = false;
      if (nw.length < 6) {
        setFieldError(recoveryNewPasswordField, recoveryNewPasswordError, "Новый пароль должен содержать минимум 6 символов.");
        hasErr = true;
      }
      if (!conf) {
        setFieldError(recoveryConfirmPasswordField, recoveryConfirmPasswordError, "Повторите новый пароль.");
        hasErr = true;
      } else if (nw !== conf) {
        setFieldError(recoveryConfirmPasswordField, recoveryConfirmPasswordError, "Пароли не совпадают.");
        hasErr = true;
      }
      if (hasErr) return;

      recoveryConfirmBtn.disabled = true;
      recoveryConfirmBtn.textContent = "Сохранение…";
      try {
        const data = await api("/api/auth/reset/confirm", {
          method: "POST",
          body: JSON.stringify({
            email: verifiedResetEmail,
            code: verifiedResetCode,
            new_password: nw,
          }),
        });
        verifiedResetEmail = "";
        verifiedResetCode = "";
        recoveryCodeInput.value = "";
        recoveryNewPassword.value = "";
        recoveryConfirmPassword.value = "";
        await enterAppWithUser(data.user);
      } catch (err) {
        recoveryError.textContent = err.message || "Не удалось обновить пароль.";
        recoveryError.classList.remove("hidden");
      } finally {
        recoveryConfirmBtn.disabled = false;
        recoveryConfirmBtn.textContent = "Сменить пароль и войти";
      }
    });
  }

  logoutBtn.addEventListener("click", async () => {
    const confirmed = await showConfirmDialog({
      title: "Выйти из аккаунта?",
      message:
        "Вы уверены, что хотите выйти из текущего аккаунта Lust & Love Master? При следующем входе потребуется ввести почту, пароль и 6-значный код подтверждения (2FA).",
      confirmText: "Выйти",
      cancelText: "Отмена",
      danger: true,
    });
    if (!confirmed) return;

    if (typeof closeSettings === "function") closeSettings(true);
    closeUserPopover();
    await withTransitionLoader("Выходим из аккаунта…", 420, async () => {
      if (state.abortController) state.abortController.abort();
      await api("/api/auth/logout", { method: "POST" }).catch(() => {});
      pending2faCredentials = null;
      showAuthScreen(true);
    });
  });

  // Main chat listeners
  newChatBtn.addEventListener("click", () => createNewChat(false));
  newStoryBtn.addEventListener("click", () => createNewChat(true));
  menuBtn.addEventListener("click", () => toggleMobileSidebar());
  if (closeSidebarBtn) {
    closeSidebarBtn.addEventListener("click", () => toggleMobileSidebar(false));
  }
  sidebarBackdrop.addEventListener("click", () => toggleMobileSidebar(false));
  if (storyBackdrop) {
    storyBackdrop.addEventListener("click", () => setStoryPanelOpen(false));
  }

  // Определение запуска как веб-приложения с экрана «Домой» (PWA standalone)
  function syncStandaloneMode() {
    const isIOSStandalone = window.navigator.standalone === true;
    const isStandalone = Boolean(
      isIOSStandalone ||
      (window.matchMedia && (
        window.matchMedia("(display-mode: standalone)").matches ||
        window.matchMedia("(display-mode: fullscreen)").matches
      ))
    );
    document.documentElement.classList.toggle("pwa-standalone", isStandalone);
    document.documentElement.classList.toggle("pwa-ios-standalone", isIOSStandalone);
    return isStandalone;
  }
  syncStandaloneMode();
  if (window.matchMedia) {
    try {
      const mqStandalone = window.matchMedia("(display-mode: standalone)");
      if (mqStandalone.addEventListener) {
        mqStandalone.addEventListener("change", () => {
          syncStandaloneMode();
          syncViewportHeight();
        });
      }
    } catch {
      // ignore older browsers
    }
  }

  // Адаптация высоты под экранную клавиатуру и PWA standalone (iOS Safari / Android Chrome)
  // Когда клавиатура закрыта — НЕ ограничиваем высоту через visualViewport.height (в iOS PWA
  // он меньше физического экрана), позволяя position: fixed; inset: 0 занять 100% экрана без пустой полосы снизу.
  function syncViewportHeight() {
    if (window.innerWidth <= 960) {
      const vv = window.visualViewport;
      const innerH = Math.round(window.innerHeight || 0);
      const docH = Math.round(document.documentElement.clientHeight || 0);
      const baseH = Math.max(innerH, docH);
      const vvH = vv ? Math.round(vv.height) : baseH;
      const vvTop = vv ? Math.max(0, Math.round(vv.offsetTop || 0)) : 0;
      const kbOpen = Boolean(vv && baseH > 0 && (baseH - vvH) > 120);

      const isIOSStandalone = window.navigator.standalone === true;
      const isPortrait = (innerH || 1) >= (window.innerWidth || 1);
      const scrW = Number(window.screen && window.screen.width) || 0;
      const scrH = Number(window.screen && window.screen.height) || 0;
      const physH = isPortrait ? Math.max(scrH, scrW) : Math.min(scrH, scrW);

      document.documentElement.classList.toggle("kb-open", kbOpen);
      if (kbOpen && vvH > 0) {
        document.documentElement.style.setProperty("--kb-height", `${vvH}px`);
        document.documentElement.style.setProperty("--vv-offset-top", `${vvTop}px`);
        document.documentElement.style.removeProperty("--pwa-full-height");
        document.documentElement.style.removeProperty("--mobile-vh");
      } else {
        document.documentElement.style.removeProperty("--kb-height");
        document.documentElement.style.removeProperty("--app-height");
        // v5.6.0: В iOS standalone PWA (status-bar-style=black) реальная высота webview — это innerHeight/vvH,
        // а не screen.height (иначе нижняя панель ввода уезжает за край экрана на ~54px).
        if (isIOSStandalone) {
          const visibleH = vvH > 0 ? vvH : innerH;
          document.documentElement.style.setProperty("--vv-offset-top", "0px");
          document.documentElement.style.removeProperty("--mobile-vh");
          if (visibleH > 0) {
            document.documentElement.style.setProperty("--pwa-full-height", `${visibleH}px`);
          } else {
            document.documentElement.style.removeProperty("--pwa-full-height");
          }
        } else {
          // В обычном мобильном браузере (iPhone Safari) position:fixed; inset:0 уходит под нижнюю панель Safari:
          // привязываем высоту строго к реальной видимой области visualViewport.height (или innerHeight)
          const visibleH = vvH > 0 ? vvH : innerH;
          document.documentElement.style.removeProperty("--pwa-full-height");
          if (visibleH > 0) {
            document.documentElement.style.setProperty("--mobile-vh", `${visibleH}px`);
          }
          document.documentElement.style.setProperty("--vv-offset-top", `${vvTop}px`);
        }
      }

      if (window.scrollY !== 0) {
        window.scrollTo(0, 0);
      }
      if (kbOpen && document.activeElement === messageInput) {
        requestAnimationFrame(() => {
          window.scrollTo(0, 0);
          if (followComposer) scrollToBottom();
        });
      }
    } else {
      document.documentElement.style.removeProperty("--kb-height");
      document.documentElement.style.removeProperty("--app-height");
      document.documentElement.style.removeProperty("--mobile-vh");
      document.documentElement.style.removeProperty("--vv-offset-top");
      document.documentElement.classList.remove("kb-open");
    }
  }

  function resetMobileViewport() {
    if (window.innerWidth > 960) return;
    const active = document.activeElement;
    if (active && typeof active.blur === "function" && ["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName)) {
      active.blur();
    }
    const snap = () => {
      window.scrollTo(0, 0);
      document.documentElement.scrollTop = 0;
      document.body.scrollTop = 0;
      syncViewportHeight();
    };
    snap();
    requestAnimationFrame(snap);
    setTimeout(snap, 120);
    setTimeout(snap, 320);
  }

  document.addEventListener("focusout", (e) => {
    if (window.innerWidth <= 960 && e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) {
      setTimeout(() => {
        window.scrollTo(0, 0);
        syncViewportHeight();
      }, 120);
    }
  });
  if (window.visualViewport) {
    const syncVisibleArea = () => {
      if (window.innerWidth > 960) return;
      syncViewportHeight();
      repositionOpenMobilePopovers();
    };
    window.visualViewport.addEventListener("resize", syncVisibleArea);
    window.visualViewport.addEventListener("scroll", syncVisibleArea);
  }
  window.addEventListener("resize", () => {
    syncStandaloneMode();
    syncViewportHeight();
    repositionOpenMobilePopovers();
    if (messageInput && state.currentChat?.story_mode) {
      messageInput.placeholder = getStoryInputPlaceholder(isStoryAwaitingSetup());
    }
    if (storyBackdrop) {
      storyBackdrop.classList.toggle("open", state.storyPanelOpen && window.innerWidth <= 960);
    }
    if (window.innerWidth > 960) {
      sidebar.classList.remove("open");
      sidebarBackdrop.classList.remove("open");
    }
  });
  window.addEventListener("orientationchange", () => {
    setTimeout(syncViewportHeight, 120);
    setTimeout(syncViewportHeight, 320);
  });
  window.addEventListener("pageshow", () => {
    syncStandaloneMode();
    syncViewportHeight();
  });
  // v5.6.0: Блокируем системный мультитач-зум всей страницы (особенно на iOS Safari / PWA),
  // чтобы зум двумя пальцами работал только внутри просмотрщика изображений.
  ["gesturestart", "gesturechange", "gestureend"].forEach((evName) => {
    document.addEventListener(evName, (e) => {
      e.preventDefault();
    }, { passive: false });
  });
  document.addEventListener(
    "touchmove",
    (e) => {
      if (e.touches && e.touches.length > 1) {
        e.preventDefault();
      }
    },
    { passive: false }
  );

  // Первичная синхронизация высоты при открытии на мобильном / PWA
  syncViewportHeight();
  requestAnimationFrame(syncViewportHeight);

  let slashActiveIndex = 0;

  function parseComposerSlashCommand(rawText) {
    const trimmed = String(rawText || "").trim();
    const match = trimmed.match(/^\/(image|video)(?:\s+([\s\S]*))?$/i);
    if (!match) return null;
    return {
      cmd: match[1].toLowerCase(),
      prompt: (match[2] || "").trim(),
    };
  }

  function getVisibleSlashItems() {
    if (!composerSlashMenu) return [];
    return Array.from(composerSlashMenu.querySelectorAll(".composer-slash-item:not(.hidden)"));
  }

  function setSlashMenuOpen(open) {
    if (!composerSlashMenu) return;
    composerSlashMenu.classList.toggle("hidden", !open);
    if (!open) slashActiveIndex = 0;
  }

  function highlightSlashItem(idx) {
    const items = getVisibleSlashItems();
    if (!items.length) return;
    slashActiveIndex = ((idx % items.length) + items.length) % items.length;
    items.forEach((el, i) => {
      const active = i === slashActiveIndex;
      el.classList.toggle("active", active);
      el.setAttribute("aria-selected", active ? "true" : "false");
    });
  }

  function exitComposerCommandMode() {
    if (!state.chatImageMode && !state.chatVideoMode) return;
    state.chatImageMode = false;
    state.chatVideoMode = false;
    syncComposerAttachmentPolicyUI(true);
    syncModelSwitchLockUI();
    if (messageInput) messageInput.focus();
  }

  function syncComposerCommandPill() {
    if (!composerCommandPill) return;
    const inStory = Boolean(state.currentChat?.story_mode);
    const activeMode = !inStory && state.chatImageMode
      ? "image"
      : (!inStory && state.chatVideoMode ? "video" : null);
    if (!activeMode) {
      composerCommandPill.classList.add("hidden");
      composerCommandPill.classList.remove("is-image", "is-video");
      composerCommandPill.dataset.mode = "";
      return;
    }
    if (composerCommandPill.dataset.mode !== activeMode) {
      const iconSvg = activeMode === "image"
        ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/></svg>'
        : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="6" width="15" height="12" rx="2.5"/><path d="M17 10l5-3v10l-5-3z"/></svg>';
      composerCommandPill.innerHTML = `${iconSvg}<span>/${activeMode}</span>`;
      composerCommandPill.dataset.mode = activeMode;
    }
    composerCommandPill.classList.toggle("is-image", activeMode === "image");
    composerCommandPill.classList.toggle("is-video", activeMode === "video");
    composerCommandPill.classList.remove("hidden");
  }

  if (composerCommandPill) {
    composerCommandPill.addEventListener("click", () => {
      if (state.isStreaming || state.isSwitchingModel) return;
      exitComposerCommandMode();
    });
  }

  function activateSlashMode(modeCmd) {
    const cleanCmd = String(modeCmd || "").replace(/^\//, "").toLowerCase();
    if (cleanCmd === "image") {
      state.chatImageMode = true;
      state.chatVideoMode = false;
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
      return true;
    }
    if (cleanCmd === "video") {
      if (!state.videoGenEnabled) {
        showAppToast("Включите генерацию видео в Настройки → Модели → Локальная генерация видео.", "warning");
        return false;
      }
      state.chatVideoMode = true;
      state.chatImageMode = false;
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
      return true;
    }
    return false;
  }

  function applySlashCommandSelection(cmd) {
    if (!messageInput || !cmd) return;
    setSlashMenuOpen(false);
    const ok = activateSlashMode(cmd);
    if (ok) {
      messageInput.value = "";
      autoResizeTextarea();
      messageInput.focus();
    }
  }

  function syncSlashCommandMenu() {
    if (!composerSlashMenu || !messageInput) return;
    if (state.currentChat?.story_mode || state.isStreaming || state.isSwitchingModel) {
      setSlashMenuOpen(false);
      return;
    }
    const raw = messageInput.value;
    const triggeredMatch = raw.match(/^\/(image|video)(?:\s+([\s\S]*))?$/i);
    if (triggeredMatch) {
      const cmdName = triggeredMatch[1].toLowerCase();
      const restText = triggeredMatch[2] || "";
      setSlashMenuOpen(false);
      if (activateSlashMode(cmdName)) {
        messageInput.value = restText;
        autoResizeTextarea();
        const len = messageInput.value.length;
        messageInput.setSelectionRange(len, len);
      }
      return;
    }
    if (!/^\/[a-z]*$/i.test(raw)) {
      setSlashMenuOpen(false);
      return;
    }
    const query = raw.toLowerCase();
    let visibleCount = 0;
    if (slashCmdImageItem) {
      const showImg = "/image".startsWith(query);
      slashCmdImageItem.classList.toggle("hidden", !showImg);
      if (showImg) visibleCount += 1;
    }
    if (slashCmdVideoItem) {
      const showVid = "/video".startsWith(query);
      slashCmdVideoItem.classList.toggle("hidden", !showVid);
      slashCmdVideoItem.classList.toggle("is-disabled-hint", !state.videoGenEnabled);
      if (slashCmdVideoDesc) {
        slashCmdVideoDesc.textContent = state.videoGenEnabled
          ? "Создать видео Wan (T2V или I2V)"
          : "Создать видео (выключено в Настройки → Модели)";
      }
      if (showVid) visibleCount += 1;
    }
    if (visibleCount > 0) {
      setSlashMenuOpen(true);
      highlightSlashItem(0);
    } else {
      setSlashMenuOpen(false);
    }
  }

  if (composerSlashMenu) {
    composerSlashMenu.querySelectorAll(".composer-slash-item").forEach((item) => {
      item.addEventListener("mousedown", (e) => {
        e.preventDefault();
      });
      item.addEventListener("click", () => {
        const cmd = item.dataset.slashCmd;
        applySlashCommandSelection(cmd);
      });
    });
  }

  document.addEventListener("click", (e) => {
    if (
      composerSlashMenu &&
      !composerSlashMenu.classList.contains("hidden") &&
      composerForm &&
      !composerForm.contains(e.target)
    ) {
      setSlashMenuOpen(false);
    }
  });

  function handleComposerSendTrigger() {
    if (state.isStreaming || state.isSwitchingModel || isStoryAwaitingSetup() || isCurrentChatImageGenerating()) return;
    if (state.currentChat?.story_mode) {
      const text = messageInput.value.trim();
      if (!text) {
        messageInput.focus();
        return;
      }
      setStorySendMenuOpen(false);
      sendTurn({ content: text, messageType: "normal" });
      return;
    }
    setSlashMenuOpen(false);
    const slashCmd = parseComposerSlashCommand(messageInput.value);
    if (slashCmd) {
      if (slashCmd.cmd === "image") {
        if (slashCmd.prompt) {
          sendChatImageTurn(slashCmd.prompt);
        } else {
          messageInput.value = "";
          autoResizeTextarea();
          state.chatImageMode = true;
          state.chatVideoMode = false;
          syncComposerAttachmentPolicyUI(true);
          syncModelSwitchLockUI();
          messageInput.focus();
        }
        return;
      }
      if (slashCmd.cmd === "video") {
        if (!state.videoGenEnabled) {
          showAppToast("Включите генерацию видео в Настройки → Модели → Локальная генерация видео.", "warning");
          return;
        }
        if (slashCmd.prompt) {
          sendChatVideoTurn(slashCmd.prompt);
        } else {
          messageInput.value = "";
          autoResizeTextarea();
          state.chatVideoMode = true;
          state.chatImageMode = false;
          syncComposerAttachmentPolicyUI(true);
          syncModelSwitchLockUI();
          messageInput.focus();
        }
        return;
      }
    }
    if (state.chatVideoMode) {
      sendChatVideoTurn();
      return;
    }
    if (state.chatImageMode) {
      sendChatImageTurn();
      return;
    }
    sendTurn({ content: messageInput.value });
  }

  composerForm.addEventListener("submit", (e) => {
    e.preventDefault();
    handleComposerSendTrigger();
  });

  messageInput.addEventListener("input", () => {
    autoResizeTextarea();
    syncSlashCommandMenu();
  });
  messageInput.addEventListener("scroll", () => {
    if (messageHighlightBackdrop) {
      messageHighlightBackdrop.scrollTop = messageInput.scrollTop;
      messageHighlightBackdrop.scrollLeft = messageInput.scrollLeft;
    }
  });
  messageInput.addEventListener("keydown", (e) => {
    if (
      e.key === "Backspace" &&
      !state.currentChat?.story_mode &&
      (state.chatImageMode || state.chatVideoMode) &&
      messageInput.selectionStart === 0 &&
      messageInput.selectionEnd === 0
    ) {
      e.preventDefault();
      exitComposerCommandMode();
      return;
    }
    const isTouchPrimary = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    const slashOpen = composerSlashMenu && !composerSlashMenu.classList.contains("hidden");
    if (slashOpen) {
      const items = getVisibleSlashItems();
      if (e.key === "ArrowDown") {
        e.preventDefault();
        highlightSlashItem(slashActiveIndex + 1);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        highlightSlashItem(slashActiveIndex - 1);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setSlashMenuOpen(false);
        return;
      }
      if (e.key === "Tab" && items.length) {
        e.preventDefault();
        const chosen = items[slashActiveIndex] || items[0];
        if (chosen?.dataset.slashCmd) applySlashCommandSelection(chosen.dataset.slashCmd);
        return;
      }
      if (e.key === "Enter" && !e.shiftKey && !isTouchPrimary && items.length) {
        const rawLower = messageInput.value.trim().toLowerCase();
        if (rawLower !== "/image" && rawLower !== "/video") {
          e.preventDefault();
          const chosen = items[slashActiveIndex] || items[0];
          if (chosen?.dataset.slashCmd) applySlashCommandSelection(chosen.dataset.slashCmd);
          return;
        }
      }
    }
    if (e.key === "Enter" && !e.shiftKey && !isTouchPrimary) {
      e.preventDefault();
      handleComposerSendTrigger();
    }
  });

  stopBtn.addEventListener("click", async () => {
    const activeStream = getActiveStream(state.currentChatId);
    if (activeStream?.controller) {
      activeStream.controller.abort();
      return;
    }
    if (state.abortController) {
      state.abortController.abort();
      return;
    }
    if (state.currentChatId && getPendingImageJobsCount(state.currentChatId) > 0) {
      stopBtn.disabled = true;
      for (const [jobMsgId, job] of state.pendingImageJobs.entries()) {
        if (String(job.chatId) === String(state.currentChatId)) {
          const updated = updatePendingImageJob(state.currentChatId, jobMsgId, {
            stage_label: "Отмена генерации",
            detail: "Отправляю сигнал остановки в ComfyUI…",
          });
          const wrapper = messagesList?.querySelector(`.message[data-msg-id="${jobMsgId}"]`);
          if (wrapper && updated) renderStoryImagePending(wrapper, state.currentChatId, jobMsgId, updated);
        }
      }
      try {
        await api(`/api/chats/${state.currentChatId}/cancel-image-generation`, {
          method: "POST",
          silentProgress: true,
        });
      } catch (err) {
        stopBtn.disabled = false;
        showAppToast(err?.message || "Не удалось отменить генерацию.", "error");
      }
    } else if (typeof isCurrentChatVideoGenerating === "function" && isCurrentChatVideoGenerating()) {
      stopBtn.disabled = true;
      try {
        await api(`/api/chats/${state.currentChatId}/cancel-video-generation`, {
          method: "POST",
          silentProgress: true,
        });
      } catch (err) {
        stopBtn.disabled = false;
        showAppToast(err?.message || "Не удалось отменить генерацию видео.", "error");
      }
    }
  });

  messagesList.addEventListener("click", async (e) => {
    const btn = e.target.closest(".copy-code-btn");
    if (!btn) return;
    const codeEl = btn.closest(".code-block")?.querySelector("pre code");
    if (!codeEl) return;
    try {
      await navigator.clipboard.writeText(codeEl.textContent || "");
      btn.textContent = "Скопировано!";
      setTimeout(() => {
        btn.textContent = "Копировать";
      }, 1500);
    } catch {
      btn.textContent = "Ошибка";
    }
  });

  const composerSuggestionsCloseBtn = document.getElementById("composerSuggestionsCloseBtn");
  if (composerSuggestionsCloseBtn) {
    composerSuggestionsCloseBtn.addEventListener("click", () => {
      composerSuggestionsDismissed = true;
      syncComposerSuggestionsVisibility();
    });
  }
  document.querySelectorAll(".starter-card").forEach((card) => {
    card.addEventListener("click", () => {
      const action = card.getAttribute("data-action");
      if (action === "image" || action === "video") {
        if (activateSlashMode(action)) messageInput.focus();
        return;
      }
      if (action === "attach") {
        const attachInput = document.getElementById("chatAttachInput");
        if (attachInput) attachInput.click();
        return;
      }
      const prompt = card.getAttribute("data-prompt");
      const forceStory = card.getAttribute("data-story") === "true";
      if (prompt) sendTurn({ content: prompt, forceStory });
    });
  });

  // ---------- Оформление: цветовая тема и вариант дизайна ----------
  const themeDarkCard = document.getElementById("themeDarkCard");
  const themeLightCard = document.getElementById("themeLightCard");
  const designStyleLiquidRadio = document.getElementById("designStyleLiquidRadio");
  const designStyleLegacyRadio = document.getElementById("designStyleLegacyRadio");
  const designStyleLiquidCard = document.getElementById("designStyleLiquidCard");
  const designStyleLegacyCard = document.getElementById("designStyleLegacyCard");

  function syncThemeColorMeta() {
    if (!themeColorMeta) return;
    const isLight = document.body.classList.contains("light-theme");
    const isLiquid = document.body.classList.contains("design-liquid");
    if (isLight) {
      themeColorMeta.setAttribute("content", isLiquid ? "#e9f0fa" : "#f6f7fb");
    } else {
      themeColorMeta.setAttribute("content", isLiquid ? "#050811" : "#0b0d13");
    }
  }

  function applyTheme(theme) {
    const isLight = theme === "light";
    document.body.classList.toggle("light-theme", isLight);
    localStorage.setItem("local_llm_theme", isLight ? "light" : "dark");
    syncThemeColorMeta();
    if (themeDarkCard) themeDarkCard.classList.toggle("active", !isLight);
    if (themeLightCard) themeLightCard.classList.toggle("active", isLight);
  }

  function applyDesignStyle(style) {
    const isLiquid = style !== "legacy";
    document.body.classList.toggle("design-liquid", isLiquid);
    localStorage.setItem("local_llm_design_style", isLiquid ? "liquid" : "legacy");
    syncThemeColorMeta();
    if (designStyleLiquidRadio) designStyleLiquidRadio.checked = isLiquid;
    if (designStyleLegacyRadio) designStyleLegacyRadio.checked = !isLiquid;
    if (designStyleLiquidCard) designStyleLiquidCard.classList.toggle("active", isLiquid);
    if (designStyleLegacyCard) designStyleLegacyCard.classList.toggle("active", !isLiquid);
  }

  applyTheme(localStorage.getItem("local_llm_theme") === "light" ? "light" : "dark");
  applyDesignStyle(localStorage.getItem("local_llm_design_style") === "legacy" ? "legacy" : "liquid");

  document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
  });
  document.querySelectorAll('input[name="designStyle"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) applyDesignStyle(radio.value);
    });
  });

  // ---------- Всплывающее меню профиля по клику на аватарку ----------
  const userMenuTrigger = document.getElementById("userMenuTrigger");
  const userPopover = document.getElementById("userPopover");
  const popoverLogoutBtn = document.getElementById("popoverLogoutBtn");

  function closeUserPopover() {
    if (userPopover) userPopover.classList.add("hidden");
    if (userMenuTrigger) userMenuTrigger.classList.remove("open");
  }

  const modelsStatusTrigger = document.getElementById("modelsStatusTrigger");
  const modelsStatusPopover = document.getElementById("modelsStatusPopover");

  function closeModelsStatusPopover() {
    if (modelsStatusPopover) {
      modelsStatusPopover.classList.remove("is-open");
      modelsStatusPopover.setAttribute("aria-hidden", "true");
    }
    if (modelsStatusTrigger) {
      modelsStatusTrigger.classList.remove("open");
      modelsStatusTrigger.setAttribute("aria-expanded", "false");
    }
  }

  function syncModelsStatusSummaryDots() {
    const pairs = [
      ["imageStatusDot", "modelsMiniDotImage"],
      ["videoStatusDot", "modelsMiniDotVideo"],
      ["statusDot", "modelsMiniDotLocal"],
      ["apiStatusDot", "modelsMiniDotApi"],
    ];
    for (const [srcId, dstId] of pairs) {
      const src = document.getElementById(srcId);
      const dst = document.getElementById(dstId);
      if (src && dst) dst.className = src.className;
    }
  }

  if (modelsStatusTrigger && modelsStatusPopover) {
    modelsStatusTrigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !modelsStatusPopover.classList.contains("is-open");
      if (willOpen) {
        closeUserPopover();
        if (typeof loadImageGenStatus === "function") loadImageGenStatus();
        if (typeof loadVideoGenStatus === "function") loadVideoGenStatus();
      }
      modelsStatusPopover.classList.toggle("is-open", willOpen);
      modelsStatusPopover.setAttribute("aria-hidden", willOpen ? "false" : "true");
      modelsStatusTrigger.classList.toggle("open", willOpen);
      modelsStatusTrigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    document.addEventListener("click", (e) => {
      if (!modelsStatusPopover.contains(e.target) && !modelsStatusTrigger.contains(e.target)) {
        closeModelsStatusPopover();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeModelsStatusPopover();
    });
  }

  if (userMenuTrigger && userPopover) {
    userMenuTrigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = userPopover.classList.contains("hidden");
      if (willOpen) closeModelsStatusPopover();
      userPopover.classList.toggle("hidden", !willOpen);
      userMenuTrigger.classList.toggle("open", willOpen);
    });
    document.addEventListener("click", (e) => {
      if (!userPopover.contains(e.target) && !userMenuTrigger.contains(e.target)) {
        closeUserPopover();
      }
    });
  }

  document.querySelectorAll("[data-open-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.openTab || "generation";
      closeUserPopover();
      openSettings(tab);
    });
  });

  if (popoverLogoutBtn) {
    popoverLogoutBtn.addEventListener("click", () => {
      closeUserPopover();
      if (logoutBtn) logoutBtn.click();
    });
  }

  // ---------- Единое окно настроек с вкладками ----------
  function centerSettingsNavItem(tabName, smooth = true) {
    const activeBtn = document.querySelector(`.settings-nav-item[data-settings-tab="${tabName}"]`);
    if (!activeBtn) return;
    const nav = activeBtn.closest(".settings-nav");
    if (!nav || nav.scrollWidth <= nav.clientWidth + 2) return;
    const targetLeft = activeBtn.offsetLeft - (nav.clientWidth - activeBtn.offsetWidth) / 2;
    const maxScroll = Math.max(0, nav.scrollWidth - nav.clientWidth);
    const clampedLeft = Math.max(0, Math.min(maxScroll, targetLeft));
    nav.scrollTo({ left: clampedLeft, behavior: smooth ? "smooth" : "auto" });
  }

  function switchSettingsTab(tabName) {
    document.querySelectorAll(".settings-nav-item").forEach((item) => {
      item.classList.toggle("active", item.dataset.settingsTab === tabName);
    });
    document.querySelectorAll(".settings-pane").forEach((pane) => {
      pane.classList.toggle("hidden", pane.dataset.settingsPane !== tabName);
    });
    requestAnimationFrame(() => centerSettingsNavItem(tabName, true));
    if (tabName === "models" && typeof refreshLlamaStatus === "function") {
      refreshLlamaStatus();
      if (typeof loadGeminiCliStatus === "function") loadGeminiCliStatus();
      if (typeof loadApiSecrets === "function") loadApiSecrets();
      if (typeof ensureLlamaLivePolling === "function") ensureLlamaLivePolling();
    } else if (typeof stopLlamaLivePolling === "function") {
      stopLlamaLivePolling();
    }
    if (tabName === "pc-guard" && typeof loadImageGenStatus === "function") {
      loadImageGenStatus();
    }
    if (tabName === "secrets" && typeof loadApiSecrets === "function") {
      loadApiSecrets();
    }
    if (tabName === "account" && state.user) {
      applyUserUI(state.user);
    }
  }

  document.querySelectorAll(".settings-nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchSettingsTab(btn.dataset.settingsTab));
  });

  async function loadGlobalSettings() {
    try {
      const data = await api("/api/settings/global");
      state.globalSystemPrompt = data.global_system_prompt || "";
      if (globalSystemPromptInput) {
        globalSystemPromptInput.value = state.globalSystemPrompt;
      }
    } catch {
      // ignore if offline or unauthenticated
    }
  }


  // ---------- Гибридный ИИ: прямой Gemini API, быстрый выбор и лимиты (v4.2.0) ----------
  const geminiCliEnabledToggle = document.getElementById("geminiCliEnabledToggle");
  const geminiEnableToggleLabel = geminiCliEnabledToggle ? geminiCliEnabledToggle.closest("label") : null;
  if (geminiEnableToggleLabel) {
    geminiEnableToggleLabel.addEventListener("click", (e) => e.stopPropagation());
  }
  const geminiCliModeLabel = document.getElementById("geminiCliModeLabel");
  const geminiCliInstalledPill = document.getElementById("geminiCliInstalledPill");
  const geminiCliAuthPill = document.getElementById("geminiCliAuthPill");
  const geminiCliActivePill = document.getElementById("geminiCliActivePill");
  const geminiUsageBox = document.getElementById("geminiUsageBox");
  const geminiCliErrorBox = document.getElementById("geminiCliErrorBox");
  const geminiCliFeedbackBox = document.getElementById("geminiCliFeedbackBox");
  const geminiApiKeyInput = document.getElementById("geminiApiKeyInput");
  const geminiServiceSelect = document.getElementById("geminiServiceSelect");
  const geminiModelLabelText = document.getElementById("geminiModelLabelText");
  const apiKeySetupGuideBody = document.getElementById("apiKeySetupGuideBody");
  const geminiCliModelSelect = document.getElementById("geminiCliModelSelect");
  const geminiCliProxyInput = document.getElementById("geminiCliProxyInput");
  if (geminiCliProxyInput) {
    geminiCliProxyInput.addEventListener("input", () => {
      geminiCliProxyInput.dataset.dirty = "1";
    });
  }
  const geminiCliTestBtn = document.getElementById("geminiCliTestBtn");
  const geminiCliLoadModelsBtn = document.getElementById("geminiCliLoadModelsBtn");
  const geminiCliLogoutBtn = document.getElementById("geminiCliLogoutBtn");
  const geminiCliSaveBtn = document.getElementById("geminiCliSaveBtn");
  const geminiModeServerBtn = document.getElementById("geminiModeServerBtn");
  const geminiModePersonalBtn = document.getElementById("geminiModePersonalBtn");
  const geminiServerInfoBox = document.getElementById("geminiServerInfoBox");
  const geminiServerInfoText = document.getElementById("geminiServerInfoText");
  const geminiPersonalBlock = document.getElementById("geminiPersonalBlock");
  const geminiPersonalSecretSelect = document.getElementById("geminiPersonalSecretSelect");
  const geminiOpenSecretsBtn = document.getElementById("geminiOpenSecretsBtn");
  const geminiAutoCascadeToggle = document.getElementById("geminiAutoCascadeToggle");
  const geminiAutoCascadeLabel = document.getElementById("geminiAutoCascadeLabel");
  const geminiModelAutoTag = document.getElementById("geminiModelAutoTag");
  const geminiModelField = document.getElementById("geminiModelField");

  const apiSecretServiceSelect = document.getElementById("apiSecretServiceSelect");
  const apiSecretLabelInput = document.getElementById("apiSecretLabelInput");
  const apiSecretKeyInput = document.getElementById("apiSecretKeyInput");
  const apiSecretDocsLink = document.getElementById("apiSecretDocsLink");
  const apiSecretServiceGuide = document.getElementById("apiSecretServiceGuide");
  const addApiSecretBtn = document.getElementById("addApiSecretBtn");
  const apiSecretsErrorBox = document.getElementById("apiSecretsErrorBox");
  const apiSecretsFeedbackBox = document.getElementById("apiSecretsFeedbackBox");
  const apiSecretsCountBadge = document.getElementById("apiSecretsCountBadge");
  const apiSecretsListContainer = document.getElementById("apiSecretsListContainer");

  let apiSecretsCache = [];
  let apiServicesCache = [
    { id: "gemini", name: "Google Gemini (AI Studio)", short_name: "Gemini" },
  ];
  let currentApiMode = "server";

  const composerToolbarRight = document.getElementById("composerToolbarRight");
  const quickGeminiWrap = composerModelsWrap;
  const quickGeminiBtn = composerModelsBtn;
  const quickGeminiDot = document.getElementById("quickGeminiDot");
  const quickGeminiLabel = null;
  const quickGeminiMenu = document.getElementById("quickGeminiMenu");

  let geminiStatusCache = null;
  let geminiFetchedModelsCache = null;

  function formatCompactNumber(num) {
    const n = Number(num || 0);
    if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`;
    if (n >= 1000) return `${(n / 1000).toFixed(1)}K`;
    return String(n);
  }

  let _lastShownGeminiErr = "";
  function setGeminiFeedback(text, isError = false) {
    if (geminiCliErrorBox) {
      geminiCliErrorBox.textContent = "";
      geminiCliErrorBox.classList.add("hidden");
    }
    if (geminiCliFeedbackBox) {
      geminiCliFeedbackBox.textContent = "";
      geminiCliFeedbackBox.classList.add("hidden");
    }
    if (text) {
      showAppToast(text, isError ? "error" : "success");
    }
  }

  let activeComposerModelsTab = savedPrefs.composerModelsTab || "api";

  function switchComposerModelsTab(tabName) {
    const valid = ["api", "local", "image", "video"].includes(tabName) ? tabName : "api";
    activeComposerModelsTab = valid;
    saveLocalSettings({ composerModelsTab: valid });
    if (!composerModelsMenu) return;
    composerModelsMenu.querySelectorAll("[data-cm-tab]").forEach((btn) => {
      const isAct = btn.dataset.cmTab === valid;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    composerModelsMenu.querySelectorAll("[data-cm-panel]").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.cmPanel === valid);
    });
    if (valid === "video" && typeof loadVideoGenStatus === "function") {
      loadVideoGenStatus();
    }
  }

  function setComposerModelsMenuOpen(open, tabName) {
    if (!composerModelsMenu || !composerModelsBtn) return;
    const willOpen = Boolean(open);
    if (willOpen && tabName) {
      switchComposerModelsTab(tabName);
    }
    composerModelsMenu.classList.toggle("is-open", willOpen);
    composerModelsMenu.setAttribute("aria-hidden", willOpen ? "false" : "true");
    composerModelsBtn.classList.toggle("open", willOpen);
    composerModelsBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    if (willOpen) {
      if (typeof setPlusMenuOpen === "function") setPlusMenuOpen(false);
      if (typeof setStorySendMenuOpen === "function") setStorySendMenuOpen(false);
      if (typeof closeModelsStatusPopover === "function") closeModelsStatusPopover();
      requestAnimationFrame(() => positionComposerModelsMenuMobile());
    } else {
      clearPopoverInlinePos(composerModelsMenu);
      composerModelsMenu.style.height = "";
    }
  }

  function setQuickGeminiMenuOpen(open) {
    setComposerModelsMenuOpen(open, open ? "api" : undefined);
  }

  function renderGeminiUsageInSettings(st) {
    if (!geminiUsageBox) return;
    const u = st?.usage;
    if (!u || !(st.has_api_key || st.authorized)) {
      geminiUsageBox.classList.add("hidden");
      geminiUsageBox.innerHTML = "";
      return;
    }
    geminiUsageBox.classList.remove("hidden");
    const cooldownHtml = u.cooldown_seconds > 0
      ? `<span class="gemini-usage-warn">Пауза 429: ${u.cooldown_seconds} с (автооткат)</span>`
      : (u.rate_limit_hits_today > 0
        ? `<span class="gemini-usage-warn">429 сегодня: ${u.rate_limit_hits_today}</span>`
        : `<span class="gemini-usage-ok">Лимит в норме</span>`);
    const tierBadge = u.tier === "free" ? "Free Tier" : (u.tier === "paid" ? "Платная" : "API");
    const rateUrl = u.rate_limit_url || "https://aistudio.google.com/rate-limit";

    geminiUsageBox.innerHTML = `
      <div class="gemini-usage-head">
        <span class="gemini-usage-title">Расход модели <strong>${escapeHtml(u.model || st.model)}</strong> (${escapeHtml(tierBadge)} · контекст ${escapeHtml(u.context_window || "1M")})</span>
        <a href="${escapeHtml(rateUrl)}" target="_blank" rel="noopener noreferrer" class="gemini-usage-link">Лимиты в AI Studio ↗</a>
      </div>
      <div class="gemini-usage-metrics">
        <div class="gemini-usage-stat"><span>Запросов/мин (RPM)</span><strong>${Number(u.rpm_used || 0)}</strong></div>
        <div class="gemini-usage-stat"><span>Запросов сегодня (RPD)</span><strong>${Number(u.rpd_used || 0)}</strong></div>
        <div class="gemini-usage-stat"><span>Токенов сегодня</span><strong>${formatCompactNumber(u.total_tokens_today)}</strong></div>
        <div class="gemini-usage-stat"><span>Статус квоты</span>${cooldownHtml}</div>
      </div>
      <div class="gemini-usage-note">Google API не отдаёт остаток квоты — показан ваш реальный расход (суточный сброс в 00:00 PT).</div>
    `;
  }

  let geminiPingAgeTimer = null;
  let geminiStatusPollTimer = null;

  function ensureGeminiLiveTimers(st) {
    // Фоновое обновление статуса каждые 10 с, чтобы видеть результаты 30-сек пинга в реальном времени
    const shouldPoll = Boolean(st && (st.has_api_key || st.authorized) && st.enabled);
    if (shouldPoll && !geminiStatusPollTimer) {
      geminiStatusPollTimer = setInterval(() => {
        if (!state.user) return;
        if (composerModelsMenu && composerModelsMenu.classList.contains("is-open")) return;
        if (!document.hidden && geminiStatusCache?.enabled) {
          loadGeminiCliStatus();
        }
      }, 10000);
    } else if (!shouldPoll && geminiStatusPollTimer) {
      clearInterval(geminiStatusPollTimer);
      geminiStatusPollTimer = null;
    }

    // 1-секундный тикер «пинг N с назад» только когда открыта вкладка API
    if (!geminiPingAgeTimer) {
      geminiPingAgeTimer = setInterval(() => {
        if (
          !composerModelsMenu ||
          !composerModelsMenu.classList.contains("is-open") ||
          activeComposerModelsTab !== "api" ||
          !quickGeminiMenu ||
          quickGeminiMenu.classList.contains("hidden")
        ) return;
        const nowMs = Date.now();
        quickGeminiMenu.querySelectorAll("[data-ping-ts]").forEach((el) => {
          const ts = Number(el.getAttribute("data-ping-ts") || 0);
          if (ts > 0) {
            const sec = Math.max(0, Math.floor((nowMs - ts) / 1000));
            el.textContent = `пинг ${sec} с назад`;
          }
        });
      }, 1000);
    }
  }

  function renderApiEngineStatusCard(st) {
    const apiDot = document.getElementById("apiStatusDot");
    const apiModel = document.getElementById("apiEngineModel");
    const apiSub = document.getElementById("apiEngineSub");
    const apiCard = document.getElementById("apiEngineStatus");
    if (!apiDot || !apiModel || !apiSub) return;

    if (typeof syncComposerAttachmentPolicyUI === "function") {
      setTimeout(() => syncComposerAttachmentPolicyUI(true), 0);
    }
    const hasKey = Boolean(st && (st.has_api_key || st.authorized));
    if (!hasKey) {
      apiDot.className = "status-indicator";
      apiModel.textContent = "API не задан";
      apiSub.textContent = "Настроить API";
      if (apiCard) apiCard.title = "API-ключ не задан. Нажмите, чтобы открыть настройки моделей по API.";
      if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();
      return;
    }

    if (!st.enabled) {
      apiDot.className = "status-indicator";
      apiModel.textContent = "API выкл.";
      apiSub.textContent = "Только локально";
      if (apiCard) apiCard.title = "Модели по API выключены. Нажмите, чтобы открыть настройки моделей по API.";
      if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();
      return;
    }

    const u = st.usage || {};
    const isTempLocal = st.runtime_engine === "local";
    const effModel = st.effective_model || st.model || "Gemini API";
    const modeLabel = st.api_mode === "personal" ? "Личное" : "Сервер";
    const cascadeLabel = st.auto_switch ? "Авто" : "Ручной";

    if (isTempLocal) {
      apiDot.className = "status-indicator loading";
      apiModel.textContent = effModel;
      apiSub.textContent = "Откат · Лок.";
    } else if (u.health_status === "error") {
      apiDot.className = "status-indicator error";
      apiModel.textContent = effModel;
      apiSub.textContent = `${modeLabel} · Ошибка`;
    } else if (u.health_status === "busy" || u.cooldown_seconds > 0) {
      apiDot.className = "status-indicator loading";
      apiModel.textContent = effModel;
      apiSub.textContent = `${modeLabel} · Ожидание`;
    } else {
      apiDot.className = "status-indicator online";
      apiModel.textContent = effModel;
      apiSub.textContent = `${modeLabel} · ${cascadeLabel}`;
    }

    if (apiCard) {
      apiCard.title = `Модель по API: ${effModel} (${modeLabel} API, ${cascadeLabel}) · Нажмите, чтобы открыть настройки`;
    }
    if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();
  }

  function renderQuickGeminiSwitcher(st) {
    renderApiEngineStatusCard(st);
    if (!quickGeminiMenu) return;
    ensureGeminiLiveTimers(st);

    const hasKey = Boolean(st && (st.has_api_key || st.authorized));
    if (composerToolbarRight) {
      composerToolbarRight.classList.toggle("has-quick-gemini", hasKey);
    }
    if (!hasKey) {
      if (quickGeminiDot) quickGeminiDot.className = "quick-gemini-dot idle";
      quickGeminiMenu.innerHTML = `
        <div class="cm-empty-box">
          <span>API-ключ не настроен. Подключите Gemini API для облачной генерации и автопереключения.</span>
          <button type="button" class="btn-secondary btn-compact" data-cm-open-settings="api">Настроить API →</button>
        </div>
      `;
      quickGeminiMenu.querySelector("[data-cm-open-settings='api']")?.addEventListener("click", () => {
        setComposerModelsMenuOpen(false);
        openSettingsModal("models", "geminiCliCard");
      });
      return;
    }

    const isForcedLocal = !st.enabled;
    if (isForcedLocal) {
      if (quickGeminiDot) quickGeminiDot.className = "quick-gemini-dot idle";
      quickGeminiMenu.innerHTML = `
        <div class="cm-empty-box">
          <span>LLM по API сейчас выключена (принудительный локальный режим).</span>
          <button type="button" class="btn-secondary btn-compact" data-cm-open-settings="api">Включить в настройках →</button>
        </div>
      `;
      quickGeminiMenu.querySelector("[data-cm-open-settings='api']")?.addEventListener("click", () => {
        setComposerModelsMenuOpen(false);
        openSettingsModal("models", "geminiCliCard");
      });
      return;
    }

    const u = st.usage || {};
    const isAuto = Boolean(st.auto_switch);
    const isTempLocal = st.runtime_engine === "local";
    const effModel = st.effective_model || st.model || "";
    const effShort = st.effective_short || st.model_short || "Gemini";

    if (quickGeminiDot) {
      let dotState = "idle";
      if (isTempLocal) {
        dotState = "warn";
      } else if (u.health_status === "ok") {
        dotState = "ok";
      } else if (u.health_status === "busy" || u.cooldown_seconds > 0) {
        dotState = "warn";
      } else if (u.health_status === "error") {
        dotState = "danger";
      }
      quickGeminiDot.className = `quick-gemini-dot ${dotState}`;
    }

    const baseCatalog = Array.isArray(st.model_catalog) ? st.model_catalog : [];
    const merged = [];
    const seen = new Set();
    baseCatalog.forEach((m) => {
      if (m && m.id && !seen.has(m.id)) {
        seen.add(m.id);
        merged.push(m);
      }
    });
    if (Array.isArray(geminiFetchedModelsCache)) {
      geminiFetchedModelsCache.forEach((m) => {
        if (m && m.id && !seen.has(m.id)) {
          seen.add(m.id);
          merged.push(m);
        }
      });
    }

    const svcShort = st.api_service_short || "Gemini";
    const rateUrl = u.rate_limit_url || st.api_service_rate_limit_url || "https://aistudio.google.com/rate-limit";
    const statusLine = isTempLocal
      ? `<div class="qgm-cooldown">Временный откат на локальную модель — умный пинг проверит освободившиеся модели во время игры (в простое — 0 запросов).</div>`
      : (u.cooldown_seconds > 0
        ? `<div class="qgm-cooldown">Пауза ${escapeHtml(effModel)}: ~${u.cooldown_seconds} с</div>`
        : "");

    const nowMs = Date.now();
    const itemsHtml = merged.map((m) => {
      const isActiveRow = !isTempLocal && (isAuto ? m.id === effModel : m.id === st.model);
      const hs = m.health_status || "unknown";
      const hl = m.health_label || "Ожидает пинга";
      const dotCls = hs === "ok" ? "ok" : (hs === "busy" ? "busy" : (hs === "error" ? "error" : "unknown"));
      const disabledAttr = isAuto ? "disabled" : "";
      const lockedCls = isAuto ? "qgm-item-locked" : "";
      const hasPing = typeof m.checked_ago_seconds === "number";
      const pingTsMs = hasPing ? Math.max(1, nowMs - m.checked_ago_seconds * 1000) : 0;
      const pingHtml = hasPing
        ? ` · <span class="qgm-ping-age" data-ping-ts="${pingTsMs}">пинг ${m.checked_ago_seconds} с назад</span>`
        : "";
      return `
        <button type="button" class="quick-model-item qgm-item ${isActiveRow ? "active" : ""} ${lockedCls}" data-gemini-model="${escapeHtml(m.id)}" ${disabledAttr}>
          <span class="qgm-item-main">
            <span class="qgm-item-row">
              <span class="qgm-health-dot ${dotCls}" title="${escapeHtml(hl)}" aria-hidden="true"></span>
              <span class="qgm-item-name">${escapeHtml(m.id)}</span>
            </span>
            <span class="qgm-item-hint"><span class="qgm-health-lbl ${dotCls}">${escapeHtml(hl)}</span>${pingHtml}</span>
          </span>
          <span class="qgm-check" aria-hidden="true">${isActiveRow ? "✓" : ""}</span>
        </button>
      `;
    }).join("");

    quickGeminiMenu.innerHTML = `
      <div class="qgm-head">
        <span class="qgm-head-title">Логика · ${escapeHtml(svcShort)} API</span>
        <div class="qgm-head-actions">
          <button type="button" class="qgm-probe-btn" id="qgmProbeBtn" title="Проверить все модели вручную (в игре умный пинг проверяет только 503-модели выше текущей раз в 60 с; в простое — 0 запросов)">Проверить</button>
          <a href="${escapeHtml(rateUrl)}" target="_blank" rel="noopener noreferrer" class="qgm-head-link">Лимиты ↗</a>
        </div>
      </div>
      <div class="qgm-auto-row">
        <div class="qgm-auto-info">
          <span class="qgm-auto-title">Автопереключение</span>
          <span class="qgm-auto-sub">${isAuto ? "От лучшей к локальной и назад" : "Ручной выбор модели"}</span>
        </div>
        <label class="qgm-toggle" title="Включить или выключить автоматическое переключение моделей">
          <input type="checkbox" id="qgmAutoSwitchToggle" ${isAuto ? "checked" : ""} />
          <span class="qgm-toggle-slider" aria-hidden="true"></span>
        </label>
      </div>
      <div class="qgm-telemetry">
        <div class="qgm-stat"><span>RPM</span><strong>${Number(u.rpm_used || 0)}</strong></div>
        <div class="qgm-stat"><span>RPD</span><strong>${Number(u.rpd_used || 0)}</strong></div>
        <div class="qgm-stat"><span>Токены</span><strong>${formatCompactNumber(u.total_tokens_today)}</strong></div>
        <div class="qgm-stat"><span>Контекст</span><strong>${escapeHtml(u.context_window || "1M")}</strong></div>
      </div>
      ${statusLine}
      <div class="qgm-list">${itemsHtml}</div>
      <div class="qgm-footer">
        <button type="button" class="qgm-foot-btn" id="qgmLocalFallbackBtn">Только локально</button>
        <button type="button" class="qgm-foot-btn" id="qgmOpenSettingsBtn">Настройки</button>
      </div>
    `;

    const autoToggle = quickGeminiMenu.querySelector("#qgmAutoSwitchToggle");
    if (autoToggle) {
      autoToggle.addEventListener("change", async () => {
        const wantAuto = Boolean(autoToggle.checked);
        try {
          const updated = await api("/api/gemini-cli/settings", {
            method: "PATCH",
            body: JSON.stringify({ auto_switch: wantAuto }),
          });
          renderGeminiCliStatus(updated);
          if (typeof showQuickModelToast === "function") {
            showQuickModelToast(wantAuto ? "Автопереключение моделей включено" : "Ручной выбор модели Gemini включён");
          }
        } catch (err) {
          autoToggle.checked = !wantAuto;
          if (typeof showQuickModelToast === "function") {
            showQuickModelToast(err.message || "Не удалось изменить режим", true);
          }
        }
      });
    }

    const probeBtn = quickGeminiMenu.querySelector("#qgmProbeBtn");
    if (probeBtn) {
      probeBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        probeBtn.disabled = true;
        probeBtn.textContent = "Пинг…";
        try {
          const updated = await api("/api/gemini-cli/probe", { method: "POST" });
          renderGeminiCliStatus(updated);
        } catch (err) {
          if (typeof showQuickModelToast === "function") {
            showQuickModelToast(err.message || "Не удалось проверить доступность моделей", true);
          }
        } finally {
          const curBtn = quickGeminiMenu.querySelector("#qgmProbeBtn");
          if (curBtn) {
            curBtn.disabled = false;
            curBtn.textContent = "Проверить";
          }
        }
      });
    }

    if (!isAuto) {
      quickGeminiMenu.querySelectorAll("[data-gemini-model]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const nextModel = btn.getAttribute("data-gemini-model");
          if (!nextModel || nextModel === st.model) {
            setQuickGeminiMenuOpen(false);
            return;
          }
          setQuickGeminiMenuOpen(false);
          try {
            const updated = await api("/api/gemini-cli/settings", {
              method: "PATCH",
              body: JSON.stringify({ model: nextModel }),
            });
            renderGeminiCliStatus(updated);
            if (typeof showQuickModelToast === "function") {
              showQuickModelToast(`Выбрана модель логики: ${nextModel}`);
            }
          } catch (err) {
            if (typeof showQuickModelToast === "function") {
              showQuickModelToast(err.message || "Не удалось переключить модель Gemini", true);
            }
          }
        });
      });
    }

    const localBtn = quickGeminiMenu.querySelector("#qgmLocalFallbackBtn");
    if (localBtn) {
      localBtn.addEventListener("click", async () => {
        setQuickGeminiMenuOpen(false);
        try {
          const updated = await api("/api/gemini-cli/settings", {
            method: "PATCH",
            body: JSON.stringify({ enabled: false }),
          });
          renderGeminiCliStatus(updated);
          if (typeof showQuickModelToast === "function") {
            showQuickModelToast("Включён режим «Только локально» (API отключён)");
          }
        } catch (err) {
          if (typeof showQuickModelToast === "function") {
            showQuickModelToast(err.message || "Не удалось отключить Gemini API", true);
          }
        }
      });
    }

    const openSetBtn = quickGeminiMenu.querySelector("#qgmOpenSettingsBtn");
    if (openSetBtn) {
      openSetBtn.addEventListener("click", () => {
        setQuickGeminiMenuOpen(false);
        openSettings("models");
        const gemCard = document.getElementById("geminiHybridCard");
        if (gemCard && gemCard.tagName === "DETAILS") gemCard.open = true;
      });
    }
  }

  function setSecretsFeedback(text, isError = false) {
    if (apiSecretsErrorBox) {
      apiSecretsErrorBox.textContent = "";
      apiSecretsErrorBox.classList.add("hidden");
    }
    if (apiSecretsFeedbackBox) {
      apiSecretsFeedbackBox.textContent = "";
      apiSecretsFeedbackBox.classList.add("hidden");
    }
    if (text) {
      showAppToast(text, isError ? "error" : "success");
    }
  }

  function getServiceMetaById(serviceId) {
    const id = String(serviceId || "gemini").trim().toLowerCase();
    return apiServicesCache.find((s) => s.id === id) || apiServicesCache[0] || {
      id: "gemini",
      name: "Google Gemini (AI Studio)",
      short_name: "Gemini",
      key_placeholder: "Вставьте API-ключ",
      docs_url: "https://aistudio.google.com/apikey",
      rate_limit_url: "https://aistudio.google.com/rate-limit",
      free_limits_summary: "",
      env_vars: ["SERVER_GEMINI_API_KEY", "GEMINI_API_KEY"],
      proxy_hint: "",
      setup_steps: [],
    };
  }

  function getServiceDisplayName(serviceId) {
    const found = apiServicesCache.find((s) => s.id === serviceId);
    return found ? found.name : (serviceId || "API");
  }

  function renderServiceGuideInto(container, serviceId, opts = {}) {
    if (!container) return;
    const meta = getServiceMetaById(serviceId);
    container.innerHTML = "";

    if (meta.free_limits_summary) {
      const lim = document.createElement("div");
      lim.className = "api-guide-limits";
      lim.textContent = meta.free_limits_summary;
      container.appendChild(lim);
    }

    if (Array.isArray(meta.setup_steps) && meta.setup_steps.length) {
      const ol = document.createElement("ol");
      ol.className = "api-guide-steps";
      meta.setup_steps.forEach((step) => {
        const li = document.createElement("li");
        li.textContent = step;
        ol.appendChild(li);
      });
      container.appendChild(ol);
    }

    if (meta.proxy_hint) {
      const ph = document.createElement("p");
      ph.className = "api-guide-proxy";
      ph.textContent = meta.proxy_hint;
      container.appendChild(ph);
    }

    if (opts.showActions) {
      const act = document.createElement("div");
      act.className = "api-guide-actions";
      if (meta.docs_url) {
        const a = document.createElement("a");
        a.href = meta.docs_url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.className = "btn-secondary api-action-btn gemini-link-btn";
        a.textContent = `Открыть ${meta.short_name || meta.name}`;
        act.appendChild(a);
      }
      const goBtn = document.createElement("button");
      goBtn.type = "button";
      goBtn.className = "btn-small";
      goBtn.textContent = "Добавить ключ во вкладке «Секреты»";
      goBtn.addEventListener("click", () => {
        if (apiSecretServiceSelect && apiServicesCache.some((s) => s.id === meta.id)) {
          apiSecretServiceSelect.value = meta.id;
          syncSecretServiceUI();
        }
        const addCard = document.getElementById("apiSecretsAddCard");
        if (addCard) addCard.open = true;
        switchSettingsTab("secrets");
      });
      act.appendChild(goBtn);
      container.appendChild(act);
    }
  }

  function syncSecretServiceUI() {
    const svcId = (apiSecretServiceSelect && apiSecretServiceSelect.value) || "gemini";
    const meta = getServiceMetaById(svcId);
    if (apiSecretKeyInput && meta.key_placeholder) {
      apiSecretKeyInput.placeholder = meta.key_placeholder;
    }
    if (apiSecretDocsLink && meta.docs_url) {
      apiSecretDocsLink.href = meta.docs_url;
      apiSecretDocsLink.textContent = `Получить ключ ${meta.short_name || meta.name}`;
    }
    renderServiceGuideInto(apiSecretServiceGuide, svcId, { showActions: false });
  }

  if (apiSecretServiceSelect) {
    apiSecretServiceSelect.addEventListener("change", () => syncSecretServiceUI());
  }

  function formatSecretDate(isoStr) {
    if (!isoStr) return "";
    try {
      const d = new Date(isoStr);
      if (Number.isNaN(d.getTime())) return "";
      return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" });
    } catch {
      return "";
    }
  }

  function applyApiModeUI(mode) {
    currentApiMode = mode === "personal" ? "personal" : "server";
    if (geminiModeServerBtn) {
      const isSrv = currentApiMode === "server";
      geminiModeServerBtn.classList.toggle("active", isSrv);
      geminiModeServerBtn.setAttribute("aria-selected", isSrv ? "true" : "false");
    }
    if (geminiModePersonalBtn) {
      const isPers = currentApiMode === "personal";
      geminiModePersonalBtn.classList.toggle("active", isPers);
      geminiModePersonalBtn.setAttribute("aria-selected", isPers ? "true" : "false");
    }
    if (geminiServerInfoBox) {
      geminiServerInfoBox.classList.toggle("hidden", currentApiMode !== "server");
    }
    if (geminiPersonalBlock) {
      geminiPersonalBlock.classList.toggle("hidden", currentApiMode !== "personal");
    }
    if (geminiCliProxyInput && geminiStatusCache) {
      const isEditingProxy =
        document.activeElement === geminiCliProxyInput ||
        geminiCliProxyInput.dataset.dirty === "1";
      if (!isEditingProxy) {
        geminiCliProxyInput.value = currentApiMode === "server"
          ? (typeof geminiStatusCache.server_proxy === "string" ? geminiStatusCache.server_proxy : (geminiStatusCache.proxy || ""))
          : (typeof geminiStatusCache.personal_proxy === "string" ? geminiStatusCache.personal_proxy : "");
      }
    }
    if (geminiCliLogoutBtn) {
      const hasPersonalSelected = Boolean(
        currentApiMode === "personal" &&
        ((geminiPersonalSecretSelect && geminiPersonalSecretSelect.value) ||
          (geminiStatusCache && geminiStatusCache.personal_secret_id))
      );
      geminiCliLogoutBtn.classList.toggle("hidden", !hasPersonalSelected);
    }
  }

  function syncAutoCascadeUI(isAuto) {
    const autoOn = Boolean(isAuto);
    if (geminiAutoCascadeToggle) geminiAutoCascadeToggle.checked = autoOn;
    if (geminiAutoCascadeLabel) {
      geminiAutoCascadeLabel.textContent = autoOn ? "Автокаскад" : "Вручную";
    }
    if (geminiCliModelSelect) {
      geminiCliModelSelect.disabled = autoOn;
    }
    if (geminiModelAutoTag) {
      geminiModelAutoTag.classList.toggle("hidden", !autoOn);
    }
    if (geminiModelField) {
      geminiModelField.classList.toggle("is-auto-locked", autoOn);
    }
  }

  function syncApiCardEnabledUI(isEnabled) {
    const enabled = Boolean(isEnabled);
    const card = document.getElementById("geminiHybridCard");
    const body = card ? card.querySelector(".model-accordion-body") : null;
    if (!body) return;
    body.classList.toggle("is-api-disabled", !enabled);
    body.setAttribute("aria-disabled", enabled ? "false" : "true");
    body.querySelectorAll("input, select, textarea, button").forEach((el) => {
      if (el.id === "geminiCliEnabledToggle") return;
      if (!enabled) {
        el.disabled = true;
      } else {
        if (el.id === "geminiCliModelSelect") {
          el.disabled = Boolean(geminiAutoCascadeToggle ? geminiAutoCascadeToggle.checked : true);
        } else {
          el.disabled = false;
        }
      }
    });
  }

  function renderPersonalSecretSelect() {
    if (!geminiPersonalSecretSelect) return;
    const activeSvc =
      (geminiStatusCache && geminiStatusCache.api_service) ||
      (geminiServiceSelect && geminiServiceSelect.value) ||
      "gemini";
    const svcName = getServiceDisplayName(activeSvc);
    const svcSecrets = apiSecretsCache.filter((s) => s.service === activeSvc);
    const desiredId =
      (geminiStatusCache && geminiStatusCache.personal_secret_id) ||
      (svcSecrets.find((s) => s.is_active) || {}).id ||
      "";
    geminiPersonalSecretSelect.innerHTML = "";
    if (!svcSecrets.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = `Ключи для ${svcName} не добавлены — добавьте во вкладке «Секреты»`;
      geminiPersonalSecretSelect.appendChild(opt);
      geminiPersonalSecretSelect.value = "";
    } else {
      svcSecrets.forEach((sec) => {
        const opt = document.createElement("option");
        opt.value = sec.id;
        const lbl = sec.label ? `${sec.label} (${sec.api_key_masked})` : `${svcName} (${sec.api_key_masked})`;
        opt.textContent = sec.is_active ? `${lbl} · активный` : lbl;
        geminiPersonalSecretSelect.appendChild(opt);
      });
      if (desiredId && svcSecrets.some((s) => s.id === desiredId)) {
        geminiPersonalSecretSelect.value = desiredId;
      } else {
        geminiPersonalSecretSelect.value = svcSecrets[0].id;
      }
    }
    if (geminiCliLogoutBtn) {
      geminiCliLogoutBtn.classList.toggle(
        "hidden",
        !(currentApiMode === "personal" && Boolean(geminiPersonalSecretSelect.value))
      );
    }
  }

  function renderApiSecrets() {
    if (apiSecretsCountBadge) {
      apiSecretsCountBadge.textContent = String(apiSecretsCache.length);
    }
    if (apiSecretServiceSelect && apiServicesCache.length) {
      const prev = apiSecretServiceSelect.value || "gemini";
      apiSecretServiceSelect.innerHTML = "";
      apiServicesCache.forEach((svc) => {
        const opt = document.createElement("option");
        opt.value = svc.id;
        opt.textContent = svc.name;
        apiSecretServiceSelect.appendChild(opt);
      });
      if (apiServicesCache.some((s) => s.id === prev)) {
        apiSecretServiceSelect.value = prev;
      }
    }
    syncSecretServiceUI();
    renderPersonalSecretSelect();

    if (!apiSecretsListContainer) return;
    apiSecretsListContainer.innerHTML = "";
    if (!apiSecretsCache.length) {
      const empty = document.createElement("div");
      empty.className = "secrets-empty";
      empty.textContent = "Личные API-ключи пока не добавлены. Добавьте ключ выше, чтобы использовать режим «Личное API».";
      apiSecretsListContainer.appendChild(empty);
      return;
    }

    apiSecretsCache.forEach((sec) => {
      const card = document.createElement("div");
      card.className = `secret-item-card${sec.is_active ? " is-active" : ""}`;

      const main = document.createElement("div");
      main.className = "secret-item-main";

      const top = document.createElement("div");
      top.className = "secret-item-top";

      const svcBadge = document.createElement("span");
      svcBadge.className = "secret-item-service";
      svcBadge.textContent = getServiceDisplayName(sec.service);
      top.appendChild(svcBadge);

      if (sec.is_active) {
        const actBadge = document.createElement("span");
        actBadge.className = "secret-item-active-badge";
        actBadge.textContent = "Активный";
        top.appendChild(actBadge);
      }

      const labelEl = document.createElement("div");
      labelEl.className = "secret-item-label";
      labelEl.textContent = sec.label || "Без названия";

      const metaEl = document.createElement("div");
      metaEl.className = "secret-item-meta";
      const dateStr = formatSecretDate(sec.created_at);
      metaEl.textContent = dateStr ? `${sec.api_key_masked} · ${dateStr}` : sec.api_key_masked;

      main.appendChild(top);
      main.appendChild(labelEl);
      main.appendChild(metaEl);

      const actions = document.createElement("div");
      actions.className = "secret-item-actions";

      if (!sec.is_active) {
        const useBtn = document.createElement("button");
        useBtn.type = "button";
        useBtn.className = "btn-secondary api-action-btn";
        useBtn.textContent = "Использовать";
        useBtn.addEventListener("click", async () => {
          useBtn.disabled = true;
          setSecretsFeedback("");
          try {
            const res = await api(`/api/secrets/${encodeURIComponent(sec.id)}/activate`, {
              method: "POST",
            });
            apiSecretsCache = Array.isArray(res.secrets) ? res.secrets : apiSecretsCache;
            if (res.gemini_status) renderGeminiCliStatus(res.gemini_status);
            renderApiSecrets();
            setSecretsFeedback("Активный API-ключ обновлён.");
          } catch (err) {
            setSecretsFeedback(err.message || "Не удалось выбрать ключ.", true);
          } finally {
            useBtn.disabled = false;
          }
        });
        actions.appendChild(useBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn-danger-outline api-action-btn";
      delBtn.textContent = "Удалить ключ";
      delBtn.addEventListener("click", async () => {
        const ok = await showConfirmDialog({
          title: "Удалить API-ключ?",
          message: `Ключ «${sec.label || sec.api_key_masked}» (${getServiceDisplayName(sec.service)}) будет удалён из вашего аккаунта.`,
          confirmText: "Удалить ключ",
          cancelText: "Отмена",
          danger: true,
        });
        if (!ok) return;
        delBtn.disabled = true;
        setSecretsFeedback("");
        try {
          const res = await api(`/api/secrets/${encodeURIComponent(sec.id)}`, {
            method: "DELETE",
          });
          apiSecretsCache = Array.isArray(res.secrets) ? res.secrets : [];
          if (res.gemini_status) renderGeminiCliStatus(res.gemini_status);
          renderApiSecrets();
          setSecretsFeedback("API-ключ удалён.");
        } catch (err) {
          setSecretsFeedback(err.message || "Не удалось удалить ключ.", true);
        } finally {
          delBtn.disabled = false;
        }
      });
      actions.appendChild(delBtn);

      card.appendChild(main);
      card.appendChild(actions);
      apiSecretsListContainer.appendChild(card);
    });
  }

  async function loadApiSecrets() {
    try {
      const res = await api("/api/secrets", { silent: true });
      if (Array.isArray(res.services) && res.services.length) {
        apiServicesCache = res.services;
      }
      apiSecretsCache = Array.isArray(res.secrets) ? res.secrets : [];
      renderApiSecrets();
    } catch {
      // ignore if unauthorized
    }
  }

  if (addApiSecretBtn) {
    addApiSecretBtn.addEventListener("click", async () => {
      const service = apiSecretServiceSelect ? apiSecretServiceSelect.value : "gemini";
      const label = apiSecretLabelInput ? apiSecretLabelInput.value.trim() : "";
      const apiKey = apiSecretKeyInput ? apiSecretKeyInput.value.trim() : "";
      setSecretsFeedback("");
      if (!apiKey) {
        setSecretsFeedback("Вставьте API-ключ перед сохранением.", true);
        if (apiSecretKeyInput) apiSecretKeyInput.focus();
        return;
      }
      addApiSecretBtn.disabled = true;
      try {
        const res = await api("/api/secrets", {
          method: "POST",
          body: JSON.stringify({
            service,
            label,
            api_key: apiKey,
            make_active: true,
          }),
        });
        if (apiSecretKeyInput) apiSecretKeyInput.value = "";
        if (apiSecretLabelInput) apiSecretLabelInput.value = "";
        apiSecretsCache = Array.isArray(res.secrets) ? res.secrets : apiSecretsCache;
        if (res.gemini_status) renderGeminiCliStatus(res.gemini_status);
        renderApiSecrets();
        if (settingsModal) snapshotModalFields(settingsModal);
        setSettingsDirty(false);
        setSecretsFeedback("API-ключ сохранён и выбран активным для личного API.");
      } catch (err) {
        setSecretsFeedback(err.message || "Не удалось сохранить ключ.", true);
      } finally {
        addApiSecretBtn.disabled = false;
      }
    });
  }

  if (geminiOpenSecretsBtn) {
    geminiOpenSecretsBtn.addEventListener("click", () => {
      const activeSvc = (geminiStatusCache && geminiStatusCache.api_service) || (geminiServiceSelect && geminiServiceSelect.value) || "gemini";
      if (apiSecretServiceSelect && apiServicesCache.some((s) => s.id === activeSvc)) {
        apiSecretServiceSelect.value = activeSvc;
      }
      syncSecretServiceUI();
      const addCard = document.getElementById("apiSecretsAddCard");
      if (addCard) addCard.open = true;
      switchSettingsTab("secrets");
    });
  }

  let _lastRenderedApiService = "";

  function renderGeminiCliStatus(st) {
    if (!st) return;
    geminiStatusCache = st;
    if (Array.isArray(st.supported_services) && st.supported_services.length) {
      apiServicesCache = st.supported_services;
    }
    const svc = st.api_service || "gemini";
    const svcMeta = getServiceMetaById(svc);
    const svcName = st.api_service_name || svcMeta.name || "Google Gemini (AI Studio)";
    const svcShort = st.api_service_short || svcMeta.short_name || "API";
    const apiMode = st.api_mode === "personal" ? "personal" : "server";
    const hasKey = Boolean(st.has_api_key || st.authorized);

    if (geminiServiceSelect && apiServicesCache.length) {
      const existingVals = Array.from(geminiServiceSelect.options).map((o) => o.value);
      const targetVals = apiServicesCache.map((s) => s.id);
      if (existingVals.join(",") !== targetVals.join(",")) {
        geminiServiceSelect.innerHTML = "";
        apiServicesCache.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.id;
          opt.textContent = s.name;
          geminiServiceSelect.appendChild(opt);
        });
      }
      if (apiServicesCache.some((s) => s.id === svc)) {
        geminiServiceSelect.value = svc;
      }
    }
    if (geminiModelLabelText) {
      geminiModelLabelText.textContent = `Модель ${svcShort}`;
    }
    renderServiceGuideInto(apiKeySetupGuideBody, svc, { showActions: true });

    applyApiModeUI(apiMode);

    if (geminiCliEnabledToggle) geminiCliEnabledToggle.checked = Boolean(st.enabled);
    if (geminiCliModeLabel) {
      geminiCliModeLabel.textContent = st.enabled ? "Включено" : "Выключено";
    }
    if (geminiCliInstalledPill) {
      geminiCliInstalledPill.textContent = apiMode === "personal" ? `Личное · ${svcShort}` : `Серверное · ${svcShort}`;
      geminiCliInstalledPill.className = "llama-pill running";
    }
    if (geminiCliAuthPill) {
      if (apiMode === "server") {
        if (st.server_available) {
          const srcName = st.server_key_source === "env" ? "env" : "файл сервера";
          geminiCliAuthPill.textContent = `Серверный (${srcName})`;
          geminiCliAuthPill.className = "llama-pill running";
        } else {
          geminiCliAuthPill.textContent = "Не настроен на сервере";
          geminiCliAuthPill.className = "llama-pill stopped";
        }
      } else {
        if (hasKey) {
          geminiCliAuthPill.textContent = `Личный (${st.api_key_masked || "активен"})`;
          geminiCliAuthPill.className = "llama-pill running";
        } else {
          geminiCliAuthPill.textContent = "Не добавлен";
          geminiCliAuthPill.className = "llama-pill stopped";
        }
      }
    }
    if (geminiServerInfoText) {
      const envList = Array.isArray(svcMeta.env_vars) && svcMeta.env_vars.length
        ? svcMeta.env_vars.map((v) => `<code>${v}</code>`).join(" / ")
        : "<code>data/server_api_keys.json</code>";
      if (st.server_available) {
        geminiServerInfoText.innerHTML = `Используется <strong>серверное API ${svcName}</strong>. Ключ и прокси хранятся на сервере (в переменных окружения или <code>data/server_api_keys.json</code>) и не передаются в браузер.`;
      } else {
        geminiServerInfoText.innerHTML = `Серверный ключ для <strong>${svcName}</strong> пока не настроен (задайте ${envList} в <code>.env</code> или добавьте секцию <code>"${svc}"</code> в <code>data/server_api_keys.json</code>) — пока используется локальная модель. Вы также можете переключиться на <strong>«Личное API»</strong>.`;
      }
    }
    if (geminiCliActivePill) {
      const shownModel = st.auto_switch ? (st.effective_model && st.effective_model !== "local" ? st.effective_model : st.model) : st.model;
      geminiCliActivePill.textContent = st.active
        ? (st.auto_switch ? `Авто (${shownModel})` : `${svcShort} (${shownModel})`)
        : "Локальная модель";
      geminiCliActivePill.className = `llama-pill ${st.active ? "running" : ""}`;
    }
    const isAutoCascade = st.auto_switch !== false;
    syncAutoCascadeUI(isAutoCascade);
    const activeDisplayModel = isAutoCascade
      ? ((st.effective_model && st.effective_model !== "local")
          ? st.effective_model
          : (st.last_used_model || st.model))
      : st.model;

    const serviceChanged = _lastRenderedApiService !== svc;
    _lastRenderedApiService = svc;

    if (geminiCliModelSelect) {
      const catalog = Array.isArray(st.model_catalog) ? st.model_catalog : [];
      if (serviceChanged && catalog.length) {
        geminiFetchedModelsCache = null;
        geminiCliModelSelect.innerHTML = "";
        catalog.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = m.id;
          const badge = m.tier === "paid" ? " [Платная]" : " [Free]";
          opt.textContent = m.hint ? `${m.id} (${m.hint})${badge}` : `${m.id}${badge}`;
          geminiCliModelSelect.appendChild(opt);
        });
      }
      if (activeDisplayModel) {
        const hasOpt = Array.from(geminiCliModelSelect.options).some((o) => o.value === activeDisplayModel);
        if (!hasOpt) {
          const catItem = catalog.find((m) => m.id === activeDisplayModel) || null;
          const opt = document.createElement("option");
          opt.value = activeDisplayModel;
          opt.textContent = catItem && catItem.hint
            ? `${activeDisplayModel} (${catItem.hint})`
            : activeDisplayModel;
          geminiCliModelSelect.prepend(opt);
        }
        geminiCliModelSelect.value = activeDisplayModel;
      }
    }
    if (geminiCliProxyInput) {
      const modeForProxy = st.api_mode === "personal" ? "personal" : "server";
      const proxyVal = modeForProxy === "server"
        ? (typeof st.server_proxy === "string" ? st.server_proxy : (st.proxy || ""))
        : (typeof st.personal_proxy === "string" ? st.personal_proxy : (st.proxy || ""));
      const isEditingProxy =
        document.activeElement === geminiCliProxyInput ||
        geminiCliProxyInput.dataset.dirty === "1";
      if (!isEditingProxy) {
        geminiCliProxyInput.value = proxyVal;
      }
      geminiCliProxyInput.disabled = false;
    }
    renderPersonalSecretSelect();
    renderGeminiUsageInSettings(st);
    renderQuickGeminiSwitcher(st);
    syncApiCardEnabledUI(Boolean(st.enabled));
    if (st.last_error && st.last_error !== _lastShownGeminiErr) {
      _lastShownGeminiErr = st.last_error;
      setGeminiFeedback(st.last_error, true);
    } else if (!st.last_error) {
      _lastShownGeminiErr = "";
    }
  }

  async function switchGeminiApiMode(targetMode) {
    const mode = targetMode === "personal" ? "personal" : "server";
    setGeminiFeedback("");
    applyApiModeUI(mode);
    try {
      const st = await api("/api/gemini-cli/settings", {
        method: "PATCH",
        body: JSON.stringify({ api_mode: mode }),
      });
      renderGeminiCliStatus(st);
      if (settingsModal) snapshotModalFields(settingsModal);
      setGeminiFeedback(
        mode === "server"
          ? "Включён режим «Серверное API»."
          : (st.personal_key_configured
            ? "Включён режим «Личное API» с вашим активным ключом."
            : "Включён режим «Личное API». Добавьте свой ключ во вкладке «Секреты».")
      );
    } catch (err) {
      setGeminiFeedback(err.message || "Не удалось переключить режим API.", true);
    }
  }

  if (geminiModeServerBtn) {
    geminiModeServerBtn.addEventListener("click", () => switchGeminiApiMode("server"));
  }
  if (geminiModePersonalBtn) {
    geminiModePersonalBtn.addEventListener("click", () => switchGeminiApiMode("personal"));
  }

  if (geminiServiceSelect) {
    geminiServiceSelect.addEventListener("change", async () => {
      const nextSvc = geminiServiceSelect.value || "gemini";
      setGeminiFeedback("");
      try {
        const st = await api("/api/gemini-cli/settings", {
          method: "PATCH",
          body: JSON.stringify({ api_service: nextSvc }),
        });
        geminiFetchedModelsCache = null;
        renderGeminiCliStatus(st);
        if (apiSecretServiceSelect && apiServicesCache.some((s) => s.id === nextSvc)) {
          apiSecretServiceSelect.value = nextSvc;
          syncSecretServiceUI();
        }
        if (settingsModal) snapshotModalFields(settingsModal);
        const meta = getServiceMetaById(nextSvc);
        setGeminiFeedback(
          st.has_api_key
            ? `Выбран сервис ${meta.name}. Запускаем быструю проверку моделей…`
            : `Выбран сервис ${meta.name}. Добавьте бесплатный ключ во вкладке «Секреты» (или настройте серверный ключ).`
        );
        if (st.enabled && st.has_api_key) {
          api("/api/gemini-cli/probe?auto=1", { method: "POST", silent: true })
            .then((probedSt) => {
              if (!probedSt) return;
              renderGeminiCliStatus(probedSt);
              if (settingsModal && !settingsModal.classList.contains("hidden") && !settingsHasUserEdits) {
                snapshotModalFields(settingsModal);
              }
            })
            .catch(() => {});
        }
      } catch (err) {
        setGeminiFeedback(err.message || "Не удалось переключить API-сервис.", true);
      }
    });
  }

  let _didInitialGeminiProbe = false;

  async function loadGeminiCliStatus() {
    if (!state.user) return null;
    try {
      const st = await api("/api/gemini-cli/status", { silent: true });
      renderGeminiCliStatus(st);
      if (settingsModal && !settingsModal.classList.contains("hidden") && !settingsHasUserEdits) {
        snapshotModalFields(settingsModal);
      }
      if (!_didInitialGeminiProbe && st && st.enabled && (st.has_api_key || st.authorized)) {
        _didInitialGeminiProbe = true;
        api("/api/gemini-cli/probe?auto=1", { method: "POST", silent: true })
          .then((probedSt) => {
            if (!probedSt) return;
            renderGeminiCliStatus(probedSt);
            if (settingsModal && !settingsModal.classList.contains("hidden") && !settingsHasUserEdits) {
              snapshotModalFields(settingsModal);
            }
          })
          .catch(() => {});
      }
    } catch {
      // ignore if unauthorized
    }
  }

  if (composerModelsBtn && composerModelsMenu) {
    switchComposerModelsTab(activeComposerModelsTab);
    composerModelsBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (state.isSwitchingModel || state.isStreaming) return;
      const willOpen = !composerModelsMenu.classList.contains("is-open");
      setComposerModelsMenuOpen(willOpen);
      if (willOpen) {
        await Promise.allSettled([
          loadGeminiCliStatus(),
          refreshLlamaStatus(),
          loadImageGenStatus(),
          loadVideoGenStatus(),
        ]);
      }
    });
    composerModelsMenu.querySelectorAll("[data-cm-tab]").forEach((tabBtn) => {
      tabBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        switchComposerModelsTab(tabBtn.dataset.cmTab);
      });
    });
  }

  document.addEventListener("click", (e) => {
    if (
      composerModelsMenu &&
      composerModelsMenu.classList.contains("is-open") &&
      composerModelsWrap &&
      !composerModelsWrap.contains(e.target)
    ) {
      setComposerModelsMenuOpen(false);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && composerModelsMenu && composerModelsMenu.classList.contains("is-open")) {
      setComposerModelsMenuOpen(false);
    }
  });

  if (geminiCliEnabledToggle) {
    geminiCliEnabledToggle.addEventListener("change", async () => {
      const wantEnabled = Boolean(geminiCliEnabledToggle.checked);
      syncApiCardEnabledUI(wantEnabled);
      setGeminiFeedback("");
      try {
        const st = await api("/api/gemini-cli/settings", {
          method: "PATCH",
          body: JSON.stringify({ enabled: wantEnabled }),
        });
        renderGeminiCliStatus(st);
        if (settingsModal) snapshotModalFields(settingsModal);
        setGeminiFeedback(
          wantEnabled
            ? (st.active
              ? "Гибридный режим включён: Gemini API ведёт логику мира, локальная модель — текст."
              : (st.api_mode === "personal"
                ? "Тумблер включён, но сначала добавьте личный API-ключ во вкладке «Секреты» — пока используется локальная модель."
                : "Тумблер включён, но серверный ключ Gemini пока не настроен — пока используется локальная модель."))
            : "Возвращено к работе по-старому: всё выполняется локальной моделью."
        );
      } catch (err) {
        geminiCliEnabledToggle.checked = !wantEnabled;
        setGeminiFeedback(err.message || "Не удалось переключить режим.", true);
      }
    });
  }

  if (geminiAutoCascadeToggle) {
    geminiAutoCascadeToggle.addEventListener("change", async () => {
      const wantAuto = Boolean(geminiAutoCascadeToggle.checked);
      syncAutoCascadeUI(wantAuto);
      setGeminiFeedback("");
      try {
        const st = await api("/api/gemini-cli/settings", {
          method: "PATCH",
          body: JSON.stringify({ auto_switch: wantAuto }),
        });
        renderGeminiCliStatus(st);
        if (settingsModal) snapshotModalFields(settingsModal);
        setGeminiFeedback(
          wantAuto
            ? "Включён автокаскадный выбор: автоматически используется самая мощная доступная модель."
            : "Автокаскад отключён: теперь вы можете выбрать конкретную модель Gemini вручную."
        );
      } catch (err) {
        syncAutoCascadeUI(!wantAuto);
        setGeminiFeedback(err.message || "Не удалось переключить режим автокаскада.", true);
      }
    });
  }

  if (geminiCliSaveBtn) {
    geminiCliSaveBtn.addEventListener("click", async () => {
      geminiCliSaveBtn.disabled = true;
      setGeminiFeedback("");
      try {
        const autoSwitchVal = geminiAutoCascadeToggle ? Boolean(geminiAutoCascadeToggle.checked) : true;
        const modelToSave = autoSwitchVal
          ? ((geminiStatusCache && geminiStatusCache.model) || (geminiCliModelSelect ? geminiCliModelSelect.value : "gemini-3.5-flash-lite"))
          : (geminiCliModelSelect ? geminiCliModelSelect.value : "gemini-3.5-flash-lite");
        const payload = {
          api_service: geminiServiceSelect ? geminiServiceSelect.value : undefined,
          api_mode: currentApiMode,
          enabled: Boolean(geminiCliEnabledToggle?.checked),
          auto_switch: autoSwitchVal,
          model: modelToSave,
        };
        if (geminiCliProxyInput) {
          payload.proxy = geminiCliProxyInput.value.trim();
          delete geminiCliProxyInput.dataset.dirty;
        }
        if (currentApiMode === "personal") {
          if (geminiPersonalSecretSelect && geminiPersonalSecretSelect.value) {
            payload.selected_secret_id = geminiPersonalSecretSelect.value;
          }
        }
        const st = await api("/api/gemini-cli/settings", {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        renderGeminiCliStatus(st);
        await loadApiSecrets();
        if (settingsModal) snapshotModalFields(settingsModal);
        setSettingsDirty(false);
        setGeminiFeedback("Настройки API сохранены.");
      } catch (err) {
        setGeminiFeedback(err.message || "Ошибка сохранения настроек.", true);
      } finally {
        geminiCliSaveBtn.disabled = false;
      }
    });
  }

  if (geminiCliTestBtn) {
    geminiCliTestBtn.addEventListener("click", async () => {
      geminiCliTestBtn.disabled = true;
      const orig = geminiCliTestBtn.textContent;
      geminiCliTestBtn.textContent = "Проверка…";
      setGeminiFeedback("");
      try {
        const autoOn = geminiAutoCascadeToggle ? Boolean(geminiAutoCascadeToggle.checked) : true;
        const testPayload = autoOn ? {} : { model: geminiCliModelSelect ? geminiCliModelSelect.value : undefined };
        const res = await api("/api/gemini-cli/test", {
          method: "POST",
          body: JSON.stringify(testPayload),
        });
        if (res.ok) {
          setGeminiFeedback(`Подключение успешно (${res.model}, ${res.latency_ms} мс): «${res.reply_preview}»`);
        } else {
          setGeminiFeedback(res.error || "Gemini API не ответил.", true);
        }
        await loadGeminiCliStatus();
      } catch (err) {
        setGeminiFeedback(err.message || "Ошибка проверки подключения.", true);
      } finally {
        geminiCliTestBtn.disabled = false;
        geminiCliTestBtn.textContent = orig;
      }
    });
  }

  if (geminiCliLoadModelsBtn) {
    geminiCliLoadModelsBtn.addEventListener("click", async () => {
      geminiCliLoadModelsBtn.disabled = true;
      const orig = geminiCliLoadModelsBtn.textContent;
      geminiCliLoadModelsBtn.textContent = "Загрузка…";
      setGeminiFeedback("");
      try {
        const res = await api("/api/gemini-cli/models");
        const list = Array.isArray(res.models) ? res.models : [];
        geminiFetchedModelsCache = list;
        if (geminiCliModelSelect && list.length > 0) {
          const isAutoNow = geminiAutoCascadeToggle
            ? Boolean(geminiAutoCascadeToggle.checked)
            : (res.auto_switch !== false);
          const preferredModel = isAutoNow
            ? ((res.effective_model && res.effective_model !== "local") ? res.effective_model : (geminiCliModelSelect.value || res.current))
            : (geminiCliModelSelect.value || res.current || "gemini-3.5-flash-lite");
          geminiCliModelSelect.innerHTML = "";
          list.forEach((m) => {
            const opt = document.createElement("option");
            opt.value = m.id;
            opt.textContent = m.label || m.id;
            geminiCliModelSelect.appendChild(opt);
          });
          if (preferredModel && list.some((m) => m.id === preferredModel)) {
            geminiCliModelSelect.value = preferredModel;
          } else {
            geminiCliModelSelect.value = list[0].id;
          }
          if (geminiStatusCache) renderQuickGeminiSwitcher(geminiStatusCache);
          const planLabel = res.plan === "paid" ? "платный план" : "план Free";
          const hiddenCount = Number(res.filtered_out_count || 0);
          const hiddenSuffix = hiddenCount > 0
            ? (res.plan === "paid"
                ? ` (скрыто устаревших: ${hiddenCount})`
                : ` (скрыто старых и платных: ${hiddenCount})`)
            : "";
          setGeminiFeedback(`Обновлено моделей (${planLabel}): ${list.length}${hiddenSuffix}.`);
        } else {
          setGeminiFeedback("Не удалось найти доступные текстовые модели Gemini.", true);
        }
      } catch (err) {
        setGeminiFeedback(err.message || "Не удалось загрузить список моделей.", true);
      } finally {
        geminiCliLoadModelsBtn.disabled = false;
        geminiCliLoadModelsBtn.textContent = orig;
      }
    });
  }

  if (geminiCliLogoutBtn) {
    geminiCliLogoutBtn.addEventListener("click", async () => {
      const selectedId =
        (geminiPersonalSecretSelect && geminiPersonalSecretSelect.value) ||
        (geminiStatusCache && geminiStatusCache.personal_secret_id) ||
        "";
      if (!selectedId) return;
      const ok = await showConfirmDialog({
        title: "Удалить личный API-ключ?",
        message: "Выбранный личный ключ будет удалён из раздела «Секреты». Вы всегда сможете добавить новый или переключиться на «Серверное API».",
        confirmText: "Удалить ключ",
        cancelText: "Отмена",
        danger: true,
      });
      if (!ok) return;
      try {
        const res = await api(`/api/secrets/${encodeURIComponent(selectedId)}`, { method: "DELETE" });
        apiSecretsCache = Array.isArray(res.secrets) ? res.secrets : [];
        if (res.gemini_status) renderGeminiCliStatus(res.gemini_status);
        renderApiSecrets();
        if (settingsModal) snapshotModalFields(settingsModal);
        setGeminiFeedback("Личный API-ключ удалён.");
      } catch (err) {
        setGeminiFeedback(err.message || "Не удалось удалить ключ.", true);
      }
    });
  }

  function openSettings(tabName = "generation", opts = {}) {
    if (globalSystemPromptInput) {
      globalSystemPromptInput.value = state.globalSystemPrompt || "";
    }
    if (globalSettingsFeedback) {
      globalSettingsFeedback.textContent = "";
    }
    switchSettingsTab(tabName);
    if (tabName === "models" && opts && opts.expandModelSection) {
      const apiCard = document.getElementById("geminiHybridCard");
      const localCard = document.getElementById("llamaLocalCard");
      const imageCard = document.getElementById("imageGenLocalCard");
      const videoCard = document.getElementById("videoGenLocalCard");
      if (opts.expandModelSection === "api") {
        if (apiCard) apiCard.open = true;
        if (localCard) localCard.open = false;
        if (imageCard) imageCard.open = false;
        if (videoCard) videoCard.open = false;
        if (apiCard) requestAnimationFrame(() => apiCard.scrollIntoView({ behavior: "smooth", block: "nearest" }));
      } else if (opts.expandModelSection === "local") {
        if (localCard) localCard.open = true;
        if (apiCard) apiCard.open = false;
        if (imageCard) imageCard.open = false;
        if (videoCard) videoCard.open = false;
        if (localCard) requestAnimationFrame(() => localCard.scrollIntoView({ behavior: "smooth", block: "nearest" }));
      } else if (opts.expandModelSection === "image") {
        if (imageCard) imageCard.open = true;
        if (apiCard) apiCard.open = false;
        if (localCard) localCard.open = false;
        if (videoCard) videoCard.open = false;
        if (imageCard) requestAnimationFrame(() => imageCard.scrollIntoView({ behavior: "smooth", block: "nearest" }));
      } else if (opts.expandModelSection === "video") {
        if (videoCard) videoCard.open = true;
        if (apiCard) apiCard.open = false;
        if (localCard) localCard.open = false;
        if (imageCard) imageCard.open = false;
        if (videoCard) requestAnimationFrame(() => videoCard.scrollIntoView({ behavior: "smooth", block: "nearest" }));
      }
    }
    settingsModal.classList.remove("hidden");
    requestAnimationFrame(() => centerSettingsNavItem(tabName, false));
    loadGeminiCliStatus();
    loadApiSecrets();
    if (typeof loadImageGenStatus === "function") loadImageGenStatus();
    if (typeof loadVideoGenStatus === "function") loadVideoGenStatus();
    scheduleAutoResizeAll();
    setSettingsDirty(false);
    snapshotModalFields(settingsModal);
    Promise.resolve(loadGlobalSettings()).finally(() => {
      if (!settingsModal.classList.contains("hidden") && !settingsHasUserEdits) {
        snapshotModalFields(settingsModal);
      }
    });
  }

  if (settingsModal) {
    const markSettingsEdited = (e) => {
      const t = e.target;
      if (!t || !t.matches("input, textarea, select")) return;
      if (t.closest('[data-settings-pane="account"], [data-settings-pane="theme"], [data-settings-pane="pc-guard"]') || t.hasAttribute("data-ignore-dirty")) return;
      if (
        t.id === "geminiCliEnabledToggle" ||
        t.id === "geminiAutoCascadeToggle" ||
        t.id === "geminiServiceSelect" ||
        t.id === "llamaModelSelect" ||
        t.id === "apiSecretServiceSelect"
      ) return;
      if (t.type === "file") return;
      setSettingsDirty(true);
    };
    settingsModal.addEventListener("input", markSettingsEdited);
    settingsModal.addEventListener("change", markSettingsEdited);
  }

  async function closeSettings(force = false) {
    if (!force && (settingsHasUserEdits || isModalDirty(settingsModal))) {
      const ok = await confirmDiscardUnsaved("В настройках есть несохранённые изменения. Закрыть без сохранения?");
      if (!ok) return;
    }
    setSettingsDirty(false);
    if (settingsModal) {
      settingsModal.querySelectorAll("details[open]").forEach((d) => {
        d.open = false;
      });
    }
    settingsModal.classList.add("hidden");
    if (typeof stopLlamaLivePolling === "function") stopLlamaLivePolling();
    resetMobileViewport();
  }

  closeSettingsBtn.addEventListener("click", () => closeSettings(false));
  settingsModal.addEventListener("click", (e) => {
    if (e.target === settingsModal) closeSettings(false);
  });

  // ---------- Вкладка Аккаунт (аватарка, смена почты и пароля по коду) ----------
  const avatarFileInput = document.getElementById("avatarFileInput");
  const removeAvatarBtn = document.getElementById("removeAvatarBtn");
  const oldEmailCodeField = document.getElementById("oldEmailCodeField");
  const oldEmailCodeInput = document.getElementById("oldEmailCodeInput");
  const oldEmailCodeError = document.getElementById("oldEmailCodeError");
  const sendOldEmailCodeBtn = document.getElementById("sendOldEmailCodeBtn");
  const newEmailField = document.getElementById("newEmailField");
  const newEmailInput = document.getElementById("newEmailInput");
  const newEmailError = document.getElementById("newEmailError");
  const sendNewEmailCodeBtn = document.getElementById("sendNewEmailCodeBtn");
  const newEmailCodeField = document.getElementById("newEmailCodeField");
  const newEmailCodeInput = document.getElementById("newEmailCodeInput");
  const newEmailCodeError = document.getElementById("newEmailCodeError");
  const saveEmailBtn = document.getElementById("saveEmailBtn");
  const profileFeedback = document.getElementById("profileFeedback");

  const pwCodeField = document.getElementById("pwCodeField");
  const pwCodeInput = document.getElementById("pwCodeInput");
  const pwCodeError = document.getElementById("pwCodeError");
  const sendPwCodeBtn = document.getElementById("sendPwCodeBtn");
  const newPasswordField = document.getElementById("newPasswordField");
  const newPasswordInput = document.getElementById("newPasswordInput");
  const newPasswordError = document.getElementById("newPasswordError");
  const confirmPasswordField = document.getElementById("confirmPasswordField");
  const confirmPasswordInput = document.getElementById("confirmPasswordInput");
  const confirmPasswordError = document.getElementById("confirmPasswordError");
  const changePasswordBtn = document.getElementById("changePasswordBtn");
  const passwordFeedback = document.getElementById("passwordFeedback");

  function showFeedback(el, text, isErr = false) {
    if (el) {
      el.textContent = "";
      el.classList.add("hidden");
    }
    showAppToast(text, isErr ? "error" : "success", isErr ? 4500 : 3400);
  }

  function resizeAvatarToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Не удалось прочитать файл"));
      reader.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error("Повреждённое изображение"));
        img.onload = () => {
          const size = 192;
          const canvas = document.createElement("canvas");
          canvas.width = size;
          canvas.height = size;
          const ctx = canvas.getContext("2d");
          const minSide = Math.min(img.width, img.height);
          const sx = (img.width - minSide) / 2;
          const sy = (img.height - minSide) / 2;
          ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
          const dataUrl = canvas.toDataURL("image/jpeg", 0.86);
          resolve(dataUrl);
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }

  if (avatarFileInput) {
    avatarFileInput.addEventListener("change", async () => {
      const file = avatarFileInput.files && avatarFileInput.files[0];
      if (!file) return;
      try {
        const dataUrl = await resizeAvatarToDataUrl(file);
        const res = await api("/api/auth/profile", {
          method: "PATCH",
          body: JSON.stringify({ avatar_url: dataUrl }),
        });
        applyUserUI(res.user);
        showFeedback(profileFeedback, "Аватарка обновлена.");
      } catch (err) {
        showFeedback(profileFeedback, err.message || "Ошибка загрузки аватарки", true);
      } finally {
        avatarFileInput.value = "";
      }
    });
  }

  if (removeAvatarBtn) {
    removeAvatarBtn.addEventListener("click", async () => {
      try {
        const res = await api("/api/auth/profile", {
          method: "PATCH",
          body: JSON.stringify({ avatar_url: "" }),
        });
        applyUserUI(res.user);
        showFeedback(profileFeedback, "Аватарка удалена.");
      } catch (err) {
        showFeedback(profileFeedback, err.message || "Не удалось удалить аватарку", true);
      }
    });
  }

  [
    [oldEmailCodeInput, oldEmailCodeField, oldEmailCodeError],
    [newEmailInput, newEmailField, newEmailError],
    [newEmailCodeInput, newEmailCodeField, newEmailCodeError],
    [pwCodeInput, pwCodeField, pwCodeError],
    [newPasswordInput, newPasswordField, newPasswordError],
    [confirmPasswordInput, confirmPasswordField, confirmPasswordError],
  ].forEach(([inp, fieldEl, errEl]) => {
    if (!inp) return;
    inp.addEventListener("input", () => setFieldError(fieldEl, errEl, ""));
  });

  if (sendOldEmailCodeBtn) {
    sendOldEmailCodeBtn.addEventListener("click", async () => {
      sendOldEmailCodeBtn.disabled = true;
      sendOldEmailCodeBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/email/send-old-code", { method: "POST" });
        const curEmail = state.user ? state.user.username : "текущую почту";
        showFeedback(profileFeedback, formatCodeSentText(curEmail, res), false);
        startCooldown(sendOldEmailCodeBtn, 45, "Отправить код");
        if (oldEmailCodeInput) oldEmailCodeInput.focus();
      } catch (err) {
        sendOldEmailCodeBtn.disabled = false;
        sendOldEmailCodeBtn.textContent = "Отправить код";
        showFeedback(profileFeedback, err.message || "Не удалось отправить код на старую почту.", true);
      }
    });
  }

  if (sendNewEmailCodeBtn) {
    sendNewEmailCodeBtn.addEventListener("click", async () => {
      const nextEmail = (newEmailInput.value || "").trim().toLowerCase();
      if (!nextEmail) {
        setFieldError(newEmailField, newEmailError, "Введите новый адрес электронной почты.");
        newEmailInput.focus();
        return;
      }
      if (!isValidEmail(nextEmail)) {
        setFieldError(newEmailField, newEmailError, "Введите корректную почту (например, new@mail.ru).");
        newEmailInput.focus();
        return;
      }
      setFieldError(newEmailField, newEmailError, "");
      sendNewEmailCodeBtn.disabled = true;
      sendNewEmailCodeBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/email/send-new-code", {
          method: "POST",
          body: JSON.stringify({ new_email: nextEmail }),
        });
        showFeedback(profileFeedback, formatCodeSentText(nextEmail, res), false);
        startCooldown(sendNewEmailCodeBtn, 45, "Отправить код");
        if (newEmailCodeInput) newEmailCodeInput.focus();
      } catch (err) {
        sendNewEmailCodeBtn.disabled = false;
        sendNewEmailCodeBtn.textContent = "Отправить код";
        showFeedback(profileFeedback, err.message || "Не удалось отправить код на новую почту.", true);
      }
    });
  }

  if (saveEmailBtn) {
    saveEmailBtn.addEventListener("click", async () => {
      clearFieldErrors([
        [oldEmailCodeField, oldEmailCodeError],
        [newEmailField, newEmailError],
        [newEmailCodeField, newEmailCodeError],
      ]);
      const oldCode = cleanCode(oldEmailCodeInput ? oldEmailCodeInput.value : "");
      const nextEmail = (newEmailInput ? newEmailInput.value : "").trim().toLowerCase();
      const newCode = cleanCode(newEmailCodeInput ? newEmailCodeInput.value : "");

      let hasErr = false;
      if (oldCode.length !== 6) {
        setFieldError(oldEmailCodeField, oldEmailCodeError, "Введите 6-значный код со старой почты.");
        hasErr = true;
      }
      if (!isValidEmail(nextEmail)) {
        setFieldError(newEmailField, newEmailError, "Введите корректную новую почту.");
        hasErr = true;
      }
      if (newCode.length !== 6) {
        setFieldError(newEmailCodeField, newEmailCodeError, "Введите 6-значный код с новой почты.");
        hasErr = true;
      }
      if (hasErr) return;

      saveEmailBtn.disabled = true;
      try {
        const res = await api("/api/auth/email/change", {
          method: "POST",
          body: JSON.stringify({
            old_code: oldCode,
            new_email: nextEmail,
            new_code: newCode,
          }),
        });
        applyUserUI(res.user);
        oldEmailCodeInput.value = "";
        newEmailInput.value = "";
        newEmailCodeInput.value = "";
        showFeedback(profileFeedback, `Почта успешно изменена на ${res.user.username}.`, false);
      } catch (err) {
        showFeedback(profileFeedback, err.message || "Не удалось сменить почту.", true);
      } finally {
        saveEmailBtn.disabled = false;
      }
    });
  }

  if (sendPwCodeBtn) {
    sendPwCodeBtn.addEventListener("click", async () => {
      sendPwCodeBtn.disabled = true;
      sendPwCodeBtn.textContent = "Отправка…";
      try {
        const res = await api("/api/auth/password/send-code", { method: "POST" });
        const curEmail = state.user ? state.user.username : "текущую почту";
        showFeedback(passwordFeedback, formatCodeSentText(curEmail, res), false);
        startCooldown(sendPwCodeBtn, 45, "Отправить код");
        if (pwCodeInput) pwCodeInput.focus();
      } catch (err) {
        sendPwCodeBtn.disabled = false;
        sendPwCodeBtn.textContent = "Отправить код";
        showFeedback(passwordFeedback, err.message || "Не удалось отправить код.", true);
      }
    });
  }

  if (changePasswordBtn) {
    changePasswordBtn.addEventListener("click", async () => {
      clearFieldErrors([
        [pwCodeField, pwCodeError],
        [newPasswordField, newPasswordError],
        [confirmPasswordField, confirmPasswordError],
      ]);
      const code = cleanCode(pwCodeInput ? pwCodeInput.value : "");
      const nw = newPasswordInput.value || "";
      const conf = confirmPasswordInput.value || "";

      let hasErr = false;
      if (code.length !== 6) {
        setFieldError(pwCodeField, pwCodeError, "Введите 6-значный код с текущей почты.");
        hasErr = true;
      }
      if (nw.length < 6) {
        setFieldError(newPasswordField, newPasswordError, "Новый пароль должен содержать минимум 6 символов.");
        hasErr = true;
      }
      if (!conf) {
        setFieldError(confirmPasswordField, confirmPasswordError, "Повторите новый пароль.");
        hasErr = true;
      } else if (nw !== conf) {
        setFieldError(confirmPasswordField, confirmPasswordError, "Пароли не совпадают.");
        hasErr = true;
      }
      if (hasErr) return;

      changePasswordBtn.disabled = true;
      try {
        await api("/api/auth/password", {
          method: "POST",
          body: JSON.stringify({ code, new_password: nw }),
        });
        pwCodeInput.value = "";
        newPasswordInput.value = "";
        confirmPasswordInput.value = "";
        showFeedback(passwordFeedback, "Пароль успешно обновлён.", false);
      } catch (err) {
        showFeedback(passwordFeedback, err.message || "Не удалось сменить пароль.", true);
      } finally {
        changePasswordBtn.disabled = false;
      }
    });
  }

  saveSettingsBtn.addEventListener("click", async () => {
    const promptVal = globalSystemPromptInput ? globalSystemPromptInput.value : "";
    saveSettingsBtn.disabled = true;
    try {
      const res = await api("/api/settings/global", {
        method: "PATCH",
        body: JSON.stringify({ global_system_prompt: promptVal }),
      });
      state.globalSystemPrompt = res.global_system_prompt || "";
      if (settingsModal) snapshotModalFields(settingsModal);
      if (globalSettingsFeedback) {
        setSettingsDirty(false);
      snapshotModalFields(settingsModal);
      globalSettingsFeedback.textContent = "";
      showAppToast("Глобальный системный промпт сохранён.", "success");
      }
      setTimeout(() => {
        if (globalSettingsFeedback) globalSettingsFeedback.textContent = "";
      }, 1600);
    } catch (err) {
      if (globalSettingsFeedback) {
        globalSettingsFeedback.textContent = err.message || "Не удалось сохранить";
      }
    } finally {
      saveSettingsBtn.disabled = false;
    }
  });

  const appSplashScreen = document.getElementById("appSplashScreen");
  const splashStatusText = document.getElementById("splashStatusText");
  const splashStartedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  let splashDismissed = false;

  function setSplashStatus(text) {
    if (window.LLMApp && window.LLMApp.splash) return window.LLMApp.splash.setStatus(text);
    if (splashStatusText && text) {
      splashStatusText.textContent = text;
    }
  }

  async function dismissSplashScreen(minVisibleMs = 920) {
    if (window.LLMApp && window.LLMApp.splash) return window.LLMApp.splash.dismiss(minVisibleMs);
    if (splashDismissed || !appSplashScreen) return;
    splashDismissed = true;
    const now = typeof performance !== "undefined" ? performance.now() : Date.now();
    const elapsed = now - splashStartedAt;
    if (elapsed < minVisibleMs) {
      await sleepMs(Math.round(minVisibleMs - elapsed));
    }
    appSplashScreen.classList.add("is-leaving");
    setTimeout(() => {
      appSplashScreen.classList.add("is-gone");
    }, 440);
  }

  // Страховочный таймер: даже при зависшей сети сплэш-экран не заблокирует интерфейс
  setTimeout(() => {
    if (!splashDismissed) dismissSplashScreen(0);
  }, 5500);

  async function init() {
    setSplashStatus("Подключение к серверу…");
    await loadHealth();
    try {
      setSplashStatus("Проверка сессии…");
      const res = await fetch(`${API_BASE}/api/auth/me`, {
        credentials: "same-origin",
      });
      if (!res.ok) {
        showAuthScreen();
        await dismissSplashScreen(860);
        return;
      }
      const data = await res.json();
      showAppScreen(data.user);
      setSplashStatus("Загрузка диалогов и историй…");
      loadGlobalSettings();
      refreshLlamaStatus();
      loadGeminiCliStatus();
      if (typeof loadImageGenStatus === "function") loadImageGenStatus();
      if (typeof loadVideoGenStatus === "function") loadVideoGenStatus();
      await loadChats();
      await openDraftNewChat(false);
      await dismissSplashScreen(950);
      if (typeof maybeShowWhatsNewModal === "function") {
        maybeShowWhatsNewModal();
      }
    } catch {
      showAuthScreen();
      await dismissSplashScreen(860);
    }
  }

  init();

  // ---------- Менеджер моделей llama-server ----------
  const engineStatusEl = document.getElementById("engineStatus");
  const refreshModelsBtn = document.getElementById("refreshModelsBtn");
  const llamaStatusPill = document.getElementById("llamaStatusPill");
  const llamaActiveLabel = document.getElementById("llamaActiveLabel");
  const llamaPathsHint = document.getElementById("llamaPathsHint");
  const llamaErrorBox = document.getElementById("llamaErrorBox");
  const llamaModelSelect = document.getElementById("llamaModelSelect");
  const llamaArgsInput = document.getElementById("llamaArgsInput");
  const llamaLogsPre = document.getElementById("llamaLogsPre");
  const llamaLogsDetails = document.getElementById("llamaLogsDetails");
  const saveLlamaArgsBtn = document.getElementById("saveLlamaArgsBtn");
  const switchLlamaBtn = document.getElementById("switchLlamaBtn");
  const llamaEnabledToggle = document.getElementById("llamaEnabledToggle");
  const llamaModeLabel = document.getElementById("llamaModeLabel");

  let llamaModelsCache = [];
  let llamaLastStatus = null;
  let llamaBusy = false;
  let llamaPollTimer = null;
  let llamaPrevPolledState = "";

  const LLAMA_STATUS_LABELS = {
    running: "Работает",
    starting: "Загружается",
    stopped: "Остановлен",
    external: "Работает",
    error: "Остановлен",
    unavailable: "Остановлен",
  };

  function isModelsPaneVisible() {
    if (!settingsModal || settingsModal.classList.contains("hidden")) return false;
    const pane = document.querySelector('.settings-pane[data-settings-pane="models"]');
    return Boolean(pane && !pane.classList.contains("hidden"));
  }

  function stopLlamaLivePolling(force = false) {
    if (!force && (llamaBusy || state.isSwitchingModel || llamaLastStatus?.status === "starting")) {
      return;
    }
    if (llamaPollTimer) {
      clearTimeout(llamaPollTimer);
      llamaPollTimer = null;
    }
  }

  function ensureLlamaLivePolling() {
    if (llamaPollTimer) {
      clearTimeout(llamaPollTimer);
      llamaPollTimer = null;
    }
    const isStarting = Boolean(llamaBusy || state.isSwitchingModel || llamaLastStatus?.status === "starting");
    const paneOpen = isModelsPaneVisible();
    if (!isStarting && !paneOpen) return;

    const delayMs = isStarting ? 1200 : 6000;
    llamaPollTimer = setTimeout(async () => {
      llamaPollTimer = null;
      if (!document.hidden) {
        await refreshLlamaStatus({ silent: true, fromPoll: true });
      }
      ensureLlamaLivePolling();
    }, delayMs);
  }

  function renderLlamaStatus(info, opts = {}) {
    const prevState = llamaPrevPolledState;
    llamaLastStatus = info;
    if (!info) return;
    const st = info.status || "stopped";
    llamaPrevPolledState = st;

    llamaStatusPill.textContent = LLAMA_STATUS_LABELS[st] || st;
    llamaStatusPill.className = `llama-pill ${st}`;
    if (st === "starting" && info.active_model) {
      llamaActiveLabel.textContent = `Загружается: ${info.active_model}…`;
    } else if (st === "error" && info.active_model) {
      llamaActiveLabel.textContent = `Ошибка загрузки: ${info.active_model}`;
    } else if (info.active_model) {
      llamaActiveLabel.textContent = `Активна: ${info.active_model}${info.pid ? ` (PID ${info.pid})` : ""}`;
    } else if (st === "external") {
      llamaActiveLabel.textContent = `Порт ${info.port} занят внешним процессом`;
    } else {
      llamaActiveLabel.textContent = "Модель не запущена";
    }

    const parts = [];
    if (info.models_dir) parts.push(`Папка моделей: ${info.models_dir}`);
    if (info.exe_path) parts.push(`Сервер: ${info.exe_path}`);
    llamaPathsHint.textContent = parts.join(" • ") || "Укажите LLAMA_SERVER_EXE и LLAMA_MODELS_DIR в .env";

    if (info.error) {
      llamaErrorBox.textContent = info.error;
      llamaErrorBox.classList.remove("hidden");
      if (llamaLogsDetails) llamaLogsDetails.open = true;
    } else if (!llamaBusy) {
      llamaErrorBox.textContent = "";
      llamaErrorBox.classList.add("hidden");
    }

    if (st === "starting" && llamaLogsDetails) {
      llamaLogsDetails.open = true;
    }

    const isEditingArgs = document.activeElement === llamaArgsInput || document.activeElement === llamaModelSelect;
    const skipFormSync = Boolean(opts.fromPoll && (llamaBusy || isEditingArgs || llamaModelsCache.length));
    if (!skipFormSync) {
      const prevSelected = llamaModelSelect.value;
      llamaModelsCache = Array.isArray(info.models) ? info.models : [];
      llamaModelSelect.innerHTML = "";
      if (!llamaModelsCache.length) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "Файлы .gguf не найдены в папке";
        llamaModelSelect.appendChild(opt);
        llamaArgsInput.value = info.default_args || "";
      } else {
        llamaModelsCache.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = m.key;
          const activeMark = m.is_active && st === "running" ? " (активна)" : "";
          opt.textContent = `${m.key} (${m.size_gb} ГБ)${activeMark}`;
          llamaModelSelect.appendChild(opt);
        });
        const targetKey =
          (info.active_model && llamaModelsCache.some((m) => m.key === info.active_model) && info.active_model) ||
          (info.user_preferred_model && llamaModelsCache.some((m) => m.key === info.user_preferred_model) && info.user_preferred_model) ||
          (prevSelected && llamaModelsCache.some((m) => m.key === prevSelected) && prevSelected) ||
          llamaModelsCache[0].key;
        llamaModelSelect.value = targetKey;
        const selectedObj = llamaModelsCache.find((m) => m.key === targetKey);
        if (document.activeElement !== llamaArgsInput) {
          llamaArgsInput.value = selectedObj ? selectedObj.launch_args || "" : info.default_args || "";
        }
      }
    }

    const nextLogText =
      Array.isArray(info.logs) && info.logs.length
        ? info.logs.join("\n")
        : "Лог пока пуст.";
    if (llamaLogsPre.textContent !== nextLogText) {
      const nearBottom =
        llamaLogsPre.scrollHeight - llamaLogsPre.scrollTop - llamaLogsPre.clientHeight < 48;
      llamaLogsPre.textContent = nextLogText;
      if (st === "starting" || nearBottom) {
        llamaLogsPre.scrollTop = llamaLogsPre.scrollHeight;
      }
    }

    const llamaIsOn = st === "running" || st === "starting" || st === "external";
    if (llamaEnabledToggle) {
      llamaEnabledToggle.checked = llamaIsOn;
      llamaEnabledToggle.disabled = llamaBusy || (!llamaIsOn && (!info.available || !llamaModelsCache.length));
    }
    if (llamaModeLabel) {
      llamaModeLabel.textContent = llamaIsOn ? "Включено" : "Выключено";
    }
    if (switchLlamaBtn) switchLlamaBtn.disabled = !info.available || !llamaModelsCache.length || llamaBusy;
    if (saveLlamaArgsBtn) saveLlamaArgsBtn.disabled = llamaBusy;
    if (typeof renderQuickModelSwitcher === "function") renderQuickModelSwitcher(info);
    if (!settingsHasUserEdits && settingsModal && !settingsModal.classList.contains("hidden")) {
      snapshotModalFields(settingsModal);
    }

    // Если статус сменился (например, Загружается -> Работает или Ошибка загрузки), обновим индикатор в шапке
    if (prevState && prevState !== st && typeof loadHealth === "function") {
      loadHealth();
    }
    if (st === "starting") {
      ensureLlamaLivePolling();
    }
  }

  async function refreshLlamaStatus(opts = {}) {
    try {
      const info = await api("/api/llama/status", { silentProgress: Boolean(opts.silent) });
      renderLlamaStatus(info, opts);
    } catch (err) {
      if (!opts.silent) {
        llamaErrorBox.textContent = err.message || "Не удалось получить статус llama-server";
        llamaErrorBox.classList.remove("hidden");
      }
    }
  }

  if (engineStatusEl) {
    const openLocalModels = () => {
      closeModelsStatusPopover();
      openSettings("models", { expandModelSection: "local" });
    };
    engineStatusEl.addEventListener("click", openLocalModels);
    engineStatusEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openLocalModels();
      }
    });
  }
  const apiEngineStatusEl = document.getElementById("apiEngineStatus");
  if (apiEngineStatusEl) {
    const openApiModels = () => {
      closeModelsStatusPopover();
      openSettings("models", { expandModelSection: "api" });
    };
    apiEngineStatusEl.addEventListener("click", openApiModels);
    apiEngineStatusEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openApiModels();
      }
    });
  }
  const imageEngineStatusEl = document.getElementById("imageEngineStatus");
  if (imageEngineStatusEl) {
    const openImageModels = () => {
      closeModelsStatusPopover();
      openSettings("models", { expandModelSection: "image" });
    };
    imageEngineStatusEl.addEventListener("click", openImageModels);
    imageEngineStatusEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openImageModels();
      }
    });
  }
  const videoEngineStatusEl = document.getElementById("videoEngineStatus");
  if (videoEngineStatusEl) {
    const openVideoModels = () => {
      closeModelsStatusPopover();
      openSettings("models", { expandModelSection: "video" });
    };
    videoEngineStatusEl.addEventListener("click", openVideoModels);
    videoEngineStatusEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openVideoModels();
      }
    });
  }
  function formatShortModelName(key) {
    if (!key) return "Модель";
    const base = String(key).split(/[\\/]/).pop() || String(key);
    const cleaned = base
      .replace(/\.gguf$/i, "")
      .replace(/[-_.]?(?:Q\d(?:_[A-Z0-9]+)*|IQ\d_[A-Z0-9]+|F16|BF16)$/i, "");
    return cleaned.length > 20 ? cleaned.slice(0, 19) + "…" : cleaned;
  }

  function setQuickModelMenuOpen(open) {
    setComposerModelsMenuOpen(open, open ? "local" : undefined);
  }

  function showQuickModelNotice(text, isError = false) {
    showAppToast(text, isError ? "error" : "success");
  }

  function renderQuickModelSwitcher(info) {
    if (!quickModelMenu) return;
    const models = Array.isArray(info?.models) ? info.models : [];
    const available = Boolean(info?.available && models.length);
    if (quickLocalDot) {
      let localDotState = "idle";
      if (state.isSwitchingModel || info?.status === "starting") localDotState = "warn";
      else if (info?.status === "running") localDotState = "ok";
      else if (info?.status === "error") localDotState = "danger";
      quickLocalDot.className = `quick-gemini-dot ${localDotState}`;
    }
    if (!available) {
      quickModelMenu.innerHTML = `
        <div class="cm-empty-box">
          <span>Локальные GGUF-модели не найдены в папке models/.</span>
          <button type="button" class="btn-secondary btn-compact" data-cm-open-settings="local">Открыть настройки →</button>
        </div>
      `;
      quickModelMenu.querySelector("[data-cm-open-settings='local']")?.addEventListener("click", () => {
        setComposerModelsMenuOpen(false);
        openSettingsModal("models", "llamaModelCard");
      });
      return;
    }

    const activeKey = info.active_model || info.user_preferred_model || "";
    quickModelMenu.innerHTML = "";
    models.forEach((m) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const isSelected = Boolean(activeKey) && m.key === activeKey;
      const isRunningActive = isSelected && info.status === "running";
      btn.className = `quick-model-item${isSelected ? " active" : ""}`;
      btn.setAttribute("aria-checked", isSelected ? "true" : "false");
      btn.title = `${m.key} (${m.size_gb} ГБ)`;
      btn.innerHTML = `
        <span class="qm-info">
          <span class="qm-name">${escapeHtml(formatShortModelName(m.key))}</span>
          <span class="qm-meta">${escapeHtml(String(m.size_gb))} ГБ${isSelected ? " • текущая" : ""}</span>
        </span>
        ${isSelected ? '<span class="qm-check" aria-hidden="true"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg></span>' : ""}
      `;
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        setQuickModelMenuOpen(false);
        if (isRunningActive || state.isSwitchingModel || isAnyChatStreaming()) return;
        switchModelQuick(m.key);
      });
      quickModelMenu.appendChild(btn);
    });
  }

  async function switchModelQuick(modelKey) {
    if (!modelKey || state.isSwitchingModel || isAnyChatStreaming()) return;
    state.isSwitchingModel = true;
    setStorySendMenuOpen(false);
    syncModelSwitchLockUI();
    if (quickModelBtn) quickModelBtn.classList.add("switching");
    if (quickModelLabel) quickModelLabel.textContent = "Запуск…";
    ensureLlamaLivePolling();

    try {
      const info = await api("/api/llama/switch", {
        method: "POST",
        body: JSON.stringify({ model_key: modelKey }),
      });
      renderLlamaStatus(info);
      await loadHealth();
      showQuickModelNotice(`Запущена модель: ${formatShortModelName(modelKey)}`);
    } catch (err) {
      await refreshLlamaStatus();
      await loadHealth();
      showQuickModelNotice(err.message || "Не удалось переключить модель", true);
    } finally {
      state.isSwitchingModel = false;
      if (quickModelBtn) quickModelBtn.classList.remove("switching");
      syncModelSwitchLockUI();
      if (quickModelLabel && llamaLastStatus) {
        const active = llamaLastStatus.active_model || llamaLastStatus.user_preferred_model || "";
        quickModelLabel.textContent = active ? formatShortModelName(active) : "Модель";
      }
    }
  }



  if (refreshModelsBtn) refreshModelsBtn.addEventListener("click", refreshLlamaStatus);

  if (llamaModelSelect) {
    llamaModelSelect.addEventListener("change", () => {
      const key = llamaModelSelect.value;
      const found = llamaModelsCache.find((m) => m.key === key);
      if (found) {
        llamaArgsInput.value = found.launch_args || "";
      }
      if (!settingsHasUserEdits && settingsModal) {
        snapshotModalFields(settingsModal);
      }
    });
  }

  document.querySelectorAll(".btn-chip[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      llamaArgsInput.value = btn.dataset.preset || "";
      setSettingsDirty(true);
    });
  });

  if (saveLlamaArgsBtn) {
    saveLlamaArgsBtn.addEventListener("click", async () => {
      const modelKey = llamaModelSelect ? llamaModelSelect.value : "";
      const rawTemp = localTempInput ? parseFloat(localTempInput.value) : state.settings.temperature;
      const rawMaxTok = localMaxTokensInput ? parseInt(localMaxTokensInput.value, 10) : state.settings.maxTokens;
      const cleanTemp = Number.isFinite(rawTemp) ? Math.min(2, Math.max(0, rawTemp)) : state.settings.temperature;
      const cleanMaxTok = Number.isFinite(rawMaxTok) ? Math.min(16384, Math.max(64, rawMaxTok)) : state.settings.maxTokens;

      state.settings.temperature = cleanTemp;
      state.settings.maxTokens = cleanMaxTok;
      saveLocalSettings({ temperature: cleanTemp, maxTokens: cleanMaxTok });
      syncLocalGenParamsUI();

      saveLlamaArgsBtn.disabled = true;
      const origText = saveLlamaArgsBtn.textContent;
      saveLlamaArgsBtn.textContent = "Сохранение…";
      try {
        if (modelKey) {
          const info = await api("/api/llama/profiles", {
            method: "POST",
            body: JSON.stringify({
              model_key: modelKey,
              launch_args: llamaArgsInput.value.trim(),
            }),
          });
          renderLlamaStatus(info);
        }
        setSettingsDirty(false);
        if (settingsModal) snapshotModalFields(settingsModal);
        showAppToast("Параметры локальной модели сохранены.", "success");
        saveLlamaArgsBtn.textContent = "Сохранено";
        setTimeout(() => {
          saveLlamaArgsBtn.textContent = origText;
        }, 1400);
      } catch (err) {
        llamaErrorBox.textContent = err.message;
        llamaErrorBox.classList.remove("hidden");
        saveLlamaArgsBtn.textContent = origText;
      } finally {
        saveLlamaArgsBtn.disabled = false;
      }
    });
  }

  async function startOrRestartLlamaServer({ isRestart = false } = {}) {
    const modelKey = llamaModelSelect?.value || llamaLastStatus?.active_model || llamaModelsCache[0]?.key || "";
    if (!modelKey || llamaBusy) return false;
    llamaBusy = true;
    if (switchLlamaBtn) switchLlamaBtn.disabled = true;
    if (llamaEnabledToggle) llamaEnabledToggle.disabled = true;
    if (saveLlamaArgsBtn) saveLlamaArgsBtn.disabled = true;
    const origText = switchLlamaBtn ? switchLlamaBtn.textContent : "Перезапустить";
    if (switchLlamaBtn) switchLlamaBtn.textContent = isRestart ? "Перезапуск…" : "Загрузка…";
    if (llamaStatusPill) {
      llamaStatusPill.textContent = "Загружается";
      llamaStatusPill.className = "llama-pill starting";
    }
    if (llamaModeLabel) llamaModeLabel.textContent = "Включено";
    if (llamaActiveLabel) llamaActiveLabel.textContent = `Загружается: ${modelKey}…`;
    if (llamaErrorBox) llamaErrorBox.classList.add("hidden");
    if (llamaLogsDetails) llamaLogsDetails.open = true;
    if (llamaLogsPre) llamaLogsPre.textContent = `[manager] Отправлена команда ${isRestart ? "перезапуска" : "запуска"} ${modelKey}…`;
    ensureLlamaLivePolling();

    try {
      const res = await fetch("/api/llama/switch", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model_key: modelKey,
          launch_args: llamaArgsInput ? llamaArgsInput.value.trim() : "",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const detail = data.detail || {};
        if (detail.llama) renderLlamaStatus(detail.llama);
        throw new Error(detail.message || (typeof detail === "string" ? detail : "Ошибка запуска локальной модели"));
      }
      renderLlamaStatus(data);
      setSettingsDirty(false);
      if (settingsModal) snapshotModalFields(settingsModal);
      showAppToast(isRestart ? "Локальная модель перезапущена." : "Локальная модель запущена.", "success");
      await loadHealth();
      return true;
    } catch (err) {
      if (llamaErrorBox) {
        llamaErrorBox.textContent = err.message || "Ошибка запуска локальной модели";
        llamaErrorBox.classList.remove("hidden");
      }
      if (llamaLogsDetails) llamaLogsDetails.open = true;
      return false;
    } finally {
      llamaBusy = false;
      if (switchLlamaBtn) switchLlamaBtn.textContent = origText;
      await refreshLlamaStatus();
      await loadHealth();
    }
  }

  if (switchLlamaBtn) {
    switchLlamaBtn.addEventListener("click", async () => {
      await startOrRestartLlamaServer({ isRestart: true });
    });
  }

  if (llamaEnabledToggle) {
    llamaEnabledToggle.addEventListener("change", async () => {
      const wantOn = Boolean(llamaEnabledToggle.checked);
      if (llamaBusy) {
        llamaEnabledToggle.checked = !wantOn;
        return;
      }
      if (wantOn) {
        const ok = await startOrRestartLlamaServer({ isRestart: false });
        if (!ok && llamaEnabledToggle) llamaEnabledToggle.checked = false;
      } else {
        llamaBusy = true;
        llamaEnabledToggle.disabled = true;
        if (switchLlamaBtn) switchLlamaBtn.disabled = true;
        try {
          const info = await api("/api/llama/stop", { method: "POST" });
          renderLlamaStatus(info);
          setSettingsDirty(false);
          if (settingsModal) snapshotModalFields(settingsModal);
          showAppToast("Локальная модель остановлена.", "info");
          await loadHealth();
        } catch (err) {
          if (llamaErrorBox) {
            llamaErrorBox.textContent = err.message;
            llamaErrorBox.classList.remove("hidden");
          }
        } finally {
          llamaBusy = false;
          await refreshLlamaStatus();
        }
      }
    });
  }


  if (chatThinkingToggle) {
    chatThinkingToggle.addEventListener("change", async () => {
      const enabled = Boolean(chatThinkingToggle.checked);
      if (composerForm) composerForm.classList.toggle("thinking-active", enabled);
      if (!state.currentChatId) {
        state.pendingThinking = enabled;
        return;
      }
      try {
        const updated = await api(`/api/chats/${state.currentChatId}`, {
          method: "PATCH",
          body: JSON.stringify({ enable_thinking: enabled }),
        });
        if (state.currentChat) {
          state.currentChat.enable_thinking = Boolean(updated.enable_thinking);
        }
      } catch (err) {
        console.error("Failed to toggle per-chat thinking:", err);
      }
    });
  }


  // ---------- Мастер стартового промпта романтической истории ----------
  const storyWizardModal = document.getElementById("storyWizardModal");
  const storyWizardOpenBtn = document.getElementById("storyWizardOpenBtn");
  const closeWizardBtn = document.getElementById("closeWizardBtn");
  const cancelWizardBtn = document.getElementById("cancelWizardBtn");
  const wizardShuffleOptionsBtn = document.getElementById("wizardShuffleOptionsBtn");
  const wizardSourceWorkGroup = document.getElementById("wizardSourceWorkGroup");
  const wizardSourceWorkInput = document.getElementById("wizardSourceWorkInput");
  const wizardSourceWorkHint = document.getElementById("wizardSourceWorkHint");
  const wizardOrientationGroup = document.getElementById("wizardOrientationGroup");
  const wizardLeadStepTitle = document.getElementById("wizardLeadStepTitle");
  const wizardPlotGrid = document.getElementById("wizardPlotGrid");
  const wizardPlotCustomInput = document.getElementById("wizardPlotCustomInput");
  const wizardMaleGrid = document.getElementById("wizardMaleGrid");
  const wizardMaleCustomInput = document.getElementById("wizardMaleCustomInput");
  const wizardRelationsGrid = document.getElementById("wizardRelationsGrid");
  const wizardRelationsCustomInput = document.getElementById("wizardRelationsCustomInput");
  const wizardDramaScale = document.getElementById("wizardDramaScale");
  const wizardDramaBadge = document.getElementById("wizardDramaBadge");
  const wizardDramaHint = document.getElementById("wizardDramaHint");
  const wizardArcGrid = document.getElementById("wizardArcGrid");
  const wizardArcCustomInput = document.getElementById("wizardArcCustomInput");
  const wizardExtraWishesInput = document.getElementById("wizardExtraWishesInput");
  const wizardAutoCharsToggle = document.getElementById("wizardAutoCharsToggle");
  const wizardDisableAutoIllustrateToggle = document.getElementById("wizardDisableAutoIllustrateToggle");
  const wizardAddManualCharBtn = document.getElementById("wizardAddManualCharBtn");
  const wizardManualCharsList = document.getElementById("wizardManualCharsList");
  const wizardGenerateBtn = document.getElementById("wizardGenerateBtn");
  const wizardErrorBox = document.getElementById("wizardErrorBox");
  const wizardResultsBox = document.getElementById("wizardResultsBox");
  const wizardTitleInput = document.getElementById("wizardTitleInput");
  const wizardWorldInput = document.getElementById("wizardWorldInput");
  const wizardProtagInput = document.getElementById("wizardProtagInput");
  const wizardCharsPreview = document.getElementById("wizardCharsPreview");
  const wizardOpeningInput = document.getElementById("wizardOpeningInput");
  const wizardInsertOpeningChk = document.getElementById("wizardInsertOpeningChk");
  const wizardApplyBtn = document.getElementById("wizardApplyBtn");
  const wizardRegenCharsSceneBtn = document.getElementById("wizardRegenCharsSceneBtn");
  let editingWizardCharIndex = null;

  const PLOT_SETTING_POOL = [
    "Мафиозная романтика",
    "Королевский брак",
    "Контракт с миллиардером",
    "Элитарный университет",
    "Тёмное фэнтези",
    "Аристократическая романтика",
    "Офисный роман и большой бизнес",
    "Историческая драма и светский бал",
    "Мистика и сверхъестественная страсть",
    "Мир шоу-бизнеса и славы",
    "Политические интриги и высший свет",
    "Криминальный мир и телохранители",
    "Антиутопия и запретная любовь",
    "Восточная сказка и дворец",
    "Спортивная романтика и большой спорт",
    "Тайное общество и закрытый клуб",
    "Брак по контракту",
    "Современный мегаполис и роскошь",
  ];

  const MALE_ARCHETYPE_POOL = [
    "Властный и сдержанный альфа",
    "Опасный собственник",
    "Холодный аристократ",
    "Харизматичный искуситель",
    "Молчаливый защитник",
    "Циничный карьерист",
    "Дерзкий бунтарь",
    "Загадочный интриган",
    "Ревнивый стратег",
    "Строгий наставник",
    "Благородный рыцарь",
    "Безжалостный лидер",
  ];

  const INITIAL_RELATIONS_OPTIONS = [
    "Вынужденный брак",
    "От ненависти до любви",
    "У мужчины уже есть любимая женщина",
    "Бывшие возлюбленные",
    "Незнакомцы",
    "Фиктивные отношения на публику",
    "Запретная связь",
  ];

  const ROMANCE_ARC_OPTIONS = [
    "Мужчина обязательно влюбится в героиню",
    "Всё зависит от событий и моих решений",
    "Несколько потенциальных возлюбленных (выбор / треугольник)",
    "Медленное сближение (slow burn) через испытания",
    "Страсть с первого дня и борьба за чувства",
  ];

  const DRAMA_HINTS = {
    1: "Лёгкая романтика, чувственность и минимум тяжёлых конфликтов.",
    2: "Умеренная интрига, лёгкая ревность и эмоциональное притяжение.",
    3: "Накал страстей, острые диалоги, соперничество и тайны.",
    4: "Высокая драма, сложные моральные выборы, секреты и риск.",
    5: "Предельный накал, роковые страсти, предательства и борьба за любовь.",
  };

  let wizardGeneratedChars = [];
  let wizardGeneratedLocations = [];
  let wizardGeneratedLocationEdges = [];
  let wizardGeneratedStructures = [];
  let wizardGeneratedNewStructTypes = [];
  let wizardGeneratedCharEdges = [];
  let wizardGeneratedClock = null;
  let wizardPlotPoolOffset = 0;
  let wizardMalePoolOffset = 0;
  const wizardState = {
    plotOptions: PLOT_SETTING_POOL.slice(0, 7),
    maleOptions: MALE_ARCHETYPE_POOL.slice(0, 6),
    selectedPlots: new Set([PLOT_SETTING_POOL[0]]),
    customPlotEnabled: false,
    selectedMales: new Set([MALE_ARCHETYPE_POOL[0]]),
    customMaleEnabled: false,
    selectedRelations: new Set(["От ненависти до любви"]),
    customRelationEnabled: false,
    dramaLevel: 3,
    selectedArcs: new Set([ROMANCE_ARC_OPTIONS[0]]),
    customArcEnabled: false,
  };

  function renderWizardCheckboxGrid(container, options, selectedSet, customEnabled, customInput, onToggleCustom) {
    if (!container) return;
    container.innerHTML = "";
    const allOpts = [...options, "Другое"];
    allOpts.forEach((opt) => {
      const isCustom = opt === "Другое";
      const label = document.createElement("label");
      label.className = "wizard-choice-pill";
      label.title = isCustom ? "Добавить свой вариант вручную" : `Выбрать или сочетать: ${opt}`;
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = opt;
      input.checked = isCustom ? Boolean(customEnabled) : selectedSet.has(opt);
      input.addEventListener("change", () => {
        if (isCustom) {
          onToggleCustom(input.checked);
          if (customInput) {
            customInput.classList.toggle("hidden", !input.checked);
            if (input.checked) customInput.focus();
          }
        } else if (input.checked) {
          selectedSet.add(opt);
        } else {
          selectedSet.delete(opt);
        }
      });
      const span = document.createElement("span");
      span.textContent = opt;
      label.appendChild(input);
      label.appendChild(span);
      container.appendChild(label);
    });
    if (customInput) {
      customInput.classList.toggle("hidden", !customEnabled);
    }
  }

  function renderWizardRelationsGrid() {
    if (!wizardRelationsGrid) return;
    wizardRelationsGrid.innerHTML = "";
    const allOpts = [...INITIAL_RELATIONS_OPTIONS, "Другое"];
    allOpts.forEach((opt) => {
      const isCustom = opt === "Другое";
      const label = document.createElement("label");
      label.className = "wizard-choice-pill";
      label.title = isCustom ? "Добавить свой вариант отношений" : `Выбрать или сочетать: ${opt}`;
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = opt;
      input.checked = isCustom
        ? wizardState.customRelationEnabled
        : wizardState.selectedRelations.has(opt);
      input.addEventListener("change", () => {
        if (isCustom) {
          wizardState.customRelationEnabled = input.checked;
          if (wizardRelationsCustomInput) {
            wizardRelationsCustomInput.classList.toggle("hidden", !input.checked);
            if (input.checked) wizardRelationsCustomInput.focus();
          }
        } else if (input.checked) {
          wizardState.selectedRelations.add(opt);
        } else {
          wizardState.selectedRelations.delete(opt);
        }
      });
      const span = document.createElement("span");
      span.textContent = opt;
      label.appendChild(input);
      label.appendChild(span);
      wizardRelationsGrid.appendChild(label);
    });
    if (wizardRelationsCustomInput) {
      wizardRelationsCustomInput.classList.toggle("hidden", !wizardState.customRelationEnabled);
    }
  }

  function syncWizardDramaUI() {
    const lvl = wizardState.dramaLevel;
    if (wizardDramaBadge) wizardDramaBadge.textContent = `${lvl} / 5`;
    if (wizardDramaHint) wizardDramaHint.textContent = DRAMA_HINTS[lvl] || DRAMA_HINTS[3];
    if (wizardDramaScale) {
      wizardDramaScale.querySelectorAll(".drama-step-btn").forEach((btn) => {
        btn.classList.toggle("active", Number(btn.dataset.drama) === lvl);
      });
    }
  }

  function renderWizardManualChars() {
    if (!wizardManualCharsList) return;
    wizardManualCharsList.innerHTML = "";
    const existing = state.characters || [];
    if (!existing.length) {
      wizardManualCharsList.innerHTML =
        '<div class="wizard-char-meta">Своих персонажей пока нет — их можно добавить кнопкой выше или доверить автогенерации.</div>';
      return;
    }
    existing.forEach((ch) => {
      const div = document.createElement("div");
      div.className = "wizard-char-item wizard-manual-char-row";
      div.innerHTML = `
        <div>
          <strong>${escapeHtml(ch.name)}${ch.role ? ` — ${escapeHtml(ch.role)}` : ""}</strong>
          <div class="wizard-char-meta">Отношения: ${ch.relationship ?? 50}/100${ch.mood ? ` • ${escapeHtml(ch.mood)}` : ""}</div>
        </div>
        <button type="button" class="chat-item-btn danger" title="Удалить персонажа из истории" aria-label="Удалить">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>
        </button>
      `;
      div.querySelector("button").addEventListener("click", async () => {
        if (!state.currentChatId || !ch.id) return;
        await api(`/api/chats/${state.currentChatId}/characters/${ch.id}`, { method: "DELETE" });
        state.characters = state.characters.filter((c) => c.id !== ch.id);
        renderCharacters();
        renderWizardManualChars();
      });
      wizardManualCharsList.appendChild(div);
    });
  }

  function renderAllWizardControls() {
    renderWizardCheckboxGrid(
      wizardPlotGrid,
      wizardState.plotOptions,
      wizardState.selectedPlots,
      wizardState.customPlotEnabled,
      wizardPlotCustomInput,
      (checked) => { wizardState.customPlotEnabled = checked; }
    );
    renderWizardCheckboxGrid(
      wizardMaleGrid,
      wizardState.maleOptions,
      wizardState.selectedMales,
      wizardState.customMaleEnabled,
      wizardMaleCustomInput,
      (checked) => { wizardState.customMaleEnabled = checked; }
    );
    renderWizardRelationsGrid();
    syncWizardDramaUI();
    renderWizardCheckboxGrid(
      wizardArcGrid,
      ROMANCE_ARC_OPTIONS,
      wizardState.selectedArcs,
      wizardState.customArcEnabled,
      wizardArcCustomInput,
      (checked) => { wizardState.customArcEnabled = checked; }
    );
    renderWizardManualChars();
  }

  function rotateFallbackWizardOptions() {
    wizardPlotPoolOffset = (wizardPlotPoolOffset + 5) % PLOT_SETTING_POOL.length;
    wizardMalePoolOffset = (wizardMalePoolOffset + 4) % MALE_ARCHETYPE_POOL.length;
    const nextPlots = [];
    for (let i = 0; i < 7; i += 1) {
      nextPlots.push(PLOT_SETTING_POOL[(wizardPlotPoolOffset + i) % PLOT_SETTING_POOL.length]);
    }
    const nextMales = [];
    for (let i = 0; i < 6; i += 1) {
      nextMales.push(MALE_ARCHETYPE_POOL[(wizardMalePoolOffset + i) % MALE_ARCHETYPE_POOL.length]);
    }
    wizardState.plotOptions = nextPlots;
    wizardState.maleOptions = nextMales;
    if (!wizardState.customPlotEnabled) wizardState.selectedPlots = new Set([nextPlots[0]]);
    if (!wizardState.customMaleEnabled) wizardState.selectedMales = new Set([nextMales[0]]);
    renderAllWizardControls();
  }

  function openStoryWizard() {
    if (!state.currentChat?.story_mode || !storyWizardModal) return;
    if (isStoryConfigured(state.currentChat)) return;
    wizardErrorBox.classList.add("hidden");
    wizardErrorBox.textContent = "";
    wizardResultsBox.classList.add("hidden");
    wizardApplyBtn.disabled = true;
    wizardGeneratedChars = [];
    wizardGeneratedLocations = [];
    wizardGeneratedLocationEdges = [];
    wizardGeneratedCharEdges = [];
    wizardGeneratedClock = null;
    const noneSourceRadio = document.querySelector('input[name="wizardSourceWorkMode"][value="none"]');
    if (noneSourceRadio) noneSourceRadio.checked = true;
    if (wizardSourceWorkInput) {
      wizardSourceWorkInput.value = "";
      wizardSourceWorkInput.classList.add("hidden");
    }
    if (wizardSourceWorkHint) wizardSourceWorkHint.classList.add("hidden");
    const savedOrient = state.currentChat?.protagonist_orientation || "men";
    const orientRadio = document.querySelector(`input[name="wizardOrientation"][value="${savedOrient}"]`);
    if (orientRadio) orientRadio.checked = true;
    if (wizardDisableAutoIllustrateToggle) {
      wizardDisableAutoIllustrateToggle.checked = state.currentChat?.auto_illustrate === false;
    }
    updateWizardOrientationUI();
    renderAllWizardControls();
    storyWizardModal.classList.remove("hidden");
    scheduleAutoResizeAll();
    snapshotModalFields(storyWizardModal);
  }

  function getSelectedWizardOrientation() {
    const checked = document.querySelector('input[name="wizardOrientation"]:checked');
    const val = checked ? checked.value : "men";
    return ["men", "women", "all"].includes(val) ? val : "men";
  }

  function getSelectedSourceWorkMode() {
    const checked = document.querySelector('input[name="wizardSourceWorkMode"]:checked');
    return checked && checked.value === "custom" ? "custom" : "none";
  }

  function updateWizardSourceWorkUI(focusInput = false) {
    const isCustom = getSelectedSourceWorkMode() === "custom";
    if (wizardSourceWorkInput) {
      wizardSourceWorkInput.classList.toggle("hidden", !isCustom);
      if (isCustom && focusInput) {
        wizardSourceWorkInput.focus();
      }
    }
    if (wizardSourceWorkHint) {
      wizardSourceWorkHint.classList.toggle("hidden", !isCustom);
    }
  }

  if (wizardSourceWorkGroup) {
    wizardSourceWorkGroup.addEventListener("change", () => updateWizardSourceWorkUI(true));
  }

  function updateWizardOrientationUI() {
    if (!wizardLeadStepTitle) return;
    const orient = getSelectedWizardOrientation();
    if (orient === "women") {
      wizardLeadStepTitle.innerHTML = '4. Характер главного любовного интереса (девушки) <small>(можно выбрать несколько)</small>';
    } else if (orient === "all") {
      wizardLeadStepTitle.innerHTML = '4. Характер главного любовного интереса <small>(можно выбрать несколько)</small>';
    } else {
      wizardLeadStepTitle.innerHTML = '4. Характер главного героя мужчины <small>(можно выбрать несколько)</small>';
    }
  }

  if (wizardOrientationGroup) {
    wizardOrientationGroup.addEventListener("change", updateWizardOrientationUI);
  }

  async function closeStoryWizard(force = false) {
    if (!force && storyWizardModal && isModalDirty(storyWizardModal)) {
      const ok = await confirmDiscardUnsaved("В мастере создания истории есть несохранённые изменения. Закрыть без сохранения?");
      if (!ok) return;
    }
    if (storyWizardModal) storyWizardModal.classList.add("hidden");
    resetMobileViewport();
  }

  function renderWizardChars(chars) {
    wizardCharsPreview.innerHTML = "";
    if (!chars.length) {
      wizardCharsPreview.innerHTML =
        '<div class="wizard-char-meta">Автогенерация выключена или персонажи появятся по ходу первой сцены.</div>';
      return;
    }
    const ordered = sortCharactersProtagonistFirst(chars);
    wizardGeneratedChars = ordered;
    ordered.forEach((ch, idx) => {
      const isProtag = getCharTagKey(ch) === "protagonist";
      const div = document.createElement("div");
      div.className = `wizard-char-item${isProtag ? " is-protagonist" : ""}`;
      const traits = (ch.traits || []).join(", ");
      const metaParts = [];
      if (ch.mood) metaParts.push(`Настроение: ${escapeHtml(ch.mood)}`);
      if (!isProtag) metaParts.push(`Отношения: ${ch.relationship ?? 45}/100`);
      if (traits) metaParts.push(`Черты: ${escapeHtml(traits)}`);
      div.innerHTML = `
        <div class="wizard-char-top">
          <div class="wizard-char-head">
            <strong>${escapeHtml(ch.name)}${ch.role ? ` — ${escapeHtml(ch.role)}` : ""}</strong>
            ${renderCharTagBadgeHtml(ch)}
          </div>
          <div class="wizard-char-actions">
            <button type="button" class="chat-item-btn edit-wiz-char-btn" title="Редактировать персонажа перед стартом" aria-label="Редактировать"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg></button>
            <button type="button" class="chat-item-btn danger del-wiz-char-btn" title="Убрать персонажа" aria-label="Удалить"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg></button>
          </div>
        </div>
        ${metaParts.length ? `<div class="wizard-char-meta">${metaParts.join(" • ")}</div>` : ""}
        ${ch.notes ? `<div>${escapeHtml(ch.notes)}</div>` : ""}
      `;
      div.querySelector(".edit-wiz-char-btn").addEventListener("click", () => {
        editingWizardCharIndex = idx;
        openCharacterModal({ ...ch, id: "" });
      });
      div.querySelector(".del-wiz-char-btn").addEventListener("click", () => {
        wizardGeneratedChars.splice(idx, 1);
        renderWizardChars(wizardGeneratedChars);
      });
      wizardCharsPreview.appendChild(div);
    });
  }

  if (wizardDramaScale) {
    wizardDramaScale.querySelectorAll(".drama-step-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        wizardState.dramaLevel = Number(btn.dataset.drama) || 3;
        syncWizardDramaUI();
      });
    });
  }

  if (wizardShuffleOptionsBtn) {
    wizardShuffleOptionsBtn.addEventListener("click", async () => {
      wizardShuffleOptionsBtn.disabled = true;
      wizardShuffleOptionsBtn.classList.add("is-spinning");
      try {
        const res = await api("/api/story/wizard-options", { method: "POST" });
        const hasPlots = Array.isArray(res.plot_settings) && res.plot_settings.length >= 5;
        const hasMales = Array.isArray(res.male_archetypes) && res.male_archetypes.length >= 4;
        if (hasPlots || hasMales) {
          if (hasPlots) {
            wizardState.plotOptions = res.plot_settings.slice(0, 7);
            if (!wizardState.customPlotEnabled) wizardState.selectedPlots = new Set([wizardState.plotOptions[0]]);
          }
          if (hasMales) {
            wizardState.maleOptions = res.male_archetypes.slice(0, 6);
            if (!wizardState.customMaleEnabled) wizardState.selectedMales = new Set([wizardState.maleOptions[0]]);
          }
          renderAllWizardControls();
        } else {
          rotateFallbackWizardOptions();
        }
      } catch {
        rotateFallbackWizardOptions();
      } finally {
        wizardShuffleOptionsBtn.disabled = false;
        wizardShuffleOptionsBtn.classList.remove("is-spinning");
      }
    });
  }

  if (wizardAddManualCharBtn) {
    wizardAddManualCharBtn.addEventListener("click", () => {
      openCharacterModal(null);
    });
  }

  if (storyWizardOpenBtn) storyWizardOpenBtn.addEventListener("click", openStoryWizard);
  if (emptyOpenWizardBtn) emptyOpenWizardBtn.addEventListener("click", openStoryWizard);
  if (closeWizardBtn) closeWizardBtn.addEventListener("click", () => closeStoryWizard(false));
  if (cancelWizardBtn) cancelWizardBtn.addEventListener("click", () => closeStoryWizard(false));
  if (storyWizardModal) {
    storyWizardModal.addEventListener("click", (e) => {
      if (e.target === storyWizardModal) closeStoryWizard(false);
    });
  }

  if (wizardGenerateBtn) {
    wizardGenerateBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const sourceWorkMode = getSelectedSourceWorkMode();
      const sourceWork = sourceWorkMode === "custom" ? (wizardSourceWorkInput?.value || "").trim() : "";
      if (sourceWorkMode === "custom" && !sourceWork) {
        wizardErrorBox.textContent = "Укажите название произведения-источника в поле «Другое» или выберите «Без определённого произведения».";
        wizardErrorBox.classList.remove("hidden");
        if (wizardSourceWorkInput) wizardSourceWorkInput.focus();
        return;
      }
      const plotList = Array.from(wizardState.selectedPlots);
      if (wizardState.customPlotEnabled && wizardPlotCustomInput?.value.trim()) {
        plotList.push(wizardPlotCustomInput.value.trim());
      }
      const plotSetting = plotList.join(", ");
      if (!plotSetting && !sourceWork) {
        wizardErrorBox.textContent = "Выберите произведение-источник или хотя бы одну основу сюжета (либо укажите свой вариант в поле «Другое»).";
        wizardErrorBox.classList.remove("hidden");
        return;
      }
      const maleList = Array.from(wizardState.selectedMales);
      if (wizardState.customMaleEnabled && wizardMaleCustomInput?.value.trim()) {
        maleList.push(wizardMaleCustomInput.value.trim());
      }
      const maleArchetype = maleList.join(", ");
      const relations = Array.from(wizardState.selectedRelations);
      if (wizardState.customRelationEnabled && wizardRelationsCustomInput?.value.trim()) {
        relations.push(wizardRelationsCustomInput.value.trim());
      }
      const arcList = Array.from(wizardState.selectedArcs);
      if (wizardState.customArcEnabled && wizardArcCustomInput?.value.trim()) {
        arcList.push(wizardArcCustomInput.value.trim());
      }
      const romanceArc = arcList.join(", ");
      const extraWishes = (wizardExtraWishesInput?.value || "").trim();
      const autoChars = Boolean(wizardAutoCharsToggle?.checked);

      wizardErrorBox.classList.add("hidden");
      wizardGenerateBtn.disabled = true;
      const origText = wizardGenerateBtn.textContent;
      wizardGenerateBtn.textContent = sourceWork ? "Изучаем произведение и создаём мир…" : "Генерация…";
      try {
        const res = await api(`/api/chats/${state.currentChatId}/enhance-story`, {
          method: "POST",
          body: JSON.stringify({
            source_work: sourceWork,
            plot_setting: plotSetting,
            male_lead_archetype: maleArchetype,
            initial_relations: relations,
            drama_level: wizardState.dramaLevel,
            romance_arc: romanceArc,
            extra_wishes: extraWishes,
            protagonist_orientation: getSelectedWizardOrientation(),
            auto_generate_characters: autoChars,
            manual_characters: state.characters || [],
          }),
        });
        wizardTitleInput.value = res.title || state.currentChat.title || "";
        wizardWorldInput.value = res.world_setting || "";
        wizardProtagInput.value = res.protagonist_profile || "";
        scheduleAutoResizeAll();
        wizardOpeningInput.value = res.opening_scene || "";
        wizardGeneratedChars = Array.isArray(res.characters) ? sortCharactersProtagonistFirst(res.characters) : [];
        wizardGeneratedLocations = Array.isArray(res.locations) ? res.locations : [];
        wizardGeneratedLocationEdges = Array.isArray(res.location_edges) ? res.location_edges : [];
        wizardGeneratedCharEdges = Array.isArray(res.character_edges) ? res.character_edges : [];
        wizardGeneratedClock = res.clock && typeof res.clock === "object" ? res.clock : null;
        wizardGeneratedStructures = Array.isArray(res.structures) ? res.structures : [];
        wizardGeneratedNewStructTypes = Array.isArray(res.new_structure_types) ? res.new_structure_types : [];
        renderWizardChars(wizardGeneratedChars);
        wizardResultsBox.classList.remove("hidden");
        wizardApplyBtn.disabled = false;
        wizardResultsBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (err) {
        wizardErrorBox.textContent = err.message || "Не удалось сгенерировать завязку.";
        wizardErrorBox.classList.remove("hidden");
      } finally {
        wizardGenerateBtn.disabled = false;
        wizardGenerateBtn.textContent = origText;
      }
    });
  }

  if (wizardRegenCharsSceneBtn) {
    wizardRegenCharsSceneBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      const worldVal = (wizardWorldInput?.value || "").trim();
      const protagVal = (wizardProtagInput?.value || "").trim();
      if (!worldVal && !protagVal) {
        wizardErrorBox.textContent = "Заполните «Мир и сеттинг» или «Анкету главной героини» перед обновлением.";
        wizardErrorBox.classList.remove("hidden");
        return;
      }
      wizardErrorBox.classList.add("hidden");
      wizardRegenCharsSceneBtn.disabled = true;
      wizardRegenCharsSceneBtn.classList.add("is-spinning");
      const spanEl = wizardRegenCharsSceneBtn.querySelector("span");
      const origLabel = spanEl ? spanEl.textContent : "";
      if (spanEl) spanEl.textContent = "Обновление…";
      try {
        const regenSourceWork = getSelectedSourceWorkMode() === "custom" ? (wizardSourceWorkInput?.value || "").trim() : "";
        const res = await api(`/api/chats/${state.currentChatId}/refresh-story-details`, {
          method: "POST",
          body: JSON.stringify({
            source_work: regenSourceWork,
            title: (wizardTitleInput?.value || "").trim(),
            world_setting: worldVal,
            protagonist_profile: protagVal,
            protagonist_orientation: getSelectedWizardOrientation(),
            auto_generate_characters: Boolean(wizardAutoCharsToggle?.checked),
            manual_characters: state.characters || [],
          }),
        });
        if (typeof res.opening_scene === "string" && res.opening_scene.trim()) {
          wizardOpeningInput.value = res.opening_scene.trim();
        }
        if (Array.isArray(res.characters)) {
          wizardGeneratedChars = sortCharactersProtagonistFirst(res.characters);
          renderWizardChars(wizardGeneratedChars);
        }
        scheduleAutoResizeAll();
      } catch (err) {
        wizardErrorBox.textContent = err.message || "Не удалось обновить персонажей и первую сцену.";
        wizardErrorBox.classList.remove("hidden");
      } finally {
        wizardRegenCharsSceneBtn.disabled = false;
        wizardRegenCharsSceneBtn.classList.remove("is-spinning");
        if (spanEl) spanEl.textContent = origLabel;
      }
    });
  }

  if (wizardApplyBtn) {
    wizardApplyBtn.addEventListener("click", async () => {
      if (!state.currentChatId) return;
      wizardApplyBtn.disabled = true;
      const origText = wizardApplyBtn.textContent;
      wizardApplyBtn.textContent = "Сохранение…";
      try {
        const patch = {
          world_setting: wizardWorldInput.value.trim(),
          protagonist_profile: wizardProtagInput.value.trim(),
          protagonist_orientation: getSelectedWizardOrientation(),
          auto_illustrate: !Boolean(wizardDisableAutoIllustrateToggle?.checked),
        };
        const nextTitle = wizardTitleInput.value.trim();
        if (nextTitle) patch.title = nextTitle;

        const updated = await api(`/api/chats/${state.currentChatId}`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        state.currentChat = { ...state.currentChat, ...updated };
        if (typeof syncChatAutoIllustrateUI === "function") syncChatAutoIllustrateUI();
        if (nextTitle) chatTitle.textContent = nextTitle; chatTitle.title = chatTitle.textContent;

        // 1. Стартовые локации
        if (wizardGeneratedLocations.length) {
          for (const loc of wizardGeneratedLocations) {
            if (!loc || !loc.name) continue;
            await api(`/api/chats/${state.currentChatId}/locations`, {
              method: "POST",
              body: JSON.stringify({
                name: loc.name,
                description: loc.description || "",
                atmosphere: loc.atmosphere || "",
              }),
            }).catch(() => {});
          }
        }
        // 2. Переходы между локациями
        if (wizardGeneratedLocationEdges.length) {
          for (const le of wizardGeneratedLocationEdges) {
            if (!le || !le.from_location || !le.to_location) continue;
            await api(`/api/chats/${state.currentChatId}/location-edges`, {
              method: "POST",
              body: JSON.stringify({
                from_location: le.from_location,
                to_location: le.to_location,
                travel_note: le.travel_note || "",
              }),
            }).catch(() => {});
          }
        }
        // 2b. Новые переиспользуемые типы структур и стартовые структуры (v4.5.1)
        if (wizardGeneratedNewStructTypes.length) {
          for (const nt of wizardGeneratedNewStructTypes) {
            if (!nt || !nt.name) continue;
            await api("/api/structure-types", {
              method: "POST",
              body: JSON.stringify({
                type_key: nt.type_key || "",
                name: nt.name,
                category: nt.category || "custom",
                description: nt.description || "",
                fixed_traits: nt.fixed_traits || {},
                default_zones: nt.default_zones || [],
                default_edges: nt.default_edges || [],
              }),
            }).catch(() => {});
          }
        }
        if (wizardGeneratedStructures.length) {
          for (const stItem of wizardGeneratedStructures) {
            if (!stItem || !stItem.name) continue;
            const hasCustomZones = Array.isArray(stItem.zones) && stItem.zones.length > 0;
            await api(`/api/chats/${state.currentChatId}/structures`, {
              method: "POST",
              body: JSON.stringify({
                name: stItem.name,
                location_name: stItem.location_name || "",
                type_key: stItem.type_key || "",
                type_name: stItem.type_name || "",
                description: stItem.description || "",
                properties: stItem.properties || {},
                from_template: !hasCustomZones && Boolean(stItem.type_key),
                zones: stItem.zones || [],
                zone_edges: stItem.zone_edges || [],
              }),
            }).catch(() => {});
          }
        }
        // 3. Персонажи (с привязкой к стартовым локациям, структурам и зонам)
        if (wizardGeneratedChars.length) {
          for (const ch of wizardGeneratedChars) {
            await api(`/api/chats/${state.currentChatId}/characters`, {
              method: "POST",
              body: JSON.stringify({
                name: ch.name,
                tag: getCharTagKey(ch),
                location_name: ch.location_name || "",
                structure_name: ch.structure_name || "",
                zone_name: ch.zone_name || "",
                role: ch.role || "",
                mood: ch.mood || "",
                relationship: ch.relationship ?? 45,
                traits: ch.traits || [],
                notes: ch.notes || "",
              }),
            });
          }
        }
        // 4. Отношения между NPC
        if (wizardGeneratedCharEdges.length) {
          for (const ce of wizardGeneratedCharEdges) {
            if (!ce || !ce.source_name || !ce.target_name) continue;
            await api(`/api/chats/${state.currentChatId}/character-edges`, {
              method: "POST",
              body: JSON.stringify({
                source_name: ce.source_name,
                target_name: ce.target_name,
                weight: ce.weight ?? 50,
                relation_label: ce.relation_label || "",
                notes: ce.notes || "",
              }),
            }).catch(() => {});
          }
        }
        // 5. Стартовое время, погода и сезон
        if (wizardGeneratedClock) {
          await api(`/api/chats/${state.currentChatId}/clock`, {
            method: "PUT",
            body: JSON.stringify({
              day_number: wizardGeneratedClock.day_number || 1,
              weekday: wizardGeneratedClock.weekday || "",
              time_of_day: wizardGeneratedClock.time_of_day || "",
              exact_time: wizardGeneratedClock.exact_time || "",
              weather: wizardGeneratedClock.weather || "",
              season: wizardGeneratedClock.season || "",
            }),
          }).catch(() => {});
        }
        state.characters = await api(`/api/chats/${state.currentChatId}/characters`);
        state.worldGraph = await api(`/api/chats/${state.currentChatId}/world-graph`);
        renderWorldGraphs();
        syncStoryUI();
        await loadChats();

        if (wizardInsertOpeningChk?.checked && wizardOpeningInput.value.trim()) {
          await api(`/api/chats/${state.currentChatId}/opening-scene`, {
            method: "POST",
            body: JSON.stringify({ content: wizardOpeningInput.value.trim() }),
          });
          await selectChat(state.currentChatId);
        }
        closeStoryWizard(true);
        if (messageInput && !messageInput.disabled) {
          messageInput.focus();
        }
      } catch (err) {
        wizardErrorBox.textContent = err.message || "Ошибка сохранения истории.";
        wizardErrorBox.classList.remove("hidden");
      } finally {
        wizardApplyBtn.disabled = false;
        wizardApplyBtn.textContent = origText;
      }
    });
  }

  // ---------- Импорт истории из ChatGPT или файла ----------
  const importStoryBtn = document.getElementById("importStoryBtn");
  const importStoryModal = document.getElementById("importStoryModal");
  const closeImportModalBtn = document.getElementById("closeImportModalBtn");
  const cancelImportModalBtn = document.getElementById("cancelImportModalBtn");
  const importTabFile = document.getElementById("importTabFile");
  const importTabPaste = document.getElementById("importTabPaste");
  const importTabUrl = document.getElementById("importTabUrl");
  const importFilePane = document.getElementById("importFilePane");
  const importPastePane = document.getElementById("importPastePane");
  const importUrlPane = document.getElementById("importUrlPane");
  const importChatgptUrlInput = document.getElementById("importChatgptUrlInput");
  const importFetchUrlBtn = document.getElementById("importFetchUrlBtn");
  const importFileInput = document.getElementById("importFileInput");
  const importFileLabel = document.getElementById("importFileLabel");
  const importPasteTextarea = document.getElementById("importPasteTextarea");
  const importParseTextBtn = document.getElementById("importParseTextBtn");
  const importErrorBox = document.getElementById("importErrorBox");
  const importPreviewBox = document.getElementById("importPreviewBox");
  const importConvSelectWrap = document.getElementById("importConvSelectWrap");
  const importConvSelect = document.getElementById("importConvSelect");
  const importPreviewStats = document.getElementById("importPreviewStats");
  const importPreviewExcerpt = document.getElementById("importPreviewExcerpt");
  const importTitleInput = document.getElementById("importTitleInput");
  const importAnalyzeToggle = document.getElementById("importAnalyzeToggle");
  const importSubmitBtn = document.getElementById("importSubmitBtn");

  let importState = {
    mode: "file",
    content: "",
    filename: "",
    conversations: [],
    selectedIndex: 0,
  };

  function setImportTab(mode) {
    importState.mode = mode;
    if (importTabFile) importTabFile.classList.toggle("active", mode === "file");
    if (importTabPaste) importTabPaste.classList.toggle("active", mode === "paste");
    if (importTabUrl) importTabUrl.classList.toggle("active", mode === "url");
    if (importFilePane) importFilePane.classList.toggle("hidden", mode !== "file");
    if (importPastePane) importPastePane.classList.toggle("hidden", mode !== "paste");
    if (importUrlPane) importUrlPane.classList.toggle("hidden", mode !== "url");
    if (importErrorBox) importErrorBox.classList.add("hidden");
  }

  function getSelectedImportOrientation() {
    const checked = document.querySelector('input[name="importOrientation"]:checked');
    const val = checked ? checked.value : "men";
    return ["men", "women", "all"].includes(val) ? val : "men";
  }

  async function fetchImportFromChatgptUrl() {
    const urlVal = importChatgptUrlInput ? importChatgptUrlInput.value.trim() : "";
    if (importErrorBox) importErrorBox.classList.add("hidden");
    if (!urlVal) {
      if (importErrorBox) {
        importErrorBox.textContent = "Вставьте публичную ссылку вида https://chatgpt.com/share/...";
        importErrorBox.classList.remove("hidden");
      }
      return;
    }
    if (importFetchUrlBtn) {
      importFetchUrlBtn.disabled = true;
      importFetchUrlBtn.textContent = "Загрузка…";
    }
    try {
      const res = await api("/api/chats/import-url", {
        method: "POST",
        body: JSON.stringify({ url: urlVal }),
      });
      importState.content = res.normalized_content || "";
      importState.filename = res.filename || "chatgpt-share.json";
      importState.conversations = res.conversations || [];
      importState.selectedIndex = 0;
      if (importConvSelect) {
        importConvSelect.innerHTML = "";
        importState.conversations.forEach((c) => {
          const opt = document.createElement("option");
          opt.value = String(c.index);
          opt.textContent = `${c.title} (${c.message_count} сообщ.)`;
          importConvSelect.appendChild(opt);
        });
      }
      renderImportPreview();
    } catch (err) {
      importState.content = "";
      importState.conversations = [];
      renderImportPreview();
      if (importErrorBox) {
        importErrorBox.textContent = err.message || "Не удалось загрузить историю по ссылке.";
        importErrorBox.classList.remove("hidden");
      }
    } finally {
      if (importFetchUrlBtn) {
        importFetchUrlBtn.disabled = false;
        importFetchUrlBtn.textContent = "Загрузить";
      }
    }
  }

  function renderImportPreview() {
    const convs = importState.conversations || [];
    if (!convs.length) {
      if (importPreviewBox) importPreviewBox.classList.add("hidden");
      if (importSubmitBtn) importSubmitBtn.disabled = true;
      return;
    }
    const item = convs[importState.selectedIndex] || convs[0];
    if (importConvSelectWrap) {
      importConvSelectWrap.classList.toggle("hidden", convs.length <= 1);
    }
    if (importPreviewStats) {
      importPreviewStats.textContent =
        `Распознано сообщений: ${item.message_count} (игрок: ${item.user_count}, мастер: ${item.assistant_count})`;
    }
    if (importPreviewExcerpt) {
      importPreviewExcerpt.textContent = item.preview ? `Начало: «${item.preview}»` : "";
    }
    if (importTitleInput && !importTitleInput.value.trim() && item.title) {
      importTitleInput.placeholder = item.title;
    }
    if (importPreviewBox) importPreviewBox.classList.remove("hidden");
    if (importSubmitBtn) importSubmitBtn.disabled = false;
  }

  async function parseImportContent(content, filename = "") {
    if (importErrorBox) importErrorBox.classList.add("hidden");
    importState.content = content;
    importState.filename = filename;
    importState.conversations = [];
    importState.selectedIndex = 0;

    if (!content || !content.trim()) {
      renderImportPreview();
      return;
    }

    try {
      const res = await api("/api/chats/import-parse", {
        method: "POST",
        body: JSON.stringify({ content, filename }),
      });
      importState.conversations = res.conversations || [];
      importState.selectedIndex = 0;
      if (importConvSelect) {
        importConvSelect.innerHTML = "";
        importState.conversations.forEach((c) => {
          const opt = document.createElement("option");
          opt.value = String(c.index);
          opt.textContent = `${c.title} (${c.message_count} сообщ.)`;
          importConvSelect.appendChild(opt);
        });
      }
      renderImportPreview();
    } catch (err) {
      renderImportPreview();
      if (importErrorBox) {
        importErrorBox.textContent = err.message || "Не удалось распознать историю.";
        importErrorBox.classList.remove("hidden");
      }
    }
  }

  function openImportModal() {
    if (!importStoryModal) return;
    closeMobileSidebar();
    importState = { mode: "file", content: "", filename: "", conversations: [], selectedIndex: 0 };
    setImportTab("file");
    if (importFileInput) importFileInput.value = "";
    if (importFileLabel) importFileLabel.textContent = "Выберите файл истории";
    if (importPasteTextarea) importPasteTextarea.value = "";
    if (importChatgptUrlInput) importChatgptUrlInput.value = "";
    const defaultImportOrient = document.querySelector('input[name="importOrientation"][value="men"]');
    if (defaultImportOrient) defaultImportOrient.checked = true;
    if (importTitleInput) {
      importTitleInput.value = "";
      importTitleInput.placeholder = "Оставьте пустым — определится автоматически";
    }
    if (importErrorBox) importErrorBox.classList.add("hidden");
    if (importPreviewBox) importPreviewBox.classList.add("hidden");
    if (importSubmitBtn) {
      importSubmitBtn.disabled = true;
      importSubmitBtn.textContent = "Импортировать историю";
    }
    importStoryModal.classList.remove("hidden");
    snapshotModalFields(importStoryModal);
  }

  async function closeImportModal(force = false) {
    if (!force && importStoryModal && isModalDirty(importStoryModal)) {
      const ok = await confirmDiscardUnsaved("В окне импорта есть введённые данные. Закрыть без импорта?");
      if (!ok) return;
    }
    if (importStoryModal) importStoryModal.classList.add("hidden");
  }

  if (importStoryBtn) importStoryBtn.addEventListener("click", openImportModal);
  if (closeImportModalBtn) closeImportModalBtn.addEventListener("click", () => closeImportModal(false));
  if (cancelImportModalBtn) cancelImportModalBtn.addEventListener("click", () => closeImportModal(false));
  if (importStoryModal) {
    importStoryModal.addEventListener("click", (e) => {
      if (e.target === importStoryModal) closeImportModal(false);
    });
  }
  if (importTabFile) importTabFile.addEventListener("click", () => setImportTab("file"));
  if (importTabPaste) importTabPaste.addEventListener("click", () => setImportTab("paste"));
  if (importTabUrl) importTabUrl.addEventListener("click", () => setImportTab("url"));
  if (importFetchUrlBtn) importFetchUrlBtn.addEventListener("click", fetchImportFromChatgptUrl);
  if (importChatgptUrlInput) {
    importChatgptUrlInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        fetchImportFromChatgptUrl();
      }
    });
  }

  if (importFileInput) {
    importFileInput.addEventListener("change", () => {
      const file = importFileInput.files && importFileInput.files[0];
      if (!file) return;
      if (importFileLabel) importFileLabel.textContent = `Файл: ${file.name}`;
      const reader = new FileReader();
      reader.onerror = () => {
        if (importErrorBox) {
          importErrorBox.textContent = "Не удалось прочитать файл.";
          importErrorBox.classList.remove("hidden");
        }
      };
      reader.onload = () => {
        parseImportContent(String(reader.result || ""), file.name);
      };
      reader.readAsText(file, "utf-8");
    });
  }

  if (importParseTextBtn) {
    importParseTextBtn.addEventListener("click", () => {
      parseImportContent(importPasteTextarea ? importPasteTextarea.value : "", "");
    });
  }

  if (importPasteTextarea) {
    let pasteTimer = null;
    importPasteTextarea.addEventListener("input", () => {
      if (pasteTimer) clearTimeout(pasteTimer);
      pasteTimer = setTimeout(() => {
        if (importState.mode === "paste") {
          parseImportContent(importPasteTextarea.value, "");
        }
      }, 450);
    });
  }

  if (importConvSelect) {
    importConvSelect.addEventListener("change", () => {
      importState.selectedIndex = parseInt(importConvSelect.value, 10) || 0;
      renderImportPreview();
    });
  }

  if (importSubmitBtn) {
    importSubmitBtn.addEventListener("click", async () => {
      if (!importState.content || !importState.conversations.length) return;
      if (importErrorBox) importErrorBox.classList.add("hidden");
      const analyze = importAnalyzeToggle ? Boolean(importAnalyzeToggle.checked) : true;
      importSubmitBtn.disabled = true;
      importSubmitBtn.textContent = analyze ? "Импорт и анализ истории…" : "Импорт…";
      try {
        const res = await api("/api/chats/import-story", {
          method: "POST",
          body: JSON.stringify({
            content: importState.content,
            filename: importState.filename,
            conversation_index: importState.selectedIndex,
            title: importTitleInput ? importTitleInput.value.trim() : "",
            protagonist_orientation: getSelectedImportOrientation(),
            analyze_with_ai: analyze,
          }),
        });
        closeImportModal(true);
        await loadChats();
        if (res && res.chat && res.chat.id) {
          await selectChat(res.chat.id);
          if (window.innerWidth > 960) setStoryPanelOpen(true);
        }
        if (res && res.warning) {
          await showConfirmDialog({
            title: "Импорт завершён",
            message: res.warning,
            confirmText: "Понятно",
            cancelText: "Закрыть",
          });
        }
      } catch (err) {
        if (importErrorBox) {
          importErrorBox.textContent = err.message || "Ошибка при импорте истории.";
          importErrorBox.classList.remove("hidden");
        }
      } finally {
        importSubmitBtn.disabled = false;
        importSubmitBtn.textContent = "Импортировать историю";
      }
    });
  }


  initChangelogUI({
    onCloseMobileSidebar: () => toggleMobileSidebar(false),
    onResetMobileViewport: resetMobileViewport,
  });

  // =========================================================================
  // Интерактивное обучение по режиму «История» (Lust & Love Master)
  // =========================================================================
  const startTutorialBtn = document.getElementById("startTutorialBtn");
  const storyTourLayer = document.getElementById("storyTourLayer");
  const tourBackdropClick = document.getElementById("tourBackdropClick");
  const storyTourSpotlight = document.getElementById("storyTourSpotlight");
  const storyTourCard = document.getElementById("storyTourCard");
  const tourStepCounter = document.getElementById("tourStepCounter");
  const tourProgressFill = document.getElementById("tourProgressFill");
  const tourCloseBtn = document.getElementById("tourCloseBtn");
  const tourTitle = document.getElementById("tourTitle");
  const tourBody = document.getElementById("tourBody");
  const tourPrevBtn = document.getElementById("tourPrevBtn");
  const tourNextBtn = document.getElementById("tourNextBtn");

  const tutorialPickerModal = document.getElementById("tutorialPickerModal");
  const tutorialPickerCloseBtn = document.getElementById("tutorialPickerCloseBtn");
  const gsTutorialBtn = document.getElementById("gsTutorialBtn");

  let tourActive = false;
  let activeTourId = "general";
  let tourIndex = 0;
  let tourSavedState = null;
  let tourRepositionTimer1 = null;
  let tourRepositionTimer2 = null;
  let tourRafId = null;

  function getStoryTutorialSteps() {
    const tours = window.STORY_TUTORIAL_TOURS || {};
    if (tours[activeTourId] && Array.isArray(tours[activeTourId].steps)) {
      return tours[activeTourId].steps;
    }
    return Array.isArray(window.STORY_TUTORIAL_STEPS) ? window.STORY_TUTORIAL_STEPS : [];
  }

  function clearTourTimers() {
    if (tourRepositionTimer1) {
      clearTimeout(tourRepositionTimer1);
      tourRepositionTimer1 = null;
    }
    if (tourRepositionTimer2) {
      clearTimeout(tourRepositionTimer2);
      tourRepositionTimer2 = null;
    }
    if (tourRafId) {
      cancelAnimationFrame(tourRafId);
      tourRafId = null;
    }
  }

  function snapshotUiBeforeTour() {
    return {
      desktopSidebarCollapsed: appShell ? appShell.classList.contains("sidebar-collapsed") : false,
      mobileSidebarOpen: sidebar ? sidebar.classList.contains("open") : false,
      storyPanelOpen: Boolean(state.storyPanelOpen),
      storyPanelHidden: storyPanel ? storyPanel.classList.contains("hidden") : true,
      storyTab: state.storyTab || "characters",
      wizardHidden: storyWizardModal ? storyWizardModal.classList.contains("hidden") : true,
      continueHidden: continueSceneBtn ? continueSceneBtn.classList.contains("hidden") : true,
      sendMenuHidden: storySendMenu ? storySendMenu.classList.contains("hidden") : true,
      plusMenuHidden: composerPlusMenu ? composerPlusMenu.classList.contains("hidden") : true,
      graphStudioHidden: document.getElementById("graphStudioModal")?.classList.contains("hidden") ?? true,
      statusBarHidden: storyStatusBar ? storyStatusBar.classList.contains("hidden") : true,
    };
  }

  function restoreUiAfterTour() {
    if (!tourSavedState) return;
    const saved = tourSavedState;
    tourSavedState = null;

    if (storyWizardModal) {
      storyWizardModal.classList.toggle("hidden", saved.wizardHidden);
    }
    setStorySendMenuOpen(!saved.sendMenuHidden);
    setPlusMenuOpen(!saved.plusMenuHidden);
    if (continueSceneBtn) {
      continueSceneBtn.classList.toggle("hidden", saved.continueHidden);
    }
    const gsModalEl = document.getElementById("graphStudioModal");
    if (gsModalEl) {
      gsModalEl.classList.toggle("hidden", saved.graphStudioHidden);
    }
    if (storyStatusBar) {
      storyStatusBar.classList.toggle("hidden", saved.statusBarHidden);
      if (!saved.statusBarHidden) requestAnimationFrame(() => positionFloatingStatusBar(false));
    }

    if (storyPanel) {
      storyPanel.classList.toggle("hidden", saved.storyPanelHidden);
      storyPanel.classList.toggle("open", saved.storyPanelOpen && !saved.storyPanelHidden);
      if (storyBackdrop) {
        storyBackdrop.classList.toggle(
          "open",
          saved.storyPanelOpen && !saved.storyPanelHidden && window.innerWidth <= 960
        );
      }
      if (storyPanelToggleBtn) {
        storyPanelToggleBtn.classList.toggle("active-btn", saved.storyPanelOpen && !saved.storyPanelHidden);
      }
    }
    state.storyPanelOpen = saved.storyPanelOpen;
    setStoryTab(saved.storyTab);

    if (window.innerWidth > 960) {
      if (appShell) appShell.classList.toggle("sidebar-collapsed", saved.desktopSidebarCollapsed);
    } else {
      if (sidebar) sidebar.classList.toggle("open", saved.mobileSidebarOpen);
      if (sidebarBackdrop) sidebarBackdrop.classList.toggle("open", saved.mobileSidebarOpen);
    }
    resetMobileViewport();
  }

  function applyTourAction(action, step = null) {
    // Сбрасываем временные всплывающие окна перед применением действия шага
    closeUserPopover();
    if (changelogModal && !changelogModal.classList.contains("hidden")) {
      changelogModal.classList.add("hidden");
    }
    if (storyWizardModal) storyWizardModal.classList.add("hidden");
    if (action !== "open_settings_models" && action !== "open_settings_secrets" && settingsModal && !settingsModal.classList.contains("hidden")) {
      settingsModal.classList.add("hidden");
    }
    if (action !== "open_graph_studio") {
      document.getElementById("graphStudioModal")?.classList.add("hidden");
      document.getElementById("gsInspector")?.classList.remove("tour-force-open");
    }
    if (action !== "open_structure_studio") {
      document.getElementById("structureStudioModal")?.classList.add("hidden");
    }
    setStorySendMenuOpen(false);
    setPlusMenuOpen(false);

    const isMobile = window.innerWidth <= 960;

    switch (action) {
      case "open_sidebar": {
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (isMobile) {
          if (sidebar) sidebar.classList.add("open");
          if (sidebarBackdrop) sidebarBackdrop.classList.add("open");
        } else if (appShell) {
          appShell.classList.remove("sidebar-collapsed");
        }
        break;
      }
      case "open_wizard": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (storyWizardModal) {
          if (typeof updateWizardOrientationUI === "function") updateWizardOrientationUI();
          if (typeof renderAllWizardControls === "function") renderAllWizardControls();
          storyWizardModal.classList.remove("hidden");
          if (typeof scheduleAutoResizeAll === "function") scheduleAutoResizeAll();
        }
        break;
      }
      case "open_story_characters":
      case "open_story_world":
      case "open_story_scene":
      case "open_story_graph": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) {
          storyPanel.classList.remove("hidden");
          storyPanel.classList.add("open");
        }
        if (storyBackdrop) {
          storyBackdrop.classList.toggle("open", isMobile);
        }
        const targetTab =
          action === "open_story_characters"
            ? "characters"
            : action === "open_story_graph"
              ? "graph"
              : "world";
        setStoryTab(targetTab);
        break;
      }
      case "close_all_panels": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        break;
      }
      case "open_send_menu": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (continueSceneBtn) continueSceneBtn.classList.remove("hidden");
        setStorySendMenuOpen(true);
        break;
      }
      case "close_send_menu": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (continueSceneBtn) continueSceneBtn.classList.remove("hidden");
        setStorySendMenuOpen(false);
        break;
      }
      case "open_plus_menu": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        setPlusMenuOpen(true);
        break;
      }
      case "show_floating_status": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (storyStatusBar) {
          storyStatusBar.classList.remove("hidden");
          requestAnimationFrame(() => positionFloatingStatusBar(false));
        }
        break;
      }
      case "open_graph_studio": {
        if (isMobile) closeMobileSidebar();
        const gsModal = document.getElementById("graphStudioModal");
        if (gsModal && gsModal.classList.contains("hidden") && graphStudio && typeof graphStudio.open === "function") {
          graphStudio.open("relationships");
        }
        const gsInsp = document.getElementById("gsInspector");
        if (gsInsp) {
          gsInsp.classList.toggle("tour-force-open", Boolean(step && step.selector === "#gsInspector"));
        }
        break;
      }
      case "open_structure_studio": {
        if (isMobile) closeMobileSidebar();
        const ssModal = document.getElementById("structureStudioModal");
        if (ssModal && ssModal.classList.contains("hidden") && structureStudio && typeof structureStudio.open === "function") {
          structureStudio.open();
        }
        break;
      }
      case "open_settings_models": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (settingsModal && settingsModal.classList.contains("hidden")) {
          openSettings("models", { expandModelSection: "api" });
        } else if (typeof switchSettingsTab === "function") {
          switchSettingsTab("models");
          const apiCard = document.getElementById("geminiHybridCard");
          if (apiCard) apiCard.open = true;
        }
        if (step && step.selector) {
          setTimeout(() => {
            const target = document.querySelector(step.selector);
            if (target) {
              let p = target.closest("details");
              while (p) {
                p.open = true;
                p = p.parentElement ? p.parentElement.closest("details") : null;
              }
              if (typeof target.scrollIntoView === "function") {
                target.scrollIntoView({ behavior: "smooth", block: "center" });
              }
            }
          }, 90);
        }
        break;
      }
      case "open_settings_secrets": {
        if (isMobile) closeMobileSidebar();
        if (storyPanel) storyPanel.classList.remove("open");
        if (storyBackdrop) storyBackdrop.classList.remove("open");
        if (settingsModal && settingsModal.classList.contains("hidden")) {
          openSettings("secrets");
        } else if (typeof switchSettingsTab === "function") {
          switchSettingsTab("secrets");
        }
        if (step && step.selector) {
          setTimeout(() => {
            const target = document.querySelector(step.selector);
            if (target) {
              if (target.tagName === "DETAILS") target.open = true;
              let p = target.closest("details");
              while (p) {
                p.open = true;
                p = p.parentElement ? p.parentElement.closest("details") : null;
              }
              if (typeof target.scrollIntoView === "function") {
                target.scrollIntoView({ behavior: "smooth", block: "center" });
              }
            }
          }, 90);
        }
        break;
      }
      default:
        break;
    }
  }

  function positionTourElements(targetEl) {
    if (!tourActive || !storyTourSpotlight || !storyTourCard) return;

    const vv = window.visualViewport;
    const vw = vv ? Math.round(vv.width) : window.innerWidth;
    const vh = vv ? Math.round(vv.height) : window.innerHeight;
    const margin = vw <= 760 ? 10 : 12;

    // Сбрасываем временные ограничения высоты перед замером натуральной высоты карточки
    storyTourCard.style.maxHeight = "";
    storyTourCard.style.overflowY = "";

    if (!targetEl) {
      storyTourSpotlight.style.left = `${vw / 2}px`;
      storyTourSpotlight.style.top = `${vh / 2}px`;
      storyTourSpotlight.style.width = "0px";
      storyTourSpotlight.style.height = "0px";
      const cardRect = storyTourCard.getBoundingClientRect();
      storyTourCard.style.left = `${Math.max(margin, (vw - cardRect.width) / 2)}px`;
      storyTourCard.style.top = `${Math.max(margin, (vh - cardRect.height) / 2)}px`;
      return;
    }

    const rect = targetEl.getBoundingClientRect();
    const safeBottom = vw <= 760 ? 14 : 0;
    if (rect.width < 2 || rect.height < 2) {
      storyTourSpotlight.style.left = `${vw / 2}px`;
      storyTourSpotlight.style.top = `${vh / 2}px`;
      storyTourSpotlight.style.width = "0px";
      storyTourSpotlight.style.height = "0px";
      const cRect = storyTourCard.getBoundingClientRect();
      const cW = cRect.width || Math.min(368, vw - margin * 2);
      const cH = Math.min(cRect.height || 180, vh - margin * 2 - safeBottom);
      storyTourCard.style.maxHeight = `${Math.max(150, vh - margin * 2 - safeBottom)}px`;
      storyTourCard.style.overflowY = "auto";
      storyTourCard.style.left = `${Math.max(margin, (vw - cW) / 2)}px`;
      storyTourCard.style.top = `${Math.max(margin, (vh - safeBottom - cH) / 2)}px`;
      return;
    }

    const pad = 6;
    const spotLeft = Math.max(4, Math.min(vw - 28, rect.left - pad));
    const spotTop = Math.max(4, Math.min(vh - 28, rect.top - pad));
    const spotRight = Math.min(vw - 4, Math.max(spotLeft + 24, rect.right + pad));
    const spotBottom = Math.min(vh - 4, Math.max(spotTop + 24, rect.bottom + pad));
    const spotWidth = spotRight - spotLeft;
    const spotHeight = spotBottom - spotTop;

    storyTourSpotlight.style.left = `${spotLeft}px`;
    storyTourSpotlight.style.top = `${spotTop}px`;
    storyTourSpotlight.style.width = `${spotWidth}px`;
    storyTourSpotlight.style.height = `${spotHeight}px`;

    const cardRect = storyTourCard.getBoundingClientRect();
    const cardW = cardRect.width || Math.min(368, vw - margin * 2);
    const cardH = cardRect.height || 180;
    const gap = 12;

    const availBelow = vh - safeBottom - spotBottom - gap - margin;
    const availAbove = spotTop - gap - margin;
    const availRight = vw - spotRight - gap - margin;
    const availLeft = spotLeft - gap - margin;

    let cardLeft;
    let cardTop;
    let effectiveCardH = cardH;

    if (availBelow >= cardH) {
      cardTop = spotBottom + gap;
      cardLeft = spotLeft + spotWidth / 2 - cardW / 2;
    } else if (availAbove >= cardH) {
      cardTop = spotTop - cardH - gap;
      cardLeft = spotLeft + spotWidth / 2 - cardW / 2;
    } else if (vw > 760 && availRight >= cardW) {
      cardLeft = spotRight + gap;
      cardTop = spotTop + spotHeight / 2 - cardH / 2;
    } else if (vw > 760 && availLeft >= cardW) {
      cardLeft = spotLeft - cardW - gap;
      cardTop = spotTop + spotHeight / 2 - cardH / 2;
    } else if (Math.max(availAbove, availBelow) < 145) {
      // Цель занимает почти весь экран (например, холст графа на мобильном):
      // не сжимаем карточку в узкую щель, а аккуратно размещаем поверх нижней части экрана
      const cappedH = Math.max(156, Math.min(280, Math.floor(vh * 0.44)));
      storyTourCard.style.maxHeight = `${cappedH}px`;
      storyTourCard.style.overflowY = "auto";
      effectiveCardH = Math.min(cardH, cappedH);
      cardLeft = (vw - cardW) / 2;
      cardTop = vh - margin - safeBottom - effectiveCardH;
    } else {
      // Размещаем карточку строго в большей свободной зоне с внутренним скроллом
      cardLeft = (vw - cardW) / 2;
      if (availAbove >= availBelow) {
        const cappedH = Math.max(145, Math.floor(availAbove));
        storyTourCard.style.maxHeight = `${cappedH}px`;
        storyTourCard.style.overflowY = "auto";
        effectiveCardH = Math.min(cardH, cappedH);
        cardTop = Math.max(margin, spotTop - gap - effectiveCardH);
      } else {
        const cappedH = Math.max(145, Math.floor(availBelow));
        storyTourCard.style.maxHeight = `${cappedH}px`;
        storyTourCard.style.overflowY = "auto";
        effectiveCardH = Math.min(cardH, cappedH);
        cardTop = Math.min(vh - margin - safeBottom - effectiveCardH, spotBottom + gap);
      }
    }

    const maxCardTop = Math.max(margin, vh - margin - safeBottom - Math.min(effectiveCardH, vh - margin * 2 - safeBottom));
    cardLeft = Math.max(margin, Math.min(vw - cardW - margin, cardLeft));
    cardTop = Math.max(margin, Math.min(maxCardTop, cardTop));

    storyTourCard.style.left = `${cardLeft}px`;
    storyTourCard.style.top = `${cardTop}px`;
  }

  function renderTourStep(index) {
    const steps = getStoryTutorialSteps();
    if (!steps.length || !storyTourLayer) {
      endStoryTutorial();
      return;
    }

    clearTourTimers();
    tourIndex = Math.max(0, Math.min(steps.length - 1, index));
    const step = steps[tourIndex];

    applyTourAction(step.action, step);

    if (tourStepCounter) {
      tourStepCounter.textContent = `Шаг ${tourIndex + 1} из ${steps.length}`;
    }
    if (tourProgressFill) {
      const pct = Math.round(((tourIndex + 1) / steps.length) * 100);
      tourProgressFill.style.width = `${pct}%`;
    }
    if (tourTitle) tourTitle.textContent = step.title || "";
    if (tourBody) tourBody.textContent = step.body || "";

    if (tourPrevBtn) {
      tourPrevBtn.disabled = tourIndex === 0;
      tourPrevBtn.classList.toggle("hidden", tourIndex === 0);
    }
    if (tourNextBtn) {
      tourNextBtn.textContent = tourIndex === steps.length - 1 ? "Готово" : "Далее";
    }

    const locateAndAlign = () => {
      if (!tourActive) return;
      const targetEl = step.selector ? document.querySelector(step.selector) : null;
      if (targetEl && typeof targetEl.scrollIntoView === "function") {
        const insideScrollable = Boolean(
          targetEl.closest(".modal-body, .story-tab-body, .chat-list")
        );
        targetEl.scrollIntoView({
          behavior: "auto",
          block: insideScrollable ? "start" : "nearest",
          inline: "nearest",
        });
      }
      positionTourElements(targetEl);
    };

    // Первый расчёт после открытия панели/вкладки и повторный — после завершения CSS-анимации
    tourRafId = requestAnimationFrame(locateAndAlign);
    tourRepositionTimer1 = setTimeout(() => {
      if (!tourActive) return;
      const targetEl = step.selector ? document.querySelector(step.selector) : null;
      positionTourElements(targetEl);
    }, 180);
    tourRepositionTimer2 = setTimeout(() => {
      if (!tourActive) return;
      const targetEl = step.selector ? document.querySelector(step.selector) : null;
      positionTourElements(targetEl);
    }, 340);
  }

  function startStoryTutorial(tourId = "general") {
    activeTourId = tourId || "general";
    if (tutorialPickerModal) tutorialPickerModal.classList.add("hidden");
    const steps = getStoryTutorialSteps();
    if (!steps.length || !storyTourLayer) return;
    if (tourActive) {
      renderTourStep(0);
      return;
    }
    tourSavedState = snapshotUiBeforeTour();
    tourActive = true;
    storyTourLayer.classList.remove("hidden");
    renderTourStep(0);
  }

  function endStoryTutorial() {
    if (!tourActive) return;
    clearTourTimers();
    tourActive = false;
    document.getElementById("gsInspector")?.classList.remove("tour-force-open");
    if (storyTourLayer) storyTourLayer.classList.add("hidden");
    restoreUiAfterTour();
  }

  if (startTutorialBtn) {
    startTutorialBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (tutorialPickerModal) {
        tutorialPickerModal.classList.remove("hidden");
      } else {
        startStoryTutorial("general");
      }
    });
  }
  if (tutorialPickerCloseBtn) {
    tutorialPickerCloseBtn.addEventListener("click", () => {
      tutorialPickerModal?.classList.add("hidden");
    });
  }
  if (tutorialPickerModal) {
    tutorialPickerModal.addEventListener("click", (e) => {
      if (e.target === tutorialPickerModal) tutorialPickerModal.classList.add("hidden");
    });
    tutorialPickerModal.querySelectorAll("[data-tour-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tid = btn.getAttribute("data-tour-id") || "general";
        startStoryTutorial(tid);
      });
    });
  }
  if (gsTutorialBtn) {
    gsTutorialBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startStoryTutorial("graphs");
    });
  }
  const ssTutorialBtn = document.getElementById("ssTutorialBtn");
  if (ssTutorialBtn) {
    ssTutorialBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startStoryTutorial("structures");
    });
  }
  if (tourCloseBtn) {
    tourCloseBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      endStoryTutorial();
    });
  }
  if (tourBackdropClick) {
    tourBackdropClick.addEventListener("click", (e) => {
      e.stopPropagation();
      endStoryTutorial();
    });
  }
  if (tourPrevBtn) {
    tourPrevBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (tourIndex > 0) renderTourStep(tourIndex - 1);
    });
  }
  if (tourNextBtn) {
    tourNextBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const steps = getStoryTutorialSteps();
      if (tourIndex < steps.length - 1) {
        renderTourStep(tourIndex + 1);
      } else {
        endStoryTutorial();
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if (!tourActive) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      endStoryTutorial();
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      const steps = getStoryTutorialSteps();
      if (tourIndex < steps.length - 1) renderTourStep(tourIndex + 1);
      else endStoryTutorial();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      if (tourIndex > 0) renderTourStep(tourIndex - 1);
    }
  });

  window.addEventListener("resize", () => {
    if (!tourActive) return;
    const steps = getStoryTutorialSteps();
    const step = steps[tourIndex];
    const targetEl = step && step.selector ? document.querySelector(step.selector) : null;
    positionTourElements(targetEl);
  });


  // Переключатели видимости пароля (глаз закрыт — скрыт, глаз открыт — показан)
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const showing = input.type === "password";
      input.type = showing ? "text" : "password";
      const closedIcon = btn.querySelector(".pw-eye-closed");
      const openIcon = btn.querySelector(".pw-eye-open");
      if (closedIcon) closedIcon.classList.toggle("hidden", showing);
      if (openIcon) openIcon.classList.toggle("hidden", !showing);
      btn.setAttribute("aria-pressed", showing ? "true" : "false");
      btn.title = showing ? "Скрыть пароль" : "Показать пароль";
      btn.setAttribute("aria-label", showing ? "Скрыть пароль" : "Показать пароль");
      input.focus();
    });
  });


  // ---------- Правовая информация (Соглашение, Конфиденциальность, Лицензия) ----------
  const legalModal = document.getElementById("legalModal");
  const legalModalCloseBtn = document.getElementById("legalModalCloseBtn");
  const popoverLegalBtn = document.getElementById("popoverLegalBtn");

  function switchLegalTab(tabName = "terms") {
    if (!legalModal) return;
    const validTabs = ["terms", "privacy", "license"];
    const target = validTabs.includes(tabName) ? tabName : "terms";
    legalModal.querySelectorAll("[data-legal-tab]").forEach((btn) => {
      const active = btn.dataset.legalTab === target;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    legalModal.querySelectorAll("[data-legal-pane]").forEach((pane) => {
      pane.classList.toggle("hidden", pane.dataset.legalPane !== target);
    });
    const body = legalModal.querySelector(".legal-body");
    if (body) body.scrollTop = 0;
  }

  // Однократное окно подтверждения условий использования (18+) для старых аккаунтов (v4.5.7)
  const legalConsentModal = document.getElementById("legalConsentModal");
  const legalConsentCheckbox = document.getElementById("legalConsentCheckbox");
  const legalConsentAcceptBtn = document.getElementById("legalConsentAcceptBtn");
  const legalConsentLogoutBtn = document.getElementById("legalConsentLogoutBtn");
  const legalConsentError = document.getElementById("legalConsentError");

  function maybeShowLegalConsentModal(user) {
    if (!legalConsentModal || !user || !user.needs_legal_consent) return false;
    if (legalConsentCheckbox) legalConsentCheckbox.checked = false;
    if (legalConsentAcceptBtn) legalConsentAcceptBtn.disabled = true;
    if (legalConsentError) {
      legalConsentError.textContent = "";
      legalConsentError.classList.add("hidden");
    }
    legalConsentModal.classList.remove("hidden");
    return true;
  }

  legalConsentCheckbox?.addEventListener("change", () => {
    if (legalConsentAcceptBtn) {
      legalConsentAcceptBtn.disabled = !legalConsentCheckbox.checked;
    }
  });

  document.getElementById("lcOpenTermsBtn")?.addEventListener("click", () => openLegalModal("terms"));
  document.getElementById("lcOpenPrivacyBtn")?.addEventListener("click", () => openLegalModal("privacy"));
  document.getElementById("lcOpenLicenseBtn")?.addEventListener("click", () => openLegalModal("license"));

  legalConsentAcceptBtn?.addEventListener("click", async () => {
    if (!legalConsentCheckbox?.checked) return;
    legalConsentAcceptBtn.disabled = true;
    if (legalConsentError) legalConsentError.classList.add("hidden");
    try {
      const res = await api("/api/auth/accept-legal", { method: "POST" });
      if (res && res.user) {
        state.user = res.user;
      }
      legalConsentModal?.classList.add("hidden");
      maybeShowWhatsNewModal();
    } catch (err) {
      if (legalConsentError) {
        legalConsentError.textContent = err.message || "Не удалось сохранить согласие. Попробуйте ещё раз.";
        legalConsentError.classList.remove("hidden");
      }
      legalConsentAcceptBtn.disabled = false;
    }
  });

  legalConsentLogoutBtn?.addEventListener("click", async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (_) {}
    legalConsentModal?.classList.add("hidden");
    window.location.reload();
  });

  function openLegalModal(tabName = "terms") {
    if (!legalModal) return;
    closeUserPopover();
    switchLegalTab(tabName);
    legalModal.classList.remove("hidden");
  }

  function closeLegalModal() {
    if (!legalModal) return;
    legalModal.classList.add("hidden");
  }

  if (popoverLegalBtn) {
    popoverLegalBtn.addEventListener("click", () => openLegalModal("terms"));
  }
  if (legalModalCloseBtn) {
    legalModalCloseBtn.addEventListener("click", closeLegalModal);
  }
  if (legalModal) {
    legalModal.addEventListener("click", (e) => {
      if (e.target === legalModal) closeLegalModal();
    });
    legalModal.querySelectorAll("[data-legal-tab]").forEach((btn) => {
      btn.addEventListener("click", () => switchLegalTab(btn.dataset.legalTab));
    });
  }
  document.querySelectorAll("[data-open-legal-tab]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      openLegalModal(btn.dataset.openLegalTab || "terms");
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && legalModal && !legalModal.classList.contains("hidden")) {
      closeLegalModal();
    }
  });
  const regLegalConsentCheckEl = document.getElementById("regLegalConsentCheck");
  if (regLegalConsentCheckEl) {
    regLegalConsentCheckEl.addEventListener("change", () => {
      const err = document.getElementById("regLegalConsentError");
      if (regLegalConsentCheckEl.checked && err) {
        err.textContent = "";
        err.classList.add("hidden");
      }
    });
  }

  initStoryImageLightbox();

  function ensureStoryImageBox(wrapper) {
    if (!wrapper) return null;
    let box = wrapper.querySelector(".msg-story-image-box");
    if (!box) {
      box = document.createElement("div");
      box.className = "msg-story-image-box";
      wrapper.appendChild(box);
    }
    return box;
  }

  const IMAGE_GEN_STEPS = [
    { key: "gpu", label: "GPU" },
    { key: "comfy", label: "ComfyUI" },
    { key: "graph", label: "Граф" },
    { key: "render", label: "Рендер" },
    { key: "final", label: "Финал" },
  ];

  const activeImagePollers = new Set();
  let imageGenElapsedTimer = null;

  function formatImageElapsed(startedAt) {
    const sec = Math.max(0, Math.floor((Date.now() - (startedAt || Date.now())) / 1000));
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function mapImageStageToStepIndex(stage) {
    switch (stage) {
      case "queued":
      case "gpu_check":
      case "vram_swap":
        return 0;
      case "starting_comfyui":
        return 1;
      case "preparing":
        return 2;
      case "rendering":
        return 3;
      case "downloading":
      case "restoring":
        return 4;
      case "done":
        return 5;
      default:
        return 0;
    }
  }

  function ensureImageGenElapsedTimer() {
    if (state.pendingImageJobs.size === 0 && state.pendingVideoJobs.size === 0) {
      if (imageGenElapsedTimer) {
        clearInterval(imageGenElapsedTimer);
        imageGenElapsedTimer = null;
      }
      return;
    }
    if (imageGenElapsedTimer) return;
    imageGenElapsedTimer = setInterval(() => {
      if (state.pendingImageJobs.size === 0 && state.pendingVideoJobs.size === 0) {
        clearInterval(imageGenElapsedTimer);
        imageGenElapsedTimer = null;
        return;
      }
      for (const [mId, job] of state.pendingImageJobs.entries()) {
        if (!job || String(job.chatId) !== String(state.currentChatId)) continue;
        const timerEl = messagesList?.querySelector(
          `.message[data-msg-id="${mId}"] .msg-story-image-box .msg-img-progress-timer`
        );
        if (timerEl) {
          timerEl.textContent = formatImageElapsed(job.startedAt);
        }
      }
      for (const [mId, job] of state.pendingVideoJobs.entries()) {
        if (!job || String(job.chatId) !== String(state.currentChatId)) continue;
        const timerEl = messagesList?.querySelector(
          `.message[data-msg-id="${mId}"] .msg-story-video-box .msg-img-progress-timer`
        );
        if (timerEl) {
          timerEl.textContent = formatImageElapsed(job.startedAt);
        }
      }
    }, 1000);
  }

  const IMAGE_DOWNLOAD_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>';

  function parseImageUrls(imageUrl) {
    if (Array.isArray(imageUrl)) {
      return imageUrl.map((u) => String(u || "").trim()).filter(Boolean);
    }
    return String(imageUrl || "")
      .split("|")
      .map((u) => u.trim())
      .filter(Boolean);
  }

  const IMAGE_ANIMATE_CORNER_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="6" width="15" height="12" rx="2.5"/><path d="M17 10l5-3v10l-5-3z"/></svg>';
  const IMAGE_REGEN_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/></svg>';

  async function sendGeneratedImageToVideoComposer(imgUrl, filename = "frame.png") {
    if (!imgUrl || state.currentChat?.story_mode) return;
    if (!state.videoGenEnabled) {
      showAppToast("Включите генерацию видео в Настройки → Модели → Локальная генерация видео.", "warning");
      return;
    }
    try {
      const resp = await fetch(imgUrl, { credentials: "same-origin" });
      if (!resp.ok) throw new Error("Не удалось загрузить изображение");
      const blob = await resp.blob();
      const file = new File([blob], filename || "frame.png", { type: blob.type || "image/png" });
      state.chatVideoMode = true;
      state.chatImageMode = false;
      clearComposerAttachments(false);
      syncComposerAttachmentPolicyUI(true);
      await addComposerFiles([file]);
      syncModelSwitchLockUI();
      if (messageInput) messageInput.focus();
    } catch (err) {
      showAppToast(err?.message || "Не удалось прикрепить фото как 1-й кадр видео.", "error");
    }
  }

  function createCornerAnimateBtn(url, dlName) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "msg-img-corner-animate-btn";
    btn.title = "Анимировать это фото (1-й кадр видео I2V)";
    btn.setAttribute("aria-label", "Анимировать фото");
    btn.innerHTML = IMAGE_ANIMATE_CORNER_SVG;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      sendGeneratedImageToVideoComposer(url, dlName);
    });
    return btn;
  }

  function buildImageGalleryGrid(urls, msgId) {
    const grid = document.createElement("div");
    grid.className = "msg-img-gallery";
    if (urls.length >= 7) {
      grid.classList.add("cols-4");
    } else if (urls.length === 3 || urls.length === 5 || urls.length === 6) {
      grid.classList.add("cols-3");
    }
    const showCornerAnimate = Boolean(!state.currentChat?.story_mode && state.videoGenEnabled);
    urls.forEach((url, idx) => {
      const dlName = `image_${msgId}_${idx + 1}.png`;
      const tile = document.createElement("div");
      tile.className = "msg-img-gallery-tile";
      const img = document.createElement("img");
      img.src = url;
      img.alt = `Сгенерированное изображение ${idx + 1}`;
      img.loading = "lazy";
      img.addEventListener("click", () => openStoryImageLightbox(url, dlName));
      tile.appendChild(img);

      if (showCornerAnimate) {
        tile.appendChild(createCornerAnimateBtn(url, dlName));
      }

      const dlLink = document.createElement("a");
      dlLink.className = "msg-img-tile-dl";
      dlLink.href = url;
      dlLink.download = dlName;
      dlLink.title = "Скачать изображение";
      dlLink.setAttribute("aria-label", "Скачать изображение");
      dlLink.innerHTML = IMAGE_DOWNLOAD_SVG;
      dlLink.addEventListener("click", (e) => e.stopPropagation());
      tile.appendChild(dlLink);

      grid.appendChild(tile);
    });
    return grid;
  }

  function registerPendingImageJob(chatId, msgId, initial = {}) {
    const id = Number(msgId);
    if (!id) return null;
    state.pendingImageMsgIds.add(id);
    const prev = state.pendingImageJobs.get(id) || {};
    const job = {
      chatId: String(chatId),
      msgId: id,
      mode: initial.mode || prev.mode || (state.currentChat?.story_mode ? "story" : "t2i"),
      batch_index: initial.batch_index ?? prev.batch_index ?? null,
      batch_total: initial.batch_total ?? prev.batch_total ?? null,
      completed_urls: Array.isArray(initial.completed_urls) ? initial.completed_urls : (prev.completed_urls || []),
      stage: initial.stage || prev.stage || "queued",
      stage_label: initial.stage_label || prev.stage_label || "Подготовка очереди",
      detail: initial.detail || prev.detail || "Задача поставлена в очередь рендера ComfyUI…",
      progress: typeof initial.progress === "number" ? initial.progress : (prev.progress ?? 4),
      step: initial.step ?? prev.step ?? null,
      total_steps: initial.total_steps ?? prev.total_steps ?? null,
      gpu_temp: initial.gpu_temp ?? prev.gpu_temp ?? null,
      startedAtServerSec:
        typeof initial.started_at === "number" && initial.started_at > 0
          ? initial.started_at
          : (initial.startedAtServerSec || prev.startedAtServerSec || null),
      startedAt:
        initial.startedAt
        || (typeof initial.started_at === "number" && initial.started_at > 0 && serverClockSynced
          ? serverEpochSecToClientMs(initial.started_at)
          : null)
        || prev.startedAt
        || (typeof initial.started_at === "number" && initial.started_at > 0
          ? serverEpochSecToClientMs(initial.started_at)
          : Date.now()),
    };
    state.pendingImageJobs.set(id, job);
    ensureImageGenElapsedTimer();
    syncChatListIndicators();
    syncModelSwitchLockUI();
    return job;
  }

  function updatePendingImageJob(chatId, msgId, data = {}) {
    const id = Number(msgId);
    if (!id) return null;
    const prev = state.pendingImageJobs.get(id) || registerPendingImageJob(chatId, id, data);
    const nextProgress =
      typeof data.progress === "number"
        ? Math.max(2, Math.min(99, Math.round(data.progress)))
        : prev.progress || 4;
    const srvSec = typeof data.started_at === "number" && data.started_at > 0
      ? data.started_at
      : (prev.startedAtServerSec || null);
    const startedAt = srvSec && serverClockSynced
      ? serverEpochSecToClientMs(srvSec)
      : (prev.startedAt || (srvSec ? serverEpochSecToClientMs(srvSec) : Date.now()));
    const updated = {
      ...prev,
      chatId: String(chatId),
      mode: data.mode || prev.mode,
      batch_index: data.batch_index ?? prev.batch_index ?? null,
      batch_total: data.batch_total ?? prev.batch_total ?? null,
      completed_urls: Array.isArray(data.completed_urls) ? data.completed_urls : (prev.completed_urls || []),
      stage: data.stage || prev.stage,
      stage_label: data.stage_label || prev.stage_label,
      detail: data.detail || prev.detail,
      progress: nextProgress,
      step: data.step ?? prev.step,
      total_steps: data.total_steps ?? prev.total_steps,
      gpu_temp: data.gpu_temp ?? prev.gpu_temp,
      startedAtServerSec: srvSec,
      startedAt,
    };
    state.pendingImageJobs.set(id, updated);
    syncModelSwitchLockUI();
    return updated;
  }

  function clearPendingImageJob(msgId) {
    const id = Number(msgId);
    state.pendingImageMsgIds.delete(id);
    state.pendingImageJobs.delete(id);
    activeImagePollers.delete(id);
    ensureImageGenElapsedTimer();
    syncChatListIndicators();
    syncModelSwitchLockUI();
  }

  function hydratePendingImageJobs(chatId, jobs) {
    if (!chatId || !Array.isArray(jobs) || !jobs.length) return;
    jobs.forEach((job) => {
      const msgId = Number(job?.message_id);
      if (!msgId) return;
      const srvSec = typeof job.started_at === "number" && job.started_at > 0 ? job.started_at : null;
      const startedAt = srvSec ? serverEpochSecToClientMs(srvSec) : undefined;
      registerPendingImageJob(chatId, msgId, { ...job, startedAtServerSec: srvSec, startedAt });
      pollStoryMessageImage(chatId, msgId);
    });
  }

  function renderStoryImagePending(wrapper, chatId, msgId, jobOverride = null) {
    const box = ensureStoryImageBox(wrapper);
    if (!box) return;
    const id = Number(msgId);
    const job =
      jobOverride ||
      state.pendingImageJobs.get(id) ||
      registerPendingImageJob(chatId, id, {
        mode: state.currentChat?.story_mode ? "story" : "t2i",
      });

    const baseTitle =
      job.mode === "i2i"
        ? "Генерация изображения (I2I)"
        : job.mode === "t2i"
        ? "Генерация изображения (T2I)"
        : "Иллюстрация сцены";
    const titleText =
      job.batch_total && job.batch_total > 1
        ? job.batch_index
          ? `${baseTitle} · ${job.batch_index} из ${job.batch_total}`
          : `${baseTitle} (×${job.batch_total})`
        : baseTitle;
    let rawPct = Number(job.progress || 4);
    if (job.stage === "rendering" && Number(job.step) > 0 && Number(job.total_steps) > 0) {
      const stepPct = 22 + Math.round(73 * Math.min(1, Number(job.step) / Number(job.total_steps)));
      if (stepPct > rawPct || rawPct <= 22) rawPct = stepPct;
    }
    const pct = Math.max(2, Math.min(99, Math.round(rawPct)));
    const stepIdx = mapImageStageToStepIndex(job.stage);

    let detailText = job.detail || "Выполняется локальный рендер ComfyUI…";
    if (job.stage === "rendering" && job.step && job.total_steps) {
      const tempSuffix = job.gpu_temp ? ` · GPU ${job.gpu_temp}°C` : "";
      detailText = `Шаг ${job.step} из ${job.total_steps}${tempSuffix}`;
    }

    let card = box.querySelector(`.msg-img-progress-card[data-msg-id="${id}"]`);
    if (!card) {
      const stepsHtml = IMAGE_GEN_STEPS.map(
        (s, idx) =>
          `<div class="msg-img-step" data-step-idx="${idx}"><span class="msg-img-step-dot"></span><span>${s.label}</span></div>`
      ).join("");
      box.innerHTML = `
        <div class="msg-img-pending-gallery" data-msg-id="${id}"></div>
        <div class="msg-img-progress-card" data-msg-id="${id}">
          <div class="msg-img-progress-head">
            <div class="msg-img-progress-title-wrap">
              <span class="msg-story-image-spinner"></span>
              <span class="msg-img-progress-title"></span>
            </div>
            <div class="msg-img-progress-meta">
              <span class="msg-img-progress-timer"></span>
              <span class="msg-img-progress-pct"></span>
            </div>
          </div>
          <div class="msg-img-stage-row">
            <div class="msg-img-stage-label"></div>
            <div class="msg-img-stage-detail"></div>
          </div>
          <div class="msg-img-bar-track">
            <div class="msg-img-bar-fill" style="width: ${pct}%"></div>
          </div>
          <div class="msg-img-steps">${stepsHtml}</div>
        </div>
      `;
      card = box.querySelector(`.msg-img-progress-card[data-msg-id="${id}"]`);
    }
    if (!card) return;

    const pendingGallery = box.querySelector(`.msg-img-pending-gallery[data-msg-id="${id}"]`);
    const completedUrls = Array.isArray(job.completed_urls) ? job.completed_urls : [];
    if (pendingGallery) {
      const prevKey = pendingGallery.dataset.urlsKey || "";
      const nextKey = completedUrls.join("|");
      if (prevKey !== nextKey) {
        pendingGallery.dataset.urlsKey = nextKey;
        pendingGallery.innerHTML = "";
        if (completedUrls.length > 0) {
          pendingGallery.appendChild(buildImageGalleryGrid(completedUrls, id));
          pendingGallery.style.marginBottom = "8px";
        } else {
          pendingGallery.style.marginBottom = "";
        }
      }
    }

    const titleEl = card.querySelector(".msg-img-progress-title");
    const timerEl = card.querySelector(".msg-img-progress-timer");
    const pctEl = card.querySelector(".msg-img-progress-pct");
    const stageLabelEl = card.querySelector(".msg-img-stage-label");
    const stageDetailEl = card.querySelector(".msg-img-stage-detail");
    const barFillEl = card.querySelector(".msg-img-bar-fill");

    if (titleEl) titleEl.textContent = titleText;
    if (timerEl) timerEl.textContent = formatImageElapsed(job.startedAt);
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (stageLabelEl) stageLabelEl.textContent = job.stage_label || "Генерация изображения";
    if (stageDetailEl) stageDetailEl.textContent = detailText;
    if (barFillEl) barFillEl.style.width = `${pct}%`;

    card.querySelectorAll(".msg-img-step").forEach((el) => {
      const idx = Number(el.dataset.stepIdx);
      el.classList.toggle("is-done", idx < stepIdx);
      el.classList.toggle("is-active", idx === stepIdx);
    });
  }

  function renderStoryImageResult(wrapper, chatId, msgId, imageUrl) {
    const box = ensureStoryImageBox(wrapper);
    if (!box) return;
    box.innerHTML = "";
    const urls = parseImageUrls(imageUrl);
    if (!urls.length) return;

    const isStoryChat = Boolean(state.currentChat?.story_mode);
    const bar = document.createElement("div");
    bar.className = "msg-story-image-toolbar";
    const lbl = document.createElement("span");
    const actionsWrap = document.createElement("div");
    actionsWrap.className = "msg-story-image-toolbar-actions";

    if (urls.length > 1) {
      box.appendChild(buildImageGalleryGrid(urls, msgId));
      lbl.textContent = `Сгенерировано изображений: ${urls.length}`;
      bar.appendChild(lbl);
      if (isStoryChat) {
        const regenBtn = document.createElement("button");
        regenBtn.type = "button";
        regenBtn.className = "msg-story-image-icon-btn";
        regenBtn.title = "Перерисовать иллюстрацию";
        regenBtn.setAttribute("aria-label", "Перерисовать иллюстрацию");
        regenBtn.innerHTML = IMAGE_REGEN_SVG;
        regenBtn.addEventListener("click", async () => {
          await triggerManualIllustration(chatId, msgId, wrapper);
        });
        actionsWrap.appendChild(regenBtn);
      }
      if (isStoryChat && state.videoGenEnabled) {
        const animBtn = document.createElement("button");
        animBtn.type = "button";
        animBtn.className = "msg-story-image-icon-btn btn-animate-image";
        animBtn.title = "Оживить иллюстрацию (I2V)";
        animBtn.setAttribute("aria-label", "Оживить иллюстрацию");
        animBtn.innerHTML = IMAGE_ANIMATE_CORNER_SVG;
        animBtn.addEventListener("click", async () => {
          await triggerManualAnimateMessage(chatId, msgId, wrapper);
        });
        actionsWrap.appendChild(animBtn);
      }
      bar.appendChild(actionsWrap);
      box.appendChild(bar);
      return;
    }

    const singleUrl = urls[0];
    const dlName = `image_${msgId}.png`;
    const singleWrap = document.createElement("div");
    singleWrap.className = "msg-story-image-single-wrap";
    const img = document.createElement("img");
    img.src = singleUrl;
    img.alt = "Иллюстрация сцены";
    img.loading = "lazy";
    img.addEventListener("click", () => openStoryImageLightbox(singleUrl, dlName));
    singleWrap.appendChild(img);
    if (!isStoryChat && state.videoGenEnabled) {
      singleWrap.appendChild(createCornerAnimateBtn(singleUrl, dlName));
    }
    box.appendChild(singleWrap);

    lbl.textContent = isStoryChat ? "Иллюстрация" : "Сгенерированное изображение";
    bar.appendChild(lbl);
    if (isStoryChat) {
      const regenBtn = document.createElement("button");
      regenBtn.type = "button";
      regenBtn.className = "msg-story-image-icon-btn";
      regenBtn.title = "Перерисовать иллюстрацию";
      regenBtn.setAttribute("aria-label", "Перерисовать иллюстрацию");
      regenBtn.innerHTML = IMAGE_REGEN_SVG;
      regenBtn.addEventListener("click", async () => {
        await triggerManualIllustration(chatId, msgId, wrapper);
      });
      actionsWrap.appendChild(regenBtn);
    }
    if (isStoryChat && state.videoGenEnabled) {
      const animBtn = document.createElement("button");
      animBtn.type = "button";
      animBtn.className = "msg-story-image-icon-btn btn-animate-image";
      animBtn.title = "Оживить иллюстрацию (I2V)";
      animBtn.setAttribute("aria-label", "Оживить иллюстрацию");
      animBtn.innerHTML = IMAGE_ANIMATE_CORNER_SVG;
      animBtn.addEventListener("click", async () => {
        await triggerManualAnimateMessage(chatId, msgId, wrapper);
      });
      actionsWrap.appendChild(animBtn);
    }
    const dlLink = document.createElement("a");
    dlLink.className = "msg-story-image-icon-btn msg-story-image-dl-btn";
    dlLink.href = singleUrl;
    dlLink.download = dlName;
    dlLink.title = "Скачать изображение";
    dlLink.setAttribute("aria-label", "Скачать изображение");
    dlLink.innerHTML = IMAGE_DOWNLOAD_SVG;
    actionsWrap.appendChild(dlLink);
    bar.appendChild(actionsWrap);
    box.appendChild(bar);
  }

  function renderStoryImageError(wrapper, errText) {
    const box = ensureStoryImageBox(wrapper);
    if (!box) return;
    const raw = String(errText || "Не удалось сгенерировать изображение.").trim();
    const text = /^(генерация (прервана|отменена)|ошибка)/i.test(raw)
      ? raw
      : `Генерация прервана: ${raw}`;
    box.innerHTML = `<div class="msg-story-image-error">${escapeHtml(text)}</div>`;
  }

  async function triggerManualIllustration(chatId, msgId, wrapper) {
    if (!chatId || !msgId) return;
    const id = Number(msgId);
    registerPendingImageJob(chatId, id, {
      mode: "story",
      stage: "queued",
      stage_label: "Подготовка очереди",
      detail: "Запускаем генерацию иллюстрации сцены…",
      progress: 4,
    });
    renderStoryImagePending(wrapper, chatId, id);
    try {
      await api(`/api/chats/${chatId}/messages/${id}/illustrate`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      pollStoryMessageImage(chatId, id);
    } catch (err) {
      clearPendingImageJob(id);
      renderStoryImageError(wrapper, err.message || "Ошибка запуска генерации.");
    }
  }

  function pollStoryMessageImage(chatId, msgId) {
    const id = Number(msgId);
    if (!id || activeImagePollers.has(id)) return;
    activeImagePollers.add(id);
    let idleCount = 0;
    let consecutiveErrors = 0;
    const finishWithError = (reason) => {
      clearPendingImageJob(id);
      markChatUnread(chatId);
      const wrapper = messagesList?.querySelector(`.message[data-msg-id="${id}"]`);
      if (state.currentChatId === chatId && wrapper) {
        renderStoryImageError(wrapper, reason);
        scrollToBottom();
      } else {
        showAppToast(`Генерация прервана: ${reason}`, "error", 5000);
      }
    };
    const tick = async () => {
      if (!activeImagePollers.has(id)) return;
      try {
        const res = await api(`/api/chats/${chatId}/messages/${id}/image-status`, {
          silentProgress: true,
        });
        consecutiveErrors = 0;
        const wrapper = messagesList?.querySelector(`.message[data-msg-id="${id}"]`);
        if (res.status === "done" && res.image_url) {
          clearPendingImageJob(id);
          markChatUnread(chatId);
          const allowRender = state.currentChat?.story_mode ? Boolean(state.imageGenEnabled) : true;
          if (state.currentChatId === chatId && wrapper && allowRender) {
            renderStoryImageResult(wrapper, chatId, id, res.image_url);
            scrollToBottom();
          }
          return;
        }
        if (res.status === "error") {
          finishWithError(res.error || "Ошибка рендера ComfyUI.");
          return;
        }
        if (res.status === "pending") {
          idleCount = 0;
          const updated = updatePendingImageJob(chatId, id, res);
          if (state.currentChatId === chatId && wrapper && updated) {
            renderStoryImagePending(wrapper, chatId, id, updated);
          }
        } else {
          idleCount += 1;
          if (idleCount >= 2) {
            finishWithError("задача генерации не найдена на сервере или сервер был перезапущен.");
            return;
          }
        }
      } catch (err) {
        consecutiveErrors += 1;
        if (consecutiveErrors >= 15) {
          finishWithError(err?.message || "потеряна связь с сервером.");
          return;
        }
      }
      setTimeout(tick, 1000);
    };
    setTimeout(tick, 700);
  }

  const imageGenEnabledToggle = document.getElementById("imageGenEnabledToggle");
  const imageGenAutoToggle = document.getElementById("imageGenAutoToggle");
  const imageGenVramSwapToggle = document.getElementById("imageGenVramSwapToggle");
  const imageGenLowVramToggle = document.getElementById("imageGenLowVramToggle");
  const imageGenStatusPill = document.getElementById("imageGenStatusPill");
  const imageGenGpuPill = document.getElementById("imageGenGpuPill");
  const imageGenPathsHint = document.getElementById("imageGenPathsHint");
  const imageGenErrorBox = document.getElementById("imageGenErrorBox");
  const imageGenFeedbackBox = document.getElementById("imageGenFeedbackBox");
  const imageGenDiffusionSelect = document.getElementById("imageGenDiffusionSelect");
  const imageGenTextEncoderSelect = document.getElementById("imageGenTextEncoderSelect");
  const imageGenVaeSelect = document.getElementById("imageGenVaeSelect");
  const imageGenStyleSelect = document.getElementById("imageGenStyleSelect");
  const imageGenMaxTempInput = document.getElementById("imageGenMaxTempInput");
  const imageGenCooldownInput = document.getElementById("imageGenCooldownInput");
  const imageGenResolutionSelect = document.getElementById("imageGenResolutionSelect");
  const imageGenStepsInput = document.getElementById("imageGenStepsInput");
  const imageGenTurnCooldownInput = document.getElementById("imageGenTurnCooldownInput");
  const imageGenTestPreview = document.getElementById("imageGenTestPreview");
  const imageGenTestPreviewImg = document.getElementById("imageGenTestPreviewImg");
  const refreshImageGenBtn = document.getElementById("refreshImageGenBtn");
  const refreshPcGuardBtn = document.getElementById("refreshPcGuardBtn");
  const restartImageGenBtn = document.getElementById("restartImageGenBtn");
  const testImageGenBtn = document.getElementById("testImageGenBtn");
  const imageGenLogsDetails = document.getElementById("imageGenLogsDetails");
  const imageGenLogsPre = document.getElementById("imageGenLogsPre");
  let imageGenPollTimer = null;

  function fillImageGenSelect(selectEl, items, currentVal, fallbackLabel) {
    if (!selectEl) return;
    selectEl.innerHTML = "";
    const list = Array.isArray(items) ? [...items] : [];
    if (currentVal && !list.includes(currentVal)) {
      list.unshift(currentVal);
    }
    if (!list.length) {
      const opt = document.createElement("option");
      opt.value = currentVal || "";
      opt.textContent = fallbackLabel || "Файлы не найдены (запустите install.bat)";
      selectEl.appendChild(opt);
      return;
    }
    for (const item of list) {
      const opt = document.createElement("option");
      opt.value = item;
      opt.textContent = item;
      if (item === currentVal) opt.selected = true;
      selectEl.appendChild(opt);
    }
  }

  function setImageGenFeedback(msg, isError = false) {
    if (imageGenErrorBox) {
      imageGenErrorBox.textContent = isError ? msg : "";
      imageGenErrorBox.classList.toggle("hidden", !isError || !msg);
    }
    if (imageGenFeedbackBox) {
      imageGenFeedbackBox.textContent = !isError ? msg : "";
      imageGenFeedbackBox.classList.toggle("hidden", isError || !msg);
    }
  }

  function renderImageGenStatus(data) {
    if (!data) return;
    state.imageGenStatus = data;
    const s = data.settings || {};
    state.imageGenEnabled = Boolean(s.enabled);

    if (imageGenEnabledToggle) imageGenEnabledToggle.checked = Boolean(s.enabled);
    const imageGenModeLabel = document.getElementById("imageGenModeLabel");
    if (imageGenModeLabel) imageGenModeLabel.textContent = s.enabled ? "Включено" : "Выключено";
    if (imageGenAutoToggle) imageGenAutoToggle.checked = Boolean(s.auto_generate_in_story);
    if (imageGenVramSwapToggle) imageGenVramSwapToggle.checked = Boolean(s.vram_swap_with_llama);
    if (imageGenLowVramToggle) imageGenLowVramToggle.checked = Boolean(s.lowvram_mode);

    const imgDot = document.getElementById("imageStatusDot");
    const imgModelEl = document.getElementById("imageEngineModel");
    const imgSubEl = document.getElementById("imageEngineSub");
    const imgCardEl = document.getElementById("imageEngineStatus");
    if (imgDot && imgModelEl && imgSubEl) {
      const rawModel = String(s.diffusion_model || "").split(/[\\/]/).pop() || "Qwen-Image 2.1";
      const shortImgModel = rawModel.replace(/\.safetensors$/i, "").replace(/\.gguf$/i, "");
      const g = data.gpu || {};
      const tempSuffix = g.available && g.temp_c != null ? ` · ${g.temp_c}°C` : "";
      if (!s.enabled) {
        imgDot.className = "status-indicator";
        imgModelEl.textContent = "Выключено";
        imgSubEl.textContent = "Картинки в историях отключены";
      } else if (!data.installed) {
        imgDot.className = "status-indicator error";
        imgModelEl.textContent = "ComfyUI не установлен";
        imgSubEl.textContent = "Запустите install.bat";
      } else if (data.status === "generating") {
        imgDot.className = "status-indicator loading";
        imgModelEl.textContent = shortImgModel;
        imgSubEl.textContent = `Рендерит кадр…${tempSuffix}`;
      } else if (data.status === "starting") {
        imgDot.className = "status-indicator loading";
        imgModelEl.textContent = shortImgModel;
        imgSubEl.textContent = `Запускается…${tempSuffix}`;
      } else if (data.status === "error") {
        imgDot.className = "status-indicator error";
        imgModelEl.textContent = shortImgModel;
        imgSubEl.textContent = "Ошибка ComfyUI";
      } else if (data.status === "running") {
        imgDot.className = "status-indicator online";
        imgModelEl.textContent = shortImgModel;
        imgSubEl.textContent = `ComfyUI запущен${tempSuffix}`;
      } else {
        imgDot.className = s.autostart_comfyui !== false ? "status-indicator online" : "status-indicator";
        imgModelEl.textContent = shortImgModel;
        imgSubEl.textContent = s.autostart_comfyui !== false
          ? `Готов (автостарт)${tempSuffix}`
          : `Остановлен${tempSuffix}`;
      }
      if (imgCardEl) {
        imgCardEl.title = `Локальная генерация изображений: ${imgModelEl.textContent} (${imgSubEl.textContent}) · Нажмите, чтобы открыть настройки`;
      }
    }
    if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();

    if (imageGenStatusPill) {
      const map = {
        running: ["Работает", "running"],
        generating: ["Работает", "running"],
        starting: ["Загружается", "starting"],
        error: ["Остановлен", "error"],
        stopped: ["Остановлен", "error"],
      };
      const [label, cls] = map[data.status] || ["Остановлен", "error"];
      imageGenStatusPill.textContent = label;
      imageGenStatusPill.className = `llama-pill ${cls}`.trim();
    }

    if (imageGenGpuPill) {
      const g = data.gpu || {};
      if (g.available && g.temp_c !== null && g.temp_c !== undefined) {
        const vramTxt = g.vram_used_mb != null && g.vram_total_mb != null
          ? ` · ${(g.vram_used_mb / 1024).toFixed(1)} / ${(g.vram_total_mb / 1024).toFixed(1)} ГБ`
          : "";
        imageGenGpuPill.textContent = `${g.temp_c}°C${vramTxt}`;
        const lim = Number(s.max_gpu_temp_c || 80);
        const cls = g.temp_c >= lim ? "gpu-hot" : (g.temp_c >= lim - 8 ? "gpu-warm" : "gpu-ok");
        imageGenGpuPill.className = `llama-pill ${cls}`;
      } else {
        imageGenGpuPill.textContent = "nvidia-smi недоступен";
        imageGenGpuPill.className = "llama-pill";
      }
    }

    if (imageGenPathsHint) {
      const cdTxt = data.cooldown_remaining > 0 ? ` · Охлаждение: ${data.cooldown_remaining} сек.` : "";
      imageGenPathsHint.textContent = `Папка ComfyUI: ${data.comfyui_dir || "./comfyui"}${cdTxt}`;
    }

    if (data.error) {
      setImageGenFeedback(data.error, true);
      if (imageGenLogsDetails) imageGenLogsDetails.open = true;
    }

    if (imageGenLogsPre) {
      const nextLogs =
        Array.isArray(data.logs) && data.logs.length
          ? data.logs.join("\n")
          : "Лог пока пуст.";
      if (imageGenLogsPre.textContent !== nextLogs) {
        const nearBottom =
          imageGenLogsPre.scrollHeight - imageGenLogsPre.scrollTop - imageGenLogsPre.clientHeight < 48;
        imageGenLogsPre.textContent = nextLogs;
        if (data.status === "starting" || data.status === "generating" || nearBottom) {
          imageGenLogsPre.scrollTop = imageGenLogsPre.scrollHeight;
        }
      }
    }
    if ((data.status === "starting" || data.status === "generating") && imageGenLogsDetails) {
      imageGenLogsDetails.open = true;
    }
    ensureImageGenLivePolling();

    const models = data.models || {};
    fillImageGenSelect(imageGenDiffusionSelect, models.diffusion_models, s.diffusion_model, "Нет файлов в diffusion_models");
    fillImageGenSelect(imageGenTextEncoderSelect, models.text_encoders, s.text_encoder, "Нет файлов в text_encoders");
    fillImageGenSelect(imageGenVaeSelect, models.vaes, s.vae_model, "Нет файлов в vae");

    if (imageGenStyleSelect && Array.isArray(data.style_presets)) {
      imageGenStyleSelect.innerHTML = "";
      for (const p of data.style_presets) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.label;
        if (p.id === s.style_preset) opt.selected = true;
        imageGenStyleSelect.appendChild(opt);
      }
    }
    if (ciStyle && Array.isArray(data.style_presets)) {
      const prevStyle = ciStyle.value || "";
      ciStyle.innerHTML = "";
      const emptyOpt = document.createElement("option");
      emptyOpt.value = "";
      emptyOpt.textContent = "Без стиля";
      ciStyle.appendChild(emptyOpt);
      for (const p of data.style_presets) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.label;
        ciStyle.appendChild(opt);
      }
      ciStyle.value = prevStyle;
    }

    if (imageGenMaxTempInput && document.activeElement !== imageGenMaxTempInput) imageGenMaxTempInput.value = String(s.max_gpu_temp_c ?? 80);
    if (imageGenCooldownInput && document.activeElement !== imageGenCooldownInput) imageGenCooldownInput.value = String(s.cooldown_seconds ?? 45);
    if (imageGenStepsInput && document.activeElement !== imageGenStepsInput) imageGenStepsInput.value = String(s.steps ?? 38);
    if (imageGenTurnCooldownInput && document.activeElement !== imageGenTurnCooldownInput) imageGenTurnCooldownInput.value = String(s.auto_turn_cooldown ?? 3);
    if (imageGenResolutionSelect) {
      imageGenResolutionSelect.value = `${s.width || 1024}x${s.height || 1024}`;
    }
    if (!chatImageParamsInitialized) {
      chatImageParamsInitialized = true;
      const resStr = `${s.width || 1024}x${s.height || 1024}`;
      if (ciResolution && Array.from(ciResolution.options).some((o) => o.value === resStr)) {
        ciResolution.value = resStr;
      }
      if (ciSteps && s.steps != null) ciSteps.value = String(s.steps);
      if (ciCfg && s.cfg != null) ciCfg.value = String(s.cfg);
    }
    syncImageGenSettingsDisabledUI(Boolean(s.enabled));
    renderQuickImageSwitcher(data);
  }

  function syncImageGenSettingsDisabledUI(enabled) {
    const body = document.querySelector("#imageGenLocalCard .model-accordion-body");
    if (!body) return;
    const isOff = !enabled;
    body.classList.toggle("is-disabled", isOff);
    body.querySelectorAll("input, select, button").forEach((el) => {
      el.disabled = isOff;
    });
  }

  function renderQuickImageSwitcher(data) {
    if (!quickImageMenu) return;
    const s = data?.settings || {};
    const models = data?.models || {};
    const installed = Boolean(data?.installed);
    const status = data?.status || "stopped";

    if (quickImageDot) {
      let dotState = "idle";
      if (!installed || status === "error") dotState = "danger";
      else if (status === "generating" || status === "starting") dotState = "warn";
      else if (status === "running" || s.enabled) dotState = "ok";
      quickImageDot.className = `quick-gemini-dot ${dotState}`;
    }

    const statusLabelMap = {
      running: "ComfyUI запущен",
      generating: "Рендерит кадр…",
      starting: "Запускается…",
      error: "Ошибка ComfyUI",
      stopped: installed ? "Готов (автостарт)" : "Не установлен",
    };
    const statusText = statusLabelMap[status] || "Остановлен";
    const diffList = Array.isArray(models.diffusion_models) ? models.diffusion_models : [];
    const encList = Array.isArray(models.text_encoders) ? models.text_encoders : [];

    const diffOptions = diffList.length
      ? diffList
          .map(
            (m) =>
              `<option value="${escapeHtml(m)}"${m === s.diffusion_model ? " selected" : ""}>${escapeHtml(m)}</option>`
          )
          .join("")
      : `<option value="">Нет файлов в diffusion_models</option>`;

    const encOptions = encList.length
      ? encList
          .map(
            (m) =>
              `<option value="${escapeHtml(m)}"${m === s.text_encoder ? " selected" : ""}>${escapeHtml(m)}</option>`
          )
          .join("")
      : `<option value="">Нет файлов в text_encoders</option>`;

    quickImageMenu.innerHTML = `
      <div class="cm-img-card">
        <div class="cm-img-status-row">
          <div class="cm-img-status-left">
            <span class="quick-gemini-dot ${quickImageDot ? quickImageDot.className.replace("quick-gemini-dot ", "") : "idle"}"></span>
            <div>
              <div class="cm-img-status-title">Qwen-Image 2.1 · ${escapeHtml(statusText)}</div>
              <div class="cm-img-status-sub">${escapeHtml(String(s.steps || 38))} шагов · ${escapeHtml(String(s.width || 1024))}×${escapeHtml(String(s.height || 1024))} · CFG ${escapeHtml(String(s.cfg ?? 1.0))}</div>
            </div>
          </div>
        </div>
        <label class="cm-img-field">
          <span>Модель диффузии (Diffusion)</span>
          <select id="cmImgDiffSelect">${diffOptions}</select>
        </label>
        <label class="cm-img-field">
          <span>Текстовый энкодер (Text Encoder)</span>
          <select id="cmImgEncSelect">${encOptions}</select>
        </label>
        <div class="cm-img-toggle-row">
          <span>Иллюстрации в режиме истории</span>
          <label class="gs-pill-switch">
            <input type="checkbox" id="cmImgEnabledToggle" ${s.enabled ? "checked" : ""} />
            <span class="gs-pill-slider"></span>
          </label>
        </div>
        <div class="cm-img-footer">
          <span class="cm-img-profile-pill">High · T2I &amp; I2I</span>
          <button type="button" class="btn-secondary btn-compact" id="cmImgOpenSettingsBtn">Настройки ComfyUI →</button>
        </div>
      </div>
    `;

    const saveQuickImgPatch = async (patch) => {
      try {
        const res = await api("/api/image-gen/settings", {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        if (res) renderImageGenStatus(res);
        if (Object.prototype.hasOwnProperty.call(patch, "enabled")) {
          showAppToast(
            patch.enabled
              ? "Локальная генерация включена — запускаю ComfyUI…"
              : "Локальная генерация выключена — ComfyUI остановлен",
            "info"
          );
        } else {
          showAppToast("Настройки генерации изображений обновлены", "success");
        }
      } catch (err) {
        showAppToast(err.message || "Не удалось сохранить настройки изображений", "error");
      }
    };

    quickImageMenu.querySelector("#cmImgDiffSelect")?.addEventListener("change", (e) => {
      if (e.target.value) saveQuickImgPatch({ diffusion_model: e.target.value });
    });
    quickImageMenu.querySelector("#cmImgEncSelect")?.addEventListener("change", (e) => {
      if (e.target.value) saveQuickImgPatch({ text_encoder: e.target.value });
    });
    quickImageMenu.querySelector("#cmImgEnabledToggle")?.addEventListener("change", (e) => {
      saveQuickImgPatch({ enabled: Boolean(e.target.checked) });
    });
    quickImageMenu.querySelector("#cmImgOpenSettingsBtn")?.addEventListener("click", () => {
      setComposerModelsMenuOpen(false);
      openSettings("models", { expandModelSection: "image" });
    });
  }

  // ---------- v5.4.0: Умные вложения (по режиму: Изображения / Локальная LLM / LLM по API) ----------
  const LOCAL_TEXT_EXTS = [
    ".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".css",
    ".js", ".ts", ".tsx", ".jsx", ".py", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".log", ".sql", ".sh", ".ps1", ".bat",
    ".java", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".php", ".rb",
  ];
  const IMAGE_ONLY_EXTS = [".png", ".jpg", ".jpeg", ".webp"];
  const IMAGE_ONLY_MIMES = new Set(["image/png", "image/jpeg", "image/webp"]);
  const API_BIN_MIMES = new Set([
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "application/pdf",
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/ogg", "audio/mp4", "audio/x-m4a", "audio/webm",
    "video/mp4", "video/webm",
  ]);
  const API_ALL_ACCEPT = [
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "application/pdf",
    "audio/mpeg", "audio/wav", "audio/ogg", "audio/mp4",
    "video/mp4", "video/webm",
    ...LOCAL_TEXT_EXTS,
  ].join(",");

  function isApiLlmActiveNow() {
    const st = geminiStatusCache;
    return Boolean(
      st &&
      (st.has_api_key || st.authorized) &&
      st.enabled &&
      st.runtime_engine !== "local"
    );
  }

  function isTextLikeFile(filename, mimeType) {
    const lower = String(filename || "").toLowerCase();
    const mime = String(mimeType || "").toLowerCase();
    return (
      LOCAL_TEXT_EXTS.some((ext) => lower.endsWith(ext)) ||
      mime.startsWith("text/") ||
      mime === "application/json" ||
      mime === "application/xml" ||
      mime === "application/javascript"
    );
  }

  function getComposerAttachmentPolicy() {
    if (state.chatVideoMode) {
      return {
        mode: "video",
        accept: IMAGE_ONLY_EXTS.join(","),
        maxCount: 1,
        maxSizeBytes: 15 * 1024 * 1024,
        badgePrefix: "I2V · Кадр",
        buttonTitle: "Прикрепить стартовый кадр для I2V (PNG, JPG, WebP — 1 файл)",
        rejectMsg: "В режиме создания видео можно прикрепить только изображение PNG, JPEG или WebP.",
        isAllowed(filename, mimeType) {
          const lower = String(filename || "").toLowerCase();
          const mime = String(mimeType || "").toLowerCase();
          return IMAGE_ONLY_MIMES.has(mime) || IMAGE_ONLY_EXTS.some((ext) => lower.endsWith(ext));
        },
      };
    }
    if (state.chatImageMode) {
      return {
        mode: "image",
        accept: IMAGE_ONLY_EXTS.join(","),
        maxCount: 4,
        maxSizeBytes: 15 * 1024 * 1024,
        badgePrefix: "I2I · Референс",
        buttonTitle: "Прикрепить изображение для I2I (только PNG, JPG, WebP — до 4 файлов)",
        rejectMsg: "В режиме создания изображений можно прикреплять только PNG, JPEG и WebP.",
        isAllowed(filename, mimeType) {
          const lower = String(filename || "").toLowerCase();
          const mime = String(mimeType || "").toLowerCase();
          return IMAGE_ONLY_MIMES.has(mime) || IMAGE_ONLY_EXTS.some((ext) => lower.endsWith(ext));
        },
      };
    }
    if (isApiLlmActiveNow()) {
      return {
        mode: "api_llm",
        accept: API_ALL_ACCEPT,
        maxCount: 5,
        maxSizeBytes: 15 * 1024 * 1024,
        badgePrefix: "API · Файлы",
        buttonTitle: "Прикрепить файлы для LLM по API (изображения, PDF, текст, код, аудио/видео — до 5 файлов)",
        rejectMsg: "Этот формат файла не поддерживается моделью по API (доступны изображения, PDF, текст/код, аудио и видео).",
        isAllowed(filename, mimeType) {
          const mime = String(mimeType || "").toLowerCase();
          const lower = String(filename || "").toLowerCase();
          if (isTextLikeFile(lower, mime)) return true;
          if (API_BIN_MIMES.has(mime)) return true;
          return [".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".webm"].some((ext) => lower.endsWith(ext));
        },
      };
    }
    return {
      mode: "local_llm",
      accept: LOCAL_TEXT_EXTS.join(","),
      maxCount: 5,
      maxSizeBytes: 2 * 1024 * 1024,
      badgePrefix: "Локальная LLM · Текст",
      buttonTitle: "Прикрепить текстовые файлы для локальной LLM (.txt, .md, .py, .json, .csv и др. — до 5 файлов)",
      rejectMsg: "Локальная LLM поддерживает только текстовые файлы и код. Для изображений и PDF переключитесь на LLM по API или режим создания изображений.",
      isAllowed(filename, mimeType) {
        return isTextLikeFile(filename, mimeType);
      },
    };
  }

  function syncComposerAttachmentPolicyUI(pruneIncompatible = false) {
    const policy = getComposerAttachmentPolicy();
    if (chatAttachInput) chatAttachInput.accept = policy.accept;
    if (chatAttachBtn) chatAttachBtn.title = policy.buttonTitle;
    if (pruneIncompatible && state.composerAttachments && state.composerAttachments.length > 0) {
      const before = state.composerAttachments.length;
      state.composerAttachments = state.composerAttachments.filter((att) =>
        policy.isAllowed(att.filename, att.mime_type)
      );
      if (state.composerAttachments.length !== before) {
        showAppToast("Несовместимые с выбранным режимом файлы убраны из вложений.", "warning");
        renderComposerAttachments();
      } else {
        renderComposerAttachments();
      }
    }
  }

  function renderComposerAttachments() {
    if (!composerAttachmentsBar) return;
    const list = state.composerAttachments || [];
    if (!list.length || state.currentChat?.story_mode) {
      composerAttachmentsBar.classList.add("hidden");
      composerAttachmentsBar.innerHTML = "";
      if (typeof syncOriginalFormatOptions === "function") syncOriginalFormatOptions();
      syncModelSwitchLockUI();
      return;
    }
    const policy = getComposerAttachmentPolicy();
    composerAttachmentsBar.classList.remove("hidden");
    composerAttachmentsBar.innerHTML = "";

    const badge = document.createElement("span");
    badge.className = "composer-att-badge";
    badge.textContent = `${policy.badgePrefix} (${list.length}/${policy.maxCount})`;
    composerAttachmentsBar.appendChild(badge);

    list.forEach((att) => {
      if (att.kind === "image" && att.previewUrl) {
        const chip = document.createElement("div");
        chip.className = "composer-att-chip";
        const img = document.createElement("img");
        img.src = att.previewUrl;
        img.alt = att.filename;
        img.title = att.filename;
        const captureDims = () => {
          if (img.naturalWidth > 0 && img.naturalHeight > 0) {
            const changed = att.width !== img.naturalWidth || att.height !== img.naturalHeight;
            att.width = img.naturalWidth;
            att.height = img.naturalHeight;
            if (changed && typeof syncOriginalFormatOptions === "function") {
              syncOriginalFormatOptions();
            }
          }
        };
        img.addEventListener("load", captureDims);
        if (img.complete) captureDims();
        img.addEventListener("click", () => openStoryImageLightbox(att.previewUrl));

        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "composer-att-remove";
        rm.title = "Убрать файл";
        rm.setAttribute("aria-label", "Убрать файл");
        rm.textContent = "×";
        rm.addEventListener("click", (e) => {
          e.stopPropagation();
          state.composerAttachments = state.composerAttachments.filter((item) => item.id !== att.id);
          renderComposerAttachments();
        });

        chip.appendChild(img);
        chip.appendChild(rm);
        composerAttachmentsBar.appendChild(chip);
      } else {
        const chip = document.createElement("div");
        chip.className = "composer-att-file-chip";
        chip.title = att.filename;
        chip.innerHTML = `
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
          <span class="composer-att-file-name">${escapeHtml(att.filename)}</span>
        `;
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "composer-att-remove";
        rm.title = "Убрать файл";
        rm.setAttribute("aria-label", "Убрать файл");
        rm.textContent = "×";
        rm.addEventListener("click", (e) => {
          e.stopPropagation();
          state.composerAttachments = state.composerAttachments.filter((item) => item.id !== att.id);
          renderComposerAttachments();
        });
        chip.appendChild(rm);
        composerAttachmentsBar.appendChild(chip);
      }
    });
    if (typeof syncOriginalFormatOptions === "function") syncOriginalFormatOptions();
    syncModelSwitchLockUI();
  }

  function clearComposerAttachments(resetImageMode = false) {
    state.composerAttachments = [];
    if (resetImageMode) {
      state.chatImageMode = false;
      state.chatVideoMode = false;
    }
    if (chatAttachInput) chatAttachInput.value = "";
    renderComposerAttachments();
  }

  async function addComposerFiles(fileList) {
    if (state.currentChat?.story_mode) return;
    const files = Array.from(fileList || []).filter(Boolean);
    if (!files.length) return;
    const policy = getComposerAttachmentPolicy();

    for (const file of files) {
      if (state.composerAttachments.length >= policy.maxCount) {
        showAppToast(`Можно прикрепить не более ${policy.maxCount} файлов за один запрос.`, "warning");
        break;
      }
      if (!policy.isAllowed(file.name, file.type)) {
        showAppToast(policy.rejectMsg, "error");
        continue;
      }
      if (file.size > policy.maxSizeBytes) {
        const mb = Math.round(policy.maxSizeBytes / (1024 * 1024));
        showAppToast(`Файл «${file.name}» превышает лимит ${mb} МБ.`, "error");
        continue;
      }

      const isText = isTextLikeFile(file.name, file.type) && !String(file.type || "").startsWith("image/");
      const isImg = String(file.type || "").startsWith("image/") || [".png", ".jpg", ".jpeg", ".webp", ".gif"].some((ext) => file.name.toLowerCase().endsWith(ext));

      if (isText) {
        const textContent = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("Ошибка чтения текстового файла"));
          reader.readAsText(file, "utf-8");
        });
        state.composerAttachments.push({
          id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
          kind: "text",
          filename: file.name || "document.txt",
          mime_type: file.type || "text/plain",
          text_content: textContent,
          data_base64: "",
          previewUrl: "",
        });
      } else {
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("Ошибка чтения файла"));
          reader.readAsDataURL(file);
        });
        const fallbackMime = file.name.toLowerCase().endsWith(".pdf")
          ? "application/pdf"
          : (file.type || "application/octet-stream");
        state.composerAttachments.push({
          id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
          kind: isImg ? "image" : "file",
          filename: file.name || "attachment",
          mime_type: fallbackMime,
          text_content: "",
          data_base64: dataUrl,
          previewUrl: isImg ? dataUrl : "",
        });
      }
    }
    renderComposerAttachments();
    if (messageInput) messageInput.focus();
  }

  function setChatImageCount(val) {
    const n = Math.max(1, Math.min(8, Math.round(Number(val) || 1)));
    state.chatImageCount = n;
    if (chatImageCountInput) {
      chatImageCountInput.value = String(n);
      if (window.CustomSelect && typeof window.CustomSelect.refresh === "function") {
        window.CustomSelect.refresh(chatImageCountInput);
      }
    }
    syncModelSwitchLockUI();
  }

  if (chatImageCountDecBtn) {
    chatImageCountDecBtn.addEventListener("click", () => setChatImageCount((state.chatImageCount || 1) - 1));
  }
  if (chatImageCountIncBtn) {
    chatImageCountIncBtn.addEventListener("click", () => setChatImageCount((state.chatImageCount || 1) + 1));
  }
  if (chatImageCountInput) {
    chatImageCountInput.addEventListener("change", () => setChatImageCount(chatImageCountInput.value));
  }
  function setImageAdvPopoverOpen(open) {
    if (!chatImageParamsAdv || !ciAdvToggleBtn) return;
    const willOpen = Boolean(open);
    chatImageParamsAdv.classList.toggle("hidden", !willOpen);
    ciAdvToggleBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
  }
  const ciAdvCloseBtn = document.getElementById("ciAdvCloseBtn");
  if (ciAdvToggleBtn && chatImageParamsAdv) {
    ciAdvToggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = chatImageParamsAdv.classList.contains("hidden");
      if (willOpen && typeof setVideoAdvPopoverOpen === "function") setVideoAdvPopoverOpen(false);
      setImageAdvPopoverOpen(willOpen);
    });
  }
  if (ciAdvCloseBtn) {
    ciAdvCloseBtn.addEventListener("click", () => setImageAdvPopoverOpen(false));
  }
  function getFirstAttachedImageDims() {
    const imgAtt = (state.composerAttachments || []).find((a) => a.kind === "image");
    if (!imgAtt) return null;
    return { width: Number(imgAtt.width) || 0, height: Number(imgAtt.height) || 0 };
  }
  function computeOriginalImageDims(rawW, rawH) {
    if (!rawW || !rawH) return { width: 1024, height: 1024 };
    const maxSide = 1024;
    const minSide = 512;
    const longest = Math.max(rawW, rawH);
    let scale = 1;
    if (longest > maxSide) scale = maxSide / longest;
    else if (longest < minSide) scale = minSide / longest;
    const align = 16;
    const w = Math.max(256, Math.min(1536, Math.round((rawW * scale) / align) * align));
    const h = Math.max(256, Math.min(1536, Math.round((rawH * scale) / align) * align));
    return { width: w || 1024, height: h || 1024 };
  }
  function computeOriginalVideoDims(rawW, rawH, fam = "wan22_5b") {
    if (!rawW || !rawH) return { width: 832, height: 480 };
    const align = fam === "wan21_1_3b" ? 16 : 32;
    const targetArea = 832 * 480;
    const scale = Math.sqrt(targetArea / (rawW * rawH));
    const w = Math.max(256, Math.min(960, Math.round((rawW * scale) / align) * align));
    const h = Math.max(256, Math.min(960, Math.round((rawH * scale) / align) * align));
    return { width: w || 832, height: h || 480 };
  }
  function syncOriginalFormatOptions() {
    const dims = getFirstAttachedImageDims();
    const hasImg = Boolean(dims);
    const updateSelect = (sel, defaultVal, labelText) => {
      if (!sel) return;
      let opt = sel.querySelector('option[value="original"]');
      if (hasImg) {
        if (!opt) {
          opt = document.createElement("option");
          opt.value = "original";
          sel.insertBefore(opt, sel.firstChild);
        }
        opt.textContent = labelText;
      } else if (opt) {
        const wasOriginal = sel.value === "original";
        opt.remove();
        if (wasOriginal) sel.value = defaultVal;
      }
      if (window.CustomSelect && typeof window.CustomSelect.refresh === "function") {
        window.CustomSelect.refresh(sel);
      }
    };
    const imgLabel = dims && dims.width && dims.height
      ? (() => { const d = computeOriginalImageDims(dims.width, dims.height); return `Исходный (${d.width}×${d.height})`; })()
      : "Исходный формат";
    const vidFam = cvModelFamily?.value || "wan22_5b";
    const vidLabel = dims && dims.width && dims.height
      ? (() => { const d = computeOriginalVideoDims(dims.width, dims.height, vidFam); return `Исходный (${d.width}×${d.height})`; })()
      : "Исходный формат";
    updateSelect(ciResolution, "1024x1024", imgLabel);
    updateSelect(cvResolution, "832x480", vidLabel);
  }
  function collectComposerImageParams() {
    let width = 1024;
    let height = 1024;
    if (ciResolution?.value === "original") {
      const dims = getFirstAttachedImageDims();
      const resolved = computeOriginalImageDims(dims?.width || 0, dims?.height || 0);
      width = resolved.width;
      height = resolved.height;
    } else {
      const [wStr, hStr] = (ciResolution?.value || "1024x1024").split("x");
      width = Math.max(256, Math.min(1536, Number(wStr) || 1024));
      height = Math.max(256, Math.min(1536, Number(hStr) || 1024));
    }
    const out = {
      width,
      height,
      steps: Math.max(1, Math.min(60, Math.round(Number(ciSteps?.value) || 38))),
      cfg: Math.max(0.5, Math.min(15, Number(ciCfg?.value ?? 1.0))),
      denoise: Math.max(0.05, Math.min(1, Number(ciDenoise?.value ?? 1.0))),
      style_preset: (ciStyle?.value || "").trim(),
      sampler_name: (ciSampler?.value || "euler").trim(),
      negative_prompt: (ciNegPrompt?.value || "").trim(),
    };
    const rawSeed = (ciSeed?.value || "").trim();
    if (rawSeed !== "" && Number.isFinite(Number(rawSeed))) {
      out.seed = Math.max(0, Math.min(2147483647, Math.floor(Number(rawSeed))));
    }
    return out;
  }

  if (chatImageModeBtn) {
    chatImageModeBtn.addEventListener("click", () => {
      if (state.currentChat?.story_mode || state.isStreaming || state.isSwitchingModel || isCurrentChatImageGenerating()) return;
      state.chatImageMode = !state.chatImageMode;
      if (state.chatImageMode) state.chatVideoMode = false;
      setPlusMenuOpen(false);
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
      if (state.chatImageMode && messageInput) messageInput.focus();
    });
  }

  if (chatAttachBtn && chatAttachInput) {
    chatAttachBtn.addEventListener("click", () => {
      if (state.currentChat?.story_mode || state.isStreaming || state.isSwitchingModel) return;
      setPlusMenuOpen(false);
      syncComposerAttachmentPolicyUI(false);
      chatAttachInput.click();
    });
    chatAttachInput.addEventListener("change", async () => {
      if (chatAttachInput.files && chatAttachInput.files.length) {
        await addComposerFiles(chatAttachInput.files);
      }
      chatAttachInput.value = "";
    });
  }

  if (messageInput) {
    messageInput.addEventListener("paste", async (e) => {
      if (state.currentChat?.story_mode) return;
      const items = Array.from(e.clipboardData?.items || []);
      const pastedFiles = items
        .filter((it) => it.kind === "file")
        .map((it) => it.getAsFile())
        .filter(Boolean);
      if (pastedFiles.length) {
        e.preventDefault();
        await addComposerFiles(pastedFiles);
      }
    });
  }

  function canAcceptChatFileDrop(e) {
    if (state.currentChat?.story_mode) return false;
    if (!state.user) return false;
    if (state.isStreaming || state.isSwitchingModel) return false;
    if (document.querySelector(".modal-overlay:not(.hidden)")) return false;
    const types = Array.from(e?.dataTransfer?.types || []);
    return types.includes("Files");
  }

  let chatDragDepth = 0;

  function setChatDropOverlayActive(active) {
    if (composerForm) composerForm.classList.toggle("is-drag-over", Boolean(active));
    if (!chatDropOverlay) return;
    if (active) {
      const policy = getComposerAttachmentPolicy();
      if (chatDropTitle) {
        chatDropTitle.textContent =
          policy.mode === "image"
            ? "Отпустите изображение для I2I"
            : policy.mode === "video"
            ? "Отпустите кадр для I2V"
            : "Отпустите файлы, чтобы прикрепить к сообщению";
      }
      if (chatDropSub) {
        chatDropSub.textContent =
          policy.mode === "image"
            ? "PNG, JPG или WebP (до 4 изображений)"
            : policy.mode === "video"
            ? "PNG, JPG или WebP (1 стартовый кадр)"
            : policy.mode === "api_llm"
            ? "Изображения, PDF, текст, код, аудио и видео (до 5 файлов)"
            : "Текстовые файлы и код (.txt, .md, .py, .json, .csv и др.)";
      }
      chatDropOverlay.classList.remove("hidden");
    } else {
      chatDropOverlay.classList.add("hidden");
    }
  }

  if (chatMainArea) {
    chatMainArea.addEventListener("dragenter", (e) => {
      if (!canAcceptChatFileDrop(e)) return;
      e.preventDefault();
      chatDragDepth += 1;
      setChatDropOverlayActive(true);
    });
    chatMainArea.addEventListener("dragover", (e) => {
      if (!canAcceptChatFileDrop(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
      if (chatDropOverlay && chatDropOverlay.classList.contains("hidden")) {
        setChatDropOverlayActive(true);
      }
    });
    chatMainArea.addEventListener("dragleave", (e) => {
      if (chatDragDepth <= 0) return;
      chatDragDepth -= 1;
      if (chatDragDepth <= 0) {
        chatDragDepth = 0;
        setChatDropOverlayActive(false);
      }
    });
    chatMainArea.addEventListener("drop", async (e) => {
      chatDragDepth = 0;
      setChatDropOverlayActive(false);
      if (!canAcceptChatFileDrop(e)) return;
      const files = e.dataTransfer?.files;
      if (files && files.length) {
        e.preventDefault();
        await addComposerFiles(files);
      }
    });
    window.addEventListener("dragend", () => {
      chatDragDepth = 0;
      setChatDropOverlayActive(false);
    });
  }

  async function sendChatImageTurn(promptOverride = null) {
    if (state.isStreaming || state.isSwitchingModel) return;
    const promptText = String(promptOverride !== null ? promptOverride : (messageInput?.value || "")).trim();
    const rawAtts = [...(state.composerAttachments || [])];
    const atts = rawAtts.filter((a) => a.kind === "image" && a.data_base64);
    if (!promptText) {
      showAppToast(
        atts.length
          ? "Опишите текстом, как изменить прикреплённое изображение."
          : "Введите текстовый промпт для генерации изображения.",
        "warning"
      );
      if (messageInput) messageInput.focus();
      return;
    }

    state.chatVideoMode = false;
    if (typeof setImageAdvPopoverOpen === "function") setImageAdvPopoverOpen(false);
    if (typeof setVideoAdvPopoverOpen === "function") setVideoAdvPopoverOpen(false);
    syncModelSwitchLockUI();
    try {
      let chatId = state.currentChatId;
      if (!chatId) {
        const created = await api("/api/chats", {
          method: "POST",
          body: JSON.stringify({ title: promptText.slice(0, 48), story_mode: false }),
        });
        chatId = created.id;
        state.currentChatId = chatId;
        state.currentChat = created;
        await loadChats();
      }

      const reqCount = Math.max(1, Math.min(8, Number(state.chatImageCount) || 1));
      const imgParams = collectComposerImageParams();
      const res = await api(`/api/chats/${chatId}/generate-image`, {
        method: "POST",
        body: JSON.stringify({
          prompt: promptText,
          count: reqCount,
          ...imgParams,
          images: atts.slice(0, 4).map((a) => ({
            filename: a.filename,
            mime_type: a.mime_type,
            data_base64: a.data_base64,
          })),
        }),
      });

      if (messageInput) {
        messageInput.value = "";
        autoResizeTextarea();
      }
      clearComposerAttachments(false);

      emptyState.classList.add("hidden");
      if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
        if (!Array.isArray(state.currentChat.messages)) state.currentChat.messages = [];
      }
      if (res.user_message) {
        if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
          state.currentChat.messages.push(res.user_message);
        }
        const { wrapper: uWrap } = createMessageElement(res.user_message, false, false);
        messagesList.appendChild(uWrap);
      }
      const assistantList = Array.isArray(res.assistant_messages) && res.assistant_messages.length
        ? res.assistant_messages
        : (res.assistant_message ? [res.assistant_message] : []);
      const modeVal = res.mode === "i2i" ? "i2i" : "t2i";
      const batchTotal = Math.max(1, Number(res.count) || reqCount || assistantList.length);
      assistantList.forEach((aMsg, idx) => {
        if (!aMsg || !aMsg.id) return;
        if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
          state.currentChat.messages.push(aMsg);
        }
        const aId = Number(aMsg.id);
        const batchIndex = idx + 1;
        registerPendingImageJob(chatId, aId, {
          mode: modeVal,
          batch_index: null,
          batch_total: batchTotal,
          completed_urls: [],
          stage: "queued",
          stage_label: "Подготовка очереди",
          detail:
            batchTotal > 1
              ? `Батч из ${batchTotal} изображений поставлен в очередь ComfyUI…`
              : modeVal === "i2i"
              ? "Задача I2I поставлена в очередь рендера ComfyUI…"
              : "Задача T2I поставлена в очередь рендера ComfyUI…",
          progress: 4,
        });
        const { wrapper: aWrap } = createMessageElement(aMsg, true, false);
        renderStoryImagePending(aWrap, chatId, aId);
        messagesList.appendChild(aWrap);
        pollStoryMessageImage(chatId, aId);
      });
      scrollToBottom();
      await loadChats();
    } catch (err) {
      showAppToast(err.message || "Не удалось запустить генерацию изображения.", "error");
    }
  }

  function ensureImageGenLivePolling() {
    if (imageGenPollTimer) {
      clearTimeout(imageGenPollTimer);
      imageGenPollTimer = null;
    }
    const st = state.imageGenStatus?.status || "";
    const active = st === "starting" || st === "generating";
    if (!active) return;
    imageGenPollTimer = setTimeout(async () => {
      imageGenPollTimer = null;
      if (!document.hidden) {
        await loadImageGenStatus();
      }
      ensureImageGenLivePolling();
    }, 1800);
  }

  async function loadImageGenStatus() {
    if (!state.user) return;
    try {
      const data = await api("/api/image-gen/status", { silentProgress: true });
      renderImageGenStatus(data);
    } catch {
      // ignore
    }
  }

  function collectImageGenFormPayload() {
    const resStr = imageGenResolutionSelect?.value || "1024x1024";
    const [wStr, hStr] = resStr.split("x");
    return {
      enabled: Boolean(imageGenEnabledToggle?.checked),
      auto_generate_in_story: Boolean(imageGenAutoToggle?.checked),
      vram_swap_with_llama: Boolean(imageGenVramSwapToggle?.checked),
      lowvram_mode: Boolean(imageGenLowVramToggle?.checked),
      diffusion_model: imageGenDiffusionSelect?.value || "",
      text_encoder: imageGenTextEncoderSelect?.value || "",
      vae_model: imageGenVaeSelect?.value || "",
      style_preset: imageGenStyleSelect?.value || "cinematic_book",
      width: Number(wStr) || 1024,
      height: Number(hStr) || 1024,
      steps: Number(imageGenStepsInput?.value) || 38,
      auto_turn_cooldown: Number(imageGenTurnCooldownInput?.value) || 3,
      max_gpu_temp_c: Number(imageGenMaxTempInput?.value) || 80,
      cooldown_seconds: Number(imageGenCooldownInput?.value) || 45,
    };
  }

  if (imageGenEnabledToggle) {
    imageGenEnabledToggle.addEventListener("change", async () => {
      const nextEnabled = Boolean(imageGenEnabledToggle.checked);
      syncImageGenSettingsDisabledUI(nextEnabled);
      try {
        const data = await api("/api/image-gen/settings", {
          method: "PATCH",
          body: JSON.stringify({ enabled: nextEnabled }),
        });
        renderImageGenStatus(data);
        if (state.currentChat && Array.isArray(state.currentChat.messages)) {
          renderMessages(state.currentChat.messages);
        }
        if (state.imageGenEnabled && imageGenLogsDetails) {
          imageGenLogsDetails.open = true;
        }
        showAppToast(
          state.imageGenEnabled
            ? "Локальная генерация включена — запускаю ComfyUI…"
            : "Локальная генерация выключена — ComfyUI остановлен",
          "info"
        );
      } catch (err) {
        syncImageGenSettingsDisabledUI(Boolean(state.imageGenEnabled));
        setImageGenFeedback(err.message || "Не удалось переключить генерацию изображений.", true);
      }
    });
  }

  if (refreshImageGenBtn) {
    refreshImageGenBtn.addEventListener("click", async () => {
      setImageGenFeedback("");
      await loadImageGenStatus();
      showAppToast("Список моделей и телеметрия GPU обновлены", "info");
    });
  }

  if (refreshPcGuardBtn) {
    refreshPcGuardBtn.addEventListener("click", async () => {
      await loadImageGenStatus();
      showAppToast("Телеметрия GPU обновлена", "info");
    });
  }

  let imageGenAutoSaveTimer = null;
  async function persistImageGenSettingsNow() {
    try {
      const data = await api("/api/image-gen/settings", {
        method: "PATCH",
        body: JSON.stringify(collectImageGenFormPayload()),
        silentProgress: true,
      });
      renderImageGenStatus(data);
    } catch (err) {
      setImageGenFeedback(err.message || "Не удалось сохранить настройки.", true);
    }
  }
  function scheduleImageGenAutoSave(immediate = false) {
    if (imageGenAutoSaveTimer) {
      clearTimeout(imageGenAutoSaveTimer);
      imageGenAutoSaveTimer = null;
    }
    if (immediate) {
      persistImageGenSettingsNow();
      return;
    }
    imageGenAutoSaveTimer = setTimeout(() => {
      imageGenAutoSaveTimer = null;
      persistImageGenSettingsNow();
    }, 400);
  }
  [
    imageGenAutoToggle,
    imageGenDiffusionSelect,
    imageGenTextEncoderSelect,
    imageGenVaeSelect,
    imageGenStyleSelect,
    imageGenResolutionSelect,
    imageGenVramSwapToggle,
    imageGenLowVramToggle,
  ].forEach((el) => {
    if (el) el.addEventListener("change", () => scheduleImageGenAutoSave(true));
  });
  [
    imageGenStepsInput,
    imageGenTurnCooldownInput,
    imageGenMaxTempInput,
    imageGenCooldownInput,
  ].forEach((el) => {
    if (!el) return;
    el.addEventListener("change", () => scheduleImageGenAutoSave(true));
    el.addEventListener("input", () => scheduleImageGenAutoSave(false));
  });

  if (restartImageGenBtn) {
    restartImageGenBtn.addEventListener("click", async () => {
      let startPoll = null;
      const origText = restartImageGenBtn.textContent;
      try {
        restartImageGenBtn.disabled = true;
        restartImageGenBtn.textContent = "Перезапуск…";
        if (imageGenLogsDetails) imageGenLogsDetails.open = true;
        setImageGenFeedback("Перезапускаю ComfyUI…");
        startPoll = setInterval(() => {
          if (!document.hidden && isModelsPaneVisible()) loadImageGenStatus();
        }, 1800);
        try {
          await api("/api/image-gen/stop", { method: "POST", silentProgress: true });
        } catch {
          // ignore if already stopped
        }
        const data = await api("/api/image-gen/start", { method: "POST" });
        renderImageGenStatus(data);
        setImageGenFeedback("ComfyUI перезапущен и готов к работе.");
        showAppToast("Сервер генерации перезапущен", "success");
      } catch (err) {
        await loadImageGenStatus();
        if (imageGenLogsDetails) imageGenLogsDetails.open = true;
        setImageGenFeedback(err.message || "Не удалось перезапустить ComfyUI.", true);
      } finally {
        if (startPoll) clearInterval(startPoll);
        restartImageGenBtn.disabled = false;
        restartImageGenBtn.textContent = origText;
      }
    });
  }

  if (testImageGenBtn) {
    testImageGenBtn.addEventListener("click", async () => {
      try {
        testImageGenBtn.disabled = true;
        setImageGenFeedback("Запускаю тестовый рендер (VRAM-swap + термозащита GPU)…");
        const res = await api("/api/image-gen/test", {
          method: "POST",
          body: JSON.stringify({}),
        });
        if (res.status) renderImageGenStatus(res.status);
        if (res.image_url && imageGenTestPreview && imageGenTestPreviewImg) {
          imageGenTestPreviewImg.src = res.image_url;
          imageGenTestPreview.classList.remove("hidden");
        }
        setImageGenFeedback("Тестовая иллюстрация успешно создана!");
      } catch (err) {
        await loadImageGenStatus();
        if (imageGenLogsDetails) imageGenLogsDetails.open = true;
        setImageGenFeedback(err.message || "Ошибка тестовой генерации.", true);
      } finally {
        testImageGenBtn.disabled = false;
      }
    });
  }

  // ---------- Локальная генерация видео (Wan 2.2 TI2V-5B / Wan 2.1 1.3B, v5.15.0) ----------
  const videoGenEnabledToggle = document.getElementById("videoGenEnabledToggle");
  const videoGenModeLabel = document.getElementById("videoGenModeLabel");
  const refreshVideoGenBtn = document.getElementById("refreshVideoGenBtn");
  const resetVideoGenOptimalBtn = document.getElementById("resetVideoGenOptimalBtn");
  const videoGenErrorBox = document.getElementById("videoGenErrorBox");
  const videoGenFeedbackBox = document.getElementById("videoGenFeedbackBox");
  const videoGenStatusPill = document.getElementById("videoGenStatusPill");
  const videoGenPathsHint = document.getElementById("videoGenPathsHint");
  const videoGenLogsDetails = document.getElementById("videoGenLogsDetails");
  const videoGenLogsPre = document.getElementById("videoGenLogsPre");
  const videoGenFamilySelect = document.getElementById("videoGenFamilySelect");
  const videoGenDiffusionSelect = document.getElementById("videoGenDiffusionSelect");
  const videoGenTextEncoderSelect = document.getElementById("videoGenTextEncoderSelect");
  const videoGenVaeSelect = document.getElementById("videoGenVaeSelect");
  const videoGenLoraSelect = document.getElementById("videoGenLoraSelect");
  const videoGenLoraStrengthInput = document.getElementById("videoGenLoraStrengthInput");
  const videoGenResolutionSelect = document.getElementById("videoGenResolutionSelect");
  const videoGenDurationInput = document.getElementById("videoGenDurationInput");
  const videoGenFpsSelect = document.getElementById("videoGenFpsSelect");
  const videoGenStepsInput = document.getElementById("videoGenStepsInput");
  const videoGenCfgInput = document.getElementById("videoGenCfgInput");
  const videoGenShiftInput = document.getElementById("videoGenShiftInput");
  const videoGenNegPromptInput = document.getElementById("videoGenNegPromptInput");

  const chatVideoModeBtn = document.getElementById("chatVideoModeBtn");
  const chatVideoParamsBar = document.getElementById("chatVideoParamsBar");
  const chatVideoModeBadge = document.getElementById("chatVideoModeBadge");
  const cvModelFamily = document.getElementById("cvModelFamily");
  const cvResolution = document.getElementById("cvResolution");
  const cvDuration = document.getElementById("cvDuration");
  const cvFps = document.getElementById("cvFps");
  const cvSteps = document.getElementById("cvSteps");
  const cvCfg = document.getElementById("cvCfg");
  const cvAdvToggleBtn = document.getElementById("cvAdvToggleBtn");
  const chatVideoParamsAdv = document.getElementById("chatVideoParamsAdv");
  const cvLoraSelect = document.getElementById("cvLoraSelect");
  const cvLoraStrength = document.getElementById("cvLoraStrength");
  const cvSeed = document.getElementById("cvSeed");
  const cvNegPrompt = document.getElementById("cvNegPrompt");
  const chatVideoRamWarn = document.getElementById("chatVideoRamWarn");

  function setVideoGenFeedback(msg, isError = false) {
    if (videoGenErrorBox) {
      videoGenErrorBox.textContent = isError ? msg : "";
      videoGenErrorBox.classList.toggle("hidden", !isError || !msg);
    }
    if (videoGenFeedbackBox) {
      videoGenFeedbackBox.textContent = !isError ? msg : "";
      videoGenFeedbackBox.classList.toggle("hidden", isError || !msg);
    }
  }

  function populateVideoSelect(el, items, selected, emptyLabel = "— не выбрано —") {
    if (!el) return;
    const prev = selected != null ? String(selected) : String(el.value || "");
    el.innerHTML = "";
    const optEmpty = document.createElement("option");
    optEmpty.value = "";
    optEmpty.textContent = emptyLabel;
    el.appendChild(optEmpty);
    const list = Array.isArray(items) ? items : [];
    const seen = new Set([""]);
    list.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      el.appendChild(opt);
      seen.add(name);
    });
    if (prev && !seen.has(prev)) {
      const optExtra = document.createElement("option");
      optExtra.value = prev;
      optExtra.textContent = `${prev} (не найдено)`;
      el.appendChild(optExtra);
    }
    el.value = prev;
  }

  function isCurrentChatVideoGenerating() {
    if (!state.currentChatId) return false;
    for (const job of state.pendingVideoJobs.values()) {
      if (String(job.chatId) === String(state.currentChatId)) return true;
    }
    return false;
  }

  function syncChatVideoRamWarning() {
    if (!chatVideoRamWarn) return;
    const res = cvResolution?.value || "832x480";
    chatVideoRamWarn.classList.toggle("hidden", res !== "1280x704");
  }

  function syncChatVideoModeUI(disabled = false) {
    const canShowBtn = Boolean(state.videoGenEnabled && !state.currentChat?.story_mode);
    if (chatVideoModeBtn) {
      chatVideoModeBtn.classList.toggle("hidden", !canShowBtn);
      chatVideoModeBtn.disabled = disabled || !state.videoGenEnabled;
      chatVideoModeBtn.classList.toggle("active", Boolean(state.chatVideoMode && canShowBtn));
      chatVideoModeBtn.setAttribute("aria-pressed", state.chatVideoMode && canShowBtn ? "true" : "false");
      chatVideoModeBtn.setAttribute("aria-checked", state.chatVideoMode && canShowBtn ? "true" : "false");
    }
    const showBar = Boolean(canShowBtn && state.chatVideoMode);
    if (chatVideoParamsBar) {
      chatVideoParamsBar.classList.toggle("hidden", !showBar);
      if (!showBar && typeof setVideoAdvPopoverOpen === "function") {
        setVideoAdvPopoverOpen(false);
      }
    }
    if (chatVideoModeBadge) {
      const hasRef = Boolean(state.composerAttachments && state.composerAttachments.length > 0);
      chatVideoModeBadge.textContent = hasRef ? "I2V" : "T2V";
      chatVideoModeBadge.title = hasRef
        ? "Image-to-Video: анимация прикреплённого кадра"
        : "Text-to-Video: создание видео по тексту";
    }
    if (showBar && messageInput && !state.isStreaming && !isCurrentChatVideoGenerating()) {
      messageInput.placeholder = (state.composerAttachments && state.composerAttachments.length > 0)
        ? "Опишите движение для оживления прикреплённого кадра (I2V)…"
        : "Опишите сцену для генерации видео (T2V)…";
    }
    syncChatVideoRamWarning();
  }

  let videoGenPollTimer = null;
  function ensureVideoGenLivePolling() {
    if (videoGenPollTimer) {
      clearTimeout(videoGenPollTimer);
      videoGenPollTimer = null;
    }
    const vd = state.videoGenStatus;
    const comfySt = vd?.comfyui?.status || "";
    const active = Boolean(
      (vd && Number(vd.active_jobs || 0) > 0) ||
      state.pendingVideoJobs.size > 0 ||
      comfySt === "starting" ||
      comfySt === "generating"
    );
    if (!active) return;
    videoGenPollTimer = setTimeout(async () => {
      videoGenPollTimer = null;
      if (!document.hidden) {
        await loadVideoGenStatus();
      }
      ensureVideoGenLivePolling();
    }, 2000);
  }

  function renderQuickVideoSwitcher(data) {
    if (!quickVideoMenu) return;
    const st = data?.settings || {};
    const models = data?.models || {};
    const sug = data?.suggested_models || {};
    const comfy = data?.comfyui || {};
    const g = data?.gpu || {};
    const installed = Boolean(comfy.installed);
    const comfyStatus = comfy.status || "stopped";
    const activeJobs = Number(data?.active_jobs || 0) + state.pendingVideoJobs.size;
    const enabled = Boolean(data?.enabled);
    const hasModel = Boolean(st.diffusion_model || sug.diffusion_model);
    const famLabel = data?.model_families?.[st.model_family]?.short_label || (st.model_family === "wan21_1_3b" ? "Wan 2.1 1.3B" : "Wan 2.2 5B");

    let dotState = "idle";
    let statusText = "Выключено";
    if (!enabled) {
      dotState = "idle";
      statusText = "Выключено";
    } else if (!installed || comfyStatus === "error") {
      dotState = "danger";
      statusText = !installed ? "ComfyUI не установлен" : "Ошибка ComfyUI";
    } else if (!hasModel) {
      dotState = "warn";
      statusText = "Нужны модели Wan";
    } else if (activeJobs > 0 || comfyStatus === "generating") {
      dotState = "warn";
      statusText = "Рендерит видео…";
    } else if (comfyStatus === "starting") {
      dotState = "warn";
      statusText = "Запускается…";
    } else if (comfyStatus === "running") {
      dotState = "ok";
      statusText = "ComfyUI запущен";
    } else {
      dotState = comfy.autostart_comfyui !== false ? "ok" : "idle";
      statusText = comfy.autostart_comfyui !== false ? "Готов (автостарт)" : "Остановлен";
    }

    if (quickVideoDot) {
      quickVideoDot.className = `quick-gemini-dot ${dotState}`;
    }

    const diffList = Array.isArray(models.diffusion_models) ? models.diffusion_models : [];
    const loraList = Array.isArray(models.loras) ? models.loras : [];
    const selectedDiff = st.diffusion_model || sug.diffusion_model || "";
    const diffOptions = diffList.length
      ? diffList
          .map(
            (m) =>
              `<option value="${escapeHtml(m)}"${m === selectedDiff ? " selected" : ""}>${escapeHtml(m)}</option>`
          )
          .join("")
      : `<option value="">Нет файлов в diffusion_models</option>`;
    const loraOptions = [`<option value="">Без LoRA</option>`]
      .concat(
        loraList.map(
          (m) =>
            `<option value="${escapeHtml(m)}"${m === (st.lora_name || "") ? " selected" : ""}>${escapeHtml(m)}</option>`
        )
      )
      .join("");

    const tempSuffix = g.available && g.temp_c != null ? ` · ${g.temp_c}°C` : "";
    quickVideoMenu.innerHTML = `
      <div class="cm-img-card">
        <div class="cm-img-status-row">
          <div class="cm-img-status-left">
            <span class="quick-gemini-dot ${dotState}"></span>
            <div>
              <div class="cm-img-status-title">${escapeHtml(famLabel)} · ${escapeHtml(statusText)}</div>
              <div class="cm-img-status-sub">${escapeHtml(String(st.duration_sec ?? 3))} с · ${escapeHtml(String(st.width || 832))}×${escapeHtml(String(st.height || 480))} · ${escapeHtml(String(st.fps || 16))} FPS · ${escapeHtml(String(st.steps || 20))} шагов${escapeHtml(tempSuffix)}</div>
            </div>
          </div>
        </div>
        <label class="cm-img-field">
          <span>Семейство модели</span>
          <select id="cmVidFamilySelect">
            <option value="wan22_5b"${(st.model_family || "wan22_5b") === "wan22_5b" ? " selected" : ""}>Wan 2.2 TI2V-5B (T2V + I2V)</option>
            <option value="wan21_1_3b"${st.model_family === "wan21_1_3b" ? " selected" : ""}>Wan 2.1 T2V-1.3B (быстрая)</option>
          </select>
        </label>
        <label class="cm-img-field">
          <span>Модель диффузии (Diffusion)</span>
          <select id="cmVidDiffSelect">${diffOptions}</select>
        </label>
        <label class="cm-img-field">
          <span>LoRA (ускорение / стиль)</span>
          <select id="cmVidLoraSelect">${loraOptions}</select>
        </label>
        <div class="cm-img-toggle-row">
          <span>Генерация видео в чате</span>
          <label class="gs-pill-switch">
            <input type="checkbox" id="cmVidEnabledToggle" ${enabled ? "checked" : ""} />
            <span class="gs-pill-slider"></span>
          </label>
        </div>
        <div class="cm-img-footer">
          <span class="cm-img-profile-pill">T2V &amp; I2V</span>
          <button type="button" class="btn-secondary btn-compact" id="cmVidOpenSettingsBtn">Настройки видео →</button>
        </div>
      </div>
    `;

    const saveQuickVidPatch = async (patch) => {
      try {
        const res = await api("/api/video-gen/settings", {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        if (res) renderVideoGenStatus(res);
      } catch (err) {
        showAppToast(err?.message || "Не удалось обновить настройки видео.", "error");
      }
    };

    quickVideoMenu.querySelector("#cmVidFamilySelect")?.addEventListener("change", (e) => {
      saveQuickVidPatch({ model_family: e.target.value });
    });
    quickVideoMenu.querySelector("#cmVidDiffSelect")?.addEventListener("change", (e) => {
      if (e.target.value) saveQuickVidPatch({ diffusion_model: e.target.value });
    });
    quickVideoMenu.querySelector("#cmVidLoraSelect")?.addEventListener("change", (e) => {
      saveQuickVidPatch({ lora_name: e.target.value });
    });
    quickVideoMenu.querySelector("#cmVidEnabledToggle")?.addEventListener("change", (e) => {
      saveQuickVidPatch({ enabled: Boolean(e.target.checked) });
    });
    quickVideoMenu.querySelector("#cmVidOpenSettingsBtn")?.addEventListener("click", () => {
      setComposerModelsMenuOpen(false);
      openSettings("models", { expandModelSection: "video" });
    });
  }

  function renderVideoGenStatus(data) {
    if (!data || typeof data !== "object") return;
    const prevVideoEnabled = state.videoGenEnabled;
    state.videoGenStatus = data;
    state.videoGenEnabled = Boolean(data.enabled);
    const st = data.settings || {};
    const models = data.models || {};
    const sug = data.suggested_models || {};
    const comfy = data.comfyui || {};
    const g = data.gpu || {};
    const installed = Boolean(comfy.installed);
    const comfyStatus = comfy.status || "stopped";
    const activeJobs = Number(data.active_jobs || 0) + state.pendingVideoJobs.size;
    const famLabel = data.model_families?.[st.model_family]?.short_label || (st.model_family === "wan21_1_3b" ? "Wan 2.1 1.3B" : "Wan 2.2 5B");

    const vidDot = document.getElementById("videoStatusDot");
    const vidModelEl = document.getElementById("videoEngineModel");
    const vidSubEl = document.getElementById("videoEngineSub");
    const vidCardEl = document.getElementById("videoEngineStatus");
    if (vidDot && vidModelEl && vidSubEl) {
      const rawModel = String(st.diffusion_model || sug.diffusion_model || "").split(/[\\/]/).pop() || famLabel;
      const shortVidModel = rawModel.replace(/\.safetensors$/i, "").replace(/\.gguf$/i, "");
      const tempSuffix = g.available && g.temp_c != null ? ` · ${g.temp_c}°C` : "";
      if (!state.videoGenEnabled) {
        vidDot.className = "status-indicator";
        vidModelEl.textContent = "Выключено";
        vidSubEl.textContent = "Генерация видео отключена";
      } else if (!installed) {
        vidDot.className = "status-indicator error";
        vidModelEl.textContent = "ComfyUI не установлен";
        vidSubEl.textContent = "Запустите install.bat";
      } else if (!(st.diffusion_model || sug.diffusion_model)) {
        vidDot.className = "status-indicator loading";
        vidModelEl.textContent = famLabel;
        vidSubEl.textContent = "Нужны модели Wan";
      } else if (activeJobs > 0 || comfyStatus === "generating") {
        vidDot.className = "status-indicator loading";
        vidModelEl.textContent = shortVidModel;
        vidSubEl.textContent = `Рендерит видео…${tempSuffix}`;
      } else if (comfyStatus === "starting") {
        vidDot.className = "status-indicator loading";
        vidModelEl.textContent = shortVidModel;
        vidSubEl.textContent = `Запускается…${tempSuffix}`;
      } else if (comfyStatus === "error") {
        vidDot.className = "status-indicator error";
        vidModelEl.textContent = shortVidModel;
        vidSubEl.textContent = "Ошибка ComfyUI";
      } else if (comfyStatus === "running") {
        vidDot.className = "status-indicator online";
        vidModelEl.textContent = shortVidModel;
        vidSubEl.textContent = `ComfyUI запущен${tempSuffix}`;
      } else {
        vidDot.className = comfy.autostart_comfyui !== false ? "status-indicator online" : "status-indicator";
        vidModelEl.textContent = shortVidModel;
        vidSubEl.textContent = comfy.autostart_comfyui !== false
          ? `Готов (автостарт)${tempSuffix}`
          : `Остановлен${tempSuffix}`;
      }
      if (vidCardEl) {
        vidCardEl.title = `Локальная генерация видео: ${vidModelEl.textContent} (${vidSubEl.textContent}) · Нажмите, чтобы открыть настройки`;
      }
    }
    if (typeof syncModelsStatusSummaryDots === "function") syncModelsStatusSummaryDots();

    if (videoGenEnabledToggle) videoGenEnabledToggle.checked = state.videoGenEnabled;
    if (videoGenModeLabel) videoGenModeLabel.textContent = state.videoGenEnabled ? "Включено" : "Выключено";
    if (videoGenStatusPill) {
      const comfyMap = {
        running: ["Работает", "running"],
        generating: ["Работает", "running"],
        starting: ["Загружается", "starting"],
        error: ["Остановлен", "error"],
        stopped: ["Остановлен", "error"],
      };
      const [vLabel, vCls] = comfyMap[comfyStatus] || ["Остановлен", "error"];
      videoGenStatusPill.textContent = vLabel;
      videoGenStatusPill.className = `llama-pill ${vCls}`;
    }
    if (videoGenLogsPre) {
      const rawLogs = Array.isArray(data.logs) ? data.logs : (Array.isArray(comfy.logs) ? comfy.logs : []);
      const nextLogs = rawLogs.length ? rawLogs.join("\n") : "Лог пока пуст.";
      if (videoGenLogsPre.textContent !== nextLogs) {
        const nearBottom =
          videoGenLogsPre.scrollHeight - videoGenLogsPre.scrollTop - videoGenLogsPre.clientHeight < 48;
        videoGenLogsPre.textContent = nextLogs;
        if (comfyStatus === "starting" || comfyStatus === "generating" || nearBottom) {
          videoGenLogsPre.scrollTop = videoGenLogsPre.scrollHeight;
        }
      }
    }
    if ((comfyStatus === "starting" || comfyStatus === "generating") && videoGenLogsDetails) {
      videoGenLogsDetails.open = true;
    }
    if (videoGenPathsHint && data.comfyui) {
      videoGenPathsHint.textContent = `Папка LoRA: ${data.comfyui.loras_dir || "comfyui/models/loras"}`;
    }

    if (videoGenFamilySelect && st.model_family) videoGenFamilySelect.value = st.model_family;
    populateVideoSelect(videoGenDiffusionSelect, models.diffusion_models, st.diffusion_model || sug.diffusion_model || "");
    populateVideoSelect(videoGenTextEncoderSelect, models.text_encoders, st.text_encoder || sug.text_encoder || "");
    populateVideoSelect(videoGenVaeSelect, models.vaes, st.vae_model || sug.vae_model || "");
    populateVideoSelect(videoGenLoraSelect, models.loras, st.lora_name || "", "Без LoRA");
    populateVideoSelect(cvLoraSelect, models.loras, cvLoraSelect?.value || st.lora_name || "", "Без LoRA");

    if (videoGenLoraStrengthInput && st.lora_strength != null && document.activeElement !== videoGenLoraStrengthInput) videoGenLoraStrengthInput.value = String(st.lora_strength);
    const resStr = `${st.width || 832}x${st.height || 480}`;
    if (videoGenResolutionSelect && Array.from(videoGenResolutionSelect.options).some((o) => o.value === resStr)) {
      videoGenResolutionSelect.value = resStr;
    }
    if (videoGenDurationInput && st.duration_sec != null && document.activeElement !== videoGenDurationInput) videoGenDurationInput.value = String(st.duration_sec);
    if (videoGenFpsSelect && st.fps != null) videoGenFpsSelect.value = String(st.fps);
    if (videoGenStepsInput && st.steps != null && document.activeElement !== videoGenStepsInput) videoGenStepsInput.value = String(st.steps);
    if (videoGenCfgInput && st.cfg != null && document.activeElement !== videoGenCfgInput) videoGenCfgInput.value = String(st.cfg);
    if (videoGenShiftInput && st.shift != null && document.activeElement !== videoGenShiftInput) videoGenShiftInput.value = String(st.shift);
    if (videoGenNegPromptInput && st.negative_prompt != null && document.activeElement !== videoGenNegPromptInput) videoGenNegPromptInput.value = String(st.negative_prompt);

    if (cvModelFamily && st.model_family) cvModelFamily.value = st.model_family;
    if (cvResolution && Array.from(cvResolution.options).some((o) => o.value === resStr)) cvResolution.value = resStr;
    if (cvDuration && st.duration_sec != null) {
      const dStr = String(Math.round(Number(st.duration_sec)));
      if (Array.from(cvDuration.options).some((o) => o.value === dStr)) cvDuration.value = dStr;
    }
    if (cvFps && st.fps != null) {
      const fStr = String(st.fps);
      if (Array.from(cvFps.options).some((o) => o.value === fStr)) cvFps.value = fStr;
    }
    if (cvSteps && st.steps != null) cvSteps.value = String(st.steps);
    if (cvCfg && st.cfg != null) cvCfg.value = String(st.cfg);
    if (cvLoraStrength && st.lora_strength != null) cvLoraStrength.value = String(st.lora_strength);
    if (cvNegPrompt && !cvNegPrompt.value && st.negative_prompt) cvNegPrompt.value = String(st.negative_prompt);
    syncVideoLoraFieldsVisibility();

    if (!state.videoGenEnabled) state.chatVideoMode = false;
    syncChatVideoModeUI(false);
    renderQuickVideoSwitcher(data);
    ensureVideoGenLivePolling();
    if (
      prevVideoEnabled !== state.videoGenEnabled &&
      !state.isStreaming &&
      state.currentChat &&
      Array.isArray(state.currentChat.messages)
    ) {
      renderMessages(state.currentChat.messages);
    }
  }

  async function loadVideoGenStatus() {
    if (!state.user) return;
    try {
      const data = await api("/api/video-gen/status", { silentProgress: true });
      renderVideoGenStatus(data);
    } catch {
      // ignore if backend does not support yet
    }
  }

  function collectVideoGenFormPayload() {
    const [wStr, hStr] = (videoGenResolutionSelect?.value || "832x480").split("x");
    return {
      enabled: Boolean(videoGenEnabledToggle?.checked),
      model_family: videoGenFamilySelect?.value || "wan22_5b",
      diffusion_model: videoGenDiffusionSelect?.value || "",
      text_encoder: videoGenTextEncoderSelect?.value || "",
      vae_model: videoGenVaeSelect?.value || "",
      lora_name: videoGenLoraSelect?.value || "",
      lora_strength: Number(videoGenLoraStrengthInput?.value ?? 1.0),
      width: Number(wStr) || 832,
      height: Number(hStr) || 480,
      duration_sec: Number(videoGenDurationInput?.value) || 3.0,
      fps: Number(videoGenFpsSelect?.value) || 16,
      steps: Number(videoGenStepsInput?.value) || 20,
      cfg: Number(videoGenCfgInput?.value) || 5.0,
      shift: Number(videoGenShiftInput?.value) || 5.0,
      negative_prompt: (videoGenNegPromptInput?.value || "").trim(),
    };
  }

  function collectComposerVideoParams() {
    const fam = cvModelFamily?.value || "wan22_5b";
    let width = 832;
    let height = 480;
    if (cvResolution?.value === "original") {
      const dims = getFirstAttachedImageDims();
      const resolved = computeOriginalVideoDims(dims?.width || 0, dims?.height || 0, fam);
      width = resolved.width;
      height = resolved.height;
    } else {
      const [wStr, hStr] = (cvResolution?.value || "832x480").split("x");
      width = Number(wStr) || 832;
      height = Number(hStr) || 480;
    }
    const out = {
      model_family: fam,
      width,
      height,
      duration_sec: Number(cvDuration?.value) || 3.0,
      fps: Number(cvFps?.value) || 16,
      steps: Number(cvSteps?.value) || 20,
      cfg: Number(cvCfg?.value) || 5.0,
      lora_name: cvLoraSelect?.value || "",
      lora_strength: Number(cvLoraStrength?.value ?? 1.0),
      negative_prompt: (cvNegPrompt?.value || "").trim(),
    };
    const rawSeed = (cvSeed?.value || "").trim();
    if (rawSeed !== "" && Number.isFinite(Number(rawSeed))) {
      out.seed = Math.max(0, Math.floor(Number(rawSeed)));
    }
    return out;
  }

  function ensureStoryVideoBox(wrapper) {
    if (!wrapper) return null;
    let box = wrapper.querySelector(".msg-story-video-box");
    if (!box) {
      box = document.createElement("div");
      box.className = "msg-story-video-box";
      wrapper.appendChild(box);
    }
    return box;
  }

  const activeVideoPollers = new Set();

  function renderStoryVideoPending(wrapper, chatId, msgId, job = null) {
    const box = ensureStoryVideoBox(wrapper);
    if (!box) return;
    const id = Number(msgId);
    const stored = state.pendingVideoJobs.get(id) || {};
    const cur = job ? { ...stored, ...job } : stored;
    let rawPct = Number(cur.progress || 4);
    if (cur.stage === "rendering" && Number(cur.step) > 0 && Number(cur.total_steps) > 0) {
      const stepPct = 22 + Math.round(72 * Math.min(1, Number(cur.step) / Number(cur.total_steps)));
      if (stepPct > rawPct || rawPct <= 22) rawPct = stepPct;
    }
    const pct = Math.max(2, Math.min(99, Math.round(rawPct)));
    const stepIdx = mapImageStageToStepIndex(cur.stage);
    const modeTag = String(cur.mode || "t2v").toUpperCase();
    const titleText = cur.mode === "scene"
      ? "Анимация сцены (видео)"
      : `Генерация видео (${modeTag})`;
    const label = cur.stage_label || "Генерация видео";
    let detail = cur.detail || "Ожидание свободного слота GPU…";
    if (cur.stage === "rendering" && cur.step && cur.total_steps) {
      const tempSuffix = cur.gpu_temp ? ` · GPU ${cur.gpu_temp}°C` : "";
      detail = `Шаг ${cur.step} из ${cur.total_steps}${tempSuffix}`;
    }

    let card = box.querySelector(`.msg-video-progress-card[data-msg-id="${id}"]`);
    if (!card) {
      const stepsHtml = IMAGE_GEN_STEPS.map(
        (s, idx) =>
          `<span class="msg-img-step${idx < stepIdx ? " is-done" : idx === stepIdx ? " is-active" : ""}" data-step-idx="${idx}">${s.label}</span>`
      ).join("");
      box.innerHTML = `
        <div class="msg-img-progress-card msg-video-progress-card" data-msg-id="${id}">
          <div class="msg-img-progress-head">
            <div class="msg-img-progress-title-wrap">
              <span class="msg-story-image-spinner"></span>
              <span class="msg-img-progress-title"></span>
            </div>
            <div class="msg-img-progress-meta">
              <span class="msg-img-progress-timer"></span>
              <span class="msg-img-progress-pct"></span>
            </div>
          </div>
          <div class="msg-img-stage-row">
            <div class="msg-img-stage-label"></div>
            <div class="msg-img-stage-detail"></div>
          </div>
          <div class="msg-img-bar-track">
            <div class="msg-img-bar-fill" style="width:${pct}%"></div>
          </div>
          <div class="msg-img-steps">${stepsHtml}</div>
        </div>
      `;
      card = box.querySelector(`.msg-video-progress-card[data-msg-id="${id}"]`);
    }
    if (!card) return;

    const titleEl = card.querySelector(".msg-img-progress-title");
    const timerEl = card.querySelector(".msg-img-progress-timer");
    const pctEl = card.querySelector(".msg-img-progress-pct");
    const stageLabelEl = card.querySelector(".msg-img-stage-label");
    const stageDetailEl = card.querySelector(".msg-img-stage-detail");
    const barFillEl = card.querySelector(".msg-img-bar-fill");

    if (titleEl) titleEl.textContent = titleText;
    if (timerEl) timerEl.textContent = formatImageElapsed(cur.startedAt);
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (stageLabelEl) stageLabelEl.textContent = label;
    if (stageDetailEl) stageDetailEl.textContent = detail;
    if (barFillEl) barFillEl.style.width = `${pct}%`;

    card.querySelectorAll(".msg-img-step").forEach((el) => {
      const idx = Number(el.dataset.stepIdx);
      el.classList.toggle("is-done", idx < stepIdx);
      el.classList.toggle("is-active", idx === stepIdx);
    });
  }

  function renderStoryVideoResult(wrapper, chatId, msgId, videoUrl, videoPrompt = "") {
    const box = ensureStoryVideoBox(wrapper);
    if (!box || !videoUrl) return;
    box.innerHTML = "";
    const wrap = document.createElement("div");
    wrap.className = "story-video-wrap";

    const video = document.createElement("video");
    video.className = "story-video-player";
    video.src = videoUrl;
    video.controls = true;
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    video.preload = "metadata";
    wrap.appendChild(video);

    const bar = document.createElement("div");
    bar.className = "story-video-toolbar";
    const lbl = document.createElement("span");
    lbl.textContent = "Сгенерированное видео";
    lbl.title = videoPrompt || "";
    bar.appendChild(lbl);

    const dl = document.createElement("a");
    dl.className = "msg-story-image-icon-btn";
    dl.href = videoUrl;
    dl.download = `video_${msgId}.mp4`;
    dl.title = "Скачать MP4";
    dl.setAttribute("aria-label", "Скачать MP4");
    dl.innerHTML = IMAGE_DOWNLOAD_SVG;
    bar.appendChild(dl);

    wrap.appendChild(bar);
    box.appendChild(wrap);
  }

  function renderStoryVideoError(wrapper, errText) {
    const box = ensureStoryVideoBox(wrapper);
    if (!box) return;
    const raw = String(errText || "Не удалось сгенерировать видео.").trim();
    box.innerHTML = `<div class="msg-story-image-error">${escapeHtml(raw)}</div>`;
  }

  function registerPendingVideoJob(chatId, msgId, initial = {}) {
    const id = Number(msgId);
    const prev = state.pendingVideoJobs.get(id) || {};
    const srvSec = typeof initial.started_at === "number" && initial.started_at > 0
      ? initial.started_at
      : (initial.startedAtServerSec || prev.startedAtServerSec || null);
    const startedAt = initial.startedAt
      || (srvSec && serverClockSynced ? serverEpochSecToClientMs(srvSec) : null)
      || prev.startedAt
      || (srvSec ? serverEpochSecToClientMs(srvSec) : Date.now());
    state.pendingVideoMsgIds.add(id);
    state.pendingVideoJobs.set(id, {
      chatId: String(chatId),
      msgId: id,
      status: "pending",
      progress: 4,
      ...prev,
      ...initial,
      startedAtServerSec: srvSec,
      startedAt,
    });
    ensureImageGenElapsedTimer();
    syncChatListIndicators();
    ensureVideoGenLivePolling();
    syncModelSwitchLockUI();
  }

  function clearPendingVideoJob(msgId) {
    const id = Number(msgId);
    state.pendingVideoMsgIds.delete(id);
    state.pendingVideoJobs.delete(id);
    activeVideoPollers.delete(id);
    ensureImageGenElapsedTimer();
    syncChatListIndicators();
    syncModelSwitchLockUI();
  }

  function hydratePendingVideoJobs(chatId, jobs) {
    if (!Array.isArray(jobs)) return;
    jobs.forEach((j) => {
      const id = Number(j.message_id);
      if (!id) return;
      registerPendingVideoJob(chatId, id, j);
      pollMessageVideoStatus(chatId, id);
    });
  }

  async function pollMessageVideoStatus(chatId, msgId) {
    const id = Number(msgId);
    if (!chatId || !id || activeVideoPollers.has(id)) return;
    activeVideoPollers.add(id);
    let attempts = 0;
    try {
      while (attempts < 2700) {
        attempts += 1;
        await new Promise((r) => setTimeout(r, 1000));
        try {
          const res = await api(`/api/chats/${chatId}/messages/${id}/video-status`, {
            silentProgress: true,
          });
          const isCurrent = String(state.currentChatId) === String(chatId);
          const wrapper = isCurrent ? messagesList?.querySelector(`.message[data-msg-id="${id}"]`) : null;
          if (res.status === "done" && res.video_url) {
            clearPendingVideoJob(id);
            markChatUnread(chatId);
            if (state.currentChat && String(state.currentChat.id) === String(chatId) && Array.isArray(state.currentChat.messages)) {
              const found = state.currentChat.messages.find((m) => Number(m.id) === id);
              if (found) {
                found.video_url = res.video_url;
                found.video_prompt = res.video_prompt || "";
              }
            }
            loadVideoGenStatus();
            if (isCurrent && wrapper) {
              renderStoryVideoResult(wrapper, chatId, id, res.video_url, res.video_prompt || "");
              scrollToBottom();
            }
            showAppToast("Видео готово!", "info");
            return;
          }
          if (res.status === "error" || res.status === "cancelled") {
            clearPendingVideoJob(id);
            if (res.status === "error") markChatUnread(chatId);
            loadVideoGenStatus();
            if (isCurrent && wrapper) {
              renderStoryVideoError(wrapper, res.error || (res.status === "cancelled" ? "Генерация видео отменена." : "Ошибка генерации видео."));
            }
            return;
          }
          if (res.status === "idle") {
            clearPendingVideoJob(id);
            return;
          }
          const prev = state.pendingVideoJobs.get(id) || {};
          const srvSec = (typeof res.started_at === "number" && res.started_at > 0)
            ? res.started_at
            : (prev.startedAtServerSec || null);
          const startedAt = (srvSec && serverClockSynced)
            ? serverEpochSecToClientMs(srvSec)
            : (prev.startedAt || (srvSec ? serverEpochSecToClientMs(srvSec) : Date.now()));
          const merged = { ...prev, ...res, chatId: String(chatId), msgId: id, startedAtServerSec: srvSec, startedAt };
          state.pendingVideoMsgIds.add(id);
          state.pendingVideoJobs.set(id, merged);
          if (isCurrent && wrapper) {
            renderStoryVideoPending(wrapper, chatId, id, merged);
          }
        } catch {
          // retry on transient errors
        }
      }
      clearPendingVideoJob(id);
    } finally {
      activeVideoPollers.delete(id);
    }
  }

  async function triggerManualAnimateMessage(chatId, msgId, wrapper, opts = {}) {
    if (!chatId || !msgId) return;
    if (!state.videoGenEnabled) {
      showAppToast("Включите генерацию видео в Настройки → Модели → Локальная генерация видео.", "warning");
      return;
    }
    const id = Number(msgId);
    if (state.pendingVideoMsgIds.has(id)) return;
    const optimalScene = Boolean(opts && opts.optimalScene);
    registerPendingVideoJob(chatId, id, {
      mode: optimalScene ? "scene" : "i2v",
      stage: "queued",
      stage_label: optimalScene ? "Анимация сцены (видео)" : "Оживление иллюстрации (I2V)",
      detail: "Запускаем генерацию видео…",
      progress: 4,
      startedAt: Date.now(),
    });
    const targetWrapper = wrapper || messagesList?.querySelector(`.message[data-msg-id="${id}"]`);
    if (targetWrapper) {
      renderStoryVideoPending(targetWrapper, chatId, id);
      const box = targetWrapper.querySelector(".msg-story-video-box");
      if (box) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    try {
      const payload = optimalScene
        ? { width: 832, height: 480, duration_sec: 3, fps: 16 }
        : collectComposerVideoParams();
      await api(`/api/chats/${chatId}/messages/${id}/animate`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      pollMessageVideoStatus(chatId, id);
    } catch (err) {
      clearPendingVideoJob(id);
      if (targetWrapper) {
        renderStoryVideoError(targetWrapper, err?.message || "Не удалось запустить генерацию видео.");
      }
    }
  }

  async function sendChatVideoTurn(promptOverride = null) {
    if (state.isStreaming || state.isSwitchingModel || isCurrentChatVideoGenerating()) return;
    if (!state.videoGenEnabled) {
      showAppToast("Включите генерацию видео в Настройки → Модели → Локальная генерация видео.", "warning");
      return;
    }
    const promptText = String(promptOverride !== null ? promptOverride : (messageInput?.value || "")).trim();
    const atts = [...(state.composerAttachments || [])].filter((a) => a.kind === "image");
    if (!promptText) {
      showAppToast("Введите описание сцены для генерации видео.", "warning");
      if (messageInput) messageInput.focus();
      return;
    }
    state.chatImageMode = false;
    if (typeof setImageAdvPopoverOpen === "function") setImageAdvPopoverOpen(false);
    if (typeof setVideoAdvPopoverOpen === "function") setVideoAdvPopoverOpen(false);
    syncModelSwitchLockUI();
    try {
      let chatId = state.currentChatId;
      if (!chatId) {
        const created = await api("/api/chats", {
          method: "POST",
          body: JSON.stringify({ title: promptText.slice(0, 48), story_mode: false }),
        });
        chatId = created.id;
        state.currentChatId = chatId;
        state.currentChat = created;
        await loadChats();
      }
      const params = collectComposerVideoParams();
      const imagesPayload = atts
        .map((a) => a.dataUrl || a.data_base64 || "")
        .filter(Boolean)
        .slice(0, 1);

      const res = await api(`/api/chats/${chatId}/generate-video`, {
        method: "POST",
        body: JSON.stringify({
          prompt: promptText,
          images: imagesPayload,
          ...params,
        }),
      });
      if (messageInput) {
        messageInput.value = "";
        autoResizeTextarea();
      }
      clearComposerAttachments(false);
      emptyState.classList.add("hidden");
      if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
        if (!Array.isArray(state.currentChat.messages)) state.currentChat.messages = [];
      }
      if (res.user_message) {
        if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
          state.currentChat.messages.push(res.user_message);
        }
        const { wrapper: uEl } = createMessageElement(res.user_message, false, false);
        messagesList.appendChild(uEl);
      }
      if (res.assistant_message) {
        if (state.currentChat && String(state.currentChat.id) === String(chatId)) {
          state.currentChat.messages.push(res.assistant_message);
        }
        const aid = Number(res.assistant_message.id);
        registerPendingVideoJob(chatId, aid, {
          mode: res.mode || "t2v",
          stage: "queued",
          stage_label: "Подготовка видео",
          detail: "Постановка задачи в очередь GPU…",
          progress: 4,
          startedAt: Date.now(),
        });
        const { wrapper: aEl } = createMessageElement(res.assistant_message, true, false);
        messagesList.appendChild(aEl);
        renderStoryVideoPending(aEl, chatId, aid);
        scrollToBottom();
        pollMessageVideoStatus(chatId, aid);
      }
      await loadChats();
    } catch (err) {
      showAppToast(err?.message || "Не удалось запустить генерацию видео.", "error");
    }
  }

  if (chatVideoModeBtn) {
    chatVideoModeBtn.addEventListener("click", () => {
      if (state.currentChat?.story_mode || state.isStreaming || state.isSwitchingModel || isCurrentChatVideoGenerating()) return;
      state.chatVideoMode = !state.chatVideoMode;
      if (state.chatVideoMode) state.chatImageMode = false;
      setPlusMenuOpen(false);
      syncComposerAttachmentPolicyUI(true);
      syncModelSwitchLockUI();
      if (state.chatVideoMode && messageInput) messageInput.focus();
    });
  }
  function isDistilledVideoLoraName(name) {
    const low = String(name || "").toLowerCase();
    return /(fastwan|dmd|self_forcing|lightning|causvid|turbo|4step|lcm)/.test(low);
  }
  function applyOptimalVideoSampling(fam, loraName, stepsEl, cfgEl, shiftEl = null) {
    const isWan21 = fam === "wan21_1_3b";
    const distilled = isDistilledVideoLoraName(loraName);
    if (stepsEl) stepsEl.value = distilled ? "4" : "20";
    if (cfgEl) cfgEl.value = distilled ? "1" : (isWan21 ? "6" : "5");
    if (shiftEl) shiftEl.value = isWan21 ? "8" : "5";
  }
  function setVideoAdvPopoverOpen(open) {
    if (!chatVideoParamsAdv || !cvAdvToggleBtn) return;
    const willOpen = Boolean(open);
    chatVideoParamsAdv.classList.toggle("hidden", !willOpen);
    cvAdvToggleBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
  }
  const cvAdvCloseBtn = document.getElementById("cvAdvCloseBtn");
  if (cvAdvToggleBtn && chatVideoParamsAdv) {
    cvAdvToggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = chatVideoParamsAdv.classList.contains("hidden");
      if (willOpen && typeof setImageAdvPopoverOpen === "function") setImageAdvPopoverOpen(false);
      setVideoAdvPopoverOpen(willOpen);
    });
  }
  if (cvAdvCloseBtn) {
    cvAdvCloseBtn.addEventListener("click", () => setVideoAdvPopoverOpen(false));
  }
  document.addEventListener("click", (e) => {
    if (chatImageParamsAdv && !chatImageParamsAdv.classList.contains("hidden")) {
      if (!chatImageParamsAdv.contains(e.target) && !(ciAdvToggleBtn && ciAdvToggleBtn.contains(e.target)) && !e.target.closest(".cs-menu")) {
        setImageAdvPopoverOpen(false);
      }
    }
    if (chatVideoParamsAdv && !chatVideoParamsAdv.classList.contains("hidden")) {
      if (!chatVideoParamsAdv.contains(e.target) && !(cvAdvToggleBtn && cvAdvToggleBtn.contains(e.target)) && !e.target.closest(".cs-menu")) {
        setVideoAdvPopoverOpen(false);
      }
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (chatImageParamsAdv && !chatImageParamsAdv.classList.contains("hidden")) setImageAdvPopoverOpen(false);
      if (chatVideoParamsAdv && !chatVideoParamsAdv.classList.contains("hidden")) setVideoAdvPopoverOpen(false);
    }
  });
  function syncVideoLoraFieldsVisibility() {
    const hasChatLora = Boolean(String(cvLoraSelect?.value || "").trim());
    const cvStrengthField = cvLoraStrength?.closest(".chat-video-adv-field");
    if (cvStrengthField) cvStrengthField.classList.toggle("hidden", !hasChatLora);

    const hasSettingsLora = Boolean(String(videoGenLoraSelect?.value || "").trim());
    const settingsStrengthField = videoGenLoraStrengthInput?.closest(".field");
    if (settingsStrengthField) settingsStrengthField.classList.toggle("hidden", !hasSettingsLora);
  }
  syncVideoLoraFieldsVisibility();

  if (cvLoraSelect) {
    cvLoraSelect.addEventListener("change", () => {
      syncVideoLoraFieldsVisibility();
      applyOptimalVideoSampling(cvModelFamily?.value || "wan22_5b", cvLoraSelect.value, cvSteps, cvCfg);
    });
  }
  if (cvModelFamily) {
    cvModelFamily.addEventListener("change", () => {
      const fam = cvModelFamily.value || "wan22_5b";
      if (cvLoraSelect) {
        const opts = Array.from(cvLoraSelect.options).map((o) => o.value).filter(Boolean);
        const match = opts.find((fn) => {
          const low = fn.toLowerCase();
          return fam === "wan22_5b" ? /(wan2[._]2|ti2v|5b)/.test(low) : /(wan2[._]1|1[._]3b)/.test(low);
        });
        if (match) {
          cvLoraSelect.value = match;
          if (window.CustomSelect && typeof window.CustomSelect.refresh === "function") {
            window.CustomSelect.refresh(cvLoraSelect);
          }
        }
      }
      syncVideoLoraFieldsVisibility();
      applyOptimalVideoSampling(fam, cvLoraSelect?.value || "", cvSteps, cvCfg);
    });
  }
  let videoGenAutoSaveTimer = null;
  async function persistVideoGenSettingsNow({ showToast = false, feedbackMsg = "" } = {}) {
    try {
      const payload = collectVideoGenFormPayload();
      const data = await api("/api/video-gen/settings", {
        method: "PATCH",
        body: JSON.stringify(payload),
        silentProgress: true,
      });
      renderVideoGenStatus(data);
      if (feedbackMsg) setVideoGenFeedback(feedbackMsg);
      if (showToast) showAppToast(feedbackMsg || "Настройки видео сохранены", "info");
    } catch (err) {
      setVideoGenFeedback(err?.message || "Не удалось сохранить настройки видео.", true);
    }
  }
  function scheduleVideoGenAutoSave(immediate = false) {
    if (videoGenAutoSaveTimer) {
      clearTimeout(videoGenAutoSaveTimer);
      videoGenAutoSaveTimer = null;
    }
    if (immediate) {
      persistVideoGenSettingsNow();
      return;
    }
    videoGenAutoSaveTimer = setTimeout(() => {
      videoGenAutoSaveTimer = null;
      persistVideoGenSettingsNow();
    }, 400);
  }

  if (videoGenLoraSelect) {
    videoGenLoraSelect.addEventListener("change", () => {
      syncVideoLoraFieldsVisibility();
      applyOptimalVideoSampling(videoGenFamilySelect?.value || "wan22_5b", videoGenLoraSelect.value, videoGenStepsInput, videoGenCfgInput, videoGenShiftInput);
      scheduleVideoGenAutoSave(true);
    });
  }
  if (videoGenFamilySelect) {
    videoGenFamilySelect.addEventListener("change", () => {
      const fam = videoGenFamilySelect.value || "wan22_5b";
      const matchFamily = (fn) => {
        const low = String(fn || "").toLowerCase();
        return fam === "wan22_5b" ? /(wan2[._]2|ti2v|5b)/.test(low) : /(wan2[._]1|1[._]3b)/.test(low);
      };
      [videoGenDiffusionSelect, videoGenVaeSelect, videoGenLoraSelect].forEach((sel) => {
        if (!sel) return;
        const opts = Array.from(sel.options).map((o) => o.value).filter(Boolean);
        const hit = opts.find(matchFamily);
        if (hit) {
          sel.value = hit;
          if (window.CustomSelect && typeof window.CustomSelect.refresh === "function") {
            window.CustomSelect.refresh(sel);
          }
        }
      });
      syncVideoLoraFieldsVisibility();
      applyOptimalVideoSampling(fam, videoGenLoraSelect?.value || "", videoGenStepsInput, videoGenCfgInput, videoGenShiftInput);
      scheduleVideoGenAutoSave(true);
    });
  }
  [videoGenDiffusionSelect, videoGenTextEncoderSelect, videoGenVaeSelect, videoGenResolutionSelect, videoGenFpsSelect].forEach((el) => {
    if (el) el.addEventListener("change", () => scheduleVideoGenAutoSave(true));
  });
  [videoGenLoraStrengthInput, videoGenDurationInput, videoGenStepsInput, videoGenCfgInput, videoGenShiftInput, videoGenNegPromptInput].forEach((el) => {
    if (!el) return;
    el.addEventListener("change", () => scheduleVideoGenAutoSave(true));
    el.addEventListener("input", () => scheduleVideoGenAutoSave(false));
  });
  if (cvResolution) {
    cvResolution.addEventListener("change", syncChatVideoRamWarning);
  }
  if (videoGenEnabledToggle) {
    videoGenEnabledToggle.addEventListener("change", async () => {
      const nextEnabled = Boolean(videoGenEnabledToggle.checked);
      try {
        const data = await api("/api/video-gen/settings", {
          method: "PATCH",
          body: JSON.stringify({ enabled: nextEnabled }),
        });
        renderVideoGenStatus(data);
        showAppToast(
          state.videoGenEnabled
            ? "Локальная генерация видео включена (только вручную)"
            : "Локальная генерация видео выключена",
          "info"
        );
      } catch (err) {
        videoGenEnabledToggle.checked = Boolean(state.videoGenEnabled);
        setVideoGenFeedback(err?.message || "Не удалось переключить генерацию видео.", true);
      }
    });
  }
  if (refreshVideoGenBtn) {
    refreshVideoGenBtn.addEventListener("click", async () => {
      setVideoGenFeedback("");
      await loadVideoGenStatus();
      showAppToast("Список видеомоделей и LoRA обновлён", "info");
    });
  }
  if (resetVideoGenOptimalBtn) {
    resetVideoGenOptimalBtn.addEventListener("click", async () => {
      try {
        resetVideoGenOptimalBtn.disabled = true;
        setVideoGenFeedback("");
        const last = state.videoGenStatus || {};
        const models = last.models || {};
        const sug = last.suggested_models || {};
        const diffs = Array.isArray(models.diffusion_models) ? models.diffusion_models : [];
        const hasWan22 = diffs.some((fn) => /(wan2[._]2|ti2v|5b)/i.test(fn));
        const optFam = hasWan22 ? "wan22_5b" : (diffs.some((fn) => /(wan2[._]1|1[._]3b)/i.test(fn)) ? "wan21_1_3b" : "wan22_5b");
        const matchFam = (fn) => {
          const low = String(fn || "").toLowerCase();
          return optFam === "wan22_5b" ? /(wan2[._]2|ti2v|5b)/.test(low) : /(wan2[._]1|1[._]3b)/.test(low);
        };
        const pickFrom = (arr, fallback) => (Array.isArray(arr) ? arr.find(matchFam) : "") || fallback || (Array.isArray(arr) ? arr[0] || "" : "");
        const optDiff = pickFrom(models.diffusion_models, sug.diffusion_model);
        const optEnc = sug.text_encoder || (Array.isArray(models.text_encoders) ? models.text_encoders[0] || "" : "");
        const optVae = pickFrom(models.vaes, sug.vae_model);
        const optLora = (Array.isArray(models.loras) ? models.loras.find((fn) => matchFam(fn) && isDistilledVideoLoraName(fn)) : "")
          || (Array.isArray(models.loras) ? models.loras.find(matchFam) : "")
          || sug.lora_name
          || "";
        const distilled = isDistilledVideoLoraName(optLora);
        const optimalPayload = {
          model_family: optFam,
          diffusion_model: optDiff,
          text_encoder: optEnc,
          vae_model: optVae,
          lora_name: optLora,
          lora_strength: 1.0,
          width: 832,
          height: 480,
          duration_sec: 3.0,
          fps: 16,
          steps: distilled ? 4 : 20,
          cfg: distilled ? 1.0 : (optFam === "wan22_5b" ? 5.0 : 6.0),
          shift: optFam === "wan22_5b" ? 5.0 : 8.0,
          negative_prompt: "blurry, low quality, deformed, distorted, static, watermark, text, logo, extra limbs, bad anatomy, artifacts, flickering, oversaturated",
        };
        const data = await api("/api/video-gen/settings", {
          method: "PATCH",
          body: JSON.stringify(optimalPayload),
        });
        renderVideoGenStatus(data);
        [videoGenFamilySelect, videoGenDiffusionSelect, videoGenTextEncoderSelect, videoGenVaeSelect, videoGenLoraSelect, videoGenResolutionSelect, videoGenFpsSelect].forEach((sel) => {
          if (sel && window.CustomSelect && typeof window.CustomSelect.refresh === "function") {
            window.CustomSelect.refresh(sel);
          }
        });
        setVideoGenFeedback("Применены оптимальные настройки видео.");
        showAppToast("Оптимальные настройки видео восстановлены", "info");
      } catch (err) {
        setVideoGenFeedback(err?.message || "Не удалось восстановить оптимальные настройки.", true);
      } finally {
        resetVideoGenOptimalBtn.disabled = false;
      }
    });
  }

  // ===== Мобильный Pull-to-Refresh: лёгкое растягивание плашки + жидкая капля с круговой стрелкой =====
  (function initMobilePullToRefresh() {
    const topbarEl = document.querySelector(".topbar");
    const dropEl = document.getElementById("mobilePtrIndicator");
    const neckEl = document.getElementById("mobilePtrNeck");
    const bubbleEl = document.getElementById("mobilePtrBubble");
    const iconEl = document.getElementById("mobilePtrReloadIcon");
    if (!topbarEl || !dropEl || !bubbleEl) return;

    const THRESHOLD = 64;
    const MAX_PULL = 104;
    let active = false;
    let pulling = false;
    let refreshing = false;
    let wasReady = false;
    let startedOnTopbar = false;
    let startX = 0;
    let startY = 0;
    let currentPull = 0;
    let returnTimer = null;

    const isMobileEnv = () =>
      window.innerWidth <= 960 ||
      (window.matchMedia && window.matchMedia("(pointer: coarse)").matches);

    const hasBlockingOverlay = () => {
      return Boolean(document.querySelector(
        ".modal-overlay:not(.hidden), .story-image-lightbox:not(.hidden), .tour-layer:not(.hidden), " +
        ".cs-menu:not(.hidden), .transition-loader:not(.hidden), .sidebar.open, .story-panel.open"
      ));
    };

    const clearReturnTimer = () => {
      if (returnTimer) {
        clearTimeout(returnTimer);
        returnTimer = null;
      }
    };

    const resetVisuals = (animated) => {
      clearReturnTimer();
      topbarEl.classList.remove("is-ptr-pressed", "is-ptr-pulling");
      dropEl.classList.remove("is-dragging", "is-ready");
      if (!refreshing) {
        dropEl.classList.remove("is-refreshing");
        dropEl.style.opacity = "";
        bubbleEl.style.transform = "";
        if (neckEl) {
          neckEl.style.opacity = "";
          neckEl.style.transform = "";
        }
        if (iconEl) iconEl.style.removeProperty("--ptr-angle");
      }
      if (animated) {
        topbarEl.classList.add("is-ptr-returning");
        topbarEl.style.transform = "";
        if (refreshing) {
          bubbleEl.style.transform = "translate3d(0, 14px, 0) scale(1)";
        }
        returnTimer = setTimeout(() => {
          topbarEl.classList.remove("is-ptr-returning");
        }, 360);
      } else {
        topbarEl.classList.remove("is-ptr-returning");
        topbarEl.style.transform = "";
      }
    };

    const onTouchStart = (e) => {
      if (active && e.touches.length > 1) {
        active = pulling = false;
        resetVisuals(true);
        return;
      }
      if (refreshing || !isMobileEnv() || e.touches.length !== 1 || hasBlockingOverlay()) return;
      const t = e.touches[0];
      const rect = topbarEl.getBoundingClientRect();
      const onTopbar = Boolean(e.target && topbarEl.contains(e.target));
      const nearTopEdge = t.clientY <= Math.max(96, rect.bottom + 24);
      const atScrollTop = messagesContainer.scrollTop <= 2;
      if (!onTopbar && !(nearTopEdge && atScrollTop && messagesContainer.contains(e.target))) return;

      clearReturnTimer();
      active = true;
      pulling = false;
      wasReady = false;
      startedOnTopbar = onTopbar;
      startX = t.clientX;
      startY = t.clientY;
      currentPull = 0;
      dropEl.style.top = `${Math.max(44, Math.round(rect.bottom) - 4)}px`;
      topbarEl.classList.remove("is-ptr-returning");
      if (onTopbar) {
        topbarEl.classList.add("is-ptr-pressed");
      }
    };

    const onTouchMove = (e) => {
      if (!active || refreshing || e.touches.length !== 1) return;
      const t = e.touches[0];
      const dx = t.clientX - startX;
      const dy = t.clientY - startY;

      if (!pulling) {
        if (dy < -6 || Math.abs(dx) > 18) {
          active = false;
          topbarEl.classList.remove("is-ptr-pressed");
          return;
        }
        if (dy > 10 && dy > Math.abs(dx) * 1.25) {
          if (!startedOnTopbar && messagesContainer.scrollTop > 2) {
            active = false;
            topbarEl.classList.remove("is-ptr-pressed");
            return;
          }
          pulling = true;
          topbarEl.classList.remove("is-ptr-pressed");
          topbarEl.classList.add("is-ptr-pulling");
          dropEl.classList.add("is-dragging");
        } else {
          return;
        }
      }

      if (e.cancelable) e.preventDefault();
      const raw = Math.max(0, dy - 10);
      currentPull = Math.min(MAX_PULL, raw * 0.56 / (1 + raw / 300));
      const progress = Math.min(1, currentPull / THRESHOLD);
      const ready = currentPull >= THRESHOLD;

      const tension = progress < 0.6 ? (progress / 0.6) : (1 - (progress - 0.6) * 0.45);
      const stretchY = (1 + tension * 0.085).toFixed(4);
      const shiftY = (tension * 2.5).toFixed(1);
      topbarEl.style.transform = `translate3d(0, ${shiftY}px, 0) scaleY(${stretchY})`;

      const dropProgress = Math.max(0, (currentPull - 6) / (THRESHOLD - 6));
      const clampedDrop = Math.min(1.25, dropProgress);
      const bubbleY = (-24 + clampedDrop * 44).toFixed(1);
      const bubbleScaleX = (0.42 + Math.min(1, clampedDrop) * 0.58 - Math.max(0, clampedDrop - 0.35) * 0.06).toFixed(3);
      const bubbleScaleY = (0.42 + Math.min(1, clampedDrop) * 0.58 + Math.max(0, 0.85 - Math.abs(clampedDrop - 0.55)) * 0.14).toFixed(3);
      dropEl.style.opacity = Math.min(1, clampedDrop * 1.6).toFixed(3);
      bubbleEl.style.transform = `translate3d(0, ${bubbleY}px, 0) scale(${bubbleScaleX}, ${bubbleScaleY})`;

      if (neckEl) {
        const neckStretch = Math.min(1.55, 0.3 + clampedDrop * 1.15).toFixed(3);
        const neckPinch = Math.max(0.28, 1 - clampedDrop * 0.68).toFixed(3);
        const neckOpacity = Math.max(0, Math.min(0.95, clampedDrop < 0.85 ? clampedDrop * 1.3 : (1.05 - clampedDrop) * 4.5)).toFixed(3);
        neckEl.style.opacity = neckOpacity;
        neckEl.style.transform = `scale(${neckPinch}, ${neckStretch})`;
      }

      dropEl.classList.toggle("is-ready", ready);
      if (ready && !wasReady && navigator.vibrate) {
        try { navigator.vibrate(12); } catch (_) {}
      }
      wasReady = ready;
      // Hand off to the CSS spin at 0°, without a jump at the threshold.
      if (iconEl) iconEl.style.setProperty("--ptr-angle", `${Math.round((progress - 1) * 300)}deg`);
    };

    const onTouchEndOrCancel = (e) => {
      if (!active) return;
      active = false;
      if (!pulling) {
        topbarEl.classList.remove("is-ptr-pressed");
        return;
      }
      pulling = false;
      if (e.type === "touchend" && currentPull >= THRESHOLD && !hasBlockingOverlay()) {
        refreshing = true;
        if (navigator.vibrate) {
          try { navigator.vibrate(14); } catch (_) {}
        }
        dropEl.classList.remove("is-dragging", "is-ready");
        dropEl.classList.add("is-refreshing");
        resetVisuals(true);
        setTimeout(() => {
          window.location.reload();
        }, 360);
      } else {
        resetVisuals(true);
      }
    };

    document.addEventListener("touchstart", onTouchStart, { passive: true });
    document.addEventListener("touchmove", onTouchMove, { passive: false });
    document.addEventListener("touchend", onTouchEndOrCancel, { passive: true });
    document.addEventListener("touchcancel", onTouchEndOrCancel, { passive: true });
  })();
})();
