from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QGroupBox, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QVBoxLayout
)

import db
from ui.theme import make_button, make_label


def ask_new_password(parent, who):
    pw, ok = QInputDialog.getText(
        parent, "Set Password",
        f"New password for {who} (min {db.MIN_PASSWORD_LEN} characters):",
        QLineEdit.EchoMode.Password,
    )
    if not ok:
        return None
    pw2, ok = QInputDialog.getText(parent, "Confirm Password", "Confirm password:", QLineEdit.EchoMode.Password)
    if not ok:
        return None
    if pw != pw2:
        QMessageBox.warning(parent, "Password", "Passwords do not match.")
        return None
    return pw


class RegisterDialog(QDialog):
    """Customer self-registration."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TargetBites — Create Account")
        self.resize(380, 250)
        self.new_email = None

        f = QFormLayout(self)
        f.setSpacing(10)
        self.name, self.email, self.phone = QLineEdit(), QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for e in (self.pw, self.pw2):
            e.setEchoMode(QLineEdit.EchoMode.Password)

        f.addRow("Full Name:", self.name)
        f.addRow("Email:", self.email)
        f.addRow("Phone:", self.phone)
        f.addRow(f"Password (min {db.MIN_PASSWORD_LEN}):", self.pw)
        f.addRow("Confirm Password:", self.pw2)
        f.addRow(make_button("Create Account", self.submit))

    def submit(self):
        if self.pw.text() != self.pw2.text():
            QMessageBox.warning(self, "Sign Up", "Passwords do not match.")
            return
        conn = db.connect()
        try:
            cid = db.register_customer(conn, self.name.text(), self.email.text(), self.phone.text(), self.pw.text())
        except ValueError as e:
            QMessageBox.warning(self, "Sign Up", str(e))
            return
        finally:
            conn.close()
        self.new_email = self.email.text().strip().lower()
        QMessageBox.information(self, "Welcome", f"Account created! Your Customer ID is {cid}.")
        self.accept()


class FirstRunSetupDialog(QDialog):
    """Shown once until a Restaurant Manager login exists."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TargetBites — First-Time Setup")
        self.resize(400, 260)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        info = make_label("Create the initial Restaurant Manager account to get started.", role="muted")
        info.setWordWrap(True)
        lay.addWidget(info)

        f = QFormLayout()
        f.setSpacing(8)
        self.name, self.email = QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for e in (self.pw, self.pw2):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        f.addRow("Full Name:", self.name)
        f.addRow("Email:", self.email)
        f.addRow(f"Password (min {db.MIN_PASSWORD_LEN}):", self.pw)
        f.addRow("Confirm Password:", self.pw2)
        lay.addLayout(f)
        lay.addWidget(make_button("Create Manager Account", self.submit))

    def submit(self):
        if self.pw.text() != self.pw2.text():
            QMessageBox.warning(self, "Setup", "Passwords do not match.")
            return
        conn = db.connect()
        try:
            eid = db.create_employee(conn, self.name.text(), self.email.text(), "Manager", self.pw.text())
        except ValueError as e:
            QMessageBox.warning(self, "Setup", str(e))
            return
        finally:
            conn.close()
        QMessageBox.information(self, "Setup Complete", f"Manager account {eid} created. You can now sign in.")
        self.accept()


class StaffDialog(QDialog):
    """Manager dialog to add a staff member."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Add Staff Member")
        self.resize(360, 220)

        f = QFormLayout(self)
        f.setSpacing(10)
        self.name, self.email = QLineEdit(), QLineEdit()
        self.role = QComboBox()
        self.role.addItems(list(db.ACCESS_ROLE))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("Optional — can be set later")

        f.addRow("Full Name:", self.name)
        f.addRow("Email:", self.email)
        f.addRow("Role:", self.role)
        f.addRow("Initial Password:", self.pw)
        f.addRow(make_button("Add Staff", self.submit))

    def submit(self):
        conn = db.connect()
        try:
            db.create_employee(conn, self.name.text(), self.email.text(), self.role.currentText(), self.pw.text() or None)
        except ValueError as e:
            QMessageBox.warning(self, "Add Staff", str(e))
            return
        finally:
            conn.close()
        self.accept()


class LoginDialog(QDialog):
    """Simple role-based Sign In dialog."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TargetBites — Sign In")
        self.resize(410, 290)
        self.user_session = None

        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        title = make_label("TargetBites", role="title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle = make_label("Restaurant Ordering & Arcade Rewards", role="muted")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(subtitle)

        box = QGroupBox("Sign In")
        f = QFormLayout(box)
        f.setSpacing(10)
        self.role = QComboBox()
        self.role.addItems(["Customer", "Cashier", "Chef", "Restaurant Manager"])
        self.ident = QLineEdit()
        self.ident.setPlaceholderText("User ID or email")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.returnPressed.connect(self.try_login)

        f.addRow("Role:", self.role)
        f.addRow("ID or Email:", self.ident)
        f.addRow("Password:", self.pw)
        f.addRow(make_button("Sign In", self.try_login))
        lay.addWidget(box)

        lay.addWidget(make_button("New customer? Create an account", self.sign_up, variant="secondary"))

    def sign_up(self):
        dlg = RegisterDialog()
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.role.setCurrentText("Customer")
            self.ident.setText(dlg.new_email)
            self.pw.clear()
            self.pw.setFocus()

    def try_login(self):
        user = db.authenticate(self.role.currentText(), self.ident.text(), self.pw.text())
        if not user:
            QMessageBox.warning(self, "Sign In Failed", "Invalid ID/email or password for this role.")
            self.pw.clear()
            return
        self.user_session = user
        self.accept()
