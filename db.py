import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "targetbites.db")
SCHEMA_PATH = os.path.join(HERE, "database.sql")

KITCHEN_FLOW = ["Received", "In Preparation", "Ready for Pickup", "Served"]

SCHEMA_VERSION = 4            # must match PRAGMA user_version in database.sql
PBKDF2_ITERS = 200_000
MIN_PASSWORD_LEN = 8
ACCESS_ROLE = {"Cashier": "POS", "Chef": "Kitchen", "Manager": "Admin"}   # Employee.Designation -> AccessRole
LOGIN_ROLE_TO_DESIGNATION = {"Cashier": "Cashier", "Chef": "Chef", "Restaurant Manager": "Manager"}


class CheckoutError(Exception):
    pass


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None          # manual BEGIN/COMMIT for atomic checkout
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(pw):
    """Salted PBKDF2-HMAC-SHA256. Stored as pbkdf2_sha256$iters$salt$hash (no plaintext anywhere)."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(pw, stored):
    if not stored:
        return False
    try:
        algo, iters, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        test = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(iters))
    except ValueError:
        return False
    return hmac.compare_digest(test.hex(), dk)


def _check_password(pw):
    if len(pw or "") < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")


def init_db():
    """Drop and rebuild the database with demo data."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = connect()
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())
    _seed(conn)
    conn.close()


def ensure_db():
    """Create the DB on first run; rebuild (demo data only!) if the schema version is outdated."""
    if not os.path.exists(DB_PATH):
        init_db()
        return
    conn = connect()
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    if version != SCHEMA_VERSION:
        init_db()


def authenticate(role_type, identifier, password):
    """Check credentials stored in the database. role_type: Customer | Cashier | Restaurant Manager."""
    ident = identifier.strip()
    conn = connect()
    try:
        if role_type == "Customer":
            row = conn.execute(
                """SELECT CustomerID AS id, FullName AS name, Email, PasswordHash FROM Customer
                   WHERE UPPER(CustomerID)=UPPER(?) OR LOWER(Email)=LOWER(?)""", (ident, ident)).fetchone()
        else:
            designation = LOGIN_ROLE_TO_DESIGNATION.get(role_type)
            if not designation:
                return None
            row = conn.execute(
                """SELECT EmployeeID AS id, FullName AS name, Email, PasswordHash FROM Employee
                   WHERE (UPPER(EmployeeID)=UPPER(?) OR LOWER(Email)=LOWER(?))
                     AND Designation=? AND IsActive=1""", (ident, ident, designation)).fetchone()
        if not row or not verify_password(password, row["PasswordHash"]):
            return None
        return {"role": role_type, "id": row["id"], "name": row["name"], "email": row["Email"]}
    finally:
        conn.close()


