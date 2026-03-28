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
  };

  const refs = {
    root: null,
    toggleBtn: null,
    panel: null,
    input: null,
    checkBtn: null,
    clearBtn: null,
    settingsBtn: null,
    status: null,
    verdict: null,
    missing: null,
    feedback: null,
  };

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
          <div class="anki-llm-checker-title">Optional answer check</div>
          <button type="button" class="anki-llm-checker-settings">Settings</button>
        </div>
        <textarea class="anki-llm-checker-input" placeholder="Wpisz swoją odpowiedź (opcjonalnie)..."></textarea>
        <div class="anki-llm-checker-actions">
          <button type="button" class="anki-llm-checker-check">Sprawdź</button>
          <button type="button" class="anki-llm-checker-clear">Wyczyść</button>
        </div>
        <div class="anki-llm-checker-status"></div>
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
    refs.status = byClass("anki-llm-checker-status");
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

    refs.clearBtn.addEventListener("click", () => {
      refs.input.value = "";
      state.activeRequestId = null;
      clearResult();
      setStatus("Wyczyściłem wpis.");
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
      setStatus("Wpisz odpowiedź przed sprawdzeniem.");
      return;
    }

    if (!state.hasApiKey) {
      setStatus("Brak API key. Otwórz Settings.");
      return;
    }

    if (!state.enabled) {
      setStatus("Plugin jest wyłączony w ustawieniach.");
      return;
    }

    const requestId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    state.activeRequestId = requestId;
    setPending(true);
    clearResult();
    setStatus("Sprawdzanie odpowiedzi...");

    const payload = encodeURIComponent(JSON.stringify({ requestId, answer }));
    sendMessage(`anki-llm-checker:check:${payload}`);
  }

  function setPending(isPending) {
    refs.checkBtn.disabled = !!isPending;
    refs.clearBtn.disabled = !!isPending;
  }

  function setStatus(message) {
    refs.status.textContent = String(message || "");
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

    refs.verdict.textContent = `Wynik: ${verdict}`;
    refs.verdict.classList.toggle("pass", verdict === "PASS");
    refs.verdict.classList.toggle("fail", verdict === "FAIL");

    refs.missing.innerHTML = "";
    if (missing.length === 0) {
      const li = document.createElement("li");
      li.textContent = "Brak wykrytych braków.";
      refs.missing.appendChild(li);
    } else {
      for (const item of missing) {
        const li = document.createElement("li");
        li.textContent = String(item || "");
        refs.missing.appendChild(li);
      }
    }

    refs.feedback.textContent = feedback || "Brak dodatkowego komentarza.";
  }

  function handleContext(event) {
    const previousCardId = state.currentCardId;
    state.enabled = !!event.enabled;
    state.hasApiKey = !!event.hasApiKey;
    state.currentCardId = event.cardId == null ? null : Number(event.cardId);

    if (!state.enabled) {
      setStatus("Plugin wyłączony. Możesz włączyć go w Settings.");
      return;
    }

    if (!state.hasApiKey) {
      setStatus("Ustaw API key w Settings, aby użyć sprawdzania LLM.");
    } else {
      setStatus("Gotowe do sprawdzenia odpowiedzi.");
    }

    if (previousCardId !== state.currentCardId) {
      state.activeRequestId = null;
      setPending(false);
      clearResult();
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
      setStatus("Sprawdzanie odpowiedzi...");
      return;
    }

    if (event.type === "error") {
      setPending(false);
      setStatus(String(event.error || "Wystąpił błąd podczas sprawdzania."));
      return;
    }

    if (event.type === "result") {
      setPending(false);
      setStatus("Gotowe.");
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
