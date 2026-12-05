"""Dark glassmorphic Qt theme for Magi Windows UI."""

MAGI_STYLESHEET = """
QWidget#MagiRoot {
    background-color: rgba(15, 20, 30, 240);
    border: 1px solid rgba(56, 189, 248, 95);
    border-radius: 16px;
    color: #F8FAFC;
    font-family: "Segoe UI", "Tahoma", sans-serif;
}

QWidget#DashboardRoot {
    background-color: #0F141E;
    color: #F8FAFC;
    font-family: "Segoe UI", "Tahoma", sans-serif;
}

QLabel {
    color: #E2E8F0;
}

QLabel#TitleLabel {
    color: #F8FAFC;
    font-size: 15px;
    font-weight: 700;
}

QLabel#StatusBadge {
    color: #94A3B8;
    font-size: 12px;
    padding: 2px 8px;
    background-color: rgba(30, 41, 59, 190);
    border-radius: 8px;
}

QLineEdit#CommandInput {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 10px 14px;
    color: #F8FAFC;
    font-size: 14px;
}

QLineEdit#CommandInput:focus {
    border: 1px solid #38BDF8;
}

QPushButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #283548;
    border-color: #38BDF8;
}

QPushButton#PrimaryBtn {
    background-color: #0284C7;
    border-color: #38BDF8;
    color: #FFFFFF;
}

QPushButton#PrimaryBtn:hover {
    background-color: #0369A1;
}

QPushButton#DangerBtn {
    background-color: rgba(185, 28, 28, 210);
    border-color: #EF4444;
    color: #FFFFFF;
}

QPushButton#DangerBtn:hover {
    background-color: #DC2626;
}

QPushButton#MicActiveBtn {
    background-color: #DC2626;
    border-color: #FCA5A5;
    color: #FFFFFF;
}

QFrame#ConfirmCard {
    background-color: rgba(120, 53, 15, 220);
    border: 1px solid #F59E0B;
    border-radius: 12px;
    padding: 8px;
}

QTextEdit, QPlainTextEdit, QTableWidget, QListWidget {
    background-color: #111827;
    color: #E2E8F0;
    border: 1px solid #1F2937;
    border-radius: 10px;
    padding: 6px;
}

QTabWidget::pane {
    border: 1px solid #1E293B;
    border-radius: 8px;
    background-color: #0F141E;
}

QTabBar::tab {
    background-color: #1E293B;
    color: #94A3B8;
    padding: 8px 16px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #0284C7;
    color: #FFFFFF;
}

QComboBox, QSpinBox, QLineEdit {
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 8px;
}
"""
