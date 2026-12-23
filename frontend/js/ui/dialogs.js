/**
 * Кастомные модальные диалоги подтверждения/ввода и отслеживание несохранённых изменений.
 */

const modalInitialSnapshots = new WeakMap();
let modalConfirmInFlight = false;
let autoResizeHandler = null;

export function setDialogAutoResizeHandler(fn) {
  autoResizeHandler = typeof fn === "function" ? fn : null;
}

export function openAppDialog({
  mode = "confirm",
  title = "Подтверждение",
  message = "",
  label = "",
  value = "",
  multiline = false,
  confirmText = "Подтвердить",
  cancelText = "Отмена",
  danger = false,
}) {
  const appDialogModal = document.getElementById("appDialogModal");
  const appDialogTitle = document.getElementById("appDialogTitle");
  const appDialogMessage = document.getElementById("appDialogMessage");
  const appDialogInputWrap = document.getElementById("appDialogInputWrap");
  const appDialogInputLabel = document.getElementById("appDialogInputLabel");
  const appDialogTextInput = document.getElementById("appDialogTextInput");
  const appDialogTextareaWrap = document.getElementById("appDialogTextareaWrap");
  const appDialogTextareaLabel = document.getElementById("appDialogTextareaLabel");
  const appDialogTextarea = document.getElementById("appDialogTextarea");
  const appDialogCloseBtn = document.getElementById("appDialogCloseBtn");
  const appDialogCancelBtn = document.getElementById("appDialogCancelBtn");
  const appDialogConfirmBtn = document.getElementById("appDialogConfirmBtn");

  const isPrompt = mode === "prompt";
  // Общая разметка обслуживает только один запрос. Повторный клик не должен
  // привязать второе действие к той же кнопке подтверждения.
  if (!appDialogModal.classList.contains("hidden")) return Promise.resolve(isPrompt ? null : false);
  const returnFocus = document.activeElement;
  const editor = multiline ? appDialogTextarea : appDialogTextInput;

  return new Promise((resolve) => {
    appDialogTitle.textContent = title;
    appDialogCancelBtn.textContent = cancelText;
    appDialogCancelBtn.classList.toggle("is-stay-btn", /^\s*остаться/i.test(String(cancelText || "")));
    appDialogConfirmBtn.textContent = confirmText;
    appDialogConfirmBtn.className = danger ? "btn-danger-solid" : "btn-primary";

    appDialogMessage.classList.toggle("hidden", !message);
    appDialogMessage.textContent = message;

    appDialogInputWrap.classList.toggle("hidden", !(isPrompt && !multiline));
    appDialogTextareaWrap.classList.toggle("hidden", !(isPrompt && multiline));

    if (isPrompt && !multiline) {
      appDialogInputLabel.textContent = label || "Значение";
      appDialogTextInput.value = value || "";
    } else if (isPrompt && multiline) {
      appDialogTextareaLabel.textContent = label || "Текст";
      appDialogTextarea.value = value || "";
    }

    appDialogModal.classList.remove("hidden");
    if (autoResizeHandler) autoResizeHandler();

    const cleanup = (result) => {
      clearTimeout(focusTimer);
      appDialogModal.classList.add("hidden");
      appDialogConfirmBtn.removeEventListener("click", onConfirm);
      appDialogCancelBtn.removeEventListener("click", onCancel);
      appDialogCloseBtn.removeEventListener("click", onCancel);
      appDialogModal.removeEventListener("click", onBackdrop);
      document.removeEventListener("keydown", onKeyDown, true);
      if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
      resolve(result);
    };

    const onConfirm = () => {
      if (!isPrompt) return cleanup(true);
      cleanup(editor.value);
    };

    const onCancel = () => cleanup(isPrompt ? null : false);
    const onBackdrop = (e) => {
      if (e.target === appDialogModal) onCancel();
    };
    const onKeyDown = (e) => {
      if (e.isComposing) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onCancel();
      } else if (e.key === "Enter" && isPrompt && e.target === editor && (!multiline || e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        e.stopPropagation();
        onConfirm();
      } else if (e.key === "Tab") {
        const first = appDialogCloseBtn;
        const last = appDialogConfirmBtn;
        if (!appDialogModal.contains(e.target) || e.target === (e.shiftKey ? first : last)) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        }
      }
    };

    appDialogConfirmBtn.addEventListener("click", onConfirm);
    appDialogCancelBtn.addEventListener("click", onCancel);
    appDialogCloseBtn.addEventListener("click", onCancel);
    appDialogModal.addEventListener("click", onBackdrop);
    document.addEventListener("keydown", onKeyDown, true);

    const focusTimer = setTimeout(() => {
      (isPrompt ? editor : danger ? appDialogCancelBtn : appDialogConfirmBtn).focus();
      if (isPrompt && !multiline) editor.select();
    }, 20);
  });
}

export function showConfirmDialog(opts) {
  return openAppDialog({ mode: "confirm", ...opts });
}

export function showPromptDialog(opts) {
  return openAppDialog({ mode: "prompt", ...opts });
}

export function serializeModalFields(modalEl) {
  if (!modalEl) return "";
  const fields = modalEl.querySelectorAll("input, textarea, select");
  const pairs = [];
  fields.forEach((el, idx) => {
    if (el.type === "button" || el.type === "submit" || el.type === "reset") return;
    if (el.closest('[data-settings-pane="account"], [data-settings-pane="theme"]') || el.hasAttribute("data-ignore-dirty")) return;
    if (modalEl.id === "settingsModal" && el.type === "file") return;
    const key = el.id || el.name || `f_${idx}`;
    if (el.type === "checkbox" || el.type === "radio") {
      pairs.push(`${key}=${el.checked ? "1" : "0"}`);
    } else if (el.type === "file") {
      pairs.push(`${key}=${el.files && el.files.length ? el.files[0].name : ""}`);
    } else {
      pairs.push(`${key}=${el.value}`);
    }
  });
  return pairs.join("\u001f");
}

export function snapshotModalFields(modalEl) {
  if (!modalEl) return;
  modalInitialSnapshots.set(modalEl, serializeModalFields(modalEl));
}

export function isModalDirty(modalEl) {
  if (!modalEl || !modalInitialSnapshots.has(modalEl)) return false;
  return modalInitialSnapshots.get(modalEl) !== serializeModalFields(modalEl);
}

export async function confirmDiscardUnsaved(message) {
  if (modalConfirmInFlight) return false;
  modalConfirmInFlight = true;
  try {
    return await showConfirmDialog({
      title: "Несохранённые изменения",
      message: message || "Есть несохранённые изменения. Закрыть окно и отменить их?",
      confirmText: "Закрыть без сохранения",
      cancelText: "Остаться",
      danger: true,
    });
  } finally {
    modalConfirmInFlight = false;
  }
}
