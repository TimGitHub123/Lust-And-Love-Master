import * as constants from "./core/constants.js?v=5.17.25";
import { apiRequest } from "./core/api.js?v=5.17.25";
import { showAppToast, hideAppToast } from "./ui/toast.js?v=5.17.25";
import {
  sleepMs,
  setSplashStatus,
  dismissSplashScreen,
  showTransitionLoader,
  hideTransitionLoader,
  withTransitionLoader,
  initSplashSafetyTimer,
} from "./ui/splash.js?v=5.17.25";
import {
  clearPopoverInlinePos,
  positionMobilePopover,
  syncStandaloneMode,
} from "./ui/viewport.js?v=5.17.25";
import { applyThemeMeta } from "./ui/theme.js?v=5.17.25";
import * as markdown from "./ui/markdown.js?v=5.17.25";
import * as dialogs from "./ui/dialogs.js?v=5.17.25";
import * as lightbox from "./ui/lightbox.js?v=5.17.25";
import * as changelog from "./ui/changelog_modal.js?v=5.17.25";

// Инициализируем базовые UI-модули до запуска основного приложения
syncStandaloneMode();
initSplashSafetyTimer(5500);

// Единая точка доступа модулей для app.js, graph_studio.js и structure_studio.js
window.LLMApp = Object.freeze({
  version: "5.17.25",
  constants,
  apiRequest,
  toast: { show: showAppToast, hide: hideAppToast },
  splash: {
    sleepMs,
    setStatus: setSplashStatus,
    dismiss: dismissSplashScreen,
    showTransition: showTransitionLoader,
    hideTransition: hideTransitionLoader,
    withTransition: withTransitionLoader,
  },
  viewport: {
    clearPopoverInlinePos,
    positionMobilePopover,
    syncStandaloneMode,
  },
  theme: { applyThemeMeta },
  markdown,
  dialogs,
  lightbox,
  changelog,
});

window.showAppToast = showAppToast;
