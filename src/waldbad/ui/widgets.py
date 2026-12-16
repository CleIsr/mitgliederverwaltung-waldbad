"""Wiederverwendbare Bausteine der Oberfläche."""

from __future__ import annotations

import functools
import traceback
from datetime import date
from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QWidget,
)
from PySide6.QtCore import QRegularExpression

from ..core.session import ReadOnlyError, SessionError
from ..services import util

SORT_ROLE = Qt.ItemDataRole.UserRole + 1


# ------------------------------------------------------------------ Meldungen


def info(parent, text: str, titel: str = "Hinweis") -> None:
    QMessageBox.information(parent, titel, text)


def warn(parent, text: str, titel: str = "Achtung") -> None:
    QMessageBox.warning(parent, titel, text)


def fehler(parent, text: str, titel: str = "Fehler") -> None:
    QMessageBox.critical(parent, titel, text)


def frage(parent, text: str, titel: str = "Bitte bestätigen") -> bool:
    return (
        QMessageBox.question(parent, titel, text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        == QMessageBox.StandardButton.Yes
    )


def guarded(func: Callable) -> Callable:
    """Fängt erwartbare Fehler ab und zeigt sie als Meldung statt abzustürzen."""

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            return func(self, *args, **kwargs)
        except ReadOnlyError:
            warn(self, "Die Datei ist schreibgeschützt geöffnet. Änderungen sind nicht möglich.")
        except (ValueError, SessionError, KeyError) as exc:
            warn(self, str(exc))
        except OSError as exc:
            fehler(self, f"Datei konnte nicht gelesen oder geschrieben werden:\n{exc}")
        except Exception as exc:  # noqa: BLE001 - letzte Sicherung gegen Abstürze
            traceback.print_exc()
            fehler(self, f"Unerwarteter Fehler: {exc}")
        return None

    return wrapper


# ------------------------------------------------------------------ Eingabefelder


class DateEdit(QLineEdit):
    """Datumseingabe im Format TT.MM.JJJJ, darf leer sein."""

    def __init__(self, parent=None, value: date | None = None):
        super().__init__(parent)
        self.setPlaceholderText("TT.MM.JJJJ")
        self.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"^(\d{0,2}\.?\d{0,2}\.?\d{0,4})?$"), self)
        )
        self.setMaximumWidth(120)
        self.set_date(value)

    def set_date(self, value: date | None) -> None:
        self.setText(util.de(value) if value else "")

    def date(self) -> date | None:
        text = self.text().strip()
        if not text:
            return None
        if len(text) == 8 and text.isdigit():
            text = f"{text[:2]}.{text[2:4]}.{text[4:]}"
        return util.parse_date(text)


class MoneyEdit(QLineEdit):
    def __init__(self, parent=None, cent: int | None = None):
        super().__init__(parent)
        self.setPlaceholderText("0,00")
        self.setMaximumWidth(120)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        if cent is not None:
            self.set_cent(cent)

    def set_cent(self, cent: int) -> None:
        self.setText(util.cent_to_str(cent, with_symbol=False))

    def cent(self) -> int:
        return util.str_to_cent(self.text() or "0")


class IdCombo(QComboBox):
    """Auswahlliste mit IDs; optional mit leerem Eintrag."""

    def __init__(self, items: list[tuple[Any, str]] | None = None, leer: str | None = "", parent=None):
        super().__init__(parent)
        self._leer = leer
        self.set_items(items or [])

    def set_items(self, items: list[tuple[Any, str]]) -> None:
        current = self.current_id()
        self.blockSignals(True)
        self.clear()
        if self._leer is not None:
            self.addItem(self._leer, None)
        for key, text in items:
            self.addItem(text, key)
        self.blockSignals(False)
        self.set_current_id(current)

    def current_id(self):
        return self.currentData()

    def set_current_id(self, key) -> None:
        idx = self.findData(key)
        self.setCurrentIndex(idx if idx >= 0 else 0)


# ------------------------------------------------------------------ Tabellen


class Cell:
    """Tabellenzelle mit Anzeigetext und Sortierschlüssel."""

    __slots__ = ("text", "sort", "align_right")

    def __init__(self, text: str, sort: Any = None, align_right: bool = False):
        self.text = text
        self.sort = text.lower() if sort is None and isinstance(text, str) else sort
        self.align_right = align_right


def date_cell(d: date | None) -> Cell:
    return Cell(util.de(d), d.toordinal() if d else 0)


def money_cell(cent: int | None) -> Cell:
    return Cell(util.cent_to_str(cent), cent or 0, align_right=True)


def num_cell(value: float | int, text: str | None = None) -> Cell:
    return Cell(text if text is not None else f"{value:g}".replace(".", ","), value, align_right=True)


class RowModel(QAbstractTableModel):
    def __init__(self, headers: list[str], parent=None):
        super().__init__(parent)
        self.headers = headers
        self.rows: list[list[Cell]] = []
        self.keys: list[Any] = []

    def set_rows(self, rows: list[tuple[Any, list[Cell | str]]]) -> None:
        self.beginResetModel()
        self.keys = [k for k, _ in rows]
        self.rows = [[c if isinstance(c, Cell) else Cell(str(c)) for c in cells] for _, cells in rows]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        cell = self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return cell.text
        if role == SORT_ROLE:
            return cell.sort
        if role == Qt.ItemDataRole.TextAlignmentRole and cell.align_right:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.UserRole:
            return self.keys[index.row()]
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return None


class DataTable(QTableView):
    activated_key = Signal(object)

    def __init__(self, headers: list[str], parent=None, multi: bool = False):
        super().__init__(parent)
        self.model_ = RowModel(headers, self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model_)
        self.proxy.setSortRole(SORT_ROLE)
        self.setModel(self.proxy)
        self.setSortingEnabled(True)
        self.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection if multi else QAbstractItemView.SelectionMode.SingleSelection
        )
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(26)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.doubleClicked.connect(self._on_double)

    def set_rows(self, rows) -> None:
        sort_col = self.horizontalHeader().sortIndicatorSection()
        sort_order = self.horizontalHeader().sortIndicatorOrder()
        self.model_.set_rows(rows)
        self.resizeColumnsToContents()
        for c in range(self.model_.columnCount() - 1):
            if self.columnWidth(c) > 320:
                self.setColumnWidth(c, 320)
        if sort_col >= 0 and sort_col < self.model_.columnCount() and self.isSortingEnabled():
            self.sortByColumn(sort_col, sort_order)

    def _on_double(self, index) -> None:
        self.activated_key.emit(self.proxy.data(index, Qt.ItemDataRole.UserRole))

    def selected_keys(self) -> list[Any]:
        rows = sorted({i.row() for i in self.selectionModel().selectedRows()})
        return [self.proxy.data(self.proxy.index(r, 0), Qt.ItemDataRole.UserRole) for r in rows]

    def selected_key(self) -> Any:
        keys = self.selected_keys()
        return keys[0] if keys else None

    def all_keys(self) -> list[Any]:
        return [self.proxy.data(self.proxy.index(r, 0), Qt.ItemDataRole.UserRole) for r in range(self.proxy.rowCount())]


def button_row(*buttons: QPushButton | QWidget, stretch_first: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    if stretch_first:
        lay.addStretch(1)
    for b in buttons:
        lay.addWidget(b)
    if not stretch_first:
        lay.addStretch(1)
    return lay


def heading(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("heading")
    return lbl