def _seed(conn):
    many = lambda sql, rows: conn.executemany(sql, rows)
    many("INSERT INTO MenuCategory VALUES (?,?,?)", [
        (1, "Fast Food", "Burger"), (2, "Fast Food", "Pizza"), (3, "Fast Food", "Roll"),
        (4, "Beverage", "Cold Drink"), (5, "Beverage", "Water"),
    ])
    many("INSERT INTO PlayerTier VALUES (?,?,?,?,?)", [
        (1, "Rookie", 0, 1.0, 0),
        (2, "Sharpshooter", 500, 1.1, 0),
        (3, "Marksman", 1000, 1.2, 5),
        (4, "Elite", 3000, 1.5, 10)
    ])
    many("""INSERT INTO Employee (EmployeeID,FullName,Email,Designation,AccessRole)
            VALUES (?,?,?,?,?)""", [
        # No manager is seeded: the first-run setup screen creates the manager account.
        # Logins for the rows below are created by the manager (Users & Access tab).
        ("EMP-204", "Hadi Naqvi", "hadi@targetbites.com", "Cashier", "POS"),
        ("EMP-205", "Zara Ahmed", "zara@targetbites.com", "Cashier", "POS"),
        ("EMP-310", "Bilal Sheikh", "bilal@targetbites.com", "Chef", "Kitchen"),
    ])

    many("""INSERT INTO MenuItem (ItemID,ItemName,CategoryID,FiatPrice,PointPrice,PrepTimeMinutes,DirectKillstreakRule)
            VALUES (?,?,?,?,?,?,?)""", [
        # Fast Food: Burgers (chicken, beef; patty type = single/double; add-on = cheese, extra sauce)
        ("ITM-101", "Chicken Burger", 1, 5.50, 550, 10, 10),
        ("ITM-102", "Beef Burger", 1, 6.50, 650, 12, 12),

        # Fast Food: Pizza (tikka, fajita, malai boti; add-on = side dips: mayo, ketchup, bar b q)
        ("ITM-103", "Tikka Pizza", 2, 10.00, 1000, 15, 18),
        ("ITM-104", "Fajita Pizza", 2, 10.50, 1050, 15, 18),
        ("ITM-105", "Malai Boti Pizza", 2, 11.50, 1150, 16, 20),

        # Fast Food: Roll (chutney, chicken, chicken cheese, chicken mayo, chicken mayo cheese)
        ("ITM-106", "Chutney Roll", 3, 3.00, 300, 6, 6),
        ("ITM-107", "Chicken Roll", 3, 3.50, 350, 7, 7),
        ("ITM-108", "Chicken Cheese Roll", 3, 4.25, 425, 8, 8),
        ("ITM-109", "Chicken Mayo Roll", 3, 4.00, 400, 7, 8),
        ("ITM-110", "Chicken Mayo Cheese Roll", 3, 4.75, 475, 8, 9),

        # Beverage: Cold Drink (Pepsi, Sprite, Coke, 7up, Fanta; all 250 ml)
        ("ITM-111", "Pepsi (250 ml)", 4, 1.50, 150, 1, 3),
        ("ITM-112", "Sprite (250 ml)", 4, 1.50, 150, 1, 3),
        ("ITM-113", "Coke (250 ml)", 4, 1.50, 150, 1, 3),
        ("ITM-114", "7up (250 ml)", 4, 1.50, 150, 1, 3),
        ("ITM-115", "Fanta (250 ml)", 4, 1.50, 150, 1, 3),

        # Beverage: Water (250 ml, 1 Liter)
        ("ITM-116", "Water (250 ml)", 5, 1.00, 100, 1, 2),
        ("ITM-117", "Water (1 Liter)", 5, 2.00, 200, 1, 4),
    ])

    many("""INSERT INTO Ingredient (IngredientID,IngredientName,CurrentStock,LowStockThreshold,MeasurementUnit,UnitCost)
            VALUES (?,?,?,?,?,?)""", [
        ("ING-01", "Burger Buns", 45, 20, "Units", 0.30),
        ("ING-02", "Chicken Patties", 30, 15, "Units", 0.80),
        ("ING-03", "Beef Patties", 14, 15, "Units", 0.95),
        ("ING-04", "Pizza Dough Bases", 25, 10, "Units", 1.10),
        ("ING-05", "Paratha Roll Wraps", 40, 15, "Units", 0.25),
        ("ING-06", "Cooked Chicken Strips", 18, 10, "Kilograms", 4.50),
        ("ING-07", "Cheese & Sauces Pack", 35, 10, "Units", 0.50),
        ("ING-08", "250ml Cold Drink Bottles", 12, 15, "Units", 0.60),
        ("ING-09", "Mineral Water Bottles", 30, 10, "Units", 0.35),
    ])

    many("INSERT INTO RecipeBOM VALUES (?,?,?)", [
        ("ITM-101", "ING-01", 1), ("ITM-101", "ING-02", 1), ("ITM-101", "ING-07", 0.5),
        ("ITM-102", "ING-01", 1), ("ITM-102", "ING-03", 1), ("ITM-102", "ING-07", 0.5),
        ("ITM-103", "ING-04", 1), ("ITM-103", "ING-06", 0.20), ("ITM-103", "ING-07", 1),
        ("ITM-104", "ING-04", 1), ("ITM-104", "ING-06", 0.20), ("ITM-104", "ING-07", 1),
        ("ITM-105", "ING-04", 1), ("ITM-105", "ING-06", 0.25), ("ITM-105", "ING-07", 1.2),
        ("ITM-106", "ING-05", 1), ("ITM-106", "ING-06", 0.10),
        ("ITM-107", "ING-05", 1), ("ITM-107", "ING-06", 0.12),
        ("ITM-108", "ING-05", 1), ("ITM-108", "ING-06", 0.12), ("ITM-108", "ING-07", 0.5),
        ("ITM-109", "ING-05", 1), ("ITM-109", "ING-06", 0.12), ("ITM-109", "ING-07", 0.4),
        ("ITM-110", "ING-05", 1), ("ITM-110", "ING-06", 0.12), ("ITM-110", "ING-07", 0.8),
        ("ITM-111", "ING-08", 1),
        ("ITM-112", "ING-08", 1),
        ("ITM-113", "ING-08", 1),
        ("ITM-114", "ING-08", 1),
        ("ITM-115", "ING-08", 1),
        ("ITM-116", "ING-09", 1),
        ("ITM-117", "ING-09", 1),
    ])

    _seed_options(conn)

    # PromoDeals with distinct RequiredTierID (KillstreakTrigger acts as Record Target: seconds in Standn't or hoops in Bucket List)
    many("""INSERT INTO PromoDeal (DealID,DealName,DealType,RequiredTierID,KillstreakTrigger,PointsCost,DiscountValue,FreeMenuItemID,ExpirationDate)
            VALUES (?,?,?,?,?,?,?,?,?)""", [
        ("DL-01", "Free Chicken Burger Deal", "FreeItem", 3, 20, 0, None, "ITM-101", "2026-12-31"),
        ("DL-02", "10% Off Total Order", "PercentOff", 2, 12, 0, 10, None, "2026-12-31"),
        ("DL-03", "Free Pepsi (250 ml) Voucher", "FreeItem", 1, 8, 0, None, "ITM-111", "2026-12-31"),
        ("DL-04", "Elite 25% Off VIP Deal", "PercentOff", 4, 25, 0, 25, None, "2026-12-31"),
    ])

    many("""INSERT INTO Customer (CustomerID,FullName,Email,PhoneNumber,CreditWalletBalance,LifetimePoints,TierID)
            VALUES (?,?,?,?,?,?,?)""", [
        ("CUST-10047", "Mughees Siddiqui", "mughees@example.com", "0300-1000047", 1450, 1600, 3),
        ("CUST-10381", "Hadi Naqvi", "hadi.c@example.com", "0300-1000381", 600, 650, 2),
        ("CUST-10003", "Sara Khan", "sara@example.com", "0300-1000003", 3200, 3900, 4),
        ("CUST-10100", "Omar Farooq", "omar@example.com", "0300-1000100", 0, 0, 1),
    ])

    many("""INSERT INTO GameSession
            (SessionID,CustomerID,GameName,PlayedAt,SurvivalTimeSec,HoopsScored,PointsEarned,UnlockedDealID)
            VALUES (?,?,?,?,?,?,?,?)""", [
        ("GS-850", "CUST-10047", "Bucket List", "2026-09-10 14:15:00", 0.0, 6, 180, None),
        ("GS-871", "CUST-10047", "Standn't", "2026-09-11 20:10:00", 38.5, 0, 462, "DL-01"),
        ("GS-884", "CUST-10047", "Bucket List", "2026-09-12 17:45:00", 0.0, 12, 420, "DL-02"),
        ("GS-901", "CUST-10047", "Bucket List", "2026-09-12 18:20:00", 0.0, 10, 340, "DL-03"),
        ("GS-902", "CUST-10003", "Standn't", "2026-09-13 19:00:00", 52.0, 0, 780, "DL-03"),
        ("GS-903", "CUST-10381", "Standn't", "2026-09-13 21:30:00", 14.5, 0, 160, None),
    ])

    many("INSERT INTO CustomerVoucher VALUES (?,?,?,?,?,?,?)", [
        ("VCH-300", "CUST-10047", "DL-01", "GS-871", "2026-09-11 20:10:00", "2026-12-31", "Active"),
        ("VCH-301", "CUST-10047", "DL-02", "GS-884", "2026-09-12 17:45:00", "2026-12-31", "Active"),
        ("VCH-302", "CUST-10047", "DL-03", "GS-901", "2026-09-12 18:20:00", "2026-12-31", "Active"),
        ("VCH-303", "CUST-10003", "DL-03", "GS-902", "2026-09-13 19:00:00", "2026-12-31", "Active")
    ])

    today = date.today().isoformat()
    _seed_order(
        conn, "ORD-499", "CUST-10003", "EMP-204", None, "Takeaway", f"{today} 12:08:00",
        "Ready for Pickup",
        [("ITM-101", 1, ["Single Patty", "Cheese"], None), ("ITM-111", 1, [], None)],
        "Cash"
    )
    _seed_order(
        conn, "ORD-500", "CUST-10381", "EMP-205", 1, "Dine-In", f"{today} 11:40:00",
        "Served",
        [("ITM-103", 1, ["Mayo Dip", "Bar B Q Dip"], None)],
        "Card"
    )


