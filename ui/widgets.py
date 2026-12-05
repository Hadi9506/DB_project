from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QMessageBox, QSpinBox, QTableWidget, QVBoxLayout, QWidget
)

import db
from ui.theme import fill_table, make_button, make_label, money


def make_cart_line(item, qty, opts, note):
    """Display/preview line. The database re-prices every line at checkout."""
    price = round(item["FiatPrice"] + sum(o["ExtraFiat"] for o in opts), 2)
    pts = int(item["PointPrice"] + sum(o["ExtraPoints"] for o in opts))
    label = " | ".join(p for p in (", ".join(o["OptionName"] for o in opts), note) if p)
    return dict(
        item_id=item["ItemID"],
        name=item["ItemName"],
        qty=qty,
        price=price,
        pts=pts,
        note=note,
        option_ids=sorted(o["OptionID"] for o in opts),
        label=label,
    )


def cart_add(cart, line):
    for existing in cart:
        if (
            existing["item_id"] == line["item_id"]
            and existing["option_ids"] == line["option_ids"]
            and existing["note"] == line["note"]
        ):
            existing["qty"] += line["qty"]
            return
    cart.append(line)


class OptionsPanel(QWidget):
    """Builds item customization widgets from ItemOption rows."""

    def __init__(self):
        super().__init__()
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 4, 0, 4)
        self.v.setSpacing(6)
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
            self.v.addWidget(make_label("Standard item — no extra options.", role="muted"))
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
                    extra = f" (+{money(o['ExtraFiat'])})" if o["ExtraFiat"] else ""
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


class CartCheckoutWidget(QWidget):
    """Shared Cart + Points/Voucher Settlement panel used by both Customer and Cashier POS."""

    def __init__(self, pay_methods, submit_label, on_complete):
        super().__init__()
        self.cart = []
        self.customer_id = None
        self.wallet_pts = 0
        self.on_complete = on_complete

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # Cart Group
        cart_box = QGroupBox("Current Order")
        cl = QVBoxLayout(cart_box)

        order_row = QHBoxLayout()
        self.otype = QComboBox()
        self.otype.addItems(["Dine-In", "Takeaway"])
        self.table = QSpinBox()
        self.table.setRange(1, 99)
        self.table.setValue(4)
        self.otype.currentTextChanged.connect(lambda t: self.table.setEnabled(t == "Dine-In"))
        order_row.addWidget(QLabel("Type:"))
        order_row.addWidget(self.otype, 1)
        order_row.addWidget(QLabel("Table #:"))
        order_row.addWidget(self.table)
        cl.addLayout(order_row)

        self.grid = QTableWidget()
        cl.addWidget(self.grid)

        cart_btns = QHBoxLayout()
        cart_btns.addWidget(make_button("Remove Item", self.remove_item, variant="secondary"))
        cart_btns.addWidget(make_button("Clear Cart", self.clear_cart, variant="danger"))
        cart_btns.addStretch()
        cl.addLayout(cart_btns)
        lay.addWidget(cart_box, 3)

        # Payment & Discounts Group
        pay_box = QGroupBox("Payment && Rewards")
        pl = QFormLayout(pay_box)
        pl.setSpacing(8)

        self.gross = QLabel("$0.00")
        self.wallet = QLabel("0 pts")
        self.points = QSpinBox()
        self.points.setSingleStep(100)
        self.points.valueChanged.connect(self.recalc)
        self.pdisc = QLabel("-$0.00")
        self.voucher = QComboBox()
        self.voucher.currentIndexChanged.connect(self.recalc)
        self.vdisc = QLabel("-$0.00")
        self.vmsg = make_label("", role="warn")
        self.vmsg.setWordWrap(True)
        self.net = make_label("$0.00", role="total")
        self.pay = QComboBox()
        self.pay.addItems(pay_methods)

        pl.addRow("Subtotal:", self.gross)
        pl.addRow("Wallet Points:", self.wallet)
        pl.addRow("Use Points (100 pts = $1):", self.points)
        pl.addRow("Points Discount:", self.pdisc)
        pl.addRow("Apply Voucher:", self.voucher)
        pl.addRow("Voucher Discount:", self.vdisc)
        pl.addRow("", self.vmsg)
        pl.addRow("Total Due:", self.net)
        pl.addRow("Payment Method:", self.pay)
        pl.addRow(make_button(submit_label, self._submit, variant="success"))
        lay.addWidget(pay_box, 2)

    def set_customer(self, customer_id):
        self.customer_id = customer_id
        conn = db.connect()
        cur_v = self.voucher.currentData()
        self.voucher.blockSignals(True)
        self.voucher.clear()
        self.voucher.addItem("None", None)
        wallet = 0
        if customer_id:
            profile = db.customer_profile(conn, customer_id)
            if profile:
                wallet = profile["CreditWalletBalance"]
            for v in db.vouchers(conn, customer_id, active_only=True):
                self.voucher.addItem(f"{v['VoucherID']} — {v['DealName']}", v["VoucherID"])
        if cur_v:
            self.voucher.setCurrentIndex(max(0, self.voucher.findData(cur_v)))
        self.voucher.blockSignals(False)
        conn.close()

        self.wallet_pts = wallet
        self.wallet.setText(f"{wallet:,} pts")
        self.points.setEnabled(bool(customer_id))
        self.voucher.setEnabled(bool(customer_id))
        self.recalc()

    def add_line(self, line):
        cart_add(self.cart, line)
        self.recalc()

    def remove_item(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.cart):
            del self.cart[r]
            self.recalc()

    def clear_cart(self):
        self.cart.clear()
        self.points.setValue(0)
        self.recalc()

    def recalc(self):
        fill_table(
            self.grid,
            ["#", "Item", "Qty", "Price", "Options / Note"],
            [
                (i + 1, l["name"], l["qty"], money(l["price"] * l["qty"]), l["label"] or "-")
                for i, l in enumerate(self.cart)
            ],
            stretch_cols=(1, 4),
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

    def _submit(self):
        if not self.cart:
            QMessageBox.information(self, "Empty Cart", "Add at least one item before checking out.")
            return
        self.on_complete(
            self.table.value(),
            self.otype.currentText(),
            self.cart,
            self.points.value(),
            self.voucher.currentData(),
            self.pay.currentText(),
        )
