from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QSpinBox, QTableWidget, QVBoxLayout, QWidget
)

import db
from ui.theme import color_table_row, fill_table, make_button, make_label, money
from ui.widgets import CartCheckoutWidget, OptionsPanel, make_cart_line


class CashierOrdersTab(QWidget):
    """Active paid orders awaiting preparation or handoff."""

    def __init__(self, on_changed):
        super().__init__()
        self.on_changed = on_changed
        self.orders = []

        lay = QVBoxLayout(self)
        box = QGroupBox("Active Orders (Serve when Ready for Pickup)")
        gl = QVBoxLayout(box)

        self.summary = make_label("", role="kpi")
        gl.addWidget(self.summary)

        self.grid = QTableWidget()
        gl.addWidget(self.grid)

        row = QHBoxLayout()
        row.addWidget(make_button("Mark Selected Served", self.serve_selected))
        row.addWidget(make_button("Serve All Ready", self.serve_all, variant="success"))
        row.addStretch()
        gl.addLayout(row)
        lay.addWidget(box)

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

        fill_table(
            self.grid,
            ["Order", "Customer", "Source", "Table / Type", "Items", "Time", "Status", "Total"],
            [
                (
                    o["OrderID"],
                    o["Customer"],
                    o["Source"],
                    f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
                    o["Items"],
                    o["OrderTimestamp"][11:16],
                    o["KitchenStatus"],
                    money(o["NetPayableFiat"]),
                )
                for o in self.orders
            ],
            stretch_cols=(1, 4),
        )

        ready = 0
        for i, o in enumerate(self.orders):
            if o["KitchenStatus"] == "Ready for Pickup":
                ready += 1
                color_table_row(self.grid, i, "#5cf28e")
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
            QMessageBox.warning(self, "Not Ready", str(e))
            return
        finally:
            conn.close()
        self.on_changed()

    def serve_all(self):
        conn = db.connect()
        n = db.serve_all_ready(conn)
        conn.close()
        if n == 0:
            QMessageBox.information(self, "Orders", "No orders are ready for pickup yet.")
        self.on_changed()


class CashierPOSTab(QWidget):
    """Counter POS terminal for creating customer or walk-in orders."""

    def __init__(self, user_session, on_order_placed):
        super().__init__()
        self.user_session = user_session
        self.on_order_placed = on_order_placed
        self.all_active_items = []
        self.items = []

        lay = QHBoxLayout(self)
        lay.setSpacing(12)

        # Left: Customer selector + Menu table + Customization
        left = QGroupBox("Counter POS")
        ll = QVBoxLayout(left)
        ll.setSpacing(8)

        cust_row = QHBoxLayout()
        cust_row.addWidget(QLabel("Customer:"))
        self.cust = QComboBox()
        self.cust.currentIndexChanged.connect(self.on_customer)
        cust_row.addWidget(self.cust, 2)
        cust_row.addWidget(QLabel("Category:"))
        self.cat_filter = QComboBox()
        self.cat_filter.addItems(["All Categories"] + db.category_names())
        self.cat_filter.currentTextChanged.connect(self.populate_items)
        cust_row.addWidget(self.cat_filter, 1)
        ll.addLayout(cust_row)

        self.menu_grid = QTableWidget()
        self.menu_grid.itemSelectionChanged.connect(self.on_item_changed)
        ll.addWidget(self.menu_grid, 3)

        cust_box = QGroupBox("Item Options")
        cl = QVBoxLayout(cust_box)
        self.sel_label = make_label("Select a menu item", role="title")
        cl.addWidget(self.sel_label)
        self.opts = OptionsPanel()
        cl.addWidget(self.opts)

        add_row = QHBoxLayout()
        add_row.addWidget(QLabel("Qty:"))
        self.qty = QSpinBox()
        self.qty.setRange(1, 50)
        add_row.addWidget(self.qty)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Special instructions (optional)")
        add_row.addWidget(self.note, 2)
        self.add_btn = make_button("Add to Cart", self.add_item)
        add_row.addWidget(self.add_btn, 1)
        cl.addLayout(add_row)
        ll.addWidget(cust_box, 1)

        lay.addWidget(left, 3)

        # Right: Cart & Payment
        self.checkout = CartCheckoutWidget(["Cash", "Card"], "Complete Order", self.complete)
        lay.addWidget(self.checkout, 2)

    def refresh(self):
        conn = db.connect()
        cur = self.cust.currentData()
        self.cust.blockSignals(True)
        self.cust.clear()
        self.cust.addItem("Walk-in (no account)", None)
        for c in db.customers(conn):
            self.cust.addItem(f"{c['CustomerID']} — {c['FullName']} ({c['TierName']})", c["CustomerID"])
        self.cust.setCurrentIndex(max(0, self.cust.findData(cur)))
        self.cust.blockSignals(False)

        self.all_active_items = [dict(i) for i in db.menu_items(conn, include_archived=False)]
        conn.close()
        self.populate_items()
        self.on_customer()

    def populate_items(self):
        cat = self.cat_filter.currentText()
        self.items = [i for i in self.all_active_items if cat == "All Categories" or i["Category"] == cat]
        fill_table(
            self.menu_grid,
            ["Item", "Category", "Price", "Points"],
            [(i["ItemName"], i["Category"], money(i["FiatPrice"]), f"{i['PointPrice']:,} pts") for i in self.items],
            stretch_cols=(0, 1),
        )
        if self.items:
            self.menu_grid.selectRow(0)
        else:
            self.on_item_changed()

    def on_item_changed(self):
        r = self.menu_grid.currentRow()
        if r < 0 or r >= len(self.items):
            self.sel_label.setText("Select a menu item")
            self.opts.load(None)
            self.add_btn.setEnabled(False)
            return
        it = self.items[r]
        self.add_btn.setEnabled(True)
        self.sel_label.setText(f"{it['ItemName']} — {money(it['FiatPrice'])}")
        self.opts.load(it["ItemID"])

    def on_customer(self):
        self.checkout.set_customer(self.cust.currentData())

    def add_item(self):
        r = self.menu_grid.currentRow()
        if r < 0 or r >= len(self.items):
            return
        it = self.items[r]
        self.checkout.add_line(make_cart_line(it, self.qty.value(), self.opts.selected(), self.note.text().strip()))
        self.note.clear()
        self.qty.setValue(1)
        self.on_item_changed()

    def complete(self, table, order_type, cart, points, voucher_id, pay_method):
        try:
            oid, net = db.checkout(
                self.cust.currentData(),
                self.user_session["id"],
                table,
                order_type,
                cart,
                points,
                voucher_id,
                pay_method,
            )
        except db.CheckoutError as e:
            QMessageBox.warning(self, "Checkout Failed", str(e))
            return
        QMessageBox.information(
            self, "Order Complete",
            f"Order {oid} paid ({money(net)}).\nSent to kitchen.",
        )
        self.checkout.clear_cart()
        self.on_order_placed()