def _seed_options(conn):
    """Customisation options as data (prices/stock impact editable by the manager)."""
    def add(item_id, group, gtype, name, fiat, default=0, bom=()):
        cur = conn.execute(
            """INSERT INTO ItemOption (ItemID,GroupName,GroupType,OptionName,ExtraFiat,ExtraPoints,IsDefault)
               VALUES (?,?,?,?,?,?,?)""", (item_id, group, gtype, name, fiat, round(fiat * 100), default))
        for ing, qty in bom:
            conn.execute("INSERT INTO OptionBOM VALUES (?,?,?)", (cur.lastrowid, ing, qty))

    for item_id, patty_ing in (("ITM-101", "ING-02"), ("ITM-102", "ING-03")):      # chicken / beef burger
        add(item_id, "Patty Type", "Single", "Single Patty", 0, 1)
        add(item_id, "Patty Type", "Single", "Double Patty", 2.00, 0, [(patty_ing, 1)])
        add(item_id, "Add-on", "Multi", "Cheese", 0.75, 0, [("ING-07", 0.5)])
        add(item_id, "Add-on", "Multi", "Extra Sauce", 0.50, 0, [("ING-07", 0.25)])
    for item_id in ("ITM-103", "ITM-104", "ITM-105"):                              # pizzas
        for dip in ("Mayo", "Ketchup", "Bar B Q"):
            add(item_id, "Add-on", "Multi", f"{dip} Dip", 0.50, 0, [("ING-07", 0.25)])


def _seed_order(conn, oid, cust, emp, table, otype, ts, status, lines, pay):
    cart = []
    for item_id, qty, opt_names, note in lines:
        ids = [conn.execute("SELECT OptionID FROM ItemOption WHERE ItemID=? AND OptionName=?",
                            (item_id, n)).fetchone()[0] for n in opt_names]
        cart.append(dict(item_id=item_id, qty=qty, option_ids=ids, note=note))
    priced, gross = price_cart(conn, cart)
    _insert_order(conn, oid, cust, emp, table, otype, ts, status, priced, gross, 0, 0.0, None, 0.0, gross, pay, "Paid")


# ---------------------------------------------------------------- queries
def tiers(conn):
    return conn.execute("SELECT * FROM PlayerTier ORDER BY TierID").fetchall()


def customers(conn):
    return conn.execute(
        """SELECT c.CustomerID, c.FullName, c.TierID, t.TierName, c.CreditWalletBalance, c.LifetimePoints
           FROM Customer c JOIN PlayerTier t ON t.TierID = c.TierID
           ORDER BY c.CustomerID"""
    ).fetchall()


def customer_profile(conn, cid):
    return conn.execute(
        """SELECT c.*, t.TierName FROM Customer c JOIN PlayerTier t ON t.TierID=c.TierID
           WHERE CustomerID=?""",
        (cid,)
    ).fetchone()


def next_tier(conn, lifetime):
    return conn.execute(
        "SELECT * FROM PlayerTier WHERE MinLifetimePoints > ? ORDER BY MinLifetimePoints LIMIT 1",
        (lifetime,)
    ).fetchone()


def session_history(conn, cid=None):
    q = """SELECT g.SessionID, g.CustomerID, c.FullName, t.TierName, g.GameName, g.PlayedAt,
                  g.SurvivalTimeSec, g.HoopsScored, g.PointsEarned, g.UnlockedDealID, p.DealName
           FROM GameSession g
           JOIN Customer c ON c.CustomerID = g.CustomerID
           JOIN PlayerTier t ON t.TierID = c.TierID
           LEFT JOIN PromoDeal p ON p.DealID = g.UnlockedDealID"""
    if cid:
        return conn.execute(q + " WHERE g.CustomerID=? ORDER BY g.PlayedAt DESC", (cid,)).fetchall()
    return conn.execute(q + " ORDER BY g.PlayedAt DESC").fetchall()


def customer_records(conn, cid):
    """Personal bests: Max Time Record (Standn't) and Max Hoops in One Try (Bucket List)."""
    row = conn.execute(
        """SELECT COALESCE(MAX(CASE WHEN GameName='Standn''t' THEN SurvivalTimeSec END), 0.0) AS max_time,
                  COALESCE(MAX(CASE WHEN GameName='Bucket List' THEN HoopsScored END), 0) AS max_hoops
           FROM GameSession WHERE CustomerID=?""",
        (cid,),
    ).fetchone()
    return {
        "max_time": round(float(row["max_time"]), 1),
        "max_hoops": int(row["max_hoops"]),
    }


customer_streaks = customer_records


