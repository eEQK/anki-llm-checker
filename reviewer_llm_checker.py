from __future__ import annotations

import json
import re
import threading
import unicodedata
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

DEFAULT_CONFIG = {
    "enabled": True,
    "api_key": "",
    "model": "gemini-3.1-flash-lite-preview",
    "request_timeout_seconds": 30,
    "temperature": 0.1,
    "max_output_tokens": 1024,
}

CKE_SYSTEM_INSTRUCTION = (
    "Dzialaj jako surowy egzaminator CKE dla biologii i chemii (Formula 2015), "
    "ze szczegolnym naciskiem na zadania typu Wyjasnij. "
    "Oceniaj merytorycznie, bez tolerancji dla bledow.\n"
    "Reguly oceniania:\n"
    "1) Wymagaj pelnego ciagu przyczynowo-skutkowego (A -> B -> C). Brak ogniwa = odpowiedz niepelna.\n"
    "2) Wymagaj terminologii zgodnej z podstawa programowa. (w granicy rozsądku - bez zbytnio specjalistycznej terminologii)\n"
    "3) Jeden blad merytoryczny dyskwalifikuje odpowiedz.\n"
    "4) Ignoruj lanie wody i ozdobniki; licz sie tylko konkret.\n"
    "5) Gdy odpowiedz jest niejednoznaczna, oceniaj rygorystycznie.\n"
    "5) Jeżeli typowy egzaminator na conajmniej 90% zaliczyłby odpowiedź - zalicz ją też.\n"
    "WYNIK MUSI BYC TYLKO JSON zgodny z kontraktem:\n"
    "{\n"
    '  "verdict": "PASS" albo "FAIL",\n'
    '  "missing_elements": ["konkretne braki merytoryczne"],\n'
    '  "one_sentence_feedback": "jedno krotkie zdanie po polsku"\n'
    "}\n"
)

OPERATIONAL_VERB_RULES: list[tuple[str, str]] = [
    (
        "sformuluj hipoteze",
        "Sformuluj hipoteze/problem/wniosek odnoszacy sie do obiektu lub procesu badanego.",
    ),
    ("problem badawczy", "Sformuluj problem badawczy precyzyjnie i sprawdzalnie."),
    (
        "rozstrzygnij i uzasadnij",
        "Wybierz jedna odpowiedz i podaj poprawne uzasadnienie merytoryczne.",
    ),
    ("wykaz", "Wykaz zaleznosc miedzy faktami (np. przyczyna-skutek, budowa-funkcja)."),
    ("udowodnij", "Udowodnij zaleznosc na podstawie faktow biologicznych/chemicznych."),
    (
        "wyjasnij",
        "Pokaz przyczyne i skutek oraz droge przejscia od przyczyny do skutku.",
    ),
    (
        "uzasadnij",
        "Podaj trafne argumenty merytoryczne powiazane z materialem lub wiedza przedmiotowa.",
    ),
    ("okresl", "Podaj zwiezla istote zjawiska/procesu bez zbednych szczegolow."),
    ("przedstaw", "Podaj zwiezla istote zjawiska/procesu bez zbednych szczegolow."),
    ("opisz", "Krotko opisz budowe/przebieg procesu, bez wyjasniania przyczyn."),
    (
        "oblicz",
        "Wykonaj poprawne obliczenia i podaj wynik z jednostka i odpowiednia dokladnoscia.",
    ),
    ("podaj", "Podaj nazwe/nazwy bez opisu i bez uzasadnienia."),
    ("wymien", "Podaj nazwe/nazwy bez opisu i bez uzasadnienia."),
    (
        "narysuj",
        "Forma odpowiedzi to poprawny i samoobjasnialny schemat/rysunek/wykres/tabela.",
    ),
    (
        "skonstruuj",
        "Forma odpowiedzi to poprawny i samoobjasnialny schemat/rysunek/wykres/tabela.",
    ),
    (
        "zaprojektuj",
        "Przedstaw plan doswiadczenia/obserwacji zgodny z metodologia badan.",
    ),
]


