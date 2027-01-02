"""Paper-style settings dialog for Shiyan configuration."""

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from shiyan.platform_win.hotkey_map import list_hotkeys
from shiyan.storage.config import Config, ConfigStore
from shiyan.ui.icons import SvgLogoWidget, app_icon
from shiyan.ui.toggle_switch import ToggleSwitch

_logger = logging.getLogger(__name__)

_QSS = """
QDialog#ShiyanSettingsDialog {
    background: #FFF1E5; color: #211A12;
    font-family: "Noto Sans CJK SC", "Microsoft YaHei UI", sans-serif;
}
QWidget#HeaderBar, QWidget#FooterBar { background: #FFF8F4; }
QWidget#HeaderBar { border-bottom: 1px solid #D4C3BB; }
QWidget#FooterBar { border-top: 1px solid #D4C3BB; }
QLabel#HeaderTitle {
    font-family: "Noto Serif CJK SC", "Songti SC", serif;
    font-size: 18px; font-weight: 700; color: #211A12;
}
QLabel#HeaderSub { font-family: "Consolas", monospace; font-size: 12px; color: #50453E; }
QLabel#CardTitle { font-size: 15px; font-weight: 600; color: #211A12; }
QLabel#FieldLabel { font-size: 14px; font-weight: 500; color: #211A12; }
QLabel#FieldHint, QLabel#CardSubtitle { font-size: 12px; color: #50453E; }
QLabel#CinnabarBadge {
    background: #FAEBDE; border: 1px solid #D4C3BB; border-radius: 11px;
    padding: 2px 10px; font-size: 12px; font-weight: 600; color: #AC3323;
}
QFrame#SettingsCard { background: #FFFFFF; border: 1px solid #D4C3BB; border-radius: 12px; }
QFrame#Divider { background: #D4C3BB; max-height: 1px; min-height: 1px; }
QComboBox, QSpinBox {
    background: #FFF8F4; border: 1px solid #D4C3BB; border-radius: 8px;
    padding: 6px 12px; min-height: 22px; font-size: 14px; color: #211A12;
}
QComboBox:focus, QSpinBox:focus { border: 1px solid #543825; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background: #FFFFFF; border: 1px solid #D4C3BB; border-radius: 8px;
    selection-background-color: #FAEBDE; selection-color: #211A12;
}
QSpinBox:disabled { background: #F5E6D8; color: #82746D; }
QWidget#Stepper { background: #FFF8F4; border: 1px solid #D4C3BB; border-radius: 8px; }
QWidget#Stepper QSpinBox { border: none; background: transparent; }
QPushButton#StepperButton {
    background: transparent; border: none; color: #50453E;
    font-size: 17px; padding: 4px 10px;
}
QPushButton#StepperButton:hover { background: #FAEBDE; color: #211A12; }
QPushButton#StepperButton:disabled { color: #B8A99D; }
QPushButton#BtnPrimary {
    background: #543825; color: #FFFFFF; border: none; border-radius: 8px;
    padding: 8px 20px; font-size: 14px; font-weight: 500;
}
QPushButton#BtnPrimary:hover { background: #6E4F3A; }
QPushButton#BtnSecondary {
    background: #FFFFFF; color: #211A12; border: 1px solid #D4C3BB;
    border-radius: 8px; padding: 8px 16px; font-size: 14px; font-weight: 500;
}
QPushButton#BtnSecondary:hover { background: #FFF1E5; }
QPushButton#BtnTertiary {
    background: transparent; color: #50453E; border: none; border-radius: 8px;
    padding: 8px 12px; font-size: 14px; font-weight: 500;
}
QPushButton#BtnTertiary:hover { background: #FAEBDE; color: #211A12; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
"""


