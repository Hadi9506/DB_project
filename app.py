import sys

from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QMainWindow,
    QMessageBox, QTabWidget, QVBoxLayout, QWidget
)

import db
from ui.auth import FirstRunSetupDialog, LoginDialog
from ui.cashier import CashierOrdersTab, CashierPOSTab
from ui.chef import ChefKitchenTab
from ui.customer import CustomerGameTab, CustomerOrdersTab, CustomerOrderTab
from ui.manager import (
    KitchenTab, ManagerGameDealsTab, ManagerOrdersTab, MenuTab, UsersTab
)
from ui.theme import STYLE, make_button, make_label

_WINDOWS = []


class MainWindow(QMainWindow):
    def __init__(self, user_session):
        super().__init__()
        self.user_session = user_session
        role = user_session["role"]
        self.setWindowTitle(f"TargetBites — {role}: {user_session['name']}")
        self.resize(1160, 780)

        root = QWidget()
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(12, 10, 12, 12)
        root_lay.setSpacing(10)

        # Clean top header bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        tl = QHBoxLayout(top_bar)
        tl.setContentsMargins(14, 8, 14, 8)
        tl.addWidget(make_label("TargetBites", role="title"))
        tl.addSpacing(12)
        tl.addWidget(make_label(f"{role}: {user_session['name']} ({user_session['id']})", role="muted"))
        tl.addStretch()
        tl.addWidget(make_button("Refresh", self.refresh_all, variant="secondary"))
        if role == "Restaurant Manager":
            tl.addWidget(make_button("Reset Demo Data", self.reset, variant="danger"))
        tl.addWidget(make_button("Switch User", self.switch_user, variant="secondary"))
        root_lay.addWidget(top_bar)

        # Role-based tabs
        self.tabs = QTabWidget()
        self.active_screens = []

        if role == "Customer":
            self.active_screens = [
                CustomerOrderTab(user_session["id"], self.refresh_all),
                CustomerOrdersTab(user_session["id"]),
                CustomerGameTab(user_session["id"], self.refresh_all),
            ]
            names = ["Order Food", "My Orders", "Game & Rewards"]
        elif role == "Cashier":
            self.active_screens = [
                CashierOrdersTab(self.refresh_all),
                CashierPOSTab(user_session, self.refresh_all),
            ]
            names = ["Orders", "Counter POS"]
        elif role == "Chef":
            self.active_screens = [ChefKitchenTab()]
            names = ["Kitchen"]
        else:
            self.active_screens = [
                KitchenTab(),
                MenuTab(self.refresh_all),
                ManagerOrdersTab(),
                ManagerGameDealsTab(self.refresh_all),
                UsersTab(user_session["id"]),
            ]
            names = ["Kitchen & Stock", "Menu", "Orders", "Game & Deals", "Users & Staff"]

        for screen, label in zip(self.active_screens, names):
            self.tabs.addTab(screen, label)

        self.tabs.currentChanged.connect(lambda _: self.tabs.currentWidget().refresh())
        root_lay.addWidget(self.tabs, 1)
        self.setCentralWidget(root)

        self.refresh_all()

    def refresh_all(self):
        for w in self.active_screens:
            w.refresh()

    def switch_user(self):
        dlg = LoginDialog()
        if dlg.exec() == LoginDialog.DialogCode.Accepted and dlg.user_session:
            win = MainWindow(dlg.user_session)
            _WINDOWS.clear()
            _WINDOWS.append(win)
            win.show()
            self.close()

    def reset(self):
        if QMessageBox.question(
            self, "Reset Demo Data",
            "Rebuild the database with fresh demo data?\nThis also deletes all added accounts and logins.",
        ) == QMessageBox.StandardButton.Yes:
            db.init_db()
            self.close()
            launch_session()


def launch_session():
    """First-run manager setup (if needed) -> login -> role-specific window."""
    if db.needs_first_run_setup():
        if FirstRunSetupDialog().exec() != FirstRunSetupDialog.DialogCode.Accepted:
            return
    login = LoginDialog()
    if login.exec() == LoginDialog.DialogCode.Accepted and login.user_session:
        win = MainWindow(login.user_session)
        _WINDOWS.clear()
        _WINDOWS.append(win)
        win.show()


def main():
    db.ensure_db()
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    launch_session()
    if _WINDOWS:
        sys.exit(app.exec())


if __name__ == "__main__":
    main()