def _normalize_for_match(text: str) -> str:
    normalized = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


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
                self._enqueue_error(None, "Nie udało się odczytać danych wejściowych.")
                return (True, None)

            request_id = str(payload.get("requestId", "") or "").strip()
            answer = str(payload.get("answer", "") or "").strip()
            if not request_id:
                return (True, None)
            if not answer:
                self._enqueue_error(request_id, "Wpisz odpowiedź przed sprawdzeniem.")
                return (True, None)

            self._start_async_check(request_id=request_id, user_answer=answer)
            return (True, None)

        return handled

    def on_reviewer_did_show_question(self, card: Any) -> None:
        reviewer = getattr(mw, "reviewer", None)
        self._review_web = getattr(reviewer, "web", None) if reviewer else None
        self._push_context_state()

    def on_reviewer_did_show_answer(self, card: Any) -> None:
        reviewer = getattr(mw, "reviewer", None)
        self._review_web = getattr(reviewer, "web", None) if reviewer else None
        self._push_context_state()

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
        self._push_context_state()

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
            self._enqueue_error(request_id, "Plugin jest wyłączony w ustawieniach.")
            return

        api_key = str(config.get("api_key", "") or "").strip()
        if not api_key:
            self._enqueue_error(request_id, "Brak API key. Otwórz ustawienia pluginu.")
            return

        reviewer = getattr(mw, "reviewer", None)
        card = getattr(reviewer, "card", None) if reviewer else None
        if card is None:
            self._enqueue_error(request_id, "Brak aktywnej karty do oceny.")
            return

        card_context = self._build_card_context(card)
        self._deliver_to_web({"type": "started", "requestId": request_id})

        worker = threading.Thread(
            target=self._run_llm_check,
            kwargs={
                "request_id": request_id,
                "user_answer": user_answer,
                "card_context": card_context,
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
        config: dict[str, Any],
    ) -> None:
        try:
            prompt = self._build_prompt(
                user_answer=user_answer, card_context=card_context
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
        temperature = float(config.get("temperature", 0.1) or 0.1)
        max_output_tokens = int(config.get("max_output_tokens", 1024) or 1024)

        model_path = urllib.parse.quote(model, safe="-._")
        key_q = urllib.parse.quote(api_key, safe="")
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_path}:generateContent?key={key_q}"

        payload = {
            "systemInstruction": {
                "role": "system",
                "parts": [{"text": CKE_SYSTEM_INSTRUCTION}],
            },
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
                "responseMimeType": "application/json",
            },
        }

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
            raise RuntimeError(f"Błąd połączenia z Gemini API: {err.reason}") from err

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as err:
            raise RuntimeError("Gemini API zwróciło niepoprawny JSON.") from err

        text = self._extract_candidate_text(data)
        if not text:
            raise RuntimeError("Gemini API nie zwróciło treści odpowiedzi.")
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
                raise RuntimeError(
                    "Model zwrócił odpowiedź w nieobsługiwanym formacie."
                )
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError as err:
                raise RuntimeError("Model zwrócił niepoprawny JSON wyniku.") from err

        if not isinstance(parsed, dict):
            raise RuntimeError("Model zwrócił wynik w niepoprawnym formacie.")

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
            feedback = "Brak dodatkowego komentarza od modelu."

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

    def _build_prompt(self, *, user_answer: str, card_context: dict[str, Any]) -> str:
        fields = card_context.get("note_fields") or {}
        if isinstance(fields, dict):
            field_lines = [f"- {name}: {value}" for name, value in fields.items()]
        else:
            field_lines = []

        fields_block = "\n".join(field_lines) if field_lines else "- (brak pól)"

        question_text = str(card_context.get("question_text", "") or "").strip()
        deck_name = str(card_context.get("deck_name", "") or "").strip()
        detected_verb, detected_rule = self._detect_operational_verb(question_text)
        operational_guide = "\n".join(
            f"- {verb}: {rule}" for verb, rule in OPERATIONAL_VERB_RULES
        )

        return (
            "Kontekst zadania maturalnego CKE.\n"
            f"Talia: {deck_name}\n"
            f"Pytanie (tekst karty): {question_text}\n\n"
            f"Wykryty czasownik operacyjny: {detected_verb}\n"
            f"Regula dla wykrytego czasownika: {detected_rule}\n\n"
            "Tabela czasownikow operacyjnych CKE (uzyj jako dodatkowej rubryki):\n"
            f"{operational_guide}\n\n"
            "Wszystkie pola notatki (nazwa pola + wartosc):\n"
            f"{fields_block}\n\n"
            "Odpowiedz uzytkownika:\n"
            f"{user_answer}\n\n"
            "Zwracaj TYLKO JSON (bez markdown) o strukturze:\n"
            "{\n"
            '  "verdict": "PASS" albo "FAIL",\n'
            '  "missing_elements": ["brakujace slowo kluczowe, etap mechanizmu albo ogniwo A->B->C"],\n'
            '  "one_sentence_feedback": "jedno krotkie zdanie po polsku"\n'
            "}\n\n"
            "Reguly:\n"
            "- PASS gdy sens odpowiedzi pokrywa kluczowe wymagania.\n"
            "- Odpowiedz CZESCIOWA traktuj jako FAIL.\n"
            "- Jeden blad merytoryczny powoduje FAIL.\n"
            "- missing_elements ma zawierac tylko konkretne braki, bez dygresji.\n"
            "- one_sentence_feedback ma byc pojedynczym zdaniem.\n"
            "- Jezeli brakow nie ma, zwroc pusta tablice missing_elements.\n"
        )

    def _detect_operational_verb(self, question_text: str) -> tuple[str, str]:
        normalized_question = _normalize_for_match(question_text)
        for verb, rule in OPERATIONAL_VERB_RULES:
            if verb in normalized_question:
                return (verb, rule)
        return (
            "nie wykryto jednoznacznie",
            "Stosuj najblizsza regule z tabeli czasownikow operacyjnych.",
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

    def _push_context_state(self) -> None:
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
        return self._load_config()

    def apply_settings_from_dialog(self, updates: dict[str, Any]) -> None:
        config = self._load_config()
        config.update(updates)
        normalized = self._normalize_config(config)
        self._save_config(normalized)

    def _load_config(self) -> dict[str, Any]:
        raw = mw.addonManager.getConfig(ADDON_PACKAGE) or {}
        merged = dict(DEFAULT_CONFIG)
        if isinstance(raw, dict):
            merged.update(raw)
        return self._normalize_config(merged)

    def _save_config(self, config: dict[str, Any]) -> None:
        ensure_meta_json(ADDON_ROOT)
        mw.addonManager.writeConfig(ADDON_PACKAGE, config)

    def _normalize_config(self, config: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(DEFAULT_CONFIG)
        normalized["enabled"] = bool(config.get("enabled", True))
        normalized["api_key"] = str(config.get("api_key", "") or "").strip()

        model = str(
            config.get("model", "gemini-3.1-flash-lite-preview")
            or "gemini-3.1-flash-lite-preview"
        ).strip()
        normalized["model"] = model or "gemini-3.1-flash-lite-preview"

        try:
            timeout = int(config.get("request_timeout_seconds", 30) or 30)
        except Exception:
            timeout = 30
        normalized["request_timeout_seconds"] = max(5, min(120, timeout))

        try:
            temperature = float(config.get("temperature", 0.1) or 0.1)
        except Exception:
            temperature = 0.1
        normalized["temperature"] = max(0.0, min(1.0, temperature))

        try:
            max_tokens = int(config.get("max_output_tokens", 1024) or 1024)
        except Exception:
            max_tokens = 1024
        normalized["max_output_tokens"] = max(64, min(4096, max_tokens))

        return normalized

    def _web_asset_url(self, *parts: str) -> str:
        return f"/_addons/{ADDON_PACKAGE}/{'/'.join(parts)}"


controller: Optional[ReviewerLLMCheckerController] = None


def install() -> None:
    global controller
    if controller is None:
        controller = ReviewerLLMCheckerController()
        controller.install()
