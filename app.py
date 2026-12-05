import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QInputDialog, QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget
)

import db

STYLE = """
QWidget { background:#14161f; color:#e6e8f0; font-size:13px; }
QTabBar::tab { background:#1e2130; padding:8px 18px; margin-right:2px; border-top-left-radius:6px; border-top-right-radius:6px; }
QTabBar::tab:selected { background:#ff4d6d; color:white; font-weight:bold; }
QGroupBox { border:1px solid #2c3046; border-radius:8px; margin-top:12px; padding-top:10px; font-weight:bold; }
QGroupBox::title { subcontrol-origin:margin; left:10px; color:#ff8fa3; }
QTableWidget { background:#191c28; gridline-color:#2c3046; alternate-background-color:#1e2130; }
QHeaderView::section { background:#262a3d; padding:5px; border:none; font-weight:bold; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background:#1e2130; border:1px solid #2c3046; border-radius:4px; padding:3px; }
QPushButton { background:#ff4d6d; color:white; border:none; border-radius:5px; padding:7px 14px; font-weight:bold; }
QPushButton:hover { background:#ff6b87; } QPushButton:disabled { background:#3a3e55; color:#888; }
QProgressBar { border:1px solid #2c3046; border-radius:5px; text-align:center; background:#1e2130; }
QProgressBar::chunk { background:#ff4d6d; border-radius:4px; }
"""

def fill(table, headers, rows, stretch=True):
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            it = QTableWidgetItem("" if val is None else str(val))
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(r, c, it)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    if stretch:
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)


def money(x):
    return f"${x:,.2f}"


def make_cart_line(item, qty, opts, note):
    """Display/preview line. The database re-prices every line at checkout."""
    price = round(item["FiatPrice"] + sum(o["ExtraFiat"] for o in opts), 2)
    pts = int(item["PointPrice"] + sum(o["ExtraPoints"] for o in opts))
    label = " | ".join(p for p in (", ".join(o["OptionName"] for o in opts), note) if p)
    return dict(item_id=item["ItemID"], name=item["ItemName"], qty=qty, price=price, pts=pts, note=note,
                option_ids=sorted(o["OptionID"] for o in opts), label=label)


def cart_add(cart, line):
    for l in cart:
        if l["item_id"] == line["item_id"] and l["option_ids"] == line["option_ids"] and l["note"] == line["note"]:
            l["qty"] += line["qty"]
            return
    cart.append(line)


def ask_new_password(parent, who):
    pw, ok = QInputDialog.getText(parent, "Set Password", f"New password for {who} (min {db.MIN_PASSWORD_LEN} chars):",
                                  QLineEdit.EchoMode.Password)
    if not ok:
        return None
    pw2, ok = QInputDialog.getText(parent, "Set Password", "Confirm password:", QLineEdit.EchoMode.Password)
    if not ok:
        return None
    if pw != pw2:
        QMessageBox.warning(parent, "Password", "Passwords do not match.")
        return None
    return pw


class OptionsPanel(QGroupBox):
    """Builds customisation widgets from ItemOption rows (nothing hardcoded per category)."""
    def __init__(self):
        super().__init__("Customizations")
        self.v = QVBoxLayout(self)
        self.combos, self.checks = [], []
        self.load(None)

    def load(self, item_id):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.combos, self.checks = [], []
        opts = []
        if item_id:
            conn = db.connect()
            opts = [dict(o) for o in db.item_options(conn, item_id)]
            conn.close()
        if not opts:
            lbl = QLabel("Standard item - no customization options.")
            lbl.setStyleSheet("color:#9aa0b8;")
            self.v.addWidget(lbl)
            return
        groups = {}
        for o in opts:
            groups.setdefault((o["GroupName"], o["GroupType"]), []).append(o)
        for (gname, gtype), items in groups.items():
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.addWidget(QLabel(f"{gname}:"))
            if gtype == "Single":
                cb = QComboBox()
                for o in items:
                    extra = f" (+{money(o['ExtraFiat'])} / +{o['ExtraPoints']} pts)" if o["ExtraFiat"] else ""
                    cb.addItem(o["OptionName"] + extra, o)
                default = next((i for i, o in enumerate(items) if o["IsDefault"]), 0)
                cb.setCurrentIndex(default)
                rl.addWidget(cb)
                self.combos.append(cb)
            else:
                for o in items:
                    chk = QCheckBox(f"{o['OptionName']} (+{money(o['ExtraFiat'])})")
                    chk.setProperty("opt", o)
                    rl.addWidget(chk)
                    self.checks.append(chk)
            rl.addStretch()
            self.v.addWidget(row)

    def selected(self):
        return [cb.currentData() for cb in self.combos] + [c.property("opt") for c in self.checks if c.isChecked()]


