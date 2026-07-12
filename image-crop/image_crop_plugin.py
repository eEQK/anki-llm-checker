from __future__ import annotations

import json
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

from aqt import gui_hooks, mw
from aqt.editor import Editor, EditorWebView
from aqt.qt import (
    QAction,
    QDialog,
    QHBoxLayout,
    QImage,
    QImageWriter,
    QLabel,
    QMenu,
    QMessageBox,
    QPainter,
    QPen,
    QPoint,
    QRect,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aqt.utils import showWarning

ADDON_PACKAGE = mw.addonManager.addonFromModule(__name__)

SAVE_MODE_NEW = "save_new"
SAVE_MODE_OVERWRITE = "overwrite"


class CropCanvas(QWidget):
    def __init__(self, image: QImage, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = image
        self._drag_start: QPoint | None = None
        self._selection = QRect()
        self.setMinimumSize(620, 420)

    def _display_rect(self) -> QRect:
        available = self.rect().adjusted(10, 10, -10, -10)
        if available.width() <= 0 or available.height() <= 0:
            return QRect()
        if self._image.isNull():
            return QRect()

        scaled_size = self._image.size()
        scaled_size.scale(available.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = available.x() + (available.width() - scaled_size.width()) // 2
        y = available.y() + (available.height() - scaled_size.height()) // 2
        return QRect(x, y, scaled_size.width(), scaled_size.height())

    def selected_image_rect(self) -> QRect:
        display = self._display_rect()
        selection = self._selection.normalized().intersected(display)
        if selection.width() < 2 or selection.height() < 2 or display.isNull():
            return QRect()

        image_width = self._image.width()
        image_height = self._image.height()

        x0 = round((selection.left() - display.left()) * image_width / display.width())
        y0 = round((selection.top() - display.top()) * image_height / display.height())
        x1 = round(
            (selection.right() + 1 - display.left()) * image_width / display.width()
        )
        y1 = round(
            (selection.bottom() + 1 - display.top()) * image_height / display.height()
        )

        x0 = max(0, min(x0, image_width - 1))
        y0 = max(0, min(y0, image_height - 1))
        x1 = max(x0 + 1, min(x1, image_width))
        y1 = max(y0 + 1, min(y1, image_height))
        return QRect(x0, y0, x1 - x0, y1 - y0)

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        _ = event
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)

        display = self._display_rect()
        if display.isNull():
            return

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(display, self._image)

        selection = self._selection.normalized().intersected(display)
        if selection.width() >= 2 and selection.height() >= 2:
            painter.setPen(QPen(Qt.GlobalColor.red, 2))
            painter.drawRect(selection)

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return

        display = self._display_rect()
        position = event.position().toPoint()
        if not display.contains(position):
            return

        self._drag_start = position
        self._selection = QRect(position, position)
        self.update()

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        if self._drag_start is None:
            return

        display = self._display_rect()
        position = event.position().toPoint()
        self._selection = QRect(self._drag_start, position).normalized().intersected(
            display
        )
        self.update()

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._drag_start is None:
            return

        display = self._display_rect()
        position = event.position().toPoint()
        self._selection = QRect(self._drag_start, position).normalized().intersected(
            display
        )
        self._drag_start = None
        self.update()


class CropDialog(QDialog):
    def __init__(self, source_image_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source_image = QImage(str(source_image_path))
        self._selected_rect = QRect()
        self._save_mode = ""

        self.setWindowTitle("Crop image")
        self.setMinimumSize(760, 580)

        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Drag a rectangle over the image, then choose Save as New File or Overwrite Original."
            )
        )

        self._canvas = CropCanvas(self._source_image, self)
        root.addWidget(self._canvas, 1)

        from aqt.qt import QPushButton

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        button_row.addWidget(cancel)

        save_new = QPushButton("Save as New File")
        save_new.clicked.connect(lambda: self._accept_with_mode(SAVE_MODE_NEW))
        button_row.addWidget(save_new)

        overwrite = QPushButton("Overwrite Original")
        overwrite.clicked.connect(lambda: self._accept_with_mode(SAVE_MODE_OVERWRITE))
        button_row.addWidget(overwrite)

        root.addLayout(button_row)

    def _accept_with_mode(self, mode: str) -> None:
        if self._source_image.isNull():
            QMessageBox.warning(self, "Image error", "Could not load image for cropping.")
            return

        rect = self._canvas.selected_image_rect()
        if rect.width() < 2 or rect.height() < 2:
            QMessageBox.warning(
                self,
                "No crop area selected",
                "Draw a crop rectangle before saving.",
            )
            return

        self._selected_rect = rect
        self._save_mode = mode
        self.accept()

    def crop_result(self) -> tuple[str, QImage] | None:
        if self._save_mode not in (SAVE_MODE_NEW, SAVE_MODE_OVERWRITE):
            return None
        if self._selected_rect.isNull():
            return None
        cropped = self._source_image.copy(self._selected_rect)
        if cropped.isNull():
            return None
        return (self._save_mode, cropped)


class ImageCropController:
    def install(self) -> None:
        self._register_web_exports()
        gui_hooks.webview_will_set_content.append(self.on_webview_will_set_content)
        gui_hooks.editor_will_show_context_menu.append(
            self.on_editor_will_show_context_menu
        )

    def on_webview_will_set_content(
        self, web_content: Any, context: object | None
    ) -> None:
        if not isinstance(context, Editor):
            return

        js_url = self._web_asset_url("web", "image_crop.js")
        if (
            isinstance(getattr(web_content, "js", None), list)
            and js_url not in web_content.js
        ):
            web_content.js.append(js_url)

    def on_editor_will_show_context_menu(
        self, editor_webview: EditorWebView, menu: QMenu
    ) -> None:
        if not self._feature_enabled():
            return
        if not self._context_has_image(editor_webview):
            return

        menu.addSeparator()
        action = QAction("Crop image...", menu)
        action.triggered.connect(
            lambda _checked=False, web=editor_webview: self._on_crop_requested(web)
        )
        menu.addAction(action)

    def _feature_enabled(self) -> bool:
        config = mw.addonManager.getConfig(ADDON_PACKAGE) or {}
        return bool(config.get("enabled", True))

    def _register_web_exports(self) -> None:
        mw.addonManager.setWebExports(__name__, r"web/.*\.js")

    def _context_has_image(self, editor_webview: EditorWebView) -> bool:
        request = editor_webview.lastContextMenuRequest()
        if request is None:
            return False
        return request.mediaType() == request.MediaType.MediaTypeImage

    def _on_crop_requested(self, editor_webview: EditorWebView) -> None:
        if mw.col is None:
            showWarning("Collection is not available.")
            return

        fallback_filename = self._filename_from_context_request(editor_webview)
        editor_webview.evalWithCallback(
            "window.__imageCropGetLastSrc ? window.__imageCropGetLastSrc() : '';",
            lambda src: self._run_crop_flow(
                editor_webview, str(src or ""), fallback_filename
            ),
        )

    def _run_crop_flow(
        self, editor_webview: EditorWebView, js_src: str, fallback_filename: str
    ) -> None:
        if mw.col is None:
            showWarning("Collection is not available.")
            return

        media_filename = self._resolve_media_filename(js_src, fallback_filename)
        if not media_filename:
            showWarning("Could not resolve the selected image in media.")
            return

        media_path = Path(mw.col.media.dir()) / media_filename
        if not media_path.is_file():
            showWarning(f"Image file not found in media: {media_filename}")
            return

        source_image = QImage(str(media_path))
        if source_image.isNull():
            showWarning("Could not open image. Unsupported image format.")
            return

        dialog = CropDialog(media_path, parent=mw)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        crop_output = dialog.crop_result()
        if crop_output is None:
            showWarning("Could not read crop result.")
            return

        save_mode, cropped_image = crop_output
        if save_mode == SAVE_MODE_OVERWRITE:
            if not self._overwrite_image(media_path, cropped_image):
                showWarning("Failed to overwrite the original image.")
                return
            editor_webview.eval(
                "window.__imageCropRefreshLastImage && window.__imageCropRefreshLastImage();"
            )
            self._save_editor_note(editor_webview)
            return

        new_filename = self._save_new_image(media_filename, cropped_image)
        if not new_filename:
            showWarning("Failed to save cropped image as new media file.")
            return

        script = (
            "if (window.__imageCropReplaceLastSrc) {"
            f"window.__imageCropReplaceLastSrc({json.dumps(new_filename)});"
            "}"
        )
        editor_webview.eval(script)
        self._save_editor_note(editor_webview)

    def _save_editor_note(self, editor_webview: EditorWebView) -> None:
        editor = getattr(editor_webview, "editor", None)
        if editor is None:
            return
        if hasattr(editor, "call_after_note_saved"):
            editor.call_after_note_saved(lambda: None, keepFocus=True)

    def _overwrite_image(self, target_path: Path, image: QImage) -> bool:
        format_name = self._best_format_for_filename(target_path.name)
        if format_name:
            return image.save(str(target_path), format_name)
        return image.save(str(target_path))

    def _save_new_image(self, source_filename: str, image: QImage) -> str:
        if mw.col is None:
            return ""

        source = Path(source_filename)
        extension = source.suffix.lower().lstrip(".")
        supported_formats = self._supported_write_formats()
        if extension not in supported_formats:
            extension = "png"

        format_name = extension.upper()
        desired_name = f"{source.stem}_crop.{extension}"

        with tempfile.NamedTemporaryFile(suffix=f".{extension}", delete=False) as handle:
            temp_path = Path(handle.name)

        save_ok = image.save(str(temp_path), format_name)
        if not save_ok:
            temp_path.unlink(missing_ok=True)
            return ""

        payload = temp_path.read_bytes()
        temp_path.unlink(missing_ok=True)
        written_name = mw.col.media.write_data(desired_name, payload)
        return str(written_name or "")

    def _supported_write_formats(self) -> set[str]:
        formats: set[str] = set()
        for fmt in QImageWriter.supportedImageFormats():
            formats.add(bytes(fmt).decode("ascii").lower())
        return formats

    def _best_format_for_filename(self, filename: str) -> str:
        extension = Path(filename).suffix.lower().lstrip(".")
        if extension in self._supported_write_formats():
            return extension.upper()
        return ""

    def _resolve_media_filename(self, js_src: str, fallback_filename: str) -> str:
        if mw.col is None:
            return ""

        media_dir = Path(mw.col.media.dir())
        candidates = [
            self._filename_from_src(js_src),
            self._normalize_media_name(fallback_filename),
        ]
        for candidate in candidates:
            if not candidate:
                continue
            if (media_dir / candidate).is_file():
                return candidate
        return ""

    def _filename_from_context_request(self, editor_webview: EditorWebView) -> str:
        request = editor_webview.lastContextMenuRequest()
        if request is None:
            return ""
        media_url = request.mediaUrl()
        if not media_url.isValid():
            return ""
        return self._normalize_media_name(media_url.fileName() or media_url.path())

    def _filename_from_src(self, src: str) -> str:
        value = src.strip()
        if not value:
            return ""

        parsed = urllib.parse.urlparse(value)
        path = parsed.path or value
        if path.startswith("/_anki/"):
            path = path[len("/_anki/") :]
        return self._normalize_media_name(path)

    def _normalize_media_name(self, name: str) -> str:
        value = urllib.parse.unquote(name.strip())
        if not value:
            return ""
        value = value.split("?", 1)[0].split("#", 1)[0].replace("\\", "/")
        return value.rsplit("/", 1)[-1].strip()

    def _web_asset_url(self, *parts: str) -> str:
        return f"/_addons/{ADDON_PACKAGE}/{'/'.join(parts)}"


def install() -> None:
    ImageCropController().install()
