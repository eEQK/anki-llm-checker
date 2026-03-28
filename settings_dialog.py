from __future__ import annotations

from typing import Any, Optional

from aqt.qt import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)


_dialog: Optional["SettingsDialog"] = None


class SettingsDialog(QDialog):
    def __init__(self, controller: Any) -> None:
        super().__init__()
        self._controller = controller
        self.setWindowTitle("Anki LLM Checker Settings")
        self.setMinimumWidth(520)

        config = controller.get_config_for_dialog()

        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(form.labelAlignment())

        self.enabled_checkbox = QCheckBox("Enable plugin")
        self.enabled_checkbox.setChecked(bool(config.get("enabled", True)))
        form.addRow("Status", self.enabled_checkbox)

        self.api_key_input = QLineEdit(str(config.get("api_key", "") or ""))
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Paste your Google AI Studio API key")
        form.addRow("API key", self.api_key_input)

        self.model_input = QLineEdit(
            str(config.get("model", "gemini-3.1-flash-lite-preview") or "gemini-3.1-flash-lite-preview")
        )
        self.model_input.setPlaceholderText("gemini-3.1-flash-lite-preview")
        form.addRow("Model", self.model_input)

        self.timeout_input = QSpinBox()
        self.timeout_input.setRange(5, 120)
        self.timeout_input.setValue(int(config.get("request_timeout_seconds", 30) or 30))
        self.timeout_input.setSuffix(" s")
        form.addRow("Request timeout", self.timeout_input)

        self.max_tokens_input = QSpinBox()
        self.max_tokens_input.setRange(64, 4096)
        self.max_tokens_input.setValue(int(config.get("max_output_tokens", 1024) or 1024))
        form.addRow("Max output tokens", self.max_tokens_input)

        root.addLayout(form)

        privacy_note = QLabel(
            "Free Tier privacy note: prompts and answers can be used by provider for model improvement. "
            "Avoid sending sensitive private data."
        )
        privacy_note.setWordWrap(True)
        root.addWidget(privacy_note)

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._save)
        button_row.addWidget(save_btn)

        root.addLayout(button_row)

    def _save(self) -> None:
        model = self.model_input.text().strip()
        if not model:
            QMessageBox.warning(self, "Missing model", "Model name cannot be empty.")
            return

        payload = {
            "enabled": bool(self.enabled_checkbox.isChecked()),
            "api_key": self.api_key_input.text().strip(),
            "model": model,
            "request_timeout_seconds": int(self.timeout_input.value()),
            "max_output_tokens": int(self.max_tokens_input.value()),
        }
        self._controller.apply_settings_from_dialog(payload)
        self.accept()


def open_settings_dialog(controller: Any) -> None:
    global _dialog
    if _dialog is not None:
        _dialog.raise_()
        _dialog.activateWindow()
        return

    dialog = SettingsDialog(controller)
    _dialog = dialog
    try:
        dialog.exec()
    finally:
        _dialog = None