class ItemOptionsEditor(QGroupBox):
    """Manager: edit customization options (prices) for the selected menu item."""
    def __init__(self):
        super().__init__("Customization Options for Selected Item (ItemOption)")
        self.item_id, self.rows = None, []
        lay = QVBoxLayout(self)
        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select)
        lay.addWidget(self.grid)
        row = QHBoxLayout()
        self.group = QComboBox(); self.group.setEditable(True); self.group.addItems(["Patty Type", "Add-on"])
        self.gtype = QComboBox(); self.gtype.addItems(["Single", "Multi"])
        self.name = QLineEdit(); self.name.setPlaceholderText("Option name")
        self.fiat = QDoubleSpinBox(); self.fiat.setRange(0, 99); self.fiat.setPrefix("+$"); self.fiat.setDecimals(2)
        for w, st in ((QLabel("Group:"), 0), (self.group, 1), (self.gtype, 0), (self.name, 2), (self.fiat, 0)):
            row.addWidget(w, st)
        lay.addLayout(row)
        btns = QHBoxLayout()
        for text, fn in (("Add Option", self.on_add), ("Update Selected", self.on_update),
                         ("Enable / Disable Selected", self.on_toggle)):
            b = QPushButton(text); b.clicked.connect(fn); btns.addWidget(b)
        lay.addLayout(btns)

    def set_item(self, item_id):
        self.item_id = item_id
        self.refresh()

    def refresh(self):
        self.rows = []
        if self.item_id:
            conn = db.connect()
            self.rows = [dict(o) for o in db.item_options(conn, self.item_id, include_inactive=True)]
            conn.close()
        fill(self.grid, ["Group", "Type", "Option", "Extra ($)", "Extra Pts", "Active"],
             [(o["GroupName"], o["GroupType"], o["OptionName"], money(o["ExtraFiat"]), o["ExtraPoints"],
               "Yes" if o["IsActive"] else "No") for o in self.rows])

    def on_select(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            o = self.rows[r]
            self.group.setCurrentText(o["GroupName"]); self.gtype.setCurrentText(o["GroupType"])
            self.name.setText(o["OptionName"]); self.fiat.setValue(o["ExtraFiat"])

    def _run(self, fn):
        if not self.item_id:
            QMessageBox.information(self, "Options", "Select a menu item first."); return
        conn = db.connect()
        try:
            fn(conn)
        except Exception as e:
            QMessageBox.warning(self, "Cannot save", str(e)); return
        finally:
            conn.close()
        self.refresh()

    def on_add(self):
        self._run(lambda c: db.save_option(c, None, self.item_id, self.group.currentText(), self.gtype.currentText(),
                                           self.name.text(), self.fiat.value()))

    def on_update(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            self._run(lambda c: db.save_option(c, self.rows[r]["OptionID"], self.item_id, self.group.currentText(),
                                               self.gtype.currentText(), self.name.text(), self.fiat.value()))

    def on_toggle(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            o = self.rows[r]
            self._run(lambda c: db.set_option_active(c, o["OptionID"], not o["IsActive"]))


# ================================================================== Login / onboarding dialogs
class RegisterDialog(QDialog):
    """Customer self-registration (writes to the Customer table)."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Create Customer Account")
        self.new_email = None
        f = QFormLayout(self)
        self.name, self.email, self.phone = QLineEdit(), QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for e in (self.pw, self.pw2):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        f.addRow("Full name:", self.name); f.addRow("Email:", self.email); f.addRow("Phone:", self.phone)
        f.addRow(f"Password (min {db.MIN_PASSWORD_LEN}):", self.pw); f.addRow("Confirm password:", self.pw2)
        b = QPushButton("Create Account"); b.clicked.connect(self.submit); f.addRow(b)

    def submit(self):
        if self.pw.text() != self.pw2.text():
            QMessageBox.warning(self, "Sign up", "Passwords do not match."); return
        conn = db.connect()
        try:
            cid = db.register_customer(conn, self.name.text(), self.email.text(), self.phone.text(), self.pw.text())
        except ValueError as e:
            QMessageBox.warning(self, "Sign up", str(e)); return
        finally:
            conn.close()
        self.new_email = self.email.text().strip().lower()
        QMessageBox.information(self, "Welcome", f"Account created. Your Customer ID is {cid}.")
        self.accept()


class FirstRunSetupDialog(QDialog):
    """Shown while no Restaurant Manager login exists. Credentials go straight into the database."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TargetBites - First-Time Setup")
        lay = QVBoxLayout(self)
        info = QLabel("No restaurant manager account exists yet.\nCreate it now; it is stored in the database.")
        info.setWordWrap(True)
        lay.addWidget(info)
        f = QFormLayout()
        self.name, self.email = QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for e in (self.pw, self.pw2):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        f.addRow("Full name:", self.name); f.addRow("Email:", self.email)
        f.addRow(f"Password (min {db.MIN_PASSWORD_LEN}):", self.pw); f.addRow("Confirm password:", self.pw2)
        lay.addLayout(f)
        b = QPushButton("Create Manager Account"); b.clicked.connect(self.submit); lay.addWidget(b)

    def submit(self):
        if self.pw.text() != self.pw2.text():
            QMessageBox.warning(self, "Setup", "Passwords do not match."); return
        conn = db.connect()
        try:
            eid = db.create_employee(conn, self.name.text(), self.email.text(), "Manager", self.pw.text())
        except ValueError as e:
            QMessageBox.warning(self, "Setup", str(e)); return
        finally:
            conn.close()
        QMessageBox.information(self, "Setup complete", f"Manager account {eid} created. Log in with this ID or email.")
        self.accept()


class StaffDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Add Staff Account")
        f = QFormLayout(self)
        self.name, self.email = QLineEdit(), QLineEdit()
        self.role = QComboBox(); self.role.addItems(list(db.ACCESS_ROLE))
        self.pw = QLineEdit(); self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("optional - can be set later")
        f.addRow("Full name:", self.name); f.addRow("Email:", self.email)
        f.addRow("Designation:", self.role); f.addRow("Initial password:", self.pw)
        b = QPushButton("Add Staff"); b.clicked.connect(self.submit); f.addRow(b)

    def submit(self):
        conn = db.connect()
        try:
            db.create_employee(conn, self.name.text(), self.email.text(), self.role.currentText(), self.pw.text() or None)
        except ValueError as e:
            QMessageBox.warning(self, "Add staff", str(e)); return
        finally:
            conn.close()
        self.accept()


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TargetBites - Role-Based Login (RBAC)")
        self.resize(440, 300)
        self.user_session = None
        lay = QVBoxLayout(self)
        banner = QLabel("TargetBites — Interactive Arcade Dining System")
        banner.setStyleSheet("font-size:16px; font-weight:bold; color:#ff8fa3; padding:4px 0;")
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(banner)
        box = QGroupBox("Sign In")
        f = QFormLayout(box)
        self.role = QComboBox()
        self.role.addItems(["Customer", "Cashier", "Restaurant Manager"])
        self.ident = QLineEdit()
        self.ident.setPlaceholderText("User ID or email")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.returnPressed.connect(self.try_login)
        f.addRow("Select Role:", self.role)
        f.addRow("User ID / Email:", self.ident)
        f.addRow("Password:", self.pw)
        btn = QPushButton("Login")
        btn.clicked.connect(self.try_login)
        f.addRow(btn)
        lay.addWidget(box)
        signup = QPushButton("New customer? Create an account")
        signup.clicked.connect(self.sign_up)
        lay.addWidget(signup)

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
            QMessageBox.warning(self, "Login Failed", "Invalid ID/email or password for this role.")
            self.pw.clear()
            return
        self.user_session = user
        self.accept()


# ================================================================== CUSTOMER SCREENS
# Customer Screen 1: Game Hub (Own Profile, Own Scores, Own Vouchers)
class CustomerGameHubTab(QWidget):
    def __init__(self, customer_id):
        super().__init__()
        self.customer_id = customer_id
        lay = QVBoxLayout(self)

        top = QGroupBox("My Player Profile (Customer && PlayerTier)")
        tl = QVBoxLayout(top)
        self.profile = QLabel()
        self.profile.setStyleSheet("font-size:15px; font-weight:bold;")
        tl.addWidget(self.profile)
        self.bar = QProgressBar()
        tl.addWidget(self.bar)
        lay.addWidget(top)

        sim = QGroupBox("Target Shooting Mini-Game")
        sl = QHBoxLayout(sim)
        play = QPushButton("Play / Submit Score (game engine coming in next milestone)")
        play.setEnabled(False)
        sl.addWidget(play)
        lay.addWidget(sim)

        g1 = QGroupBox("My Gaming && Reward History")
        l1 = QVBoxLayout(g1)
        self.hist = QTableWidget()
        l1.addWidget(self.hist)
        lay.addWidget(g1, 2)

        g2 = QGroupBox("My Earned Vouchers (CustomerVoucher)")
        l2 = QVBoxLayout(g2)
        self.vch = QTableWidget()
        l2.addWidget(self.vch)
        lay.addWidget(g2, 1)

    def refresh(self):
        conn = db.connect()
        p = db.customer_profile(conn, self.customer_id)
        if not p:
            conn.close()
            return
        self.profile.setText(
            f"{p['FullName']} ({self.customer_id})   |   Rank: {p['TierName']} (Tier {p['TierID']})   |   "
            f"Wallet: {p['CreditWalletBalance']:,} Credits   |   Lifetime: {p['LifetimePoints']:,} pts"
        )
        nt = db.next_tier(conn, p["LifetimePoints"])
        if nt:
            self.bar.setMaximum(nt["MinLifetimePoints"])
            self.bar.setValue(p["LifetimePoints"])
            self.bar.setFormat(f"{p['LifetimePoints']} / {nt['MinLifetimePoints']} pts to {nt['TierName']}")
        else:
            self.bar.setMaximum(1)
            self.bar.setValue(1)
            self.bar.setFormat("Max rank reached")

        fill(
            self.hist,
            ["Session ID", "Date & Time", "Shots / Hit", "Streak", "Points", "Reward Unlocked"],
            [(h["SessionID"], h["PlayedAt"][:16], f"{h['TotalShots']} / {h['TargetsHit']}", h["MaxKillstreak"],
              f"{h['PointsEarned']} pts", h["DealName"] or "None")
             for h in db.session_history(conn, self.customer_id)]
        )
        fill(
            self.vch,
            ["Voucher ID", "Deal", "Type", "Min Rank Required", "Issued", "Expires", "Status"],
            [(v["VoucherID"], v["DealName"], v["DealType"], v["ReqTierName"],
              v["IssuedAt"][:16], v["ExpiresAt"], v["VoucherStatus"])
             for v in db.vouchers(conn, self.customer_id)]
        )
        conn.close()


# Customer Screen 2: Browse Menu & Select Items to Cart
class CustomerMenuBrowseTab(QWidget):
    def __init__(self, shared_cart, on_cart_updated):
        super().__init__()
        self.cart = shared_cart
        self.on_cart_updated = on_cart_updated
        self.items = []

        lay = QVBoxLayout(self)

        # Category Filter Bar
        top_box = QGroupBox("Browse Restaurant Menu (Fast Food && Beverages)")
        tl = QHBoxLayout(top_box)
        tl.addWidget(QLabel("Filter by Category:"))
        self.cat_filter = QComboBox()
        self.cat_filter.addItems(["All Categories"] + db.category_names())
        self.cat_filter.currentTextChanged.connect(self.refresh)
        tl.addWidget(self.cat_filter, 1)
        tl.addStretch(2)
        lay.addWidget(top_box)

        # Menu Catalog Table
        cat_group = QGroupBox("Available Menu Items (Select a row to customize && add to your cart)")
        cgl = QVBoxLayout(cat_group)
        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select_item)
        cgl.addWidget(self.grid)
        lay.addWidget(cat_group, 2)

        # Customization & Add-to-Cart Panel
        cust_group = QGroupBox("Customize Selected Item && Add to Self-Service Cart")
        cl = QVBoxLayout(cust_group)

        self.sel_label = QLabel("Selected Item: None")
        self.sel_label.setStyleSheet("font-size:14px; font-weight:bold; color:#ff8fa3;")
        cl.addWidget(self.sel_label)

        self.opts = OptionsPanel()
        cl.addWidget(self.opts)

        # Quantity, Special Note, and Add Button
        act_row = QHBoxLayout()
        act_row.addWidget(QLabel("Quantity:"))
        self.qty = QSpinBox()
        self.qty.setRange(1, 50)
        act_row.addWidget(self.qty)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Special instructions (optional)")
        act_row.addWidget(self.note, 2)
        self.add_btn = QPushButton("Add Selected Item to Self-Service Cart  ▶")
        self.add_btn.clicked.connect(self.add_to_cart)
        act_row.addWidget(self.add_btn, 1)
        cl.addLayout(act_row)

        lay.addWidget(cust_group, 1)

    def refresh(self):
        conn = db.connect()
        all_items = [dict(i) for i in db.menu_items(conn, include_archived=False)]
        conn.close()
        cat = self.cat_filter.currentText()
        self.items = [i for i in all_items if cat == "All Categories" or i["Category"] == cat]
        fill(
            self.grid,
            ["Item ID", "Item Name", "Category", "Fiat Price ($)", "Points Cost", "Prep Time", "Streak Unlock"],
            [(i["ItemID"], i["ItemName"], i["Category"], money(i["FiatPrice"]),
              f"{i['PointPrice']:,} pts", f"{i['PrepTimeMinutes']} min",
              f"{i['DirectKillstreakRule']} Kills" if i["DirectKillstreakRule"] else "-")
             for i in self.items]
        )
        if self.items:
            self.grid.selectRow(0)
        else:
            self.on_select_item()

    def on_select_item(self):
        r = self.grid.currentRow()
        if r < 0 or r >= len(self.items):
            self.sel_label.setText("Selected Item: None")
            self.opts.load(None)
            self.add_btn.setEnabled(False)
            return
        it = self.items[r]
        self.add_btn.setEnabled(True)
        self.sel_label.setText(
            f"Selected: {it['ItemName']} ({it['Category']})  —  Base Price: {money(it['FiatPrice'])} / {it['PointPrice']} pts"
        )
        self.opts.load(it["ItemID"])

    def add_to_cart(self):
        r = self.grid.currentRow()
        if r < 0 or r >= len(self.items):
            return
        it = self.items[r]
        line = make_cart_line(it, self.qty.value(), self.opts.selected(), self.note.text().strip())
        cart_add(self.cart, line)
        self.note.clear()
        self.qty.setValue(1)
        self.on_select_item()
        self.on_cart_updated()
        QMessageBox.information(
            self, "Added to Cart",
            f"Added {it['ItemName']} ({line['label'] or 'Standard'}) to your Self-Service Cart!"
        )



# Customer Screen 3: Self-Service Cart & Checkout
class CustomerSelfCartTab(QWidget):
    def __init__(self, customer_id, shared_cart):
        super().__init__()
        self.customer_id = customer_id
        self.cart = shared_cart
        self.wallet_pts = 0

        lay = QHBoxLayout(self)
        left = QGroupBox("My Self-Service Order Cart")
        ll = QVBoxLayout(left)
        hdr = QFormLayout()
        self.cust_lbl = QLabel()
        self.cust_lbl.setStyleSheet("font-weight:bold; color:#ff8fa3;")
        self.table = QSpinBox()
        self.table.setRange(1, 99)
        self.table.setValue(4)
        self.otype = QComboBox()
        self.otype.addItems(["Dine-In", "Takeaway"])
        self.otype.currentTextChanged.connect(lambda t: self.table.setEnabled(t == "Dine-In"))
        hdr.addRow("Customer Account:", self.cust_lbl)
        hdr.addRow("Order Type:", self.otype)
        hdr.addRow("Table #:", self.table)
        ll.addLayout(hdr)

        self.grid = QTableWidget()
        ll.addWidget(self.grid)

        btn_row = QHBoxLayout()
        rm = QPushButton("Remove Selected Item")
        rm.clicked.connect(self.remove_item)
        clr = QPushButton("Clear Entire Cart")
        clr.clicked.connect(self.clear_cart)
        btn_row.addWidget(rm)
        btn_row.addWidget(clr)
        ll.addLayout(btn_row)
        lay.addWidget(left, 3)

        right = QGroupBox("Self-Service Settlement (Points && Vouchers)")
        rl = QFormLayout(right)
        self.gross = QLabel()
        self.wallet = QLabel()
        self.points = QSpinBox()
        self.points.setSingleStep(100)
        self.points.valueChanged.connect(self.recalc)
        self.pdisc = QLabel()
        self.voucher = QComboBox()
        self.voucher.currentIndexChanged.connect(self.recalc)
        self.vdisc = QLabel()
        self.vmsg = QLabel()
        self.vmsg.setStyleSheet("color:#ffb347;")
        self.vmsg.setWordWrap(True)
        self.net = QLabel()
        self.net.setStyleSheet("font-size:22px; font-weight:bold; color:#5cf28e;")
        self.pay = QComboBox()
        self.pay.addItems(["Card", "Cash"])
        rl.addRow("Order Gross Total:", self.gross)
        rl.addRow("My Wallet Balance:", self.wallet)
        rl.addRow("Redeem Points:", self.points)
        rl.addRow("Point Offset (100p=$1):", self.pdisc)
        rl.addRow("My Active Voucher:", self.voucher)
        rl.addRow("Voucher Discount:", self.vdisc)
        rl.addRow("", self.vmsg)
        rl.addRow("Net Payable:", self.net)
        rl.addRow("Payment Method:", self.pay)
        go = QPushButton("Place Self-Service Order")
        go.clicked.connect(self.complete)
        rl.addRow(go)
        lay.addWidget(right, 2)

    def refresh(self):
        conn = db.connect()
        p = db.customer_profile(conn, self.customer_id)
        self.cust_lbl.setText(f"{p['FullName']} ({self.customer_id}) — Rank: {p['TierName']}")
        self.wallet_pts = p["CreditWalletBalance"]
        self.wallet.setText(f"{self.wallet_pts:,} Points")

        cur_v = self.voucher.currentData()
        self.voucher.blockSignals(True)
        self.voucher.clear()
        self.voucher.addItem("None", None)
        for v in db.vouchers(conn, self.customer_id, active_only=True):
            self.voucher.addItem(f"{v['VoucherID']} ({v['DealName']})", v["VoucherID"])
        if cur_v:
            self.voucher.setCurrentIndex(max(0, self.voucher.findData(cur_v)))
        self.voucher.blockSignals(False)

        conn.close()
        self.recalc()

    def remove_item(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.cart):
            del self.cart[r]
            self.recalc()

    def clear_cart(self):
        self.cart.clear()
        self.recalc()

    def recalc(self):
        fill(
            self.grid,
            ["#", "Item", "Qty", "Subtotal ($)", "Pts Value", "Customizations / Note"],
            [(i + 1, l["name"], l["qty"], money(l["price"] * l["qty"]),
              f"{l['pts'] * l['qty']:,} pts", l["label"])
             for i, l in enumerate(self.cart)]
        )
        gross = round(sum(l["price"] * l["qty"] for l in self.cart), 2)
        vdisc, err = db.voucher_discount(self.customer_id, self.voucher.currentData(), self.cart, gross)
        self.vmsg.setText(err or "")
        cap = min(self.wallet_pts, int(max(0, gross - vdisc) * 100))
        cap -= cap % 100
        self.points.blockSignals(True)
        self.points.setRange(0, cap)
        self.points.setValue(min(self.points.value(), cap))
        self.points.blockSignals(False)
        pdisc = self.points.value() / 100.0
        self.gross.setText(money(gross))
        self.pdisc.setText(f"-{money(pdisc)}")
        self.vdisc.setText(f"-{money(vdisc)}")
        self.net.setText(money(gross - pdisc - vdisc))

    def complete(self):
        try:
            oid, net = db.checkout(
                self.customer_id, None, self.table.value(),
                self.otype.currentText(), self.cart, self.points.value(),
                self.voucher.currentData(), self.pay.currentText()
            )
        except db.CheckoutError as e:
            QMessageBox.warning(self, "Order Failed", str(e))
            return
        QMessageBox.information(
            self, "Order Confirmed",
            f"Your Order {oid} ({money(net)}) has been sent to the Kitchen!"
        )
        self.cart.clear()
        self.points.setValue(0)
        self.window().refresh_all()


# ================================================================== CASHIER SCREEN
# Cashier Screen 1: Incoming Orders (customer orders -> served once the kitchen has prepared them)
class CashierOrdersTab(QWidget):
    def __init__(self, user_session):
        super().__init__()
        self.user_session = user_session
        self.orders = []
        lay = QVBoxLayout(self)
        g = QGroupBox("Incoming Orders (customer self-service && POS) - serve only when Ready for Pickup")
        gl = QVBoxLayout(g)
        self.summary = QLabel()
        self.summary.setStyleSheet("font-weight:bold; color:#5cf28e;")
        gl.addWidget(self.summary)
        self.grid = QTableWidget()
        gl.addWidget(self.grid)
        row = QHBoxLayout()
        b1 = QPushButton("Mark Selected as Served")
        b1.clicked.connect(self.serve_selected)
        b2 = QPushButton("Serve All Ready Orders")
        b2.clicked.connect(self.serve_all)
        row.addWidget(b1)
        row.addWidget(b2)
        gl.addLayout(row)
        lay.addWidget(g)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

    def refresh(self):
        keep = None
        r = self.grid.currentRow()
        if 0 <= r < len(self.orders):
            keep = self.orders[r]["OrderID"]
        conn = db.connect()
        self.orders = [dict(o) for o in db.cashier_orders(conn)]
        conn.close()
        fill(
            self.grid,
            ["Order ID", "Customer", "Source", "Table / Type", "Items Ordered", "Time", "Kitchen Status", "Net ($)"],
            [(o["OrderID"], o["Customer"], o["Source"],
              f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
              o["Items"], o["OrderTimestamp"][11:16], o["KitchenStatus"], money(o["NetPayableFiat"]))
             for o in self.orders]
        )
        ready = 0
        for i, o in enumerate(self.orders):
            if o["KitchenStatus"] == "Ready for Pickup":
                ready += 1
                for c in range(self.grid.columnCount()):
                    self.grid.item(i, c).setForeground(QBrush(QColor("#5cf28e")))
            if o["OrderID"] == keep:
                self.grid.selectRow(i)
        self.summary.setText(f"{len(self.orders)} active order(s)   |   {ready} ready to serve")

    def serve_selected(self):
        r = self.grid.currentRow()
        if not (0 <= r < len(self.orders)):
            QMessageBox.information(self, "Orders", "Select an order first.")
            return
        conn = db.connect()
        try:
            db.serve_order(conn, self.orders[r]["OrderID"])
        except ValueError as e:
            QMessageBox.warning(self, "Not ready", str(e))
            return
        finally:
            conn.close()
        self.window().refresh_all()

    def serve_all(self):
        conn = db.connect()
        n = db.serve_all_ready(conn)
        conn.close()
        if n == 0:
            QMessageBox.information(self, "Orders", "No orders are ready for pickup yet.")
        self.window().refresh_all()


# Cashier Screen 2: Transaction & POS
class CashierPOSTab(QWidget):
    def __init__(self, user_session):
        super().__init__()
        self.user_session = user_session
        self.cart = []
        lay = QHBoxLayout(self)
        left = QGroupBox("Cashier Order Cart Assembly (POS Terminal)")
        ll = QVBoxLayout(left)
        hdr = QFormLayout()
        self.cust = QComboBox()
        self.cust.currentIndexChanged.connect(self.on_customer)
        self.table = QSpinBox()
        self.table.setRange(1, 99)
        self.table.setValue(4)
        self.otype = QComboBox()
        self.otype.addItems(["Dine-In", "Takeaway"])
        self.otype.currentTextChanged.connect(lambda t: self.table.setEnabled(t == "Dine-In"))
        self.cashier_lbl = QLabel(f"{user_session['id']} ({user_session['name']})")
        self.cashier_lbl.setStyleSheet("font-weight:bold; color:#ff8fa3;")
        hdr.addRow("Customer:", self.cust)
        hdr.addRow("Table #:", self.table)
        hdr.addRow("Order Type:", self.otype)
        hdr.addRow("Processed By Cashier:", self.cashier_lbl)
        ll.addLayout(hdr)

        cat_row = QHBoxLayout()
        self.cat_filter = QComboBox()
        self.cat_filter.addItems(["All Categories"] + db.category_names())
        self.cat_filter.currentTextChanged.connect(self.populate_items)
        self.item = QComboBox()
        self.item.currentIndexChanged.connect(self.on_item_changed)
        self.qty = QSpinBox()
        self.qty.setRange(1, 50)
        cat_row.addWidget(QLabel("Category:"))
        cat_row.addWidget(self.cat_filter, 2)
        cat_row.addWidget(QLabel("Item:"))
        cat_row.addWidget(self.item, 3)
        cat_row.addWidget(QLabel("Qty:"))
        cat_row.addWidget(self.qty)
        ll.addLayout(cat_row)

        self.opts = OptionsPanel()
        ll.addWidget(self.opts)

        add = QHBoxLayout()
        self.note = QLineEdit()
        self.note.setPlaceholderText("Special instructions (optional)")
        b = QPushButton("Add to POS Cart")
        b.clicked.connect(self.add_item)
        add.addWidget(self.note, 3)
        add.addWidget(b, 1)
        ll.addLayout(add)

        self.grid = QTableWidget()
        ll.addWidget(self.grid)
        rm = QPushButton("Remove Selected")
        rm.clicked.connect(self.remove_item)
        ll.addWidget(rm)
        lay.addWidget(left, 3)

        right = QGroupBox("Complex Checkout && Settlement")
        rl = QFormLayout(right)
        self.gross = QLabel()
        self.wallet = QLabel()
        self.points = QSpinBox()
        self.points.setSingleStep(100)
        self.points.valueChanged.connect(self.recalc)
        self.pdisc = QLabel()
        self.voucher = QComboBox()
        self.voucher.currentIndexChanged.connect(self.recalc)
        self.vdisc = QLabel()
        self.vmsg = QLabel()
        self.vmsg.setStyleSheet("color:#ffb347;")
        self.vmsg.setWordWrap(True)
        self.net = QLabel()
        self.net.setStyleSheet("font-size:22px; font-weight:bold; color:#5cf28e;")
        self.pay = QComboBox()
        self.pay.addItems(["Cash", "Card"])
        rl.addRow("Order Gross Total:", self.gross)
        rl.addRow("Wallet Balance:", self.wallet)
        rl.addRow("Redeem Points:", self.points)
        rl.addRow("Point Offset (100p=$1):", self.pdisc)
        rl.addRow("Voucher:", self.voucher)
        rl.addRow("Voucher Discount:", self.vdisc)
        rl.addRow("", self.vmsg)
        rl.addRow("Net Payable:", self.net)
        rl.addRow("Payment Method:", self.pay)
        go = QPushButton("Complete Transaction && Print")
        go.clicked.connect(self.complete)
        rl.addRow(go)
        lay.addWidget(right, 2)

    def refresh(self):
        conn = db.connect()
        cur = self.cust.currentData()
        self.cust.blockSignals(True)
        self.cust.clear()
        self.cust.addItem("Walk-in (no account)", None)
        for c in db.customers(conn):
            self.cust.addItem(f"{c['CustomerID']} - {c['FullName']} ({c['TierName']})", c["CustomerID"])
        self.cust.setCurrentIndex(max(0, self.cust.findData(cur)))
        self.cust.blockSignals(False)
        self.all_active_items = [dict(i) for i in db.menu_items(conn, include_archived=False)]
        conn.close()
        self.populate_items()
        self.on_customer()

    def populate_items(self):
        cat = self.cat_filter.currentText()
        self.item.blockSignals(True)
        self.item.clear()
        for i in getattr(self, "all_active_items", []):
            if cat == "All Categories" or i["Category"] == cat:
                self.item.addItem(f"[{i['Category']}] {i['ItemName']}  -  ${i['FiatPrice']:.2f}", i)
        self.item.blockSignals(False)
        self.on_item_changed()

    def on_item_changed(self):
        it = self.item.currentData()
        self.opts.load(it["ItemID"] if it else None)

    def on_customer(self):
        cid = self.cust.currentData()
        conn = db.connect()
        self.voucher.blockSignals(True)
        self.voucher.clear()
        self.voucher.addItem("None", None)
        wallet = 0
        if cid:
            wallet = db.customer_profile(conn, cid)["CreditWalletBalance"]
            for v in db.vouchers(conn, cid, active_only=True):
                self.voucher.addItem(f"{v['VoucherID']} ({v['DealName']})", v["VoucherID"])
        self.voucher.blockSignals(False)
        conn.close()
        self.wallet_pts = wallet
        self.wallet.setText(f"{wallet:,} Points")
        self.points.setEnabled(bool(cid))
        self.recalc()

    def add_item(self):
        it = self.item.currentData()
        if not it:
            return
        cart_add(self.cart, make_cart_line(it, self.qty.value(), self.opts.selected(), self.note.text().strip()))
        self.note.clear()
        self.qty.setValue(1)
        self.on_item_changed()
        self.recalc()

    def remove_item(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.cart):
            del self.cart[r]
            self.recalc()

    def recalc(self):
        fill(
            self.grid,
            ["#", "Item", "Qty", "Price ($)", "Pts Value", "Customizations / Note"],
            [(i + 1, l["name"], l["qty"], money(l["price"] * l["qty"]),
              f"{l['pts'] * l['qty']:,} pts", l["label"])
             for i, l in enumerate(self.cart)]
        )
        gross = round(sum(l["price"] * l["qty"] for l in self.cart), 2)
        vdisc, err = db.voucher_discount(self.cust.currentData(), self.voucher.currentData(), self.cart, gross)
        self.vmsg.setText(err or "")
        cap = min(getattr(self, "wallet_pts", 0), int(max(0, gross - vdisc) * 100))
        cap -= cap % 100
        self.points.blockSignals(True)
        self.points.setRange(0, cap)
        self.points.setValue(min(self.points.value(), cap))
        self.points.blockSignals(False)
        pdisc = self.points.value() / 100.0
        self.gross.setText(money(gross))
        self.pdisc.setText(f"-{money(pdisc)}")
        self.vdisc.setText(f"-{money(vdisc)}")
        self.net.setText(money(gross - pdisc - vdisc))

    def complete(self):
        try:
            oid, net = db.checkout(
                self.cust.currentData(), self.user_session["id"], self.table.value(),
                self.otype.currentText(), self.cart, self.points.value(),
                self.voucher.currentData(), self.pay.currentText()
            )
        except db.CheckoutError as e:
            QMessageBox.warning(self, "Checkout failed", str(e))
            return
        QMessageBox.information(
            self, "Transaction complete",
            f"{oid} paid: {money(net)}\nProcessed by {self.user_session['id']} ({self.user_session['name']}).\nSent to kitchen."
        )
        self.cart.clear()
        self.points.setValue(0)
        self.window().refresh_all()


# ================================================================== RESTAURANT MANAGER SCREENS
# Manager Screen 1: Kitchen & Stock
class KitchenTab(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        g1 = QGroupBox("Active Kitchen Orders (Real-Time Queue)")
        l1 = QVBoxLayout(g1)
        self.queue = QTableWidget()
        l1.addWidget(self.queue)
        b = QPushButton("Advance Selected Order Status  ▶")
        b.clicked.connect(self.advance)
        l1.addWidget(b)
        lay.addWidget(g1, 1)

        g2 = QGroupBox("Inventory Depletion && Restock Monitoring (RecipeBOM → Ingredient)")
        l2 = QVBoxLayout(g2)
        self.stock = QTableWidget()
        l2.addWidget(self.stock)
        rb = QHBoxLayout()
        self.rs = QSpinBox()
        self.rs.setRange(1, 1000)
        self.rs.setValue(20)
        r = QPushButton("Restock Selected Ingredient")
        r.clicked.connect(self.restock)
        rb.addWidget(QLabel("Amount:"))
        rb.addWidget(self.rs)
        rb.addWidget(r)
        rb.addStretch()
        l2.addLayout(rb)
        lay.addWidget(g2, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

    def refresh(self):
        conn = db.connect()
        self.orders = db.kitchen_queue(conn)
        fill(
            self.queue,
            ["Order ID", "Table / Type", "Items Ordered", "Time", "Preparation Status"],
            [(o["OrderID"], f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
              o["Items"], o["OrderTimestamp"][11:16], o["KitchenStatus"]) for o in self.orders]
        )
        self.ings = db.ingredients(conn)
        fill(
            self.stock,
            ["Ing ID", "Ingredient", "Current Stock", "Threshold", "Unit", "Alert Status"],
            [(i["IngredientID"], i["IngredientName"], f"{i['CurrentStock']:g}", f"{i['LowStockThreshold']:g}",
              i["MeasurementUnit"], i["AlertStatus"]) for i in self.ings]
        )
        for r, i in enumerate(self.ings):
            if i["CurrentStock"] <= i["LowStockThreshold"]:
                for c in range(6):
                    self.stock.item(r, c).setForeground(QBrush(QColor("#ff6b6b")))
        conn.close()

    def advance(self):
        r = self.queue.currentRow()
        if 0 <= r < len(self.orders):
            conn = db.connect()
            db.advance_status(conn, self.orders[r]["OrderID"])
            conn.close()
            self.refresh()

    def restock(self):
        r = self.stock.currentRow()
        if 0 <= r < len(self.ings):
            conn = db.connect()
            db.restock(conn, self.ings[r]["IngredientID"], self.rs.value())
            conn.close()
            self.refresh()


# Manager Screen 2: Editable Menu
class MenuTab(QWidget):
    def __init__(self):
        super().__init__()
        self.cur_id = None
        lay = QVBoxLayout(self)
        box = QGroupBox("Add / Edit Menu Items, Point Pricing && Streak Rules")
        f = QFormLayout(box)
        self.name = QLineEdit()
        self.cat = QComboBox()
        self.cat.addItems(db.category_names())
        self.prep = QSpinBox()
        self.prep.setRange(1, 120)
        self.prep.setSuffix(" min")
        self.fiat = QDoubleSpinBox()
        self.fiat.setRange(0, 999)
        self.fiat.setPrefix("$")
        self.fiat.setDecimals(2)
        self.pts = QSpinBox()
        self.pts.setRange(0, 100000)
        self.pts.setSuffix(" pts")
        self.streak = QSpinBox()
        self.streak.setRange(0, 100)
        self.streak.setSuffix(" kills (0 = none)")
        f.addRow("Item Name:", self.name)
        f.addRow("Category:", self.cat)
        f.addRow("Prep Time:", self.prep)
        f.addRow("Fiat Price:", self.fiat)
        f.addRow("Points Cost:", self.pts)
        f.addRow("Killstreak Unlock:", self.streak)
        btns = QHBoxLayout()
        self.save = QPushButton("Save / Update Item")
        self.save.clicked.connect(self.on_save)
        new = QPushButton("New Item")
        new.clicked.connect(self.clear_form)
        self.arch = QPushButton("Archive / Restore")
        self.arch.clicked.connect(self.on_archive)
        for b in (self.save, new, self.arch):
            btns.addWidget(b)
        f.addRow(btns)
        lay.addWidget(box)

        g = QGroupBox("Active Restaurant Catalog (click a row to edit)")
        gl = QVBoxLayout(g)
        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select)
        gl.addWidget(self.grid)
        lay.addWidget(g, 2)
        self.opt_editor = ItemOptionsEditor()
        lay.addWidget(self.opt_editor, 1)

    def refresh(self):
        conn = db.connect()
        self.items = db.menu_items(conn)
        fill(
            self.grid,
            ["Item ID", "Item Name", "Category", "Price ($)", "Points Cost", "Prep", "Streak Rule", "Archived"],
            [(i["ItemID"], i["ItemName"], i["Category"], f"${i['FiatPrice']:.2f}", f"{i['PointPrice']:,} pts",
              f"{i['PrepTimeMinutes']} min",
              f"{i['DirectKillstreakRule']} Kills (Free)" if i["DirectKillstreakRule"] else "-",
              "Yes" if i["IsArchived"] else "") for i in self.items]
        )
        conn.close()

    def clear_form(self):
        self.cur_id = None
        self.name.clear()
        self.fiat.setValue(0)
        self.pts.setValue(0)
        self.streak.setValue(0)
        self.prep.setValue(5)
        self.grid.clearSelection()
        self.opt_editor.set_item(None)

    def on_select(self):
        r = self.grid.currentRow()
        if r < 0 or r >= len(self.items):
            return
        i = self.items[r]
        self.cur_id = i["ItemID"]
        self.name.setText(i["ItemName"])
        self.cat.setCurrentText(i["Category"])
        self.prep.setValue(i["PrepTimeMinutes"])
        self.fiat.setValue(i["FiatPrice"])
        self.pts.setValue(i["PointPrice"])
        self.streak.setValue(i["DirectKillstreakRule"] or 0)
        self.opt_editor.set_item(self.cur_id)

    def on_save(self):
        conn = db.connect()
        try:
            db.save_menu_item(
                conn, self.cur_id, self.name.text(), self.cat.currentText(), self.fiat.value(),
                self.pts.value(), self.prep.value(), self.streak.value() or None
            )
        except Exception as e:
            QMessageBox.warning(self, "Cannot save", str(e))
            return
        finally:
            conn.close()
        self.clear_form()
        self.window().refresh_all()

    def on_archive(self):
        if not self.cur_id:
            return
        conn = db.connect()
        arch = conn.execute("SELECT IsArchived FROM MenuItem WHERE ItemID=?", (self.cur_id,)).fetchone()[0]
        db.set_archived(conn, self.cur_id, not arch)
        conn.close()
        self.window().refresh_all()


# Manager Screen 3: Order Summary (Including Who Processed the Order)
class ManagerOrderSummaryTab(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)

        top = QGroupBox("Order Audit && Revenue Summary (CustomerOrder → Employee && Customer)")
        tl = QHBoxLayout(top)
        self.kpi_label = QLabel()
        self.kpi_label.setStyleSheet("font-size:14px; font-weight:bold; color:#5cf28e;")
        tl.addWidget(self.kpi_label)
        tl.addStretch()
        tl.addWidget(QLabel("Filter by Processor:"))
        self.emp_filter = QComboBox()
        self.emp_filter.currentIndexChanged.connect(self.populate_table)
        tl.addWidget(self.emp_filter)
        lay.addWidget(top)

        g = QGroupBox("Complete Order History (Showing Cashier / Staff Who Processed Each Order)")
        gl = QVBoxLayout(g)
        self.table = QTableWidget()
        gl.addWidget(self.table)
        lay.addWidget(g)

    def refresh(self):
        conn = db.connect()
        self.all_orders = [dict(o) for o in db.all_orders_summary(conn)]
        cur_emp = self.emp_filter.currentData()
        self.emp_filter.blockSignals(True)
        self.emp_filter.clear()
        self.emp_filter.addItem("All Staff / Cashiers", None)
        for c in db.cashiers(conn):
            self.emp_filter.addItem(f"{c['EmployeeID']} - {c['FullName']} ({c['Designation']})", c["EmployeeID"])
        if cur_emp:
            self.emp_filter.setCurrentIndex(max(0, self.emp_filter.findData(cur_emp)))
        self.emp_filter.blockSignals(False)
        conn.close()
        self.populate_table()

    def populate_table(self):
        emp_id = self.emp_filter.currentData()
        rows = [
            o for o in getattr(self, "all_orders", [])
            if not emp_id or o["ProcessedByEmpID"] == emp_id
        ]
        total_gross = sum(o["GrossFiatTotal"] for o in rows)
        total_net = sum(o["NetPayableFiat"] for o in rows)
        total_pts = sum(o["PointsRedeemed"] for o in rows)
        self.kpi_label.setText(
            f"Orders: {len(rows)}   |   Gross Fiat: {money(total_gross)}   |   "
            f"Net Collected: {money(total_net)}   |   Points Redeemed: {total_pts:,} pts"
        )
        fill(
            self.table,
            [
                "Order ID", "Timestamp", "Customer", "Processed By (Cashier / Staff)",
                "Type / Table", "Items Ordered", "Gross ($)", "Pts Disc", "Voucher Disc",
                "Net Paid ($)", "Method", "Kitchen Status"
            ],
            [(
                o["OrderID"],
                o["OrderTimestamp"][:16],
                o["CustomerDisplay"],
                o["ProcessedByDisplay"],
                f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
                o["ItemsSummary"],
                money(o["GrossFiatTotal"]),
                f"-{money(o['PointDiscountFiat'])}" if o["PointDiscountFiat"] else "$0.00",
                f"-{money(o['VoucherDiscountFiat'])} ({o['AppliedVoucherID']})" if o["VoucherDiscountFiat"] else "$0.00",
                money(o["NetPayableFiat"]),
                o["PaymentMethod"],
                o["KitchenStatus"]
            ) for o in rows]
        )


# Manager Screen 4: Editable Game Hub (Customer Scores + Rank-Based Voucher Rules + Customer Vouchers)
class ManagerGameHubAdminTab(QWidget):
    def __init__(self):
        super().__init__()
        self.cur_session_id = None
        self.cur_deal_id = None
        self.cur_voucher_id = None

        lay = QVBoxLayout(self)

        # Top Section: View & Edit Customer Game Scores (Not Manager's Own)
        g_scores = QGroupBox("1. Customer Game Scores (View && Edit Customer Sessions — No Manager Personal Profile)")
        sl = QHBoxLayout(g_scores)

        score_left = QVBoxLayout()
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Filter Customer:"))
        self.cust_filter = QComboBox()
        self.cust_filter.currentIndexChanged.connect(self.refresh_sessions)
        filter_row.addWidget(self.cust_filter, 1)
        score_left.addLayout(filter_row)
        self.sess_table = QTableWidget()
        self.sess_table.itemSelectionChanged.connect(self.on_select_session)
        score_left.addWidget(self.sess_table)
        sl.addLayout(score_left, 3)

        score_form_box = QGroupBox("Edit Selected Customer Score")
        sf = QFormLayout(score_form_box)
        self.lbl_sess_id = QLabel("Select a session row")
        self.sp_shots = QSpinBox()
        self.sp_shots.setRange(1, 500)
        self.sp_hits = QSpinBox()
        self.sp_hits.setRange(0, 500)
        self.sp_streak = QSpinBox()
        self.sp_streak.setRange(0, 500)
        self.sp_pts = QSpinBox()
        self.sp_pts.setRange(0, 50000)
        self.cb_sess_deal = QComboBox()
        sf.addRow("Session:", self.lbl_sess_id)
        sf.addRow("Total Shots:", self.sp_shots)
        sf.addRow("Targets Hit:", self.sp_hits)
        sf.addRow("Max Killstreak:", self.sp_streak)
        sf.addRow("Points Earned:", self.sp_pts)
        sf.addRow("Unlocked Deal:", self.cb_sess_deal)
        btn_save_sess = QPushButton("Update Customer Session")
        btn_save_sess.clicked.connect(self.save_session)
        sf.addRow(btn_save_sess)
        sl.addWidget(score_form_box, 2)
        lay.addWidget(g_scores, 1)

        # Middle Section: Rank Eligibility Rules (Which PlayerTier is eligible for which Voucher/PromoDeal)
        g_rules = QGroupBox("2. Rank-Based Voucher Eligibility Rules (PromoDeal → Minimum PlayerTier Rank)")
        rl = QHBoxLayout(g_rules)
        self.deals_table = QTableWidget()
        self.deals_table.itemSelectionChanged.connect(self.on_select_deal)
        rl.addWidget(self.deals_table, 3)

        deal_form_box = QGroupBox("Edit Rank Eligibility && Deal Rule")
        df = QFormLayout(deal_form_box)
        self.ed_deal_name = QLineEdit()
        self.cb_deal_type = QComboBox()
        self.cb_deal_type.addItems(["FreeItem", "PercentOff"])
        self.cb_req_tier = QComboBox()
        self.sp_deal_streak = QSpinBox()
        self.sp_deal_streak.setRange(1, 200)
        self.sp_deal_disc = QDoubleSpinBox()
        self.sp_deal_disc.setRange(0, 100)
        self.sp_deal_disc.setSuffix("%")
        self.cb_free_item = QComboBox()
        self.ed_deal_exp = QLineEdit("2026-12-31")
        df.addRow("Deal Name:", self.ed_deal_name)
        df.addRow("Deal Type:", self.cb_deal_type)
        df.addRow("Eligible Min Rank:", self.cb_req_tier)
        df.addRow("Killstreak Trigger:", self.sp_deal_streak)
        df.addRow("Discount (%):", self.sp_deal_disc)
        df.addRow("Free Item:", self.cb_free_item)
        df.addRow("Expiration:", self.ed_deal_exp)
        deal_btns = QHBoxLayout()
        b_save_deal = QPushButton("Save Rule")
        b_save_deal.clicked.connect(self.save_deal)
        b_new_deal = QPushButton("New Rule")
        b_new_deal.clicked.connect(self.clear_deal_form)
        deal_btns.addWidget(b_save_deal)
        deal_btns.addWidget(b_new_deal)
        df.addRow(deal_btns)
        rl.addWidget(deal_form_box, 2)
        lay.addWidget(g_rules, 1)

        # Bottom Section: Customer Vouchers Management (View, Edit & Issue Customer Vouchers based on Rank)
        g_vch = QGroupBox("3. Customer Vouchers Management (Assign / Edit Customer Vouchers Enforcing Rank Eligibility)")
        vl = QHBoxLayout(g_vch)
        self.vch_table = QTableWidget()
        self.vch_table.itemSelectionChanged.connect(self.on_select_voucher)
        vl.addWidget(self.vch_table, 3)

        vch_form_box = QGroupBox("Issue / Edit Customer Voucher")
        vf = QFormLayout(vch_form_box)
        self.lbl_vch_id = QLabel("New Voucher")
        self.cb_vch_cust = QComboBox()
        self.cb_vch_deal = QComboBox()
        self.ed_vch_exp = QLineEdit("2026-12-31")
        self.cb_vch_status = QComboBox()
        self.cb_vch_status.addItems(["Active", "Redeemed", "Expired"])
        vf.addRow("Voucher ID:", self.lbl_vch_id)
        vf.addRow("Customer (Rank):", self.cb_vch_cust)
        vf.addRow("Voucher Deal (Min Rank):", self.cb_vch_deal)
        vf.addRow("Expires At:", self.ed_vch_exp)
        vf.addRow("Status:", self.cb_vch_status)
        vch_btns = QHBoxLayout()
        b_save_vch = QPushButton("Save / Issue Voucher")
        b_save_vch.clicked.connect(self.save_voucher)
        b_new_vch = QPushButton("New Voucher")
        b_new_vch.clicked.connect(self.clear_voucher_form)
        vch_btns.addWidget(b_save_vch)
        vch_btns.addWidget(b_new_vch)
        vf.addRow(vch_btns)
        vl.addWidget(vch_form_box, 2)
        lay.addWidget(g_vch, 1)

    def refresh(self):
        conn = db.connect()
        cur_c = self.cust_filter.currentData()
        self.cust_filter.blockSignals(True)
        self.cust_filter.clear()
        self.cust_filter.addItem("All Customers", None)
        self.cb_vch_cust.clear()
        for c in db.customers(conn):
            label = f"{c['CustomerID']} - {c['FullName']} [{c['TierName']} / Tier {c['TierID']}]"
            self.cust_filter.addItem(label, c["CustomerID"])
            self.cb_vch_cust.addItem(label, c["CustomerID"])
        if cur_c:
            self.cust_filter.setCurrentIndex(max(0, self.cust_filter.findData(cur_c)))
        self.cust_filter.blockSignals(False)

        self.cb_req_tier.clear()
        for t in db.tiers(conn):
            self.cb_req_tier.addItem(f"Tier {t['TierID']} - {t['TierName']} ({t['MinLifetimePoints']}+ pts)", t["TierID"])

        self.cb_free_item.clear()
        self.cb_free_item.addItem("None", None)
        for m in db.menu_items(conn, include_archived=False):
            self.cb_free_item.addItem(f"{m['ItemID']} - {m['ItemName']}", m["ItemID"])

        self.deals_list = [dict(d) for d in db.deals(conn)]
        self.cb_sess_deal.clear()
        self.cb_sess_deal.addItem("None", None)
        self.cb_vch_deal.clear()
        for d in self.deals_list:
            self.cb_sess_deal.addItem(f"{d['DealID']} - {d['DealName']}", d["DealID"])
            self.cb_vch_deal.addItem(
                f"{d['DealID']} - {d['DealName']} (Requires: {d['TierName']})", d["DealID"]
            )

        fill(
            self.deals_table,
            ["Deal ID", "Deal Name", "Type", "Eligible Min Rank", "Streak Trigger", "Discount", "Free Item", "Expires"],
            [(d["DealID"], d["DealName"], d["DealType"], f"Tier {d['RequiredTierID']} ({d['TierName']})",
              d["KillstreakTrigger"], f"{d['DiscountValue']:g}%" if d["DiscountValue"] else "-",
              d["FreeMenuItemID"] or "-", d["ExpirationDate"])
             for d in self.deals_list]
        )

        self.vouchers_list = [dict(v) for v in db.vouchers(conn)]
        fill(
            self.vch_table,
            ["Voucher ID", "Customer", "Customer Rank", "Deal Name", "Required Rank", "Expires", "Status"],
            [(v["VoucherID"], f"{v['CustomerID']} ({v['FullName']})",
              f"Tier {v['CustTierID']} ({v['CustTierName']})",
              v["DealName"], f"Tier {v['RequiredTierID']} ({v['ReqTierName']})",
              v["ExpiresAt"], v["VoucherStatus"])
             for v in self.vouchers_list]
        )
        conn.close()
        self.refresh_sessions()

    def refresh_sessions(self):
        conn = db.connect()
        cid = self.cust_filter.currentData()
        self.sessions_list = [dict(s) for s in db.session_history(conn, cid)]
        conn.close()
        fill(
            self.sess_table,
            ["Session ID", "Customer", "Rank", "Played At", "Shots / Hit", "Accuracy", "Streak", "Points", "Deal Unlocked"],
            [(s["SessionID"], f"{s['CustomerID']} ({s['FullName']})", s["TierName"],
              s["PlayedAt"][:16], f"{s['TotalShots']} / {s['TargetsHit']}",
              f"{s['AccuracyPct']:.1f}%", s["MaxKillstreak"], f"{s['PointsEarned']} pts",
              s["DealName"] or "None")
             for s in self.sessions_list]
        )

    def on_select_session(self):
        r = self.sess_table.currentRow()
        if r < 0 or r >= len(self.sessions_list):
            return
        s = self.sessions_list[r]
        self.cur_session_id = s["SessionID"]
        self.lbl_sess_id.setText(f"{s['SessionID']} ({s['FullName']})")
        self.sp_shots.setValue(s["TotalShots"])
        self.sp_hits.setValue(s["TargetsHit"])
        self.sp_streak.setValue(s["MaxKillstreak"])
        self.sp_pts.setValue(s["PointsEarned"])
        self.cb_sess_deal.setCurrentIndex(max(0, self.cb_sess_deal.findData(s["UnlockedDealID"])))

    def save_session(self):
        if not self.cur_session_id:
            QMessageBox.warning(self, "No Session Selected", "Click a customer session row first.")
            return
        conn = db.connect()
        try:
            db.update_game_session(
                conn, self.cur_session_id, self.sp_shots.value(), self.sp_hits.value(),
                self.sp_streak.value(), self.sp_pts.value(), self.cb_sess_deal.currentData()
            )
        except Exception as e:
            QMessageBox.warning(self, "Update Failed", str(e))
            return
        finally:
            conn.close()
        self.window().refresh_all()

    def on_select_deal(self):
        r = self.deals_table.currentRow()
        if r < 0 or r >= len(self.deals_list):
            return
        d = self.deals_list[r]
        self.cur_deal_id = d["DealID"]
        self.ed_deal_name.setText(d["DealName"])
        self.cb_deal_type.setCurrentText(d["DealType"])
        self.cb_req_tier.setCurrentIndex(max(0, self.cb_req_tier.findData(d["RequiredTierID"])))
        self.sp_deal_streak.setValue(d["KillstreakTrigger"])
        self.sp_deal_disc.setValue(d["DiscountValue"] or 0)
        self.cb_free_item.setCurrentIndex(max(0, self.cb_free_item.findData(d["FreeMenuItemID"])))
        self.ed_deal_exp.setText(d["ExpirationDate"])

    def clear_deal_form(self):
        self.cur_deal_id = None
        self.ed_deal_name.clear()
        self.sp_deal_disc.setValue(0)
        self.sp_deal_streak.setValue(10)
        self.cb_free_item.setCurrentIndex(0)
        self.deals_table.clearSelection()

    def save_deal(self):
        conn = db.connect()
        try:
            db.save_promo_deal(
                conn, self.cur_deal_id, self.ed_deal_name.text(), self.cb_deal_type.currentText(),
                self.cb_req_tier.currentData(), self.sp_deal_streak.value(),
                self.sp_deal_disc.value(), self.cb_free_item.currentData(), self.ed_deal_exp.text()
            )
        except Exception as e:
            QMessageBox.warning(self, "Cannot Save Rule", str(e))
            return
        finally:
            conn.close()
        self.clear_deal_form()
        self.window().refresh_all()

    def on_select_voucher(self):
        r = self.vch_table.currentRow()
        if r < 0 or r >= len(self.vouchers_list):
            return
        v = self.vouchers_list[r]
        self.cur_voucher_id = v["VoucherID"]
        self.lbl_vch_id.setText(v["VoucherID"])
        self.cb_vch_cust.setCurrentIndex(max(0, self.cb_vch_cust.findData(v["CustomerID"])))
        self.cb_vch_deal.setCurrentIndex(max(0, self.cb_vch_deal.findData(v["DealID"])))
        self.ed_vch_exp.setText(v["ExpiresAt"])
        self.cb_vch_status.setCurrentText(v["VoucherStatus"])

    def clear_voucher_form(self):
        self.cur_voucher_id = None
        self.lbl_vch_id.setText("New Voucher (Auto-ID)")
        self.cb_vch_status.setCurrentText("Active")
        self.vch_table.clearSelection()

    def save_voucher(self):
        conn = db.connect()
        try:
            db.save_customer_voucher(
                conn, self.cur_voucher_id, self.cb_vch_cust.currentData(),
                self.cb_vch_deal.currentData(), self.ed_vch_exp.text(),
                self.cb_vch_status.currentText()
            )
        except Exception as e:
            QMessageBox.warning(self, "Voucher Eligibility / Save Error", str(e))
            return
        finally:
            conn.close()
        self.clear_voucher_form()
        self.window().refresh_all()


# ================================================================== Main Window
# Manager Screen 5: Users & Access (credentials are stored in the database)
class UsersAccessTab(QWidget):
    def __init__(self, current_id):
        super().__init__()
        self.current_id = current_id
        self.rows = []
        lay = QVBoxLayout(self)
        g = QGroupBox("User Accounts (Customer && Employee) - passwords are stored salted-hashed, never shown")
        gl = QVBoxLayout(g)
        self.grid = QTableWidget()
        gl.addWidget(self.grid)
        row = QHBoxLayout()
        for text, fn in (("Set / Reset Password", self.on_password), ("Add Staff Account", self.on_add_staff),
                         ("Activate / Deactivate Staff", self.on_toggle),
                         ("Delete Staff Account", self.on_delete)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        gl.addLayout(row)
        lay.addWidget(g)

    def refresh(self):
        conn = db.connect()
        self.rows = [dict(r) for r in db.accounts_overview(conn)]
        conn.close()
        fill(self.grid, ["Type", "ID", "Name", "Email", "Role", "Login", "Active"],
             [(r["Kind"], r["Id"], r["FullName"], r["Email"], r["Role"],
               "Set" if r["HasLogin"] else "Not set up", "Yes" if r["IsActive"] else "No") for r in self.rows])

    def _selected(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            return self.rows[r]
        QMessageBox.information(self, "Users", "Select an account first.")
        return None

    def on_password(self):
        acc = self._selected()
        if not acc:
            return
        pw = ask_new_password(self, f"{acc['FullName']} ({acc['Id']})")
        if pw is None:
            return
        conn = db.connect()
        try:
            db.set_password(conn, acc["Kind"], acc["Id"], pw)
        except ValueError as e:
            QMessageBox.warning(self, "Password", str(e)); return
        finally:
            conn.close()
        self.refresh()

    def on_add_staff(self):
        if StaffDialog().exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def on_delete(self):
        acc = self._selected()
        if not acc:
            return
        if acc["Kind"] != "Employee":
            QMessageBox.information(self, "Users", "Only staff accounts can be deleted here."); return
        if QMessageBox.question(
            self, "Delete staff account",
            f"Permanently delete {acc['FullName']} ({acc['Id']})?\nThis cannot be undone."
        ) != QMessageBox.StandardButton.Yes:
            return
        conn = db.connect()
        try:
            db.delete_employee(conn, acc["Id"], self.current_id)
        except ValueError as e:
            QMessageBox.warning(self, "Delete staff", str(e)); return
        finally:
            conn.close()
        self.refresh()

    def on_toggle(self):
        acc = self._selected()
        if not acc:
            return
        if acc["Kind"] != "Employee":
            QMessageBox.information(self, "Users", "Only staff accounts can be deactivated here."); return
        if acc["Id"] == self.current_id:
            QMessageBox.warning(self, "Users", "You cannot deactivate your own account."); return
        conn = db.connect()
        try:
            db.set_employee_active(conn, acc["Id"], not acc["IsActive"])
        except ValueError as e:
            QMessageBox.warning(self, "Users", str(e)); return
        finally:
            conn.close()
        self.refresh()


class MainWindow(QMainWindow):
    def __init__(self, user_session):
        super().__init__()
        self.user_session = user_session
        role = user_session["role"]
        self.setWindowTitle(
            f"TargetBites - Interactive Arcade Dining System  |  {role}: {user_session['name']} ({user_session['id']})"
        )
        self.resize(1180, 820)
        self.tabs = QTabWidget()
        self.active_screens = []

        if role == "Customer":
            self.shared_cart = []
            self.cust_hub = CustomerGameHubTab(user_session["id"])
            self.cust_cart = CustomerSelfCartTab(user_session["id"], self.shared_cart)
            self.cust_menu = CustomerMenuBrowseTab(self.shared_cart, self.cust_cart.recalc)
            self.active_screens = [self.cust_hub, self.cust_menu, self.cust_cart]
            self.tabs.addTab(self.cust_hub, "1. Game Hub")
            self.tabs.addTab(self.cust_menu, "2. Browse Menu && Add to Cart")
            self.tabs.addTab(self.cust_cart, "3. Self-Service Cart")

        elif role == "Cashier":
            self.cashier_orders = CashierOrdersTab(user_session)
            self.cashier_pos = CashierPOSTab(user_session)
            self.active_screens = [self.cashier_orders, self.cashier_pos]
            self.tabs.addTab(self.cashier_orders, "1. Incoming Orders")
            self.tabs.addTab(self.cashier_pos, "2. Counter POS")

        else:  # Restaurant Manager
            self.mgr_kitchen = KitchenTab()
            self.mgr_menu = MenuTab()
            self.mgr_orders = ManagerOrderSummaryTab()
            self.mgr_game_admin = ManagerGameHubAdminTab()
            self.mgr_users = UsersAccessTab(user_session["id"])
            self.active_screens = [
                self.mgr_kitchen, self.mgr_menu, self.mgr_orders, self.mgr_game_admin, self.mgr_users
            ]
            self.tabs.addTab(self.mgr_kitchen, "1. Kitchen && Stock")
            self.tabs.addTab(self.mgr_menu, "2. Editable Menu")
            self.tabs.addTab(self.mgr_orders, "3. Order Summary (Processed By)")
            self.tabs.addTab(self.mgr_game_admin, "4. Customer Scores && Rank Vouchers")
            self.tabs.addTab(self.mgr_users, "5. Users && Access")

        self.tabs.currentChanged.connect(lambda _: self.tabs.currentWidget().refresh())
        self.setCentralWidget(self.tabs)

        session_menu = self.menuBar().addMenu("Session")
        logout_act = QAction("Switch User / Logout", self)
        logout_act.triggered.connect(self.switch_user)
        session_menu.addAction(logout_act)

        if role == "Restaurant Manager":      # destructive: wipes data AND accounts, so manager only
            demo_menu = self.menuBar().addMenu("Demo")
            act = QAction("Reset demo data", self)
            act.triggered.connect(self.reset)
            demo_menu.addAction(act)

        self.refresh_all()

    def refresh_all(self):
        for w in self.active_screens:
            w.refresh()

    def switch_user(self):
        dlg = LoginDialog()
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user_session:
            self.new_win = MainWindow(dlg.user_session)
            self.new_win.show()
            self.close()

    def reset(self):
        if QMessageBox.question(
            self, "Reset",
            "Rebuild the database with fresh demo data?\nThis also deletes ALL user accounts and logins."
        ) == QMessageBox.StandardButton.Yes:
            db.init_db()
            self.close()
            launch_session()


_WINDOWS = []


def launch_session():
    """First-run manager setup (if needed) -> login -> role-specific window."""
    if db.needs_first_run_setup():
        if FirstRunSetupDialog().exec() != QDialog.DialogCode.Accepted:
            return
    login = LoginDialog()
    if login.exec() == QDialog.DialogCode.Accepted and login.user_session:
        w = MainWindow(login.user_session)
        _WINDOWS.clear()
        _WINDOWS.append(w)
        w.show()


def main():
    db.ensure_db()
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    launch_session()
    if _WINDOWS:
        sys.exit(app.exec())


if __name__ == "__main__":
    main()
