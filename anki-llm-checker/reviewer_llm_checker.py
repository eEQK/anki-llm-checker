from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Optional

from aqt import gui_hooks, mw
from aqt.qt import QAction
from aqt.reviewer import Reviewer
from aqt.webview import AnkiWebView

from .addon_meta import ensure_meta_json
from .settings_dialog import open_settings_dialog

ADDON_PACKAGE = mw.addonManager.addonFromModule(__name__)
ADDON_ROOT = Path(__file__).resolve().parent
ADDON_DISPLAY_NAME = "Anki LLM Checker"
POLL_INTERVAL_MS = 150

CONFIG_FILE_FALLBACK = {
    "enabled": True,
    "api_key": "",
    "model": "",
    "request_timeout_seconds": 1,
    "temperature": 1.0,
    "thinking_level": "off",
    "max_output_tokens": 1,
    "clear_input_on_next_card": True,
}

DEFAULT_PERSONA_PROMPT = (
    "Dzialaj jako surowy egzaminator CKE oceniajacy arkusze maturalne z biologii i chemii (Formula 2023), "
    "ze szczegolnym naciskiem na zadania typu 'Wyjasnij'.\n"
    "Zasady oceniania:\n"
    "- Sprawdzaj pelny ciag przyczynowo-skutkowy (A -> B -> C). Brak ogniwa = odpowiedz niepelna.\n"
    "- Wymagaj terminologii biologicznej/chemicznej zgodnej z podstawa programowa.\n"
    "- Jeden blad merytoryczny dyskwalifikuje cale wyjasnienie.\n"
    "- Ignoruj lanie wody. Liczy sie konkret.\n"
    "- Jesli egzaminator CKE zaliczylby zadanie na ponad 90% - zalicz tez.\n"
    "Tabela czasownikow operacyjnych CKE:\n"
    "- Podaj, wymien: podaj nazwe lub nazwy bez opisu, uzasadnienia i wyjasnienia.\n"
    "- Oblicz: wykonaj obliczenia, podaj wynik z odpowiednia dokladnoscia i jednostka.\n"
    "- Okresl, przedstaw: zwiezle przedstaw istote procesu/zjawiska lub przyczyne bez nadmiaru szczegolow.\n"
    "- Opisz: opisz budowe lub przebieg procesu/zjawiska bez wyjasniania przyczyn.\n"
    "- Uzasadnij: podaj argumenty merytoryczne odnoszace sie do materialu zrodlowego lub wiedzy.\n"
    "- Rozstrzygnij i uzasadnij: wybierz jedna odpowiedz i uzasadnij wybor.\n"
    "- Wykaz, udowodnij: wykaz zaleznosc miedzy faktami (np. przyczyna-skutek, budowa-funkcja).\n"
    "- Wyjasnij: pokaz przyczyne, skutek i droge od przyczyny do skutku.\n"
    "- Narysuj, skonstruuj: przygotuj samoobjasnialny schemat/rysunek/wykres/tabele.\n"
    "- Zaprojektuj: przedstaw plan doswiadczenia lub obserwacji zgodny z metodologia badan.\n"
    "- Sformuluj hipoteze/problem badawczy/wniosek: sformuluj zgodnie z obiektem lub procesem badanym.\n"
    "Badz rygorystyczny i konkretny."
)

IMMUTABLE_OUTPUT_CONTRACT_EN = (
    "Output requirements (always enforce):\n"
    "YOU MUST RETURN ONLY JSON matching exactly this schema:\n"
    "{\n"
    '  "verdict": "PASS" or "FAIL",\n'
    '  "missing_elements": ["specific missing factual elements"],\n'
    '  "one_sentence_feedback": "one short sentence in Polish"\n'
    "}\n"
    "No markdown. No extra text. No extra keys.\n"
    "If the answer is only partial, return FAIL.\n"
    "If there is any factual error, return FAIL.\n"
)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