def record_game_session(conn, customer_id, game_name, survival_time_sec, hoops_scored, base_points):
    """Record a completed mini-game session, award multiplied points, promote tier, and mint eligible voucher."""
    if game_name not in ("Standn't", "Bucket List"):
        raise ValueError("GameName must be 'Standn't' or 'Bucket List'.")
    survival_time_sec = round(max(0.0, float(survival_time_sec)), 1)
    hoops_scored = max(0, int(hoops_scored))
    base_points = max(0, int(base_points))
    record_metric = survival_time_sec if game_name == "Standn't" else hoops_scored

    conn.execute("BEGIN IMMEDIATE")
    try:
        cust = conn.execute(
            """SELECT c.CustomerID, c.CreditWalletBalance, c.LifetimePoints, c.TierID,
                      t.TierName, t.StreakMultiplierBonus
               FROM Customer c JOIN PlayerTier t ON t.TierID = c.TierID
               WHERE c.CustomerID=?""",
            (customer_id,),
        ).fetchone()
        if not cust:
            raise ValueError("Customer not found.")

        mult = float(cust["StreakMultiplierBonus"] or 1.0)
        points_earned = int(round(base_points * mult))
        new_wallet = cust["CreditWalletBalance"] + points_earned
        new_lifetime = cust["LifetimePoints"] + points_earned

        tier_row = conn.execute(
            "SELECT TierID, TierName FROM PlayerTier WHERE MinLifetimePoints <= ? ORDER BY MinLifetimePoints DESC LIMIT 1",
            (new_lifetime,),
        ).fetchone()
        new_tier_id = tier_row["TierID"]
        new_tier_name = tier_row["TierName"]

        conn.execute(
            """UPDATE Customer
               SET CreditWalletBalance=?, LifetimePoints=?, TierID=?
               WHERE CustomerID=?""",
            (new_wallet, new_lifetime, new_tier_id, customer_id),
        )

        deal = conn.execute(
            """SELECT DealID, DealName, ExpirationDate
               FROM PromoDeal
               WHERE IsActive=1
                 AND ExpirationDate >= date('now','localtime')
                 AND RequiredTierID <= ?
                 AND KillstreakTrigger <= ?
               ORDER BY RequiredTierID DESC, KillstreakTrigger DESC
               LIMIT 1""",
            (new_tier_id, record_metric),
        ).fetchone()

        max_gs = conn.execute(
            """SELECT COALESCE(MAX(num), 900) FROM (
                   SELECT CAST(SUBSTR(SessionID, 4) AS INTEGER) AS num FROM GameSession
                   UNION ALL
                   SELECT CAST(SUBSTR(SourceSessionID, 4) AS INTEGER) AS num FROM CustomerVoucher WHERE SourceSessionID IS NOT NULL
               )"""
        ).fetchone()[0]
        n = int(max_gs or 900) + 1
        session_id = f"GS-{n}"
        while conn.execute("SELECT 1 FROM GameSession WHERE SessionID=? UNION ALL SELECT 1 FROM CustomerVoucher WHERE SourceSessionID=?", (session_id, session_id)).fetchone():
            n += 1
            session_id = f"GS-{n}"

        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        deal_id = deal["DealID"] if deal else None

        conn.execute(
            """INSERT INTO GameSession
               (SessionID,CustomerID,GameName,PlayedAt,SurvivalTimeSec,HoopsScored,PointsEarned,UnlockedDealID)
               VALUES (?,?,?,?,?,?,?,?)""",
            (session_id, customer_id, game_name, now_ts, survival_time_sec, hoops_scored, points_earned, deal_id),
        )

        voucher_id = None
        if deal:
            existing_v = conn.execute(
                "SELECT VoucherID FROM CustomerVoucher WHERE SourceSessionID=?",
                (session_id,),
            ).fetchone()
            if existing_v:
                voucher_id = existing_v[0]
            else:
                vn = conn.execute(
                    "SELECT COALESCE(MAX(CAST(SUBSTR(VoucherID,5) AS INTEGER)),300)+1 FROM CustomerVoucher"
                ).fetchone()[0]
                voucher_id = f"VCH-{vn}"
                while conn.execute("SELECT 1 FROM CustomerVoucher WHERE VoucherID=?", (voucher_id,)).fetchone():
                    vn += 1
                    voucher_id = f"VCH-{vn}"
                conn.execute(
                    """INSERT OR IGNORE INTO CustomerVoucher
                       (VoucherID,CustomerID,DealID,SourceSessionID,IssuedAt,ExpiresAt,VoucherStatus)
                       VALUES (?,?,?,?,?,?, 'Active')""",
                    (voucher_id, customer_id, deal_id, session_id, now_ts, deal["ExpirationDate"]),
                )

        conn.execute("COMMIT")
        return {
            "session_id": session_id,
            "game_name": game_name,
            "survival_time_sec": survival_time_sec,
            "hoops_scored": hoops_scored,
            "multiplier": mult,
            "points_earned": points_earned,
            "new_wallet": new_wallet,
            "new_lifetime": new_lifetime,
            "old_tier": cust["TierName"],
            "new_tier": new_tier_name,
            "promoted": new_tier_id > cust["TierID"],
            "unlocked_deal": deal["DealName"] if deal else None,
            "voucher_id": voucher_id,
        }
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def update_game_session(conn, session_id, game_name, survival_time_sec, hoops_scored, points, deal_id):
    if game_name not in ("Standn't", "Bucket List"):
        raise ValueError("GameName must be 'Standn't' or 'Bucket List'.")
    survival_time_sec = round(max(0.0, float(survival_time_sec)), 1)
    hoops_scored = max(0, int(hoops_scored))
    points = max(0, int(points))
    old = conn.execute("SELECT * FROM GameSession WHERE SessionID=?", (session_id,)).fetchone()
    if not old:
        raise ValueError("Session not found.")
    diff_pts = points - old["PointsEarned"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            """UPDATE GameSession
               SET GameName=?, SurvivalTimeSec=?, HoopsScored=?, PointsEarned=?, UnlockedDealID=?
               WHERE SessionID=?""",
            (game_name, survival_time_sec, hoops_scored, points, deal_id or None, session_id)
        )
        if diff_pts != 0:
            conn.execute(
                """UPDATE Customer
                   SET CreditWalletBalance = MAX(0, CreditWalletBalance + ?),
                       LifetimePoints = MAX(0, LifetimePoints + ?)
                   WHERE CustomerID=?""",
                (diff_pts, diff_pts, old["CustomerID"])
            )
            # Re-evaluate Customer TierID based on updated LifetimePoints
            lp = conn.execute(
                "SELECT LifetimePoints FROM Customer WHERE CustomerID=?", (old["CustomerID"],)
            ).fetchone()[0]
            new_tier = conn.execute(
                "SELECT TierID FROM PlayerTier WHERE MinLifetimePoints <= ? ORDER BY MinLifetimePoints DESC LIMIT 1",
                (lp,)
            ).fetchone()[0]
            conn.execute("UPDATE Customer SET TierID=? WHERE CustomerID=?", (new_tier, old["CustomerID"]))
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def vouchers(conn, cid=None, active_only=False):
    q = """SELECT v.VoucherID, v.CustomerID, c.FullName, c.TierID AS CustTierID, ct.TierName AS CustTierName,
                  v.DealID, p.DealName, p.DealType, p.RequiredTierID, rt.TierName AS ReqTierName,
                  v.IssuedAt, v.ExpiresAt, v.VoucherStatus
           FROM CustomerVoucher v
           JOIN Customer c ON c.CustomerID = v.CustomerID
           JOIN PlayerTier ct ON ct.TierID = c.TierID
           JOIN PromoDeal p ON p.DealID = v.DealID
           JOIN PlayerTier rt ON rt.TierID = p.RequiredTierID"""
    conds, params = [], []
    if cid:
        conds.append("v.CustomerID=?")
        params.append(cid)
    if active_only:
        conds.append("v.VoucherStatus='Active' AND v.ExpiresAt >= date('now','localtime')")
    if conds:
        q += " WHERE " + " AND ".join(conds)
    return conn.execute(q + " ORDER BY v.IssuedAt DESC", params).fetchall()


