PRAGMA foreign_keys = ON;
PRAGMA user_version = 4;   -- schema version checked by db.ensure_db()

CREATE TABLE PlayerTier (
    TierID INTEGER PRIMARY KEY,
    TierName TEXT NOT NULL UNIQUE,
    MinLifetimePoints INTEGER NOT NULL CHECK (MinLifetimePoints >= 0),
    StreakMultiplierBonus REAL NOT NULL DEFAULT 1.0,
    TierDiscountPct REAL NOT NULL DEFAULT 0
);

CREATE TABLE Customer (
    CustomerID TEXT PRIMARY KEY,
    FullName TEXT NOT NULL,
    Email TEXT NOT NULL UNIQUE,
    PhoneNumber TEXT NOT NULL UNIQUE,
    PasswordHash TEXT,   -- salted PBKDF2 string; NULL = login not set up yet
    CreditWalletBalance INTEGER NOT NULL DEFAULT 0,
    LifetimePoints INTEGER NOT NULL DEFAULT 0,
    TierID INTEGER NOT NULL DEFAULT 1 REFERENCES PlayerTier(TierID) ON UPDATE CASCADE ON DELETE NO ACTION,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (CreditWalletBalance >= 0 AND LifetimePoints >= 0)
);

CREATE TABLE Employee (
    EmployeeID TEXT PRIMARY KEY,
    FullName TEXT NOT NULL,
    Email TEXT NOT NULL UNIQUE,
    Designation TEXT NOT NULL CHECK (Designation IN ('Cashier','Chef','Manager')),
    AccessRole TEXT NOT NULL CHECK (AccessRole IN ('POS','Kitchen','Admin')),
    PasswordHash TEXT,   -- salted PBKDF2 string; NULL = login not set up yet
    IsActive INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE MenuCategory (
    CategoryID INTEGER PRIMARY KEY,
    GroupName TEXT NOT NULL,          -- 'Fast Food' | 'Beverage'
    CategoryName TEXT NOT NULL,       -- 'Burger', 'Pizza', 'Roll', 'Cold Drink', 'Water'
    UNIQUE (GroupName, CategoryName)
);

CREATE TABLE MenuItem (
    ItemID TEXT PRIMARY KEY,
    ItemName TEXT NOT NULL,
    CategoryID INTEGER NOT NULL REFERENCES MenuCategory(CategoryID),
    FiatPrice REAL NOT NULL,
    PointPrice INTEGER NOT NULL,
    PrepTimeMinutes INTEGER NOT NULL DEFAULT 5,
    DirectKillstreakRule INTEGER,
    IsArchived INTEGER NOT NULL DEFAULT 0,
    CHECK (FiatPrice > 0 AND PointPrice > 0)
);

CREATE TABLE PromoDeal (
    DealID TEXT PRIMARY KEY,
    DealName TEXT NOT NULL,
    DealType TEXT NOT NULL CHECK (DealType IN ('FreeItem','PercentOff')),
    RequiredTierID INTEGER NOT NULL DEFAULT 1 REFERENCES PlayerTier(TierID),
    KillstreakTrigger INTEGER NOT NULL,
    PointsCost INTEGER NOT NULL DEFAULT 0,
    DiscountValue REAL,
    FreeMenuItemID TEXT REFERENCES MenuItem(ItemID),
    ExpirationDate TEXT NOT NULL,
    IsActive INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE GameSession (
    SessionID TEXT PRIMARY KEY,
    CustomerID TEXT NOT NULL REFERENCES Customer(CustomerID) ON DELETE RESTRICT,
    GameName TEXT NOT NULL CHECK (GameName IN ('Standn''t','Bucket List')),
    PlayedAt TEXT NOT NULL,
    SurvivalTimeSec REAL NOT NULL DEFAULT 0 CHECK (SurvivalTimeSec >= 0),
    HoopsScored INTEGER NOT NULL DEFAULT 0 CHECK (HoopsScored >= 0),
    PointsEarned INTEGER NOT NULL CHECK (PointsEarned >= 0),
    UnlockedDealID TEXT REFERENCES PromoDeal(DealID)
);

CREATE TABLE CustomerVoucher (
    VoucherID TEXT PRIMARY KEY,
    CustomerID TEXT NOT NULL REFERENCES Customer(CustomerID),
    DealID TEXT NOT NULL REFERENCES PromoDeal(DealID),
    SourceSessionID TEXT UNIQUE REFERENCES GameSession(SessionID),
    IssuedAt TEXT NOT NULL,
    ExpiresAt TEXT NOT NULL,
    VoucherStatus TEXT NOT NULL DEFAULT 'Active' CHECK (VoucherStatus IN ('Active','Redeemed','Expired'))
);

CREATE TABLE Ingredient (
    IngredientID TEXT PRIMARY KEY,
    IngredientName TEXT NOT NULL,
    CurrentStock REAL NOT NULL CHECK (CurrentStock >= 0),
    LowStockThreshold REAL NOT NULL,
    MeasurementUnit TEXT NOT NULL,
    UnitCost REAL NOT NULL DEFAULT 0,
    AlertStatus TEXT NOT NULL DEFAULT 'Adequate'
);

CREATE TABLE RecipeBOM (
    ItemID TEXT NOT NULL REFERENCES MenuItem(ItemID) ON DELETE CASCADE,
    IngredientID TEXT NOT NULL REFERENCES Ingredient(IngredientID) ON DELETE RESTRICT,
    QuantityRequired REAL NOT NULL CHECK (QuantityRequired > 0),
    PRIMARY KEY (ItemID, IngredientID)
);

CREATE TABLE CustomerOrder (
    OrderID TEXT PRIMARY KEY,
    CustomerID TEXT REFERENCES Customer(CustomerID),
    ProcessedByEmpID TEXT REFERENCES Employee(EmployeeID),   -- NULL = customer self-service order
    TableNumber INTEGER,
    OrderType TEXT NOT NULL CHECK (OrderType IN ('Dine-In','Takeaway')),
    OrderTimestamp TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    KitchenStatus TEXT NOT NULL DEFAULT 'Received'
        CHECK (KitchenStatus IN ('Received','In Preparation','Ready for Pickup','Served')),
    GrossFiatTotal REAL NOT NULL,
    PointsRedeemed INTEGER NOT NULL DEFAULT 0,
    PointDiscountFiat REAL NOT NULL DEFAULT 0,
    AppliedVoucherID TEXT REFERENCES CustomerVoucher(VoucherID),
    VoucherDiscountFiat REAL NOT NULL DEFAULT 0,
    NetPayableFiat REAL NOT NULL,
    PaymentMethod TEXT NOT NULL CHECK (PaymentMethod IN ('Cash','Card')),
    PaymentStatus TEXT NOT NULL DEFAULT 'Paid' CHECK (PaymentStatus IN ('Paid','Pending')),
    CHECK (ABS(NetPayableFiat - (GrossFiatTotal - PointDiscountFiat - VoucherDiscountFiat)) < 0.005)
);

CREATE TABLE OrderLineItem (
    OrderID TEXT NOT NULL REFERENCES CustomerOrder(OrderID) ON DELETE CASCADE,
    LineNum INTEGER NOT NULL DEFAULT 1,
    ItemID TEXT NOT NULL REFERENCES MenuItem(ItemID) ON DELETE RESTRICT,
    Quantity INTEGER NOT NULL CHECK (Quantity > 0),
    UnitFiatPrice REAL NOT NULL,
    UnitPointPrice INTEGER NOT NULL,
    SpecialInstructions TEXT,
    LineSubtotalFiat REAL NOT NULL,
    PRIMARY KEY (OrderID, LineNum)
);

-- Customisation options (patty type, add-ons, side dips) live in data, not code.
CREATE TABLE ItemOption (
    OptionID INTEGER PRIMARY KEY AUTOINCREMENT,
    ItemID TEXT NOT NULL REFERENCES MenuItem(ItemID) ON DELETE CASCADE,
    GroupName TEXT NOT NULL,                                   -- e.g. 'Patty Type', 'Add-on'
    GroupType TEXT NOT NULL CHECK (GroupType IN ('Single','Multi')),
    OptionName TEXT NOT NULL,
    ExtraFiat REAL NOT NULL DEFAULT 0 CHECK (ExtraFiat >= 0),
    ExtraPoints INTEGER NOT NULL DEFAULT 0 CHECK (ExtraPoints >= 0),
    IsDefault INTEGER NOT NULL DEFAULT 0,
    IsActive INTEGER NOT NULL DEFAULT 1,
    UNIQUE (ItemID, GroupName, OptionName)
);

-- Extra stock an option consumes (e.g. Double Patty -> +1 patty)
CREATE TABLE OptionBOM (
    OptionID INTEGER NOT NULL REFERENCES ItemOption(OptionID) ON DELETE CASCADE,
    IngredientID TEXT NOT NULL REFERENCES Ingredient(IngredientID) ON DELETE RESTRICT,
    QuantityRequired REAL NOT NULL CHECK (QuantityRequired > 0),
    PRIMARY KEY (OptionID, IngredientID)
);

-- Options chosen on each order line, with price snapshot
CREATE TABLE OrderLineOption (
    OrderID TEXT NOT NULL,
    LineNum INTEGER NOT NULL,
    OptionID INTEGER NOT NULL REFERENCES ItemOption(OptionID) ON DELETE RESTRICT,
    ExtraFiat REAL NOT NULL,
    ExtraPoints INTEGER NOT NULL,
    PRIMARY KEY (OrderID, LineNum, OptionID),
    FOREIGN KEY (OrderID, LineNum) REFERENCES OrderLineItem(OrderID, LineNum) ON DELETE CASCADE
);

-- Human-readable line text for kitchen / audit screens
CREATE VIEW OrderLineText AS
SELECT l.OrderID, l.LineNum,
       l.Quantity || 'x ' || m.ItemName
       || COALESCE(' (' || (SELECT GROUP_CONCAT(o.OptionName, ', ')
                            FROM OrderLineOption x JOIN ItemOption o ON o.OptionID = x.OptionID
                            WHERE x.OrderID = l.OrderID AND x.LineNum = l.LineNum) || ')', '')
       || CASE WHEN l.SpecialInstructions IS NOT NULL AND l.SpecialInstructions <> ''
               THEN ' [' || l.SpecialInstructions || ']' ELSE '' END AS LineText
FROM OrderLineItem l JOIN MenuItem m ON m.ItemID = l.ItemID;

-- Keep Ingredient.AlertStatus in sync with stock automatically
CREATE TRIGGER trg_ing_alert_ins AFTER INSERT ON Ingredient
BEGIN
    UPDATE Ingredient SET AlertStatus =
        CASE WHEN NEW.CurrentStock <= NEW.LowStockThreshold
             THEN 'LOW STOCK - RESTOCK REQUIRED' ELSE 'Adequate' END
    WHERE IngredientID = NEW.IngredientID;
END;

CREATE TRIGGER trg_ing_alert_upd AFTER UPDATE OF CurrentStock, LowStockThreshold ON Ingredient
BEGIN
    UPDATE Ingredient SET AlertStatus =
        CASE WHEN NEW.CurrentStock <= NEW.LowStockThreshold
             THEN 'LOW STOCK - RESTOCK REQUIRED' ELSE 'Adequate' END
    WHERE IngredientID = NEW.IngredientID;
END;