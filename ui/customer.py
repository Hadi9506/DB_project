from PyQt6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QSpinBox, QTableWidget, QVBoxLayout, QWidget
)

import db
from ui.theme import fill_table, make_button, make_label, money
from ui.widgets import CartCheckoutWidget, OptionsPanel, make_cart_line


class CustomerOrderTab(QWidget):
    """Side-by-side Menu Browser and Self-Service Cart/Checkout."""

    def __init__(self, customer_id, on_order_placed):
        super().__init__()
        self.customer_id = customer_id
        self.on_order_placed = on_order_placed
        self.items = []

        lay = QHBoxLayout(self)
        lay.setSpacing(12)

        # Left: Menu & Item Customization
        left = QGroupBox("Menu")
        ll = QVBoxLayout(left)
        ll.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Category:"))
        self.cat_filter = QComboBox()
        self.cat_filter.addItems(["All Categories"] + db.category_names())
        self.cat_filter.currentTextChanged.connect(self.refresh_menu)
        filter_row.addWidget(self.cat_filter, 1)
        ll.addLayout(filter_row)

        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select_item)
        ll.addWidget(self.grid, 3)

        cust_box = QGroupBox("Customize Selected Item")
        cl = QVBoxLayout(cust_box)
        self.sel_label = make_label("Select an item above", role="title")
        cl.addWidget(self.sel_label)

        self.opts = OptionsPanel()
        cl.addWidget(self.opts)

        act_row = QHBoxLayout()
        act_row.addWidget(QLabel("Qty:"))
        self.qty = QSpinBox()
        self.qty.setRange(1, 50)
        act_row.addWidget(self.qty)

        self.note = QLineEdit()
        self.note.setPlaceholderText("Special instructions (optional)")
        act_row.addWidget(self.note, 2)

        self.add_btn = make_button("Add to Cart", self.add_to_cart)
        act_row.addWidget(self.add_btn, 1)
        cl.addLayout(act_row)

        self.status_lbl = make_label("", role="status")
        cl.addWidget(self.status_lbl)
        ll.addWidget(cust_box, 1)

        lay.addWidget(left, 3)

        # Right: Cart & Checkout
        self.checkout = CartCheckoutWidget(["Card", "Cash"], "Place Order", self.place_order)
        lay.addWidget(self.checkout, 2)

    def refresh(self):
        self.refresh_menu()
        self.checkout.set_customer(self.customer_id)

    def refresh_menu(self):
        conn = db.connect()
        all_items = [dict(i) for i in db.menu_items(conn, include_archived=False)]
        conn.close()

        cat = self.cat_filter.currentText()
        self.items = [i for i in all_items if cat == "All Categories" or i["Category"] == cat]
        fill_table(
            self.grid,
            ["Item", "Category", "Price", "Points", "Prep", "Streak Unlock"],
            [
                (
                    i["ItemName"],
                    i["Category"],
                    money(i["FiatPrice"]),
                    f"{i['PointPrice']:,} pts",
                    f"{i['PrepTimeMinutes']}m",
                    f"{i['DirectKillstreakRule']} kills" if i["DirectKillstreakRule"] else "-",
                )
                for i in self.items
            ],
            stretch_cols=(0, 1),
        )
        if self.items:
            self.grid.selectRow(0)
        else:
            self.on_select_item()

    def on_select_item(self):
        r = self.grid.currentRow()
        if r < 0 or r >= len(self.items):
            self.sel_label.setText("Select an item above")
            self.opts.load(None)
            self.add_btn.setEnabled(False)
            return
        it = self.items[r]
        self.add_btn.setEnabled(True)
        self.sel_label.setText(f"{it['ItemName']}  —  {money(it['FiatPrice'])} ({it['PointPrice']:,} pts)")
        self.opts.load(it["ItemID"])

    def add_to_cart(self):
        r = self.grid.currentRow()
        if r < 0 or r >= len(self.items):
            return
        it = self.items[r]
        line = make_cart_line(it, self.qty.value(), self.opts.selected(), self.note.text().strip())
        self.checkout.add_line(line)
        self.note.clear()
        self.qty.setValue(1)
        self.on_select_item()
        self.status_lbl.setText(f"Added {line['qty']}x {it['ItemName']} to cart.")

    def place_order(self, table, order_type, cart, points, voucher_id, pay_method):
        try:
            oid, net = db.checkout(
                self.customer_id, None, table, order_type, cart, points, voucher_id, pay_method
            )
        except db.CheckoutError as e:
            QMessageBox.warning(self, "Order Failed", str(e))
            return
        QMessageBox.information(
            self, "Order Placed",
            f"Order {oid} ({money(net)}) has been sent to the kitchen!",
        )
        self.checkout.clear_cart()
        self.status_lbl.clear()
        self.on_order_placed()


