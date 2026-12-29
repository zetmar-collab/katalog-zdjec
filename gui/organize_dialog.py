from pathlib import Path

from PyQt5.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)


class OrganizeDialog(QDialog):
    """Podgląd „skąd → dokąd” przed przeniesieniem plików."""

    def __init__(self, moves, root, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Porządkowanie zdjęć — podgląd")
        self.resize(720, 460)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            f"Zostanie przeniesionych plików: <b>{len(moves)}</b>. "
            "Operację można cofnąć (Ctrl+Z)."))

        tree = QTreeWidget()
        tree.setRootIsDecorated(False)
        tree.setHeaderLabels(["Skąd", "Dokąd"])
        tree.setColumnWidth(0, 340)
        for src, dst in moves:
            QTreeWidgetItem(tree, [str(Path(src).relative_to(root)),
                                   str(Path(dst).relative_to(root))])
        layout.addWidget(tree)

        buttons = QDialogButtonBox()
        buttons.addButton("Przenieś", QDialogButtonBox.AcceptRole)
        buttons.addButton("Anuluj", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