class StepperControl(QWidget):
    """A bordered −/+ stepper around a button-less QSpinBox."""

    def __init__(
        self,
        *,
        minimum: int,
        maximum: int,
        step: int,
        suffix: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Stepper")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.minus_button = QPushButton("−")
        self.minus_button.setObjectName("StepperButton")
        self.spin = QSpinBox()
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setSuffix(suffix)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.plus_button = QPushButton("+")
        self.plus_button.setObjectName("StepperButton")
        layout.addWidget(self.minus_button)
        layout.addWidget(self.spin)
        layout.addWidget(self.plus_button)
        self.minus_button.clicked.connect(self.spin.stepDown)
        self.plus_button.clicked.connect(self.spin.stepUp)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, value: int) -> None:  # noqa: N802 - Qt-style API
        self.spin.setValue(value)

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self.spin.setEnabled(enabled)
        self.minus_button.setEnabled(enabled)
        self.plus_button.setEnabled(enabled)


def _divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    return line


def _card(title: str, subtitle: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("SettingsCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(14)
    header = QHBoxLayout()
    title_label = QLabel(title)
    title_label.setObjectName("CardTitle")
    subtitle_label = QLabel(subtitle)
    subtitle_label.setObjectName("CardSubtitle")
    header.addWidget(title_label)
    header.addStretch(1)
    header.addWidget(subtitle_label)
    layout.addLayout(header)
    layout.addWidget(_divider())
    return card, layout


def _row(label_text: str, hint_text: str, control: QWidget, badge: str = "") -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(16)
    left = QVBoxLayout()
    left.setSpacing(3)
    title_row = QHBoxLayout()
    label = QLabel(label_text)
    label.setObjectName("FieldLabel")
    title_row.addWidget(label)
    if badge:
        badge_label = QLabel(badge)
        badge_label.setObjectName("CinnabarBadge")
        title_row.addWidget(badge_label)
    title_row.addStretch(1)
    hint = QLabel(hint_text)
    hint.setObjectName("FieldHint")
    hint.setWordWrap(True)
    left.addLayout(title_row)
    left.addWidget(hint)
    row.addLayout(left, 1)
    row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class SettingsWindow(QDialog):
    """Modal paper-style settings dialog for editing Config."""

    def __init__(
        self,
        config: Config,
        config_store: ConfigStore,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._store = config_store
        self.setObjectName("ShiyanSettingsDialog")
        self.setWindowTitle("拾言设置")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(680, 560)
        self.resize(760, 840)
        self.setModal(True)
        self.setStyleSheet(_QSS)
        self._build_ui()
        self._load_from_config()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 14, 24, 14)
        header_layout.addWidget(SvgLogoWidget(28))
        title = QLabel("拾言设置")
        title.setObjectName("HeaderTitle")
        subtitle = QLabel("Scripta")
        subtitle.setObjectName("HeaderSub")
        self._offline_badge = QLabel("● 离线模式")
        self._offline_badge.setObjectName("CinnabarBadge")
        header_layout.addWidget(title)
        header_layout.addSpacing(8)
        header_layout.addWidget(subtitle)
        header_layout.addStretch(1)
        header_layout.addWidget(self._offline_badge)
        root.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(24, 20, 24, 20)
        body_layout.setSpacing(16)

        recording_card, recording_layout = _card("录音与快捷键", "热键触发与单次时长上限")
        self._hotkey_combo = QComboBox()
        self._hotkey_combo.setMinimumWidth(250)
        for name, info in list_hotkeys():
            self._hotkey_combo.addItem(f"{info.display_name} ({name})", name)
        recording_layout.addLayout(
            _row(
                "录音快捷键", "部分键盘没有右 Ctrl，可选择左 Ctrl 或 Caps Lock", self._hotkey_combo
            )
        )
        recording_layout.addWidget(_divider())
        self._audio_duration = StepperControl(minimum=10, maximum=3600, step=30, suffix=" 秒")
        recording_layout.addLayout(
            _row("单次录音上限", "达到上限后自动结束并开始转写", self._audio_duration)
        )
        body_layout.addWidget(recording_card)

        queue_card, queue_layout = _card("任务调度", "控制并发队列深度")
        self._queue_spin = StepperControl(minimum=1, maximum=20, step=1, suffix=" 个任务")
        queue_layout.addLayout(
            _row(
                "最大未完成任务数",
                "超出上限时暂停接收新录音，避免本地内存占用过高",
                self._queue_spin,
            )
        )
        body_layout.addWidget(queue_card)

        history_card, history_layout = _card("历史记录与隐私", "本地留存与网络隔离策略")
        self._history_switch = ToggleSwitch()
        self._history_switch.setAccessibleName("启用历史记录")
        history_layout.addLayout(
            _row("启用历史记录", "在本地保存近期转写文本，便于随时回溯复制", self._history_switch)
        )
        self._history_retention = StepperControl(
            minimum=0, maximum=365, step=1, suffix=" 天 (0=永久)"
        )
        self._retention_row = QWidget()
        retention_layout = _row(
            "历史保留天数", "设为 0 表示永久保留，超过天数后自动清理", self._history_retention
        )
        retention_layout.setContentsMargins(12, 0, 0, 0)
        self._retention_row.setLayout(retention_layout)
        history_layout.addWidget(self._retention_row)
        history_layout.addWidget(_divider())
        self._offline_switch = ToggleSwitch()
        self._offline_switch.setAccessibleName("严格离线模式")
        history_layout.addLayout(
            _row(
                "严格离线模式",
                "禁用所有云端请求，语音识别与后处理完全在本地运行",
                self._offline_switch,
                badge="隐私优先",
            )
        )
        body_layout.addWidget(history_card)
        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, stretch=1)

        footer = QWidget()
        footer.setObjectName("FooterBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(24, 14, 24, 14)
        self._reset_button = QPushButton("↻ 恢复默认")
        self._reset_button.setObjectName("BtnTertiary")
        self._cancel_button = QPushButton("取消")
        self._cancel_button.setObjectName("BtnSecondary")
        self._save_button = QPushButton("保存")
        self._save_button.setObjectName("BtnPrimary")
        self._save_button.setDefault(True)
        footer_layout.addWidget(self._reset_button)
        footer_layout.addStretch(1)
        footer_layout.addWidget(self._cancel_button)
        footer_layout.addSpacing(8)
        footer_layout.addWidget(self._save_button)
        root.addWidget(footer)

        self._history_switch.toggled.connect(self._on_history_toggled)
        self._offline_switch.toggled.connect(self._offline_badge.setVisible)
        self._reset_button.clicked.connect(self._on_reset)
        self._cancel_button.clicked.connect(self.reject)
        self._save_button.clicked.connect(self._on_save)

    def _load_from_config(self) -> None:
        for i in range(self._hotkey_combo.count()):
            if self._hotkey_combo.itemData(i) == self._config.hotkey:
                self._hotkey_combo.setCurrentIndex(i)
                break
        self._queue_spin.setValue(self._config.queue_max_unfinished)
        self._audio_duration.setValue(int(self._config.audio_max_duration_seconds))
        self._history_switch.setChecked(self._config.history_enabled)
        self._history_retention.setValue(self._config.history_retention_days)
        self._offline_switch.setChecked(self._config.strict_offline)
        self._on_history_toggled(self._config.history_enabled)
        self._offline_badge.setVisible(self._config.strict_offline)

    def _on_history_toggled(self, checked: bool) -> None:
        self._retention_row.setEnabled(checked)
        self._history_retention.setEnabled(checked)

    def _collect_config(self) -> Config:
        return Config(
            hotkey=self._hotkey_combo.currentData(),
            queue_max_unfinished=self._queue_spin.value(),
            audio_max_duration_seconds=float(self._audio_duration.value()),
            history_enabled=self._history_switch.isChecked(),
            history_retention_days=self._history_retention.value(),
            strict_offline=self._offline_switch.isChecked(),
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
        config = self._collect_config()
        errors = config.validate()
        if errors:
            QMessageBox.warning(self, "配置无效", "\n".join(errors))
            return
        try:
            self._store.save(config)
            self._config = config
            _logger.info("Config saved via settings window")
            self.accept()
        except Exception as exc:
            _logger.exception("Config save failed")
            QMessageBox.critical(self, "保存失败", str(exc))

    def _on_reset(self) -> None:
        reply = QMessageBox.question(self, "恢复默认", "确定要恢复所有设置为默认值吗？")
        if reply != QMessageBox.StandardButton.Yes:
            return
        # Only reset the form. The file changes only when the user clicks Save.
        self._config = Config()
        self._load_from_config()