class CustomerGameTab(QWidget):
    """Customer's rank progress, vouchers, and game session history."""

    def __init__(self, customer_id):
        super().__init__()
        self.customer_id = customer_id

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        # Profile & Rank Card
        top = QGroupBox("Player Profile")
        tl = QVBoxLayout(top)
        self.profile = make_label("", role="title")
        tl.addWidget(self.profile)
        self.bar = QProgressBar()
        tl.addWidget(self.bar)
        lay.addWidget(top)

        # Mini-game banner
        sim = QGroupBox("Target Shooting Mini-Game")
        sl = QHBoxLayout(sim)
        sl.addWidget(make_label("Play target rounds to earn credit points and unlock deal vouchers.", role="muted"), 1)
        play = make_button("Play Game (Next Milestone)", variant="secondary")
        play.setEnabled(False)
        sl.addWidget(play)
        lay.addWidget(sim)

        # Vouchers & Game History side-by-side for easy reading
        tables_row = QHBoxLayout()
        tables_row.setSpacing(12)

        vch_box = QGroupBox("My Vouchers")
        vl = QVBoxLayout(vch_box)
        self.vch = QTableWidget()
        vl.addWidget(self.vch)
        tables_row.addWidget(vch_box, 1)

        hist_box = QGroupBox("Recent Game History")
        hl = QVBoxLayout(hist_box)
        self.hist = QTableWidget()
        hl.addWidget(self.hist)
        tables_row.addWidget(hist_box, 1)

        lay.addLayout(tables_row, 1)

    def refresh(self):
        conn = db.connect()
        p = db.customer_profile(conn, self.customer_id)
        if not p:
            conn.close()
            return
        self.profile.setText(
            f"{p['FullName']}  |  Rank: {p['TierName']} (Tier {p['TierID']})  |  "
            f"Wallet: {p['CreditWalletBalance']:,} pts  |  Lifetime: {p['LifetimePoints']:,} pts"
        )
        nt = db.next_tier(conn, p["LifetimePoints"])
        if nt:
            self.bar.setMaximum(nt["MinLifetimePoints"])
            self.bar.setValue(p["LifetimePoints"])
            self.bar.setFormat(f"{p['LifetimePoints']:,} / {nt['MinLifetimePoints']:,} pts to {nt['TierName']}")
        else:
            self.bar.setMaximum(1)
            self.bar.setValue(1)
            self.bar.setFormat("Max Rank Reached (Elite)")

        fill_table(
            self.vch,
            ["Voucher", "Deal", "Min Rank", "Expires", "Status"],
            [
                (v["VoucherID"], v["DealName"], v["ReqTierName"], v["ExpiresAt"], v["VoucherStatus"])
                for v in db.vouchers(conn, self.customer_id)
            ],
            stretch_cols=(1,),
        )
        fill_table(
            self.hist,
            ["Date", "Hits / Shots", "Streak", "Points", "Deal Unlocked"],
            [
                (
                    h["PlayedAt"][:16],
                    f"{h['TargetsHit']} / {h['TotalShots']}",
                    h["MaxKillstreak"],
                    f"{h['PointsEarned']} pts",
                    h["DealName"] or "-",
                )
                for h in db.session_history(conn, self.customer_id)
            ],
            stretch_cols=(4,),
        )
        conn.close()
