"""Settings window for Shiyan configuration."""

import logging

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from shiyan.platform_win.hotkey_map import list_hotkeys
from shiyan.storage.config import Config, ConfigStore
from shiyan.ui.icons import app_icon

_logger = logging.getLogger(__name__)


class SettingsWindow(QDialog):
    """Modal settings dialog for editing Config."""

    def __init__(
        self,
        config: Config,
        config_store: ConfigStore,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._store = config_store
        self.setWindowTitle("拾言设置")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(480, 520)
        self.setModal(True)
        self._build_ui()
        self._load_from_config()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # --- Hotkey ---
        hotkey_group = QWidget()
        hotkey_layout = QFormLayout(hotkey_group)
        hotkey_layout.setSpacing(8)

        self._hotkey_combo = QComboBox()
        for name, info in list_hotkeys():
            self._hotkey_combo.addItem(f"{info.display_name} ({name})", name)
        hotkey_layout.addRow("录音快捷键", self._hotkey_combo)

        hotkey_note = QLabel("部分键盘没有右 Ctrl，可选择左 Ctrl 或 Caps Lock")
        hotkey_note.setStyleSheet("color: #888; font-size: 11px;")
        hotkey_layout.addRow("", hotkey_note)

        layout.addWidget(hotkey_group)

        # --- Queue ---
        queue_group = QWidget()
        queue_layout = QFormLayout(queue_group)
        queue_layout.setSpacing(8)

        self._queue_spin = QSpinBox()
        self._queue_spin.setRange(1, 10)
        self._queue_spin.setSuffix(" 个任务")
        queue_layout.addRow("最大未完成任务数", self._queue_spin)

        layout.addWidget(queue_group)

        # --- Audio ---
        audio_group = QWidget()
        audio_layout = QFormLayout(audio_group)
        audio_layout.setSpacing(8)

        self._audio_duration = QSpinBox()
        self._audio_duration.setRange(30, 600)
        self._audio_duration.setSuffix(" 秒")
        audio_layout.addRow("单次录音上限", self._audio_duration)

        layout.addWidget(audio_group)

        # --- History ---
        history_group = QWidget()
        history_layout = QFormLayout(history_group)
        history_layout.setSpacing(8)

        self._history_enabled = QCheckBox("启用历史记录")
        history_layout.addRow(self._history_enabled)

        self._history_retention = QSpinBox()
        self._history_retention.setRange(0, 365)
        self._history_retention.setSuffix(" 天 (0=永久)")
        history_layout.addRow("历史保留天数", self._history_retention)

        layout.addWidget(history_group)

        # --- Privacy ---
        privacy_group = QWidget()
        privacy_layout = QFormLayout(privacy_group)
        privacy_layout.setSpacing(8)

        self._strict_offline = QCheckBox("严格离线模式（禁用所有云端请求）")
        privacy_layout.addRow(self._strict_offline)

        layout.addWidget(privacy_group)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)

        btn_reset = QPushButton("恢复默认")
        btn_reset.clicked.connect(self._on_reset)
        btn_layout.addWidget(btn_reset)

        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)

        btn_save = QPushButton("保存")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._on_save)
        btn_layout.addWidget(btn_save)

        layout.addLayout(btn_layout)

    def _load_from_config(self) -> None:
        """Populate UI from current Config."""
        # Hotkey
        for i in range(self._hotkey_combo.count()):
            if self._hotkey_combo.itemData(i) == self._config.hotkey:
                self._hotkey_combo.setCurrentIndex(i)
                break

        # Queue
        self._queue_spin.setValue(self._config.queue_max_unfinished)

        # Audio
        self._audio_duration.setValue(int(self._config.audio_max_duration_seconds))

        # History
        self._history_enabled.setChecked(self._config.history_enabled)
        self._history_retention.setValue(self._config.history_retention_days)

        # Privacy
        self._strict_offline.setChecked(self._config.strict_offline)

    def _collect_config(self) -> Config:
        """Build Config from UI values."""
        return Config(
            hotkey=self._hotkey_combo.currentData(),
            queue_max_unfinished=self._queue_spin.value(),
            audio_max_duration_seconds=float(self._audio_duration.value()),
            history_enabled=self._history_enabled.isChecked(),
            history_retention_days=self._history_retention.value(),
            strict_offline=self._strict_offline.isChecked(),
            # Preserve other fields from existing config
            audio_sample_rate=self._config.audio_sample_rate,
            stt_engine=self._config.stt_engine,
            stt_num_threads=self._config.stt_num_threads,
            audio_retention_days=self._config.audio_retention_days,
            audio_capacity_mb=self._config.audio_capacity_mb,
            log_level=self._config.log_level,
            log_retention_days=self._config.log_retention_days,
            paste_delay_ms=self._config.paste_delay_ms,
            enhancement_enabled=self._config.enhancement_enabled,
            llm_model=self._config.llm_model,
            llm_api_key_ref=self._config.llm_api_key_ref,
            llm_timeout_seconds=self._config.llm_timeout_seconds,
            sensitive_processes=self._config.sensitive_processes,
        )

    def _on_save(self) -> None:
        """Validate and save config."""
        config = self._collect_config()
        errors = config.validate()
        if errors:
            QMessageBox.warning(self, "配置无效", "\n".join(errors))
            return

        try:
            self._store.save(config)
            _logger.info("Config saved via settings window")
            self.accept()
        except Exception as exc:
            _logger.exception("Config save failed")
            QMessageBox.critical(self, "保存失败", str(exc))

    def _on_reset(self) -> None:
        """Reset to defaults after confirmation."""
        reply = QMessageBox.question(
            self,
            "恢复默认",
            "确定要恢复所有设置为默认值吗？",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            config = self._store.reset_to_defaults()
            self._config = config
            self._load_from_config()
            _logger.info("Config reset to defaults")
        except Exception as exc:
            _logger.exception("Config reset failed")
            QMessageBox.critical(self, "重置失败", str(exc))
