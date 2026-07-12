(() => {
  if (window.AnkiLLMChecker) {
    return;
  }

  const state = {
    panelVisible: false,
    enabled: true,
    hasApiKey: false,
    currentCardId: null,
    activeRequestId: null,
    clearInputOnNextCard: true,
  };

  const refs = {
    root: null,
    toggleBtn: null,
    panel: null,
    input: null,
    checkBtn: null,
    clearBtn: null,
    settingsBtn: null,
    verdict: null,
    missing: null,
    feedback: null,
  };

  const isMacPlatform = (() => {
    try {
      const platform = String(navigator.platform || "").toLowerCase();
      return platform.includes("mac");
    } catch (_error) {
      return false;
    }
  })();

  const submitShortcutLabel = isMacPlatform ? "⌘⏎" : "Ctrl+Enter";

  function byClass(className) {
    return refs.root ? refs.root.querySelector(`.${className}`) : null;
  }

  function ensureUi() {
    if (refs.root) {
      return;
    }

    const root = document.createElement("div");
    root.className = "anki-llm-checker-root";
    root.innerHTML = `
      <button type="button" class="anki-llm-checker-toggle">LLM Check</button>
      <div class="anki-llm-checker-panel anki-llm-checker-hidden">
        <div class="anki-llm-checker-header">
          <div class="anki-llm-checker-title">Answer check</div>
          <button type="button" class="anki-llm-checker-settings">Settings</button>
        </div>
        <textarea class="anki-llm-checker-input" placeholder="Type your answer..."></textarea>
        <div class="anki-llm-checker-actions">
          <button type="button" class="anki-llm-checker-check">Check (${submitShortcutLabel})</button>
          <button type="button" class="anki-llm-checker-clear">Clear</button>
        </div>
        <div class="anki-llm-checker-result anki-llm-checker-hidden">
          <div class="anki-llm-checker-verdict"></div>
          <ul class="anki-llm-checker-missing"></ul>
          <p class="anki-llm-checker-feedback"></p>
        </div>
      </div>
    `;

    document.body.appendChild(root);

    refs.root = root;
    refs.toggleBtn = byClass("anki-llm-checker-toggle");
    refs.panel = byClass("anki-llm-checker-panel");
    refs.input = byClass("anki-llm-checker-input");
    refs.checkBtn = byClass("anki-llm-checker-check");
    refs.clearBtn = byClass("anki-llm-checker-clear");
    refs.settingsBtn = byClass("anki-llm-checker-settings");
    refs.verdict = byClass("anki-llm-checker-verdict");
    refs.missing = byClass("anki-llm-checker-missing");
    refs.feedback = byClass("anki-llm-checker-feedback");

    refs.toggleBtn.addEventListener("click", () => {
      state.panelVisible = !state.panelVisible;
      refs.panel.classList.toggle("anki-llm-checker-hidden", !state.panelVisible);
    });

    refs.settingsBtn.addEventListener("click", () => {
      sendMessage("anki-llm-checker:open-settings");
    });

    refs.checkBtn.addEventListener("click", onCheck);
    refs.input.addEventListener("keydown", onInputKeyDown);

    refs.clearBtn.addEventListener("click", () => {
      refs.input.value = "";
      state.activeRequestId = null;
      clearResult();
    });

    sendMessage("anki-llm-checker:refresh-context");
  }

  function sendMessage(message) {
    if (typeof pycmd === "function") {
      pycmd(message);
    }
  }

  function onCheck() {
    const answer = String(refs.input.value || "").trim();
    if (!answer) {
      setStatus("Type an answer before checking.");
      return;
    }

    if (!state.hasApiKey) {
      setStatus("API key is missing. Open Settings.");
      return;
    }

    if (!state.enabled) {
      setStatus("Plugin is disabled in Settings.");
      return;
    }

    const requestId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    state.activeRequestId = requestId;
    setPending(true);
    clearResult();

    const payload = encodeURIComponent(JSON.stringify({ requestId, answer }));
    sendMessage(`anki-llm-checker:check:${payload}`);
  }

  function onInputKeyDown(event) {
    if (!event) {
      return;
    }
    const isEnter = event.key === "Enter";
    if (!isEnter) {
      return;
    }
    const modifierPressed = isMacPlatform ? !!event.metaKey : !!event.ctrlKey;
    if (!modifierPressed) {
      return;
    }
    event.preventDefault();
    onCheck();
  }

  function setPending(isPending) {
    refs.checkBtn.disabled = !!isPending;
    refs.clearBtn.disabled = !!isPending;
  }

  function setStatus(message) {
    // Status is handled in settings dialog in this version.
    void message;
  }

  function clearResult() {
    const resultRoot = refs.verdict && refs.verdict.closest(".anki-llm-checker-result");
    if (!resultRoot) {
      return;
    }
    resultRoot.classList.add("anki-llm-checker-hidden");
    refs.verdict.textContent = "";
    refs.verdict.classList.remove("pass");
    refs.verdict.classList.remove("fail");
    refs.missing.innerHTML = "";
    refs.feedback.textContent = "";
  }

  function showResult(result) {
    const verdict = String((result && result.verdict) || "FAIL").toUpperCase() === "PASS" ? "PASS" : "FAIL";
    const missing = Array.isArray(result && result.missing_elements) ? result.missing_elements : [];
    const feedback = String((result && result.one_sentence_feedback) || "").trim();

    const resultRoot = refs.verdict.closest(".anki-llm-checker-result");
    resultRoot.classList.remove("anki-llm-checker-hidden");

    refs.verdict.textContent = `Verdict: ${verdict}`;
    refs.verdict.classList.toggle("pass", verdict === "PASS");
    refs.verdict.classList.toggle("fail", verdict === "FAIL");

    refs.missing.innerHTML = "";
    if (missing.length === 0) {
      const li = document.createElement("li");
      li.textContent = "No missing elements detected.";
      refs.missing.appendChild(li);
    } else {
      for (const item of missing) {
        const li = document.createElement("li");
        li.textContent = String(item || "");
        refs.missing.appendChild(li);
      }
    }

    refs.feedback.textContent = feedback || "No additional feedback.";
  }

  function handleContext(event) {
    const previousCardId = state.currentCardId;
    state.enabled = !!event.enabled;
    state.hasApiKey = !!event.hasApiKey;
    state.currentCardId = event.cardId == null ? null : Number(event.cardId);
    state.clearInputOnNextCard = event.clearInputOnNextCard !== false;

    if (!state.enabled) {
      setStatus("Plugin is disabled. You can enable it in Settings.");
      return;
    }

    if (!state.hasApiKey) {
      setStatus("Set your API key in Settings to use LLM checks.");
    } else {
      setStatus("Ready to check answers.");
    }

    if (previousCardId !== state.currentCardId) {
      state.activeRequestId = null;
      setPending(false);
      clearResult();
      if (state.clearInputOnNextCard && event.transition === "new_card") {
        refs.input.value = "";
      }
    }
  }

  function receivePythonEvent(event) {
    ensureUi();
    if (!event || typeof event !== "object") {
      return;
    }

    if (event.type === "context") {
      handleContext(event);
      return;
    }

    if (event.requestId && state.activeRequestId && event.requestId !== state.activeRequestId) {
      return;
    }

    if (event.type === "started") {
      setPending(true);
      setStatus("Checking answer...");
      return;
    }

    if (event.type === "error") {
      setPending(false);
      setStatus(String(event.error || "An error occurred while checking."));
      return;
    }

    if (event.type === "result") {
      setPending(false);
      setStatus("Done.");
      showResult(event.result || {});
    }
  }

  window.AnkiLLMChecker = {
    receivePythonEvent,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ensureUi, { once: true });
  } else {
    ensureUi();
  }
})();
