from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QSpinBox, QTableWidget, QTabWidget,
    QVBoxLayout, QWidget
)

import db
from ui.auth import StaffDialog, ask_new_password
from ui.theme import color_table_row, fill_table, make_button, make_label, money


class KitchenTab(QWidget):
    """Active kitchen queue and ingredient inventory restocking."""

    def __init__(self):
        super().__init__()
        self.orders = []
        self.ings = []

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        g1 = QGroupBox("Kitchen Order Queue")
        l1 = QVBoxLayout(g1)
        self.queue = QTableWidget()
        l1.addWidget(self.queue)
        row1 = QHBoxLayout()
        row1.addWidget(make_button("Advance Selected Order Status", self.advance))
        row1.addStretch()
        l1.addLayout(row1)
        lay.addWidget(g1, 1)

        g2 = QGroupBox("Ingredient Stock")
        l2 = QVBoxLayout(g2)
        self.stock = QTableWidget()
        l2.addWidget(self.stock)
        rb = QHBoxLayout()
        rb.addWidget(QLabel("Restock Amount:"))
        self.rs = QSpinBox()
        self.rs.setRange(1, 1000)
        self.rs.setValue(20)
        rb.addWidget(self.rs)
        rb.addWidget(make_button("Restock Selected", self.restock, variant="success"))
        rb.addStretch()
        l2.addLayout(rb)
        lay.addWidget(g2, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

    def refresh(self):
        conn = db.connect()
        self.orders = db.kitchen_queue(conn)
        fill_table(
            self.queue,
            ["Order", "Table / Type", "Items", "Time", "Status"],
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
        self.ings = db.ingredients(conn)
        fill_table(
            self.stock,
            ["ID", "Ingredient", "In Stock", "Threshold", "Unit", "Status"],
            [
                (
                    i["IngredientID"],
                    i["IngredientName"],
                    f"{i['CurrentStock']:g}",
                    f"{i['LowStockThreshold']:g}",
                    i["MeasurementUnit"],
                    "LOW STOCK" if i["CurrentStock"] <= i["LowStockThreshold"] else "Adequate",
                )
                for i in self.ings
            ],
            stretch_cols=(1,),
        )
        for r, i in enumerate(self.ings):
            if i["CurrentStock"] <= i["LowStockThreshold"]:
                color_table_row(self.stock, r, "#ff6b6b")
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


class ItemOptionsEditor(QWidget):
    """Editor for a selected menu item's customization options."""

    def __init__(self):
        super().__init__()
        self.item_id = None
        self.rows = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.header = make_label("Select a menu item on the left to manage its options.", role="muted")
        lay.addWidget(self.header)

        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select)
        lay.addWidget(self.grid)

        form = QFormLayout()
        self.group = QComboBox()
        self.group.setEditable(True)
        self.group.addItems(["Patty Type", "Add-on"])
        self.gtype = QComboBox()
        self.gtype.addItems(["Single", "Multi"])
        self.name = QLineEdit()
        self.name.setPlaceholderText("Option name (e.g. Extra Cheese)")
        self.fiat = QDoubleSpinBox()
        self.fiat.setRange(0, 99)
        self.fiat.setPrefix("+$")
        self.fiat.setDecimals(2)
        form.addRow("Group:", self.group)
        form.addRow("Selection:", self.gtype)
        form.addRow("Option Name:", self.name)
        form.addRow("Extra Price:", self.fiat)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addWidget(make_button("Add Option", self.on_add))
        btns.addWidget(make_button("Update Selected", self.on_update, variant="secondary"))
        btns.addWidget(make_button("Enable / Disable", self.on_toggle, variant="secondary"))
        lay.addLayout(btns)

    def set_item(self, item_id, item_name=None):
        self.item_id = item_id
        self.header.setText(f"Options for: {item_name}" if item_id else "Select a menu item on the left.")
        self.refresh()

    def refresh(self):
        self.rows = []
        if self.item_id:
            conn = db.connect()
            self.rows = [dict(o) for o in db.item_options(conn, self.item_id, include_inactive=True)]
            conn.close()
        fill_table(
            self.grid,
            ["Group", "Type", "Option", "Extra", "Active"],
            [
                (o["GroupName"], o["GroupType"], o["OptionName"], money(o["ExtraFiat"]), "Yes" if o["IsActive"] else "No")
                for o in self.rows
            ],
            stretch_cols=(2,),
        )

    def on_select(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            o = self.rows[r]
            self.group.setCurrentText(o["GroupName"])
            self.gtype.setCurrentText(o["GroupType"])
            self.name.setText(o["OptionName"])
            self.fiat.setValue(o["ExtraFiat"])

    def _run(self, fn):
        if not self.item_id:
            QMessageBox.information(self, "Options", "Select a menu item first.")
            return
        conn = db.connect()
        try:
            fn(conn)
        except Exception as e:
            QMessageBox.warning(self, "Cannot Save", str(e))
            return
        finally:
            conn.close()
        self.refresh()

    def on_add(self):
        self._run(lambda c: db.save_option(c, None, self.item_id, self.group.currentText(), self.gtype.currentText(), self.name.text(), self.fiat.value()))

    def on_update(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            self._run(lambda c: db.save_option(c, self.rows[r]["OptionID"], self.item_id, self.group.currentText(), self.gtype.currentText(), self.name.text(), self.fiat.value()))

    def on_toggle(self):
        r = self.grid.currentRow()
        if 0 <= r < len(self.rows):
            o = self.rows[r]
            self._run(lambda c: db.set_option_active(c, o["OptionID"], not o["IsActive"]))


class MenuTab(QWidget):
    """Side-by-side Menu Catalog and Item / Options Editor."""

    def __init__(self, on_changed):
        super().__init__()
        self.on_changed = on_changed
        self.cur_id = None
        self.items = []

        lay = QHBoxLayout(self)
        lay.setSpacing(12)

        # Left: Catalog table
        left = QGroupBox("Menu Catalog")
        ll = QVBoxLayout(left)
        self.grid = QTableWidget()
        self.grid.itemSelectionChanged.connect(self.on_select)
        ll.addWidget(self.grid)

        left_btns = QHBoxLayout()
        left_btns.addWidget(make_button("New Item", self.clear_form, variant="secondary"))
        left_btns.addWidget(make_button("Archive / Restore", self.on_archive, variant="secondary"))
        left_btns.addStretch()
        ll.addLayout(left_btns)
        lay.addWidget(left, 3)

        # Right: Tabbed Item Form & Options Editor
        right_tabs = QTabWidget()

        item_tab = QWidget()
        il = QVBoxLayout(item_tab)
        f = QFormLayout()
        f.setSpacing(10)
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
        self.streak.setSuffix(" target (0 = none)")

        f.addRow("Item Name:", self.name)
        f.addRow("Category:", self.cat)
        f.addRow("Prep Time:", self.prep)
        f.addRow("Price ($):", self.fiat)
        f.addRow("Points Cost:", self.pts)
        f.addRow("Score / Record Target:", self.streak)
        il.addLayout(f)
        il.addWidget(make_button("Save Item", self.on_save))
        il.addStretch()
        right_tabs.addTab(item_tab, "Item Details")

        self.opt_editor = ItemOptionsEditor()
        right_tabs.addTab(self.opt_editor, "Customizations")

        lay.addWidget(right_tabs, 2)

    def refresh(self):
        conn = db.connect()
        self.items = db.menu_items(conn)
        conn.close()
        fill_table(
            self.grid,
            ["ID", "Item", "Category", "Price", "Points", "Prep", "Record Target", "Archived"],
            [
                (
                    i["ItemID"],
                    i["ItemName"],
                    i["Category"],
                    money(i["FiatPrice"]),
                    f"{i['PointPrice']:,}",
                    f"{i['PrepTimeMinutes']}m",
                    f"{i['DirectKillstreakRule']}" if i["DirectKillstreakRule"] else "-",
                    "Yes" if i["IsArchived"] else "",
                )
                for i in self.items
            ],
            stretch_cols=(1, 2),
        )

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
        self.opt_editor.set_item(self.cur_id, i["ItemName"])

    def on_save(self):
        conn = db.connect()
        try:
            db.save_menu_item(
                conn, self.cur_id, self.name.text(), self.cat.currentText(),
                self.fiat.value(), self.pts.value(), self.prep.value(), self.streak.value() or None,
            )
        except Exception as e:
            QMessageBox.warning(self, "Cannot Save", str(e))
            return
        finally:
            conn.close()
        self.clear_form()
        self.on_changed()

    def on_archive(self):
        if not self.cur_id:
            return
        conn = db.connect()
        arch = conn.execute("SELECT IsArchived FROM MenuItem WHERE ItemID=?", (self.cur_id,)).fetchone()[0]
        db.set_archived(conn, self.cur_id, not arch)
        conn.close()
        self.on_changed()


class ManagerOrdersTab(QWidget):
    """Order audit and revenue summary."""

    def __init__(self):
        super().__init__()
        self.all_orders = []

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        top = QGroupBox("Summary")
        tl = QHBoxLayout(top)
        self.kpi_label = make_label("", role="kpi")
        tl.addWidget(self.kpi_label)
        tl.addStretch()
        tl.addWidget(QLabel("Staff Filter:"))
        self.emp_filter = QComboBox()
        self.emp_filter.currentIndexChanged.connect(self.populate_table)
        tl.addWidget(self.emp_filter)
        lay.addWidget(top)

        g = QGroupBox("Order History")
        gl = QVBoxLayout(g)
        self.table = QTableWidget()
        gl.addWidget(self.table)
        lay.addWidget(g, 1)

    def refresh(self):
        conn = db.connect()
        self.all_orders = [dict(o) for o in db.all_orders_summary(conn)]
        cur_emp = self.emp_filter.currentData()
        self.emp_filter.blockSignals(True)
        self.emp_filter.clear()
        self.emp_filter.addItem("All Orders", None)
        for c in db.cashiers(conn):
            self.emp_filter.addItem(f"{c['FullName']} ({c['EmployeeID']})", c["EmployeeID"])
        if cur_emp:
            self.emp_filter.setCurrentIndex(max(0, self.emp_filter.findData(cur_emp)))
        self.emp_filter.blockSignals(False)
        conn.close()
        self.populate_table()

    def populate_table(self):
        emp_id = self.emp_filter.currentData()
        rows = [o for o in self.all_orders if not emp_id or o["ProcessedByEmpID"] == emp_id]
        total_gross = sum(o["GrossFiatTotal"] for o in rows)
        total_net = sum(o["NetPayableFiat"] for o in rows)
        total_pts = sum(o["PointsRedeemed"] for o in rows)
        self.kpi_label.setText(
            f"Orders: {len(rows)}   |   Gross: {money(total_gross)}   |   "
            f"Net Collected: {money(total_net)}   |   Points Redeemed: {total_pts:,} pts"
        )
        fill_table(
            self.table,
            ["Order", "Time", "Customer", "Processed By", "Type", "Items", "Gross", "Pts Disc", "Voucher", "Net Paid", "Method", "Status"],
            [
                (
                    o["OrderID"],
                    o["OrderTimestamp"][:16],
                    o["CustomerDisplay"],
                    o["ProcessedByDisplay"],
                    f"Table {o['TableNumber']}" if o["OrderType"] == "Dine-In" else "Takeaway",
                    o["ItemsSummary"],
                    money(o["GrossFiatTotal"]),
                    f"-{money(o['PointDiscountFiat'])}" if o["PointDiscountFiat"] else "-",
                    f"-{money(o['VoucherDiscountFiat'])}" if o["VoucherDiscountFiat"] else "-",
                    money(o["NetPayableFiat"]),
                    o["PaymentMethod"],
                    o["KitchenStatus"],
                )
                for o in rows
            ],
            stretch_cols=(2, 3, 5),
        )


class ManagerGameDealsTab(QWidget):
    """Cleanly separated sub-tabs for Customer Scores, Deal Rules, and Customer Vouchers."""

    def __init__(self, on_changed):
        super().__init__()
        self.on_changed = on_changed
        self.cur_session_id = None
        self.cur_deal_id = None
        self.cur_voucher_id = None
        self.sessions_list = []
        self.deals_list = []
        self.vouchers_list = []

        lay = QVBoxLayout(self)
        self.subtabs = QTabWidget()
        self.subtabs.addTab(self._build_scores_tab(), "Customer Scores")
        self.subtabs.addTab(self._build_deals_tab(), "Deal Rules")
        self.subtabs.addTab(self._build_vouchers_tab(), "Customer Vouchers")
        lay.addWidget(self.subtabs)

    def _build_scores_tab(self):
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setSpacing(12)

        left = QVBoxLayout()
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Customer:"))
        self.cust_filter = QComboBox()
        self.cust_filter.currentIndexChanged.connect(self.refresh_sessions)
        frow.addWidget(self.cust_filter, 1)
        left.addLayout(frow)
        self.sess_table = QTableWidget()
        self.sess_table.itemSelectionChanged.connect(self.on_select_session)
        left.addWidget(self.sess_table)
        lay.addLayout(left, 3)

        box = QGroupBox("Edit Session Score")
        sf = QFormLayout(box)
        sf.setSpacing(10)
        self.lbl_sess_id = make_label("Select a session", role="muted")
        self.cb_sess_game = QComboBox()
        self.cb_sess_game.addItems(["Standn't", "Bucket List"])
        self.sp_time = QDoubleSpinBox(); self.sp_time.setRange(0, 60.0); self.sp_time.setDecimals(1); self.sp_time.setSuffix(" s")
        self.sp_hoops = QSpinBox(); self.sp_hoops.setRange(0, 200)
        self.sp_pts = QSpinBox(); self.sp_pts.setRange(0, 50000)
        self.cb_sess_deal = QComboBox()
        sf.addRow("Session:", self.lbl_sess_id)
        sf.addRow("Game:", self.cb_sess_game)
        sf.addRow("Survival Time (s):", self.sp_time)
        sf.addRow("Hoops Scored:", self.sp_hoops)
        sf.addRow("Points Earned:", self.sp_pts)
        sf.addRow("Unlocked Deal:", self.cb_sess_deal)
        sf.addRow(make_button("Update Session", self.save_session))
        lay.addWidget(box, 2)
        return tab

    def _build_deals_tab(self):
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setSpacing(12)

        self.deals_table = QTableWidget()
        self.deals_table.itemSelectionChanged.connect(self.on_select_deal)
        lay.addWidget(self.deals_table, 3)

        box = QGroupBox("Deal Rule")
        df = QFormLayout(box)
        df.setSpacing(10)
        self.ed_deal_name = QLineEdit()
        self.cb_deal_type = QComboBox()
        self.cb_deal_type.addItems(["FreeItem", "PercentOff"])
        self.cb_deal_type.currentTextChanged.connect(self._toggle_deal_fields)
        self.cb_req_tier = QComboBox()
        self.sp_deal_streak = QSpinBox(); self.sp_deal_streak.setRange(1, 200)
        self.sp_deal_disc = QDoubleSpinBox(); self.sp_deal_disc.setRange(0, 100); self.sp_deal_disc.setSuffix("%")
        self.cb_free_item = QComboBox()
        self.ed_deal_exp = QLineEdit("2026-12-31")

        df.addRow("Deal Name:", self.ed_deal_name)
        df.addRow("Deal Type:", self.cb_deal_type)
        df.addRow("Min Rank Required:", self.cb_req_tier)
        df.addRow("Score / Record Target:", self.sp_deal_streak)
        df.addRow("Discount (%):", self.sp_deal_disc)
        df.addRow("Free Item:", self.cb_free_item)
        df.addRow("Expires:", self.ed_deal_exp)

        btns = QHBoxLayout()
        btns.addWidget(make_button("Save Rule", self.save_deal))
        btns.addWidget(make_button("New Rule", self.clear_deal_form, variant="secondary"))
        df.addRow(btns)
        lay.addWidget(box, 2)
        self._toggle_deal_fields(self.cb_deal_type.currentText())
        return tab

    def _build_vouchers_tab(self):
        tab = QWidget()
        lay = QHBoxLayout(tab)
        lay.setSpacing(12)

        self.vch_table = QTableWidget()
        self.vch_table.itemSelectionChanged.connect(self.on_select_voucher)
        lay.addWidget(self.vch_table, 3)

        box = QGroupBox("Issue / Edit Voucher")
        vf = QFormLayout(box)
        vf.setSpacing(10)
        self.lbl_vch_id = make_label("New Voucher", role="muted")
        self.cb_vch_cust = QComboBox()
        self.cb_vch_deal = QComboBox()
        self.ed_vch_exp = QLineEdit("2026-12-31")
        self.cb_vch_status = QComboBox()
        self.cb_vch_status.addItems(["Active", "Redeemed", "Expired"])

        vf.addRow("Voucher:", self.lbl_vch_id)
        vf.addRow("Customer:", self.cb_vch_cust)
        vf.addRow("Deal:", self.cb_vch_deal)
        vf.addRow("Expires:", self.ed_vch_exp)
        vf.addRow("Status:", self.cb_vch_status)

        btns = QHBoxLayout()
        btns.addWidget(make_button("Save / Issue", self.save_voucher))
        btns.addWidget(make_button("New Voucher", self.clear_voucher_form, variant="secondary"))
        vf.addRow(btns)
        lay.addWidget(box, 2)
        return tab

    def _toggle_deal_fields(self, dtype):
        is_pct = dtype == "PercentOff"
        self.sp_deal_disc.setEnabled(is_pct)
        self.cb_free_item.setEnabled(not is_pct)

    def refresh(self):
        conn = db.connect()
        cur_c = self.cust_filter.currentData()
        self.cust_filter.blockSignals(True)
        self.cust_filter.clear()
        self.cust_filter.addItem("All Customers", None)
        self.cb_vch_cust.clear()
        for c in db.customers(conn):
            label = f"{c['CustomerID']} — {c['FullName']} ({c['TierName']})"
            self.cust_filter.addItem(label, c["CustomerID"])
            self.cb_vch_cust.addItem(label, c["CustomerID"])
        if cur_c:
            self.cust_filter.setCurrentIndex(max(0, self.cust_filter.findData(cur_c)))
        self.cust_filter.blockSignals(False)

        self.cb_req_tier.clear()
        for t in db.tiers(conn):
            self.cb_req_tier.addItem(f"Tier {t['TierID']} — {t['TierName']}", t["TierID"])

        self.cb_free_item.clear()
        self.cb_free_item.addItem("None", None)
        for m in db.menu_items(conn, include_archived=False):
            self.cb_free_item.addItem(f"{m['ItemID']} — {m['ItemName']}", m["ItemID"])

        self.deals_list = [dict(d) for d in db.deals(conn)]
        self.cb_sess_deal.clear()
        self.cb_sess_deal.addItem("None", None)
        self.cb_vch_deal.clear()
        for d in self.deals_list:
            self.cb_sess_deal.addItem(f"{d['DealID']} — {d['DealName']}", d["DealID"])
            self.cb_vch_deal.addItem(f"{d['DealID']} — {d['DealName']} (Min: {d['TierName']})", d["DealID"])

        fill_table(
            self.deals_table,
            ["ID", "Deal Name", "Type", "Min Rank", "Record Target", "Reward", "Expires"],
            [
                (
                    d["DealID"],
                    d["DealName"],
                    d["DealType"],
                    d["TierName"],
                    d["KillstreakTrigger"],
                    f"{d['DiscountValue']:g}% Off" if d["DiscountValue"] else (d["FreeMenuItemID"] or "-"),
                    d["ExpirationDate"],
                )
                for d in self.deals_list
            ],
            stretch_cols=(1,),
        )

        self.vouchers_list = [dict(v) for v in db.vouchers(conn)]
        fill_table(
            self.vch_table,
            ["Voucher", "Customer", "Rank", "Deal", "Min Rank", "Expires", "Status"],
            [
                (
                    v["VoucherID"],
                    v["FullName"],
                    v["CustTierName"],
                    v["DealName"],
                    v["ReqTierName"],
                    v["ExpiresAt"],
                    v["VoucherStatus"],
                )
                for v in self.vouchers_list
            ],
            stretch_cols=(1, 3),
        )
        conn.close()
        self.refresh_sessions()

    def refresh_sessions(self):
        conn = db.connect()
        self.sessions_list = [dict(s) for s in db.session_history(conn, self.cust_filter.currentData())]
        conn.close()
        fill_table(
            self.sess_table,
            ["Session", "Customer", "Game", "Rank", "Date", "Survival Time (s)", "Hoops Scored", "Points Earned", "Deal Unlocked"],
            [
                (
                    s["SessionID"],
                    s["FullName"],
                    s["GameName"],
                    s["TierName"],
                    s["PlayedAt"][:16],
                    f"{s['SurvivalTimeSec']:.1f}s" if s["GameName"] == "Standn't" else "-",
                    s["HoopsScored"] if s["GameName"] == "Bucket List" else "-",
                    f"{s['PointsEarned']:,} pts",
                    s["DealName"] or "-",
                )
                for s in self.sessions_list
            ],
            stretch_cols=(1, 8),
        )

    def on_select_session(self):
        r = self.sess_table.currentRow()
        if 0 <= r < len(self.sessions_list):
            s = self.sessions_list[r]
            self.cur_session_id = s["SessionID"]
            self.lbl_sess_id.setText(f"{s['SessionID']} ({s['FullName']})")
            self.cb_sess_game.setCurrentText(s["GameName"])
            self.sp_time.setValue(float(s["SurvivalTimeSec"]))
            self.sp_hoops.setValue(int(s["HoopsScored"]))
            self.sp_pts.setValue(s["PointsEarned"])
            self.cb_sess_deal.setCurrentIndex(max(0, self.cb_sess_deal.findData(s["UnlockedDealID"])))

    def save_session(self):
        if not self.cur_session_id:
            QMessageBox.information(self, "Session", "Select a session row first.")
            return
        conn = db.connect()
        try:
            db.update_game_session(
                conn, self.cur_session_id, self.cb_sess_game.currentText(),
                self.sp_time.value(), self.sp_hoops.value(),
                self.sp_pts.value(), self.cb_sess_deal.currentData(),
            )
        except Exception as e:
            QMessageBox.warning(self, "Update Failed", str(e))
            return
        finally:
            conn.close()
        self.on_changed()

    def on_select_deal(self):
        r = self.deals_table.currentRow()
        if 0 <= r < len(self.deals_list):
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
                self.sp_deal_disc.value(), self.cb_free_item.currentData(), self.ed_deal_exp.text(),
            )
        except Exception as e:
            QMessageBox.warning(self, "Cannot Save Rule", str(e))
            return
        finally:
            conn.close()
        self.clear_deal_form()
        self.on_changed()

    def on_select_voucher(self):
        r = self.vch_table.currentRow()
        if 0 <= r < len(self.vouchers_list):
            v = self.vouchers_list[r]
            self.cur_voucher_id = v["VoucherID"]
            self.lbl_vch_id.setText(v["VoucherID"])
            self.cb_vch_cust.setCurrentIndex(max(0, self.cb_vch_cust.findData(v["CustomerID"])))
            self.cb_vch_deal.setCurrentIndex(max(0, self.cb_vch_deal.findData(v["DealID"])))
            self.ed_vch_exp.setText(v["ExpiresAt"])
            self.cb_vch_status.setCurrentText(v["VoucherStatus"])

    def clear_voucher_form(self):
        self.cur_voucher_id = None
        self.lbl_vch_id.setText("New Voucher")
        self.cb_vch_status.setCurrentText("Active")
        self.vch_table.clearSelection()

    def save_voucher(self):
        conn = db.connect()
        try:
            db.save_customer_voucher(
                conn, self.cur_voucher_id, self.cb_vch_cust.currentData(),
                self.cb_vch_deal.currentData(), self.ed_vch_exp.text(), self.cb_vch_status.currentText(),
            )
        except Exception as e:
            QMessageBox.warning(self, "Cannot Save Voucher", str(e))
            return
        finally:
            conn.close()
        self.clear_voucher_form()
        self.on_changed()


class UsersTab(QWidget):
    """Manage customer and staff accounts."""

    def __init__(self, current_id):
        super().__init__()
        self.current_id = current_id
        self.rows = []

        lay = QVBoxLayout(self)
        box = QGroupBox("Accounts")
        gl = QVBoxLayout(box)
        self.grid = QTableWidget()
        gl.addWidget(self.grid)

        row = QHBoxLayout()
        row.addWidget(make_button("Set / Reset Password", self.on_password))
        row.addWidget(make_button("Add Staff", self.on_add_staff, variant="success"))
        row.addWidget(make_button("Enable / Disable Staff", self.on_toggle, variant="secondary"))
        row.addWidget(make_button("Delete Staff", self.on_delete, variant="danger"))
        row.addStretch()
        gl.addLayout(row)
        lay.addWidget(box)

    def refresh(self):
        conn = db.connect()
        self.rows = [dict(r) for r in db.accounts_overview(conn)]
        conn.close()
        fill_table(
            self.grid,
            ["Type", "ID", "Name", "Email", "Role", "Password", "Active"],
            [
                (r["Kind"], r["Id"], r["FullName"], r["Email"], r["Role"], "Set" if r["HasLogin"] else "Not set", "Yes" if r["IsActive"] else "No")
                for r in self.rows
            ],
            stretch_cols=(2, 3),
        )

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
            QMessageBox.warning(self, "Password", str(e))
            return
        finally:
            conn.close()
        self.refresh()

    def on_add_staff(self):
        if StaffDialog().exec() == StaffDialog.DialogCode.Accepted:
            self.refresh()

    def on_delete(self):
        acc = self._selected()
        if not acc:
            return
        if acc["Kind"] != "Employee":
            QMessageBox.information(self, "Users", "Only staff accounts can be deleted here.")
            return
        if QMessageBox.question(
            self, "Delete Staff", f"Permanently delete {acc['FullName']} ({acc['Id']})?"
        ) != QMessageBox.StandardButton.Yes:
            return
        conn = db.connect()
        try:
            db.delete_employee(conn, acc["Id"], self.current_id)
        except ValueError as e:
            QMessageBox.warning(self, "Delete Staff", str(e))
            return
        finally:
            conn.close()
        self.refresh()

    def on_toggle(self):
        acc = self._selected()
        if not acc:
            return
        if acc["Kind"] != "Employee":
            QMessageBox.information(self, "Users", "Only staff accounts can be disabled here.")
            return
        if acc["Id"] == self.current_id:
            QMessageBox.warning(self, "Users", "You cannot disable your own account.")
            return
        conn = db.connect()
        try:
            db.set_employee_active(conn, acc["Id"], not acc["IsActive"])
        except ValueError as e:
            QMessageBox.warning(self, "Users", str(e))
            return
        finally:
            conn.close()
        self.refresh()