def save_customer_voucher(conn, voucher_id, cust_id, deal_id, expires_at, status):
    """Manager creates or updates a CustomerVoucher, verifying customer rank eligibility."""
    cust = conn.execute(
        """SELECT c.CustomerID, c.FullName, c.TierID, t.TierName
           FROM Customer c JOIN PlayerTier t ON t.TierID=c.TierID WHERE c.CustomerID=?""",
        (cust_id,)
    ).fetchone()
    deal = conn.execute(
        """SELECT d.*, t.TierName AS ReqTierName
           FROM PromoDeal d JOIN PlayerTier t ON t.TierID=d.RequiredTierID WHERE d.DealID=?""",
        (deal_id,)
    ).fetchone()
    if not cust or not deal:
        raise ValueError("Customer or PromoDeal not found.")
    if cust["TierID"] < deal["RequiredTierID"]:
        raise ValueError(
            f"Rank Eligibility Error: {cust['FullName']} is {cust['TierName']} (Tier {cust['TierID']}), "
            f"but '{deal['DealName']}' requires at least {deal['ReqTierName']} (Tier {deal['RequiredTierID']})."
        )
    if voucher_id:
        conn.execute(
            """UPDATE CustomerVoucher
               SET CustomerID=?, DealID=?, ExpiresAt=?, VoucherStatus=?
               WHERE VoucherID=?""",
            (cust_id, deal_id, expires_at, status, voucher_id)
        )
        return voucher_id
    n = conn.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(VoucherID,5) AS INTEGER)),300)+1 FROM CustomerVoucher"
    ).fetchone()[0]
    vid = f"VCH-{n}"
    conn.execute(
        """INSERT INTO CustomerVoucher (VoucherID,CustomerID,DealID,SourceSessionID,IssuedAt,ExpiresAt,VoucherStatus)
           VALUES (?,?,?,NULL,?,?,?)""",
        (vid, cust_id, deal_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), expires_at, status)
    )
    return vid


def save_promo_deal(conn, deal_id, name, dtype, req_tier_id, streak, disc_val, free_item_id, exp_date):
    if not name.strip():
        raise ValueError("Deal Name is required.")
    if dtype == "PercentOff":
        free_item_id = None
        if not disc_val or disc_val <= 0:
            raise ValueError("PercentOff deal requires a discount percentage > 0.")
    else:
        disc_val = None
        if not free_item_id:
            raise ValueError("FreeItem deal requires selecting a Free Menu Item.")
    if deal_id:
        conn.execute(
            """UPDATE PromoDeal
               SET DealName=?, DealType=?, RequiredTierID=?, KillstreakTrigger=?,
                   DiscountValue=?, FreeMenuItemID=?, ExpirationDate=?
               WHERE DealID=?""",
            (name, dtype, req_tier_id, streak, disc_val, free_item_id, exp_date, deal_id)
        )
        return deal_id
    n = conn.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(DealID,4) AS INTEGER)),10)+1 FROM PromoDeal"
    ).fetchone()[0]
    did = f"DL-{n:02d}"
    conn.execute(
        """INSERT INTO PromoDeal (DealID,DealName,DealType,RequiredTierID,KillstreakTrigger,PointsCost,
                                  DiscountValue,FreeMenuItemID,ExpirationDate)
           VALUES (?,?,?,?,?,0,?,?,?)""",
        (did, name, dtype, req_tier_id, streak, disc_val, free_item_id, exp_date)
    )
    return did


def menu_items(conn, include_archived=True):
    q = """SELECT m.*, c.GroupName || ' - ' || c.CategoryName AS Category
           FROM MenuItem m JOIN MenuCategory c ON c.CategoryID = m.CategoryID"""
    if not include_archived:
        q += " WHERE m.IsArchived=0"
    return conn.execute(q + " ORDER BY m.ItemID").fetchall()


def deals(conn):
    return conn.execute(
        """SELECT d.*, t.TierName FROM PromoDeal d JOIN PlayerTier t ON t.TierID=d.RequiredTierID
           ORDER BY DealID"""
    ).fetchall()


def save_menu_item(conn, item_id, name, cat, fiat, pts, prep, streak):
    """cat is the category display name ('Fast Food - Burger'); it must exist in MenuCategory."""
    if not name.strip() or fiat <= 0 or pts <= 0:
        raise ValueError("Name required; prices must be > 0.")
    row = conn.execute("SELECT CategoryID FROM MenuCategory WHERE GroupName || ' - ' || CategoryName = ?",
                       (cat,)).fetchone()
    if not row:
        raise ValueError(f"Unknown category '{cat}'.")
    cat_id = row[0]
    if item_id:
        conn.execute(
            """UPDATE MenuItem SET ItemName=?,CategoryID=?,FiatPrice=?,PointPrice=?,PrepTimeMinutes=?,
               DirectKillstreakRule=? WHERE ItemID=?""", (name, cat_id, fiat, pts, prep, streak, item_id))
        return item_id
    n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(ItemID,5) AS INTEGER)),100)+1 FROM MenuItem").fetchone()[0]
    item_id = f"ITM-{n}"
    conn.execute(
        """INSERT INTO MenuItem (ItemID,ItemName,CategoryID,FiatPrice,PointPrice,PrepTimeMinutes,DirectKillstreakRule)
           VALUES (?,?,?,?,?,?,?)""", (item_id, name, cat_id, fiat, pts, prep, streak))
    return item_id


def set_archived(conn, item_id, flag):
    conn.execute("UPDATE MenuItem SET IsArchived=? WHERE ItemID=?", (1 if flag else 0, item_id))


def cashiers(conn):
    return conn.execute(
        "SELECT EmployeeID, FullName, Designation FROM Employee WHERE Designation IN ('Cashier','Manager') AND IsActive=1"
    ).fetchall()


def all_orders_summary(conn):
    """Manager order audit. ProcessedByEmpID is NULL for customer self-service orders."""
    return conn.execute(
        """SELECT o.OrderID,
                  COALESCE(o.CustomerID || ' (' || c.FullName || ')', 'Walk-In Customer') AS CustomerDisplay,
                  COALESCE(o.ProcessedByEmpID || ' - ' || e.FullName || ' (' || e.Designation || ')',
                           'Self-Service (customer app)') AS ProcessedByDisplay,
                  o.ProcessedByEmpID, o.OrderType, o.TableNumber, o.OrderTimestamp, o.KitchenStatus,
                  o.GrossFiatTotal, o.PointsRedeemed, o.PointDiscountFiat, o.AppliedVoucherID,
                  o.VoucherDiscountFiat, o.NetPayableFiat, o.PaymentMethod,
                  GROUP_CONCAT(t.LineText, ', ') AS ItemsSummary
           FROM CustomerOrder o
           LEFT JOIN Customer c ON c.CustomerID = o.CustomerID
           LEFT JOIN Employee e ON e.EmployeeID = o.ProcessedByEmpID
           JOIN OrderLineText t ON t.OrderID = o.OrderID
           GROUP BY o.OrderID
           ORDER BY o.OrderTimestamp DESC""").fetchall()