class ReviewerLLMCheckerController:
    def __init__(self) -> None:
        self._review_web: Optional[AnkiWebView] = None
        self._timer = None
        self._result_queue: Queue[dict[str, Any]] = Queue()
        self._settings_action: Optional[QAction] = None

    def install(self) -> None:
        self._register_web_exports()
        self._install_menu()
        gui_hooks.webview_will_set_content.append(self.on_webview_will_set_content)
        gui_hooks.webview_did_receive_js_message.append(self.on_js_message)
        gui_hooks.reviewer_did_show_question.append(self.on_reviewer_did_show_question)
        gui_hooks.reviewer_did_show_answer.append(self.on_reviewer_did_show_answer)
        self._start_timer()

    def on_webview_will_set_content(
        self, web_content: Any, context: object | None
    ) -> None:
        if not isinstance(context, Reviewer):
            return

        css_url = self._web_asset_url("web", "llm_checker.css")
        js_url = self._web_asset_url("web", "llm_checker.js")

        if (
            isinstance(getattr(web_content, "css", None), list)
            and css_url not in web_content.css
        ):
            web_content.css.append(css_url)
        if (
            isinstance(getattr(web_content, "js", None), list)
            and js_url not in web_content.js
        ):
            web_content.js.append(js_url)

    def on_js_message(
        self, handled: tuple[bool, Any], message: str, context: Any
    ) -> tuple[bool, Any]:
        if message == "anki-llm-checker:open-settings":
            self._open_settings_dialog()
            return (True, None)

        if message == "anki-llm-checker:refresh-context":
            self._push_context_state()
            return (True, None)

        if message.startswith("anki-llm-checker:check:"):
            payload_raw = message.split("anki-llm-checker:check:", 1)[1]
            try:
                payload = json.loads(urllib.parse.unquote(payload_raw))
            except Exception:
                self._enqueue_error(None, "Failed to parse input data.")
                return (True, None)

            request_id = str(payload.get("requestId", "") or "").strip()
            answer = str(payload.get("answer", "") or "").strip()
            if not request_id:
                return (True, None)
            if not answer:
                self._enqueue_error(request_id, "Type an answer before checking.")
                return (True, None)

            self._start_async_check(request_id=request_id, user_answer=answer)
            return (True, None)

        return handled

    def on_reviewer_did_show_question(self, card: Any) -> None:
        reviewer = getattr(mw, "reviewer", None)
        self._review_web = getattr(reviewer, "web", None) if reviewer else None
        self._push_context_state(transition="new_card")

    def on_reviewer_did_show_answer(self, card: Any) -> None:
        reviewer = getattr(mw, "reviewer", None)
        self._review_web = getattr(reviewer, "web", None) if reviewer else None
        self._push_context_state(transition="same_card")

    def _register_web_exports(self) -> None:
        try:
            mw.addonManager.setWebExports(__name__, r"web/.*\.(css|js)")
        except Exception:
            pass

    def _install_menu(self) -> None:
        tools_menu = getattr(getattr(mw, "form", None), "menuTools", None)
        if tools_menu is None:
            return

        for action in tools_menu.actions():
            if action.objectName() == "ankiLlmCheckerSettingsAction":
                self._settings_action = action
                return

        action = QAction("Anki LLM Checker Settings", mw)
        action.setObjectName("ankiLlmCheckerSettingsAction")
        action.setMenuRole(QAction.MenuRole.NoRole)
        action.triggered.connect(self._open_settings_dialog)
        tools_menu.addAction(action)
        self._settings_action = action

    def _open_settings_dialog(self) -> None:
        open_settings_dialog(self)
        self._push_context_state(transition="same_card")

    def _start_timer(self) -> None:
        self._timer = mw.progress.timer(POLL_INTERVAL_MS, self._on_tick, repeat=True)

    def _on_tick(self) -> None:
        self._drain_result_queue()

    def _drain_result_queue(self) -> None:
        while True:
            try:
                event = self._result_queue.get_nowait()
            except Empty:
                return
            self._deliver_to_web(event)

    def _start_async_check(self, request_id: str, user_answer: str) -> None:
        config = self._load_config()
        if not bool(config.get("enabled", True)):
            self._enqueue_error(request_id, "Plugin is disabled in Settings.")
            return

        api_key = str(config.get("api_key", "") or "").strip()
        if not api_key:
            self._enqueue_error(request_id, "API key is missing. Open plugin settings.")
            return

        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None) if reviewer else None
        if card is None:
            self._enqueue_error(request_id, "No active card available for evaluation.")
            return

        card_context = self._build_card_context(card)
        persona_prompt = (
            str(config.get("persona_prompt", "") or "").strip()
            or DEFAULT_PERSONA_PROMPT
        )
        self._deliver_to_web({"type": "started", "requestId": request_id})

        worker = threading.Thread(
            target=self._run_llm_check,
            kwargs={
                "request_id": request_id,
                "user_answer": user_answer,
                "card_context": card_context,
                "persona_prompt": persona_prompt,
                "config": config,
            },
            daemon=True,
        )
        worker.start()

    def _run_llm_check(
        self,
        *,
        request_id: str,
        user_answer: str,
        card_context: dict[str, Any],
        persona_prompt: str,
        config: dict[str, Any],
    ) -> None:
        try:
            prompt = self._build_prompt(
                user_answer=user_answer,
                card_context=card_context,
                persona_prompt=persona_prompt,
            )
            result = self._call_gemini(prompt=prompt, config=config)
            self._result_queue.put(
                {"type": "result", "requestId": request_id, "result": result}
            )
        except Exception as err:
            self._result_queue.put(
                {"type": "error", "requestId": request_id, "error": str(err)}
            )

    def _call_gemini(self, *, prompt: str, config: dict[str, Any]) -> dict[str, Any]:
        model = str(
            config.get("model", "gemini-3.1-flash-lite-preview")
            or "gemini-3.1-flash-lite-preview"
        ).strip()
        api_key = str(config.get("api_key", "") or "").strip()
        timeout = int(config.get("request_timeout_seconds", 30) or 30)
        temperature = float(config.get("temperature", 1.0) or 1.0)
        thinking_level = str(config.get("thinking_level", "off") or "off").strip().lower()
        max_output_tokens = int(config.get("max_output_tokens", 1024) or 1024)

        model_path = urllib.parse.quote(model, safe="-._")
        key_q = urllib.parse.quote(api_key, safe="")
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_path}:generateContent?key={key_q}"

        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
                "responseMimeType": "application/json",
            },
        }

        thinking_payload = self._thinking_config_for_model(model=model, level=thinking_level)
        if thinking_payload is not None:
            payload["generationConfig"]["thinkingConfig"] = thinking_payload

        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            response_text = err.read().decode("utf-8", errors="replace")
            detail = self._extract_http_error(response_text)
            raise RuntimeError(f"Gemini API error ({err.code}): {detail}") from err
        except urllib.error.URLError as err:
            raise RuntimeError(f"Connection error to Gemini API: {err.reason}") from err

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as err:
            raise RuntimeError("Gemini API returned invalid JSON.") from err

        text = self._extract_candidate_text(data)
        if not text:
            raise RuntimeError("Gemini API returned an empty response.")
        return self._parse_llm_result(text)

    def _extract_http_error(self, response_text: str) -> str:
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError:
            return response_text[:300] or "Unknown error"

        error = payload.get("error")
        if isinstance(error, dict):
            message = str(error.get("message", "") or "").strip()
            if message:
                return message
        return response_text[:300] or "Unknown error"

    def _extract_candidate_text(self, payload: dict[str, Any]) -> str:
        candidates = payload.get("candidates")
        if not isinstance(candidates, list):
            return ""

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            content = candidate.get("content")
            if not isinstance(content, dict):
                continue
            parts = content.get("parts")
            if not isinstance(parts, list):
                continue
            for part in parts:
                if not isinstance(part, dict):
                    continue
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
        return ""

    def _parse_llm_result(self, text: str) -> dict[str, Any]:
        parsed: Any
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, flags=re.DOTALL)
            if not match:
                raise RuntimeError("Model returned an unsupported response format.")
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError as err:
                raise RuntimeError("Model returned invalid result JSON.") from err

        if not isinstance(parsed, dict):
            raise RuntimeError("Model returned a result in an invalid format.")

        verdict = self._normalize_verdict(parsed)
        missing_raw = parsed.get("missing_elements")
        if isinstance(missing_raw, str):
            missing_list = [missing_raw]
        elif isinstance(missing_raw, list):
            missing_list = [
                str(item).strip() for item in missing_raw if str(item).strip()
            ]
        else:
            missing_list = []

        feedback = str(
            parsed.get("one_sentence_feedback")
            or parsed.get("feedback")
            or parsed.get("explanation")
            or ""
        ).strip()
        if not feedback:
            feedback = "No additional feedback from the model."

        return {
            "verdict": verdict,
            "missing_elements": missing_list,
            "one_sentence_feedback": feedback,
        }

    def _normalize_verdict(self, parsed: dict[str, Any]) -> str:
        if isinstance(parsed.get("pass"), bool):
            return "PASS" if parsed["pass"] else "FAIL"

        verdict_raw = (
            str(
                parsed.get("verdict")
                or parsed.get("result")
                or parsed.get("pass")
                or ""
            )
            .strip()
            .upper()
        )
        if verdict_raw in {"PASS", "TRUE", "TAK", "YES"}:
            return "PASS"
        if verdict_raw in {"FAIL", "FALSE", "NIE", "NO"}:
            return "FAIL"
        if verdict_raw in {"PRAWIDLOWA", "PRAWIDŁOWA", "CORRECT"}:
            return "PASS"
        if verdict_raw in {
            "CZESCIOWA",
            "CZĘŚCIOWA",
            "PARTIAL",
            "BLEDNA",
            "BŁĘDNA",
            "INCORRECT",
        }:
            return "FAIL"
        return "FAIL"

    def _build_prompt(
        self, *, user_answer: str, card_context: dict[str, Any], persona_prompt: str
    ) -> str:
        fields = card_context.get("note_fields") or {}
        if isinstance(fields, dict):
            field_lines = [f"- {name}: {value}" for name, value in fields.items()]
        else:
            field_lines = []

        fields_block = (
            "\n".join(field_lines) if field_lines else "- (no note fields found)"
        )

        question_text = str(card_context.get("question_text", "") or "").strip()
        deck_name = str(card_context.get("deck_name", "") or "").strip()

        return (
            "Configurable persona instructions (Polish):\n"
            f"{persona_prompt}\n\n"
            "Task context:\n"
            f"Deck: {deck_name}\n"
            f"Question (card text): {question_text}\n\n"
            "All note fields (field name + value):\n"
            f"{fields_block}\n\n"
            "User answer:\n"
            f"{user_answer}\n\n"
            f"{IMMUTABLE_OUTPUT_CONTRACT_EN}"
        )

    def _build_card_context(self, card: Any) -> dict[str, Any]:
        note_fields: dict[str, str] = {}
        try:
            note = card.note()
            for name, value in note.items():
                key = str(name or "").strip()
                if not key:
                    continue
                note_fields[key] = self._html_to_text(str(value or ""))
        except Exception:
            note_fields = {}

        try:
            question_text = self._html_to_text(str(card.question() or ""))
        except Exception:
            question_text = ""

        deck_name = ""
        try:
            did = getattr(card, "odid", 0) or getattr(card, "did", 0)
            deck_name = str(mw.col.decks.name(did) or "")
        except Exception:
            deck_name = ""

        return {
            "question_text": question_text,
            "deck_name": deck_name,
            "note_fields": note_fields,
        }

    def _html_to_text(self, value: str) -> str:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = unescape(text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _push_context_state(self, transition: str = "same_card") -> None:
        config = self._load_config()
        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None) if reviewer else None

        card_id: int | None = None
        if card is not None:
            try:
                card_id = int(getattr(card, "id", 0) or 0)
            except Exception:
                card_id = None

        self._deliver_to_web(
            {
                "type": "context",
                "enabled": bool(config.get("enabled", True)),
                "hasApiKey": bool(str(config.get("api_key", "") or "").strip()),
                "cardId": card_id,
                "model": str(config.get("model", "") or ""),
                "clearInputOnNextCard": bool(
                    config.get("clear_input_on_next_card", True)
                ),
                "transition": transition,
            }
        )

    def _enqueue_error(self, request_id: Optional[str], message: str) -> None:
        self._result_queue.put(
            {"type": "error", "requestId": request_id, "error": message}
        )

    def _deliver_to_web(self, payload: dict[str, Any]) -> None:
        reviewer = getattr(mw, "reviewer", None)
        self._review_web = (
            getattr(reviewer, "web", None) if reviewer else self._review_web
        )
        if self._review_web is None:
            return

        try:
            encoded = json.dumps(payload, ensure_ascii=False)
            self._review_web.eval(
                f"""
                (() => {{
                  if (window.AnkiLLMChecker && window.AnkiLLMChecker.receivePythonEvent) {{
                    window.AnkiLLMChecker.receivePythonEvent({encoded});
                  }}
                }})()
                """
            )
        except Exception:
            pass

    def get_config_for_dialog(self) -> dict[str, Any]:
        config = self._load_config()
        config["readiness_status"] = self._build_readiness_status(config)
        return config

    def apply_settings_from_dialog(self, updates: dict[str, Any]) -> None:
        config = self._load_config()
        config.update(updates)
        normalized = self._normalize_config(config)
        self._save_config(normalized)

    def _config_defaults(self) -> dict[str, Any]:
        defaults = dict(CONFIG_FILE_FALLBACK)
        file_config = _read_json(ADDON_ROOT / "config.json")
        if isinstance(file_config, dict):
            defaults.update(file_config)
        defaults.pop("persona_prompt", None)
        return defaults

    def _load_config(self) -> dict[str, Any]:
        raw = mw.addonManager.getConfig(ADDON_PACKAGE) or {}
        merged = self._config_defaults()
        if isinstance(raw, dict):
            merged.update(raw)
        return self._normalize_config(merged)

    def _save_config(self, config: dict[str, Any]) -> None:
        ensure_meta_json(ADDON_ROOT)
        mw.addonManager.writeConfig(ADDON_PACKAGE, config)

    def _normalize_config(self, config: dict[str, Any]) -> dict[str, Any]:
        defaults = self._config_defaults()
        normalized: dict[str, Any] = {}

        normalized["enabled"] = bool(
            config.get("enabled", defaults.get("enabled", True))
        )
        normalized["api_key"] = str(
            config.get("api_key", defaults.get("api_key", "")) or ""
        ).strip()
        normalized["clear_input_on_next_card"] = bool(
            config.get(
                "clear_input_on_next_card",
                defaults.get("clear_input_on_next_card", True),
            )
        )
        normalized["persona_prompt"] = (
            str(
                config.get("persona_prompt", DEFAULT_PERSONA_PROMPT)
                or DEFAULT_PERSONA_PROMPT
            ).strip()
            or DEFAULT_PERSONA_PROMPT
        )
        thinking_level_raw = str(
            config.get("thinking_level", defaults.get("thinking_level", "off")) or "off"
        ).strip().lower()
        allowed_thinking_levels = {"off", "minimal", "low", "medium", "high"}
        normalized["thinking_level"] = (
            thinking_level_raw if thinking_level_raw in allowed_thinking_levels else "off"
        )

        model = str(
            config.get("model", defaults.get("model", "gemini-3.1-flash-lite-preview"))
            or "gemini-3.1-flash-lite-preview"
        ).strip()
        normalized["model"] = model or "gemini-3.1-flash-lite-preview"

        try:
            timeout = int(
                config.get(
                    "request_timeout_seconds",
                    defaults.get("request_timeout_seconds", 30),
                )
                or 30
            )
        except Exception:
            timeout = int(defaults.get("request_timeout_seconds", 30) or 30)
        normalized["request_timeout_seconds"] = max(5, min(120, timeout))

        try:
            temperature = float(
                config.get("temperature", defaults.get("temperature", 1.0)) or 1.0
            )
        except Exception:
            temperature = float(defaults.get("temperature", 1.0) or 1.0)
        normalized["temperature"] = max(0.0, min(1.0, temperature))

        try:
            max_tokens = int(
                config.get("max_output_tokens", defaults.get("max_output_tokens", 1024))
                or 1024
            )
        except Exception:
            max_tokens = int(defaults.get("max_output_tokens", 1024) or 1024)
        normalized["max_output_tokens"] = max(64, min(4096, max_tokens))

        return normalized

    def _thinking_config_for_model(self, *, model: str, level: str) -> dict[str, Any] | None:
        if level == "off":
            return None
        model_name = str(model or "").lower()
        if not model_name.startswith("gemini-3"):
            return None
        supported_levels = {"minimal", "low", "medium", "high"}
        if level not in supported_levels:
            return None
        return {"thinkingLevel": level}

    def _build_readiness_status(self, config: dict[str, Any]) -> str:
        if not bool(config.get("enabled", True)):
            return "Plugin is disabled in Settings."
        if not str(config.get("api_key", "") or "").strip():
            return "API key is missing — set your key to use answer checking."
        return "Ready to check answers."

    def _web_asset_url(self, *parts: str) -> str:
        return f"/_addons/{ADDON_PACKAGE}/{'/'.join(parts)}"


controller: Optional[ReviewerLLMCheckerController] = None


def install() -> None:
    global controller
    if controller is None:
        controller = ReviewerLLMCheckerController()
        controller.install()
