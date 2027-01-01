"""History management and performance panel."""

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shiyan.core.models import JobState
from shiyan.storage.history import HistoryStore
from shiyan.ui.icons import app_icon

_logger = logging.getLogger(__name__)

_STATUS_COLORS = {
    JobState.SUCCEEDED.value: "#4caf50",
    JobState.WAITING_FOR_USER.value: "#ff9800",
    JobState.FAILED.value: "#f44336",
    JobState.NO_SPEECH.value: "#9e9e9e",
    JobState.TRANSCRIBING.value: "#2196f3",
    JobState.RECORDED.value: "#2196f3",
}


class HistoryPanel(QWidget):
    """Window for browsing, searching, copying and pruning dictation history."""

    def __init__(self, history: HistoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history = history
        self.setWindowTitle("拾言 · 历史管理")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(720, 480)
        self.setStyleSheet("""
            QWidget { font-size: 13px; }
            QLineEdit { padding: 4px; }
            QPushButton { padding: 4px 12px; }
            QTableWidget::item { padding: 4px; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Toolbar
        toolbar = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索文本、应用或错误...")
        self._search.returnPressed.connect(self._refresh)
        toolbar.addWidget(self._search, stretch=1)

        btn_search = QPushButton("搜索")
        btn_search.clicked.connect(self._refresh)
        toolbar.addWidget(btn_search)

        btn_refresh = QPushButton("刷新")
        btn_refresh.clicked.connect(self._refresh)
        toolbar.addWidget(btn_refresh)

        btn_prune = QPushButton("清理 7 天前记录")
        btn_prune.clicked.connect(self._prune_old)
        toolbar.addWidget(btn_prune)

        btn_clear = QPushButton("清空全部")
        btn_clear.clicked.connect(self._clear_all)
        toolbar.addWidget(btn_clear)

        layout.addLayout(toolbar)

        # Table
        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["#", "时间", "应用", "状态", "文本", "STT(ms)", "E2E(ms)"]
        )
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setStretchLastSection(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

        # Stats bar
        self._stats_label = QLabel("加载中...")
        layout.addWidget(self._stats_label)

        self._refresh()

    # ---- Actions ----

    def _refresh(self) -> None:
        query = self._search.text().strip()
        try:
            if query:
                rows = self._history.search_jobs(query, limit=500)
            else:
                rows = self._history.list_jobs(limit=500)
        except Exception as exc:
            _logger.exception("History refresh failed")
            self._stats_label.setText(f"刷新失败：{exc}")
            return

        self._table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            self._table.setItem(i, 0, QTableWidgetItem(str(row.get("sequence", ""))))
            updated = row.get("updated_at", "")
            self._table.setItem(i, 1, QTableWidgetItem(str(updated)[:19] if updated else ""))
            self._table.setItem(i, 2, QTableWidgetItem(str(row.get("app_process", ""))))

            status = str(row.get("status", ""))
            status_item = QTableWidgetItem(status)
            status_item.setForeground(Qt.GlobalColor.white)
            status_item.setBackground(Qt.GlobalColor.darkGray)
            self._table.setItem(i, 3, status_item)

            text = str(row.get("enhanced_text") or row.get("raw_text") or "")
            self._table.setItem(i, 4, QTableWidgetItem(text[:120]))

            stt = row.get("stt_latency_ms")
            self._table.setItem(i, 5, QTableWidgetItem(str(stt) if stt is not None else "—"))

            e2e = row.get("end_to_end_latency_ms")
            self._table.setItem(i, 6, QTableWidgetItem(str(e2e) if e2e is not None else "—"))

            # Store job_id in first column for retrieval
            self._table.item(i, 0).setData(Qt.ItemDataRole.UserRole, row.get("id"))

        self._update_stats()

    def _update_stats(self) -> None:
        try:
            storage = self._history.get_storage_stats()
            latency = self._history.get_latency_stats(days=7)
        except Exception as exc:
            _logger.exception("Stats query failed")
            self._stats_label.setText(f"统计失败：{exc}")
            return

        parts = [
            f"总计 {storage['total']} 条",
            f"成功 {storage['succeeded']} / 失败 {storage['failed']} / 等待 {storage['waiting_user']}",
        ]
        if latency["sample_count"]:
            parts.append(
                f"STT P50={latency['stt_p50']}ms P95={latency['stt_p95']}ms  "
                f"E2E P50={latency['e2e_p50']}ms P95={latency['e2e_p95']}ms  "
                f"样本={latency['sample_count']}"
            )
        else:
            parts.append("延迟统计：样本不足")
        self._stats_label.setText("  |  ".join(parts))

    def _prune_old(self) -> None:
        reply = QMessageBox.question(
            self,
            "确认清理",
            "删除 7 天前的已完成的记录？此操作不可恢复。",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            count = self._history.prune_old_jobs(days=7)
            QMessageBox.information(self, "清理完成", f"已删除 {count} 条记录")
            self._refresh()
        except Exception as exc:
            _logger.exception("Prune failed")
            QMessageBox.critical(self, "错误", f"清理失败：{exc}")

    def _clear_all(self) -> None:
        reply = QMessageBox.warning(
            self,
            "确认清空",
            "删除全部历史记录？此操作不可恢复。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            rows = self._history.list_jobs(limit=10000)
            count = 0
            for row in rows:
                if self._history.delete_job(row["id"]):
                    count += 1
            QMessageBox.information(self, "清空完成", f"已删除 {count} 条记录")
            self._refresh()
        except Exception as exc:
            _logger.exception("Clear all failed")
            QMessageBox.critical(self, "错误", f"清空失败：{exc}")

    def _show_context_menu(self, position: object) -> None:
        index = self._table.indexAt(position)
        if not index.isValid():
            return
        row = index.row()
        job_id = self._table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        raw = self._table.item(row, 4).text()

        menu = QMenu(self)
        act_copy = QAction("复制文本", self)
        act_copy.triggered.connect(lambda: self._copy_text(raw))
        menu.addAction(act_copy)

        act_delete = QAction("删除记录", self)
        act_delete.triggered.connect(lambda: self._delete_record(job_id))
        menu.addAction(act_delete)

        menu.exec(self._table.viewport().mapToGlobal(position))

    def _copy_text(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)

    def _delete_record(self, job_id: str) -> None:
        from uuid import UUID

        try:
            self._history.delete_job(UUID(job_id))
            self._refresh()
        except Exception as exc:
            _logger.exception("Delete record failed")
            QMessageBox.critical(self, "错误", f"删除失败：{exc}")