def customer_orders(conn, cid):
    """Order history for a single customer (both self-service and POS)."""
    return conn.execute(
        """SELECT o.OrderID, o.OrderTimestamp, o.OrderType, o.TableNumber,
                  GROUP_CONCAT(t.LineText, ', ') AS ItemsSummary,
                  o.NetPayableFiat, o.KitchenStatus, o.PaymentMethod
           FROM CustomerOrder o
           JOIN OrderLineText t ON t.OrderID = o.OrderID
           WHERE o.CustomerID=?
           GROUP BY o.OrderID
           ORDER BY o.OrderTimestamp DESC""",
        (cid,),
    ).fetchall()


def kitchen_queue(conn):
    return conn.execute(
        """SELECT o.OrderID, o.TableNumber, o.OrderType, o.OrderTimestamp, o.KitchenStatus,
                  GROUP_CONCAT(t.LineText, ', ') AS Items
           FROM CustomerOrder o JOIN OrderLineText t ON t.OrderID = o.OrderID
           WHERE o.PaymentStatus='Paid' AND o.KitchenStatus <> 'Served'
           GROUP BY o.OrderID ORDER BY o.OrderTimestamp""").fetchall()


def set_kitchen_status(conn, order_id, new_status):
    """Transition a paid kitchen order directly to a target KitchenStatus."""
    if new_status not in KITCHEN_FLOW:
        raise ValueError(f"Invalid status '{new_status}'.")
    row = conn.execute(
        "SELECT KitchenStatus, PaymentStatus FROM CustomerOrder WHERE OrderID=?",
        (order_id,),
    ).fetchone()
    if not row:
        raise ValueError("Order not found.")
    if row["PaymentStatus"] != "Paid":
        raise ValueError("Only paid orders can be updated in the kitchen.")
    cur_idx = KITCHEN_FLOW.index(row["KitchenStatus"])
    new_idx = KITCHEN_FLOW.index(new_status)
    if new_idx <= cur_idx:
        raise ValueError(f"{order_id} is already '{row['KitchenStatus']}'.")
    conn.execute("UPDATE CustomerOrder SET KitchenStatus=? WHERE OrderID=?", (new_status, order_id))


def advance_status(conn, order_id):
    cur = conn.execute("SELECT KitchenStatus FROM CustomerOrder WHERE OrderID=?", (order_id,)).fetchone()
    if not cur:
        raise ValueError("Order not found.")
    i = KITCHEN_FLOW.index(cur[0])
    if i < len(KITCHEN_FLOW) - 1:
        conn.execute("UPDATE CustomerOrder SET KitchenStatus=? WHERE OrderID=?", (KITCHEN_FLOW[i + 1], order_id))


def ingredients(conn):
    return conn.execute("SELECT * FROM Ingredient ORDER BY IngredientID").fetchall()


def restock(conn, ing_id, amount):
    conn.execute("UPDATE Ingredient SET CurrentStock = CurrentStock + ? WHERE IngredientID=?", (amount, ing_id))


# ---------------------------------------------------------------- checkout
def _voucher_discount(conn, cust_id, vid, lines, gross):
    v = conn.execute(
        """SELECT v.*, p.DealType, p.DiscountValue, p.FreeMenuItemID, p.DealName,
                  p.RequiredTierID, rt.TierName AS ReqTierName
           FROM CustomerVoucher v
           JOIN PromoDeal p ON p.DealID=v.DealID
           JOIN PlayerTier rt ON rt.TierID=p.RequiredTierID
           WHERE v.VoucherID=?""",
        (vid,)
    ).fetchone()
    if not v or v["CustomerID"] != cust_id:
        raise CheckoutError("Voucher does not belong to this customer.")
    if v["VoucherStatus"] != "Active" or v["ExpiresAt"] < date.today().isoformat():
        raise CheckoutError("Voucher is not active (redeemed or expired).")
    cust = conn.execute("SELECT TierID FROM Customer WHERE CustomerID=?", (cust_id,)).fetchone()
    if cust and cust["TierID"] < v["RequiredTierID"]:
        raise CheckoutError(f"Customer rank is below required tier ({v['ReqTierName']}) for this voucher.")
    if v["DealType"] == "FreeItem":
        for ln in lines:
            if ln["item_id"] == v["FreeMenuItemID"]:
                return conn.execute("SELECT FiatPrice FROM MenuItem WHERE ItemID=?", (ln["item_id"],)).fetchone()[0]
        raise CheckoutError(f"'{v['DealName']}' needs its free item in the cart.")
    return round(gross * (v["DiscountValue"] or 0) / 100.0, 2)


def voucher_discount(cust_id, vid, lines, gross):
    """Preview helper for the POS screen (returns (discount, error_or_None))."""
    if not vid:
        return 0.0, None
    conn = connect()
    try:
        return _voucher_discount(conn, cust_id, vid, lines, gross), None
    except CheckoutError as e:
        return 0.0, str(e)
    finally:
        conn.close()


def price_cart(conn, cart):
    """Re-price a cart from the database. Client-supplied prices are never trusted.
    cart: list of {item_id, qty, option_ids, note}."""
    lines, gross = [], 0.0
    for c in cart:
        qty = int(c["qty"])
        if qty <= 0:
            raise CheckoutError("Quantity must be positive.")
        it = conn.execute("SELECT * FROM MenuItem WHERE ItemID=? AND IsArchived=0", (c["item_id"],)).fetchone()
        if not it:
            raise CheckoutError(f"{c['item_id']} is archived or missing.")
        opts, single_groups = [], set()
        for oid in c.get("option_ids") or []:
            o = conn.execute("SELECT * FROM ItemOption WHERE OptionID=? AND ItemID=? AND IsActive=1",
                             (oid, it["ItemID"])).fetchone()
            if not o:
                raise CheckoutError(f"Invalid customisation for {it['ItemName']}.")
            if o["GroupType"] == "Single":
                if o["GroupName"] in single_groups:
                    raise CheckoutError(f"Only one '{o['GroupName']}' choice allowed for {it['ItemName']}.")
                single_groups.add(o["GroupName"])
            opts.append(o)
        unit = round(it["FiatPrice"] + sum(o["ExtraFiat"] for o in opts), 2)
        unit_pts = it["PointPrice"] + sum(o["ExtraPoints"] for o in opts)
        sub = round(unit * qty, 2)
        gross += sub
        lines.append(dict(item_id=it["ItemID"], qty=qty, price=unit, pts=unit_pts,
                          note=(c.get("note") or None), sub=sub, opts=opts))
    return lines, round(gross, 2)


