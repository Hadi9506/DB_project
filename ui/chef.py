from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QMessageBox,
    QSpinBox, QTableWidget, QVBoxLayout, QWidget
)

import db
from ui.theme import color_table_row, fill_table, make_button, make_label


class ChefKitchenTab(QWidget):
    """Simplified kitchen queue and ingredient stock check for Chef staff."""

    def __init__(self):
        super().__init__()
        self.orders = []
        self.ings = []

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        # Top Panel: Live Kitchen Orders
        orders_box = QGroupBox("Live Kitchen Orders")
        ol = QVBoxLayout(orders_box)

        self.summary = make_label("", role="kpi")
        ol.addWidget(self.summary)

        self.queue = QTableWidget()
        ol.addWidget(self.queue)

        order_btns = QHBoxLayout()
        order_btns.addWidget(make_button("Start Preparing", lambda: self._set_status("In Preparation")))
        order_btns.addWidget(make_button("Mark Ready for Pickup", lambda: self._set_status("Ready for Pickup"), variant="success"))
        order_btns.addWidget(make_button("Next Step", self.advance, variant="secondary"))
        order_btns.addStretch()
        ol.addLayout(order_btns)
        lay.addWidget(orders_box, 3)

        # Bottom Panel: Simple Kitchen Stock Check
        stock_box = QGroupBox("Kitchen Stock Check")
        sl = QVBoxLayout(stock_box)

        self.stock = QTableWidget()
        sl.addWidget(self.stock)

        stock_btns = QHBoxLayout()
        stock_btns.addWidget(QLabel("Add Stock:"))
        self.rs = QSpinBox()
        self.rs.setRange(1, 1000)
        self.rs.setValue(20)
        stock_btns.addWidget(self.rs)
        stock_btns.addWidget(make_button("Restock Item", self.restock, variant="success"))
        stock_btns.addStretch()
        sl.addLayout(stock_btns)
        lay.addWidget(stock_box, 2)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

    def refresh(self):
        keep_order = None
        r = self.queue.currentRow()
        if 0 <= r < len(self.orders):
            keep_order = self.orders[r]["OrderID"]

        keep_ing = None
        ri = self.stock.currentRow()
        if 0 <= ri < len(self.ings):
            keep_ing = self.ings[ri]["IngredientID"]

        conn = db.connect()
        self.orders = [dict(o) for o in db.kitchen_queue(conn)]
        self.ings = [dict(i) for i in db.ingredients(conn)]
        conn.close()

        fill_table(
            self.queue,
            ["Order #", "Table / Takeaway", "Items to Prepare", "Order Time", "Status"],
            [
                (
                    o["OrderID"],
                    f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
                    o["Items"],
                    o["OrderTimestamp"][11:16],
                    o["KitchenStatus"],
                )
                for o in self.orders
            ],
            stretch_cols=(2,),
        )

        preparing = 0
        ready = 0
        for i, o in enumerate(self.orders):
            st = o["KitchenStatus"]
            if st == "Ready for Pickup":
                ready += 1
                color_table_row(self.queue, i, "#5cf28e")
            elif st == "In Preparation":
                preparing += 1
                color_table_row(self.queue, i, "#ffb347")
            if o["OrderID"] == keep_order:
                self.queue.selectRow(i)

        self.summary.setText(
            f"{len(self.orders)} active order(s)   |   {preparing} preparing   |   {ready} ready for pickup"
        )

        fill_table(
            self.stock,
            ["Ingredient Name", "In Stock", "Minimum Needed", "Unit", "Stock Status"],
            [
                (
                    i["IngredientName"],
                    f"{i['CurrentStock']:g}",
                    f"{i['LowStockThreshold']:g}",
                    i["MeasurementUnit"],
                    "Low Stock" if i["CurrentStock"] <= i["LowStockThreshold"] else "Adequate",
                )
                for i in self.ings
            ],
            stretch_cols=(0,),
        )

        for row_idx, i in enumerate(self.ings):
            if i["CurrentStock"] <= i["LowStockThreshold"]:
                color_table_row(self.stock, row_idx, "#ff6b6b")
            if i["IngredientID"] == keep_ing:
                self.stock.selectRow(row_idx)

    def _selected_order(self):
        r = self.queue.currentRow()
        if 0 <= r < len(self.orders):
            return self.orders[r]
        QMessageBox.information(self, "Kitchen Queue", "Select an order first.")
        return None

    def _set_status(self, target_status):
        order = self._selected_order()
        if not order:
            return
        conn = db.connect()
        try:
            db.set_kitchen_status(conn, order["OrderID"], target_status)
        except ValueError as e:
            QMessageBox.warning(self, "Status Update", str(e))
            return
        finally:
            conn.close()
        self.refresh()

    def advance(self):
        order = self._selected_order()
        if not order:
            return
        conn = db.connect()
        try:
            db.advance_status(conn, order["OrderID"])
        except ValueError as e:
            QMessageBox.warning(self, "Status Update", str(e))
            return
        finally:
            conn.close()
        self.refresh()

    def restock(self):
        r = self.stock.currentRow()
        if not (0 <= r < len(self.ings)):
            QMessageBox.information(self, "Kitchen Stock", "Select an ingredient first.")
            return
        conn = db.connect()
        db.restock(conn, self.ings[r]["IngredientID"], self.rs.value())
        conn.close()
        self.refresh()