def _insert_order(conn, oid, cust, emp, table, otype, ts, status, lines, gross, points, pdisc, vid, vdisc,
                  net, method, pay_status):
    conn.execute(
        """INSERT INTO CustomerOrder (OrderID,CustomerID,ProcessedByEmpID,TableNumber,OrderType,OrderTimestamp,
           KitchenStatus,GrossFiatTotal,PointsRedeemed,PointDiscountFiat,AppliedVoucherID,VoucherDiscountFiat,
           NetPayableFiat,PaymentMethod,PaymentStatus) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (oid, cust, emp, table if otype == "Dine-In" else None, otype, ts, status, gross, points, pdisc,
         vid, vdisc, net, method, pay_status))
    for idx, l in enumerate(lines, start=1):
        conn.execute(
            """INSERT INTO OrderLineItem (OrderID,LineNum,ItemID,Quantity,UnitFiatPrice,UnitPointPrice,
               SpecialInstructions,LineSubtotalFiat) VALUES (?,?,?,?,?,?,?,?)""",
            (oid, idx, l["item_id"], l["qty"], l["price"], l["pts"], l["note"], l["sub"]))
        for o in l["opts"]:
            conn.execute("INSERT INTO OrderLineOption VALUES (?,?,?,?,?)",
                         (oid, idx, o["OptionID"], o["ExtraFiat"], o["ExtraPoints"]))


def _deplete(conn, table, key_col, key, qty):
    conn.execute(
        f"""UPDATE Ingredient SET CurrentStock = CurrentStock - ? * (
                SELECT QuantityRequired FROM {table} WHERE {key_col}=? AND IngredientID=Ingredient.IngredientID)
            WHERE IngredientID IN (SELECT IngredientID FROM {table} WHERE {key_col}=?)""",
        (qty, key, key))


def checkout(cust_id, emp_id, table, order_type, cart, points, voucher_id, pay_method):
    """Atomic across order/wallet/voucher/inventory. emp_id=None marks a customer self-service order.
    cart: list of {item_id, qty, option_ids, note}; prices are recomputed here from the database."""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not cart:
            raise CheckoutError("Cart is empty.")
        lines, gross = price_cart(conn, cart)
        if points % 100:
            raise CheckoutError("Points must be redeemed in multiples of 100.")
        if (points or voucher_id) and not cust_id:
            raise CheckoutError("Walk-in orders cannot use points or vouchers.")
        if points:
            wallet = conn.execute("SELECT CreditWalletBalance FROM Customer WHERE CustomerID=?",
                                  (cust_id,)).fetchone()[0]
            if wallet < points:
                raise CheckoutError(f"Wallet has only {wallet} points.")
        vdisc = _voucher_discount(conn, cust_id, voucher_id, lines, gross) if voucher_id else 0.0
        pdisc = points / 100.0
        net = round(gross - pdisc - vdisc, 2)
        if net < 0:
            raise CheckoutError("Discounts exceed the order total.")
        n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(OrderID,5) AS INTEGER)),500)+1 FROM CustomerOrder").fetchone()[0]
        oid = f"ORD-{n}"
        _insert_order(conn, oid, cust_id, emp_id, table, order_type, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      "Received", lines, gross, points, pdisc, voucher_id or None, vdisc, net, pay_method, "Paid")
        if points:
            conn.execute("UPDATE Customer SET CreditWalletBalance = CreditWalletBalance - ? WHERE CustomerID=?",
                         (points, cust_id))
        if voucher_id:
            conn.execute("UPDATE CustomerVoucher SET VoucherStatus='Redeemed' WHERE VoucherID=?", (voucher_id,))
        for l in lines:                     # stock: recipe + every chosen option
            _deplete(conn, "RecipeBOM", "ItemID", l["item_id"], l["qty"])
            for o in l["opts"]:
                _deplete(conn, "OptionBOM", "OptionID", o["OptionID"], l["qty"])
        conn.execute("COMMIT")
        return oid, net
    except sqlite3.IntegrityError as e:
        conn.execute("ROLLBACK")
        raise CheckoutError(f"Not enough ingredient stock or a constraint failed ({e}).")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- categories & options
def category_names():
    conn = connect()
    try:
        return [r[0] for r in conn.execute(
            "SELECT GroupName || ' - ' || CategoryName FROM MenuCategory ORDER BY CategoryID")]
    finally:
        conn.close()


def item_options(conn, item_id, include_inactive=False):
    q = "SELECT * FROM ItemOption WHERE ItemID=?"
    if not include_inactive:
        q += " AND IsActive=1"
    return conn.execute(q + " ORDER BY GroupName DESC, OptionID", (item_id,)).fetchall()


def save_option(conn, option_id, item_id, group, gtype, name, fiat):
    if not group.strip() or not name.strip() or fiat < 0 or gtype not in ("Single", "Multi"):
        raise ValueError("Group, option name and a non-negative price are required.")
    pts = round(fiat * 100)
    try:
        if option_id:
            conn.execute("UPDATE ItemOption SET GroupName=?,GroupType=?,OptionName=?,ExtraFiat=?,ExtraPoints=? "
                         "WHERE OptionID=?", (group.strip(), gtype, name.strip(), fiat, pts, option_id))
        else:
            conn.execute("INSERT INTO ItemOption (ItemID,GroupName,GroupType,OptionName,ExtraFiat,ExtraPoints) "
                         "VALUES (?,?,?,?,?,?)", (item_id, group.strip(), gtype, name.strip(), fiat, pts))
    except sqlite3.IntegrityError:
        raise ValueError("That option already exists for this item.")


def set_option_active(conn, option_id, flag):
    conn.execute("UPDATE ItemOption SET IsActive=? WHERE OptionID=?", (1 if flag else 0, option_id))


# ---------------------------------------------------------------- accounts (credentials live in the DB)
def needs_first_run_setup():
    """True until a Restaurant Manager account with a password exists."""
    conn = connect()
    try:
        return conn.execute("""SELECT COUNT(*) FROM Employee WHERE Designation='Manager' AND IsActive=1
                               AND PasswordHash IS NOT NULL""").fetchone()[0] == 0
    finally:
        conn.close()


def create_employee(conn, full_name, email, designation, password=None):
    if designation not in ACCESS_ROLE:
        raise ValueError("Designation must be Cashier, Chef or Manager.")
    if not full_name.strip() or "@" not in email:
        raise ValueError("Full name and a valid email are required.")
    if password is not None:
        _check_password(password)
    n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(EmployeeID,5) AS INTEGER)),100)+1 FROM Employee").fetchone()[0]
    emp_id = f"EMP-{n}"
    try:
        conn.execute("INSERT INTO Employee (EmployeeID,FullName,Email,Designation,AccessRole,PasswordHash) "
                     "VALUES (?,?,?,?,?,?)",
                     (emp_id, full_name.strip(), email.strip().lower(), designation, ACCESS_ROLE[designation],
                      hash_password(password) if password else None))
    except sqlite3.IntegrityError:
        raise ValueError("That email is already registered.")
    return emp_id


def register_customer(conn, full_name, email, phone, password):
    """Customer self-registration (Module 1, F1a): wallet 0, lifetime 0, Rookie tier."""
    if not full_name.strip() or "@" not in email or not phone.strip():
        raise ValueError("Full name, a valid email and a phone number are required.")
    _check_password(password)
    n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(CustomerID,6) AS INTEGER)),10000)+1 FROM Customer").fetchone()[0]
    cid = f"CUST-{n}"
    try:
        conn.execute("""INSERT INTO Customer (CustomerID,FullName,Email,PhoneNumber,PasswordHash,
                        CreditWalletBalance,LifetimePoints,TierID) VALUES (?,?,?,?,?,0,0,1)""",
                     (cid, full_name.strip(), email.strip().lower(), phone.strip(), hash_password(password)))
    except sqlite3.IntegrityError:
        raise ValueError("That email or phone number is already registered.")
    return cid


def set_password(conn, kind, ident, new_password):
    _check_password(new_password)
    table, col = ("Customer", "CustomerID") if kind == "Customer" else ("Employee", "EmployeeID")
    cur = conn.execute(f"UPDATE {table} SET PasswordHash=? WHERE {col}=?", (hash_password(new_password), ident))
    if cur.rowcount == 0:
        raise ValueError("Account not found.")


def accounts_overview(conn):
    return conn.execute(
        """SELECT 'Customer' AS Kind, CustomerID AS Id, FullName, Email, 'Customer' AS Role, 1 AS IsActive,
                  PasswordHash IS NOT NULL AS HasLogin FROM Customer
           UNION ALL
           SELECT 'Employee', EmployeeID, FullName, Email, Designation, IsActive, PasswordHash IS NOT NULL
           FROM Employee ORDER BY 1, 2""").fetchall()


def set_employee_active(conn, emp_id, flag):
    emp = conn.execute("SELECT Designation FROM Employee WHERE EmployeeID=?", (emp_id,)).fetchone()
    if not emp:
        raise ValueError("Employee not found.")
    if not flag and emp["Designation"] == "Manager":
        others = conn.execute("""SELECT COUNT(*) FROM Employee WHERE Designation='Manager' AND IsActive=1
                                 AND PasswordHash IS NOT NULL AND EmployeeID<>?""", (emp_id,)).fetchone()[0]
        if others == 0:
            raise ValueError("Cannot deactivate the last active manager account.")
    conn.execute("UPDATE Employee SET IsActive=? WHERE EmployeeID=?", (1 if flag else 0, emp_id))


def delete_employee(conn, emp_id, acting_id):
    """Hard-delete a staff account. Only an active Manager may do this, never to themselves, never to the
    last manager, and never when the employee has processed orders (history must stay intact)."""
    actor = conn.execute("SELECT 1 FROM Employee WHERE EmployeeID=? AND Designation='Manager' AND IsActive=1",
                         (acting_id,)).fetchone()
    if not actor:
        raise ValueError("Only an active restaurant manager can delete staff accounts.")
    if emp_id == acting_id:
        raise ValueError("You cannot delete your own account.")
    emp = conn.execute("SELECT Designation FROM Employee WHERE EmployeeID=?", (emp_id,)).fetchone()
    if not emp:
        raise ValueError("Staff account not found.")
    if emp["Designation"] == "Manager":
        others = conn.execute("""SELECT COUNT(*) FROM Employee WHERE Designation='Manager' AND IsActive=1
                                 AND PasswordHash IS NOT NULL AND EmployeeID<>?""", (emp_id,)).fetchone()[0]
        if others == 0:
            raise ValueError("Cannot delete the last active manager account.")
    n = conn.execute("SELECT COUNT(*) FROM CustomerOrder WHERE ProcessedByEmpID=?", (emp_id,)).fetchone()[0]
    if n:
        raise ValueError(f"{emp_id} processed {n} order(s), which must keep their audit trail. "
                         "Use Activate / Deactivate Staff instead.")
    conn.execute("DELETE FROM Employee WHERE EmployeeID=?", (emp_id,))


def cashier_orders(conn):
    """Active paid orders for the cashier screen (ready-for-pickup orders first)."""
    return conn.execute(
        """SELECT o.OrderID, COALESCE(o.CustomerID || ' - ' || c.FullName, 'Walk-in') AS Customer,
                  CASE WHEN o.ProcessedByEmpID IS NULL THEN 'Customer self-service'
                       ELSE 'POS - ' || o.ProcessedByEmpID END AS Source,
                  o.TableNumber, o.OrderType, o.OrderTimestamp, o.KitchenStatus, o.NetPayableFiat,
                  GROUP_CONCAT(t.LineText, ', ') AS Items
           FROM CustomerOrder o
           LEFT JOIN Customer c ON c.CustomerID = o.CustomerID
           JOIN OrderLineText t ON t.OrderID = o.OrderID
           WHERE o.PaymentStatus='Paid' AND o.KitchenStatus <> 'Served'
           GROUP BY o.OrderID
           ORDER BY (o.KitchenStatus = 'Ready for Pickup') DESC, o.OrderTimestamp""").fetchall()


def serve_order(conn, order_id):
    """Cashier hands the order over. Only allowed once the kitchen marked it Ready for Pickup."""
    row = conn.execute("SELECT KitchenStatus FROM CustomerOrder WHERE OrderID=?", (order_id,)).fetchone()
    if not row:
        raise ValueError("Order not found.")
    if row[0] != "Ready for Pickup":
        raise ValueError(f"{order_id} is still '{row[0]}'. The kitchen must mark it Ready for Pickup first.")
    conn.execute("UPDATE CustomerOrder SET KitchenStatus='Served' WHERE OrderID=?", (order_id,))


def serve_all_ready(conn):
    cur = conn.execute("UPDATE CustomerOrder SET KitchenStatus='Served' "
                       "WHERE KitchenStatus='Ready for Pickup' AND PaymentStatus='Paid'")
    return cur.rowcount


if __name__ == "__main__":
    init_db()
    print("Created", DB_PATH)