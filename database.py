"""
DisLife - Database layer (aiosqlite)
Handles schema creation and all CRUD helpers used by cogs.
"""

import time
import random
import aiosqlite
import config

_db: aiosqlite.Connection | None = None

# ------------------------------------------------------------------
# INTERSERVER ECONOMY
# ------------------------------------------------------------------
# Every economy-related table (users, properties, vehicles, companies,
# crypto, gangs) is keyed under this single sentinel guild_id instead of
# the real guild snowflake. Every function below still accepts a guild_id
# parameter (so no cog needed to change), but internally ignores it in
# favor of this shared bucket — meaning a user's cash, bank, job, jail
# status, properties, vehicles, companies, crypto holdings, and gang all
# carry over identically no matter which server the command is run in.
# `guild_settings` (command prefix) is NOT part of this — each server
# still keeps its own custom prefix.
GLOBAL_ECONOMY_KEY = "global"


def _eg(guild_id) -> str:
    """Economy guild-key: always resolves to the shared global bucket."""
    return GLOBAL_ECONOMY_KEY


async def init_db():
    """Open the database connection and create tables if needed."""
    global _db
    _db = await aiosqlite.connect(config.DATABASE_FILE)
    _db.row_factory = aiosqlite.Row
    await _db.executescript(SCHEMA)
    await _db.commit()
    await _migrate_schema()
    await _migrate_to_global_economy()
    return _db


async def _migrate_schema():
    """Add any columns that don't exist yet, so upgrades don't require a fresh DB."""
    tables_needed_cols = {
        "users": {
            "is_blacklisted": "INTEGER NOT NULL DEFAULT 0",
            "jail_until": "INTEGER NOT NULL DEFAULT 0",
            "daily_streak": "INTEGER NOT NULL DEFAULT 0",
            "tax_owed": "INTEGER NOT NULL DEFAULT 0",
            "tax_assessed_at": "INTEGER NOT NULL DEFAULT 0",
            "tax_due_at": "INTEGER NOT NULL DEFAULT 0",
            # reputation
            "reputation": "INTEGER NOT NULL DEFAULT 0",
            "last_rep_given": "INTEGER NOT NULL DEFAULT 0",
            # education
            "education_level": "INTEGER NOT NULL DEFAULT 0",
            "studying_tier": "INTEGER NOT NULL DEFAULT 0",
            "studying_until": "INTEGER NOT NULL DEFAULT 0",
            # side hustles / lawyers / traits cooldowns
            "last_sidehustle": "INTEGER NOT NULL DEFAULT 0",
            "last_lawyer": "INTEGER NOT NULL DEFAULT 0",
            "last_trait_roll": "INTEGER NOT NULL DEFAULT 0",
            # banking: credit card / credit score
            "credit_score": f"INTEGER NOT NULL DEFAULT {config.CREDIT_STARTING_SCORE}",
            "credit_limit": f"INTEGER NOT NULL DEFAULT {config.CREDIT_STARTING_LIMIT}",
            "credit_balance": "INTEGER NOT NULL DEFAULT 0",
            "last_credit_interest": "INTEGER NOT NULL DEFAULT 0",
            # banking: savings
            "savings": "INTEGER NOT NULL DEFAULT 0",
            "last_savings_interest": "INTEGER NOT NULL DEFAULT 0",
            # banking: bankruptcy
            "bankrupt_until": "INTEGER NOT NULL DEFAULT 0",
            # vehicles: theft cooldown lives on the attacker, not the vehicle
            "last_theft_attempt": "INTEGER NOT NULL DEFAULT 0",
        },
        "user_vehicles": {
            "condition": f"INTEGER NOT NULL DEFAULT {config.VEHICLE_CONDITION_MAX}",
            "fuel": f"INTEGER NOT NULL DEFAULT {config.VEHICLE_FUEL_CAPACITY}",
            "mileage": "INTEGER NOT NULL DEFAULT 0",
            "insurance_plan": "TEXT",
            "insured_until": "INTEGER NOT NULL DEFAULT 0",
            "last_claim": "INTEGER NOT NULL DEFAULT 0",
        },
        "gangs": {
            "description": "TEXT",
            "reputation_local": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "reputation_business": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "reputation_loyalty": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "reputation_diplomatic": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "reputation_rival": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "reputation_community": f"INTEGER NOT NULL DEFAULT {config.GANG_REPUTATION_START}",
            "stability": "INTEGER NOT NULL DEFAULT 80",
            "last_payroll": "INTEGER NOT NULL DEFAULT 0",
            "last_war_declared": "INTEGER NOT NULL DEFAULT 0",
        },
    }
    for table, needed_cols in tables_needed_cols.items():
        cur = await _db.execute(f"PRAGMA table_info({table})")
        existing_cols = {row["name"] for row in await cur.fetchall()}
        for col, decl in needed_cols.items():
            if col not in existing_cols:
                await _db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    await _db.commit()


async def _migrate_to_global_economy():
    """
    One-time (but safely re-runnable) migration: consolidates any economy data
    that was previously split per-guild into the single shared GLOBAL_ECONOMY_KEY
    bucket. Naturally idempotent — once everything already lives under
    GLOBAL_ECONOMY_KEY, the lookups below find nothing left to merge, so this
    is cheap to call on every startup.
    """
    gk = GLOBAL_ECONOMY_KEY

    # --- users: merge every per-guild profile per user into one global profile ---
    cur = await _db.execute("SELECT DISTINCT user_id FROM users WHERE guild_id != ?", (gk,))
    stale_user_ids = [row["user_id"] for row in await cur.fetchall()]

    for uid in stale_user_ids:
        cur = await _db.execute("SELECT * FROM users WHERE user_id = ?", (uid,))
        rows = await cur.fetchall()
        if not rows:
            continue

        best_job_row = max(rows, key=lambda r: (r["job_level"], r["job_xp"]))
        merged = {
            "cash": sum(r["cash"] for r in rows),
            "bank": sum(r["bank"] for r in rows),
            "bank_capacity": max(r["bank_capacity"] for r in rows),
            "job": best_job_row["job"],
            "job_level": best_job_row["job_level"],
            "job_xp": 0,  # avoid a partial-XP mismatch under the merged level
            "last_work": max(r["last_work"] for r in rows),
            "last_daily": max(r["last_daily"] for r in rows),
            "last_weekly": max(r["last_weekly"] for r in rows),
            "last_crime": max(r["last_crime"] for r in rows),
            "gang_id": next((r["gang_id"] for r in rows if r["gang_id"]), None),
            "is_blacklisted": 1 if any(r["is_blacklisted"] for r in rows) else 0,
            "jail_until": max(r["jail_until"] for r in rows),
            "daily_streak": max(r["daily_streak"] for r in rows),
            "tax_owed": sum(r["tax_owed"] for r in rows),
            "tax_assessed_at": max(r["tax_assessed_at"] for r in rows),
            "tax_due_at": max(r["tax_due_at"] for r in rows),
        }

        cur2 = await _db.execute("SELECT * FROM users WHERE user_id = ? AND guild_id = ?", (uid, gk))
        existing_global = await cur2.fetchone()
        if existing_global:
            merged["cash"] += existing_global["cash"]
            merged["bank"] += existing_global["bank"]
            merged["bank_capacity"] = max(merged["bank_capacity"], existing_global["bank_capacity"])
            merged["tax_owed"] += existing_global["tax_owed"]
            merged["jail_until"] = max(merged["jail_until"], existing_global["jail_until"])
            merged["daily_streak"] = max(merged["daily_streak"], existing_global["daily_streak"])
            await _db.execute("DELETE FROM users WHERE user_id = ? AND guild_id = ?", (uid, gk))

        await _db.execute("DELETE FROM users WHERE user_id = ?", (uid,))
        await _db.execute(
            """INSERT INTO users (user_id, guild_id, cash, bank, bank_capacity, job, job_level, job_xp,
               last_work, last_daily, last_weekly, last_crime, gang_id, is_blacklisted, jail_until,
               daily_streak, tax_owed, tax_assessed_at, tax_due_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                uid, gk, merged["cash"], merged["bank"], merged["bank_capacity"], merged["job"],
                merged["job_level"], merged["job_xp"], merged["last_work"], merged["last_daily"],
                merged["last_weekly"], merged["last_crime"], merged["gang_id"], merged["is_blacklisted"],
                merged["jail_until"], merged["daily_streak"], merged["tax_owed"], merged["tax_assessed_at"],
                merged["tax_due_at"],
            ),
        )

    # --- crypto holdings: composite primary key means same-symbol rows across
    # former guilds must be summed rather than blindly re-keyed ---
    cur = await _db.execute("SELECT DISTINCT user_id, symbol FROM user_crypto WHERE guild_id != ?", (gk,))
    stale_pairs = await cur.fetchall()
    for pair in stale_pairs:
        uid, sym = pair["user_id"], pair["symbol"]
        cur2 = await _db.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM user_crypto WHERE user_id = ? AND symbol = ?", (uid, sym)
        )
        total_amount = (await cur2.fetchone())["s"]
        await _db.execute("DELETE FROM user_crypto WHERE user_id = ? AND symbol = ?", (uid, sym))
        if total_amount > 0:
            await _db.execute(
                "INSERT INTO user_crypto (user_id, guild_id, symbol, amount) VALUES (?, ?, ?, ?)",
                (uid, gk, sym, total_amount),
            )

    # --- properties/vehicles/companies/gangs: each row has its own unique
    # entry_id/gang_id, so no merge conflicts are possible — just re-key ---
    for table in ("user_properties", "user_vehicles", "user_companies", "gangs"):
        await _db.execute(f"UPDATE {table} SET guild_id = ? WHERE guild_id != ?", (gk, gk))

    await _db.commit()


def db() -> aiosqlite.Connection:
    if _db is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _db


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    cash INTEGER NOT NULL DEFAULT 1000,
    bank INTEGER NOT NULL DEFAULT 0,
    bank_capacity INTEGER NOT NULL DEFAULT 5000,
    job TEXT,
    job_level INTEGER NOT NULL DEFAULT 1,
    job_xp INTEGER NOT NULL DEFAULT 0,
    last_work INTEGER NOT NULL DEFAULT 0,
    last_daily INTEGER NOT NULL DEFAULT 0,
    last_weekly INTEGER NOT NULL DEFAULT 0,
    last_crime INTEGER NOT NULL DEFAULT 0,
    gang_id INTEGER,
    is_blacklisted INTEGER NOT NULL DEFAULT 0,
    jail_until INTEGER NOT NULL DEFAULT 0,
    daily_streak INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id TEXT PRIMARY KEY,
    prefix TEXT NOT NULL DEFAULT 'd'
);

CREATE TABLE IF NOT EXISTS disabled_channels (
    guild_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS user_properties (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    property_id INTEGER NOT NULL,
    purchased_price INTEGER NOT NULL,
    purchased_at INTEGER NOT NULL,
    last_collect INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_vehicles (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    vehicle_id INTEGER NOT NULL,
    purchased_price INTEGER NOT NULL,
    purchased_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_companies (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    company_id INTEGER NOT NULL,
    custom_name TEXT,
    purchased_price INTEGER NOT NULL,
    purchased_at INTEGER NOT NULL,
    last_collect INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS gangs (
    gang_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    name TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    bank INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_ranks (
    rank_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    level INTEGER NOT NULL,
    salary INTEGER NOT NULL DEFAULT 0,
    perm_manage_members INTEGER NOT NULL DEFAULT 0,
    perm_manage_ranks INTEGER NOT NULL DEFAULT 0,
    perm_treasury_view INTEGER NOT NULL DEFAULT 0,
    perm_treasury_withdraw INTEGER NOT NULL DEFAULT 0,
    perm_manage_territory INTEGER NOT NULL DEFAULT 0,
    perm_manage_diplomacy INTEGER NOT NULL DEFAULT 0,
    perm_manage_businesses INTEGER NOT NULL DEFAULT 0,
    perm_manage_army INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS gang_members (
    gang_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    rank_id INTEGER NOT NULL,
    joined_at INTEGER NOT NULL,
    loyalty INTEGER NOT NULL DEFAULT 60,
    contribution INTEGER NOT NULL DEFAULT 0,
    custom_salary INTEGER,
    last_paid INTEGER NOT NULL DEFAULT 0,
    is_soldier INTEGER NOT NULL DEFAULT 0,
    injured_until INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (gang_id, user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS gang_applications (
    application_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    message TEXT,
    created_at INTEGER NOT NULL,
    UNIQUE (gang_id, user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS gang_transactions (
    transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    actor_id TEXT,
    description TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_territory_influence (
    gang_id INTEGER NOT NULL,
    territory_id TEXT NOT NULL,
    influence REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (gang_id, territory_id)
);

CREATE TABLE IF NOT EXISTS gang_businesses (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    business_id TEXT NOT NULL,
    purchased_at INTEGER NOT NULL,
    last_collect INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS gang_hq (
    gang_id INTEGER PRIMARY KEY,
    hq_id TEXT NOT NULL,
    purchased_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_armory (
    gang_id INTEGER NOT NULL,
    weapon_id TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (gang_id, weapon_id)
);

CREATE TABLE IF NOT EXISTS gang_wars (
    war_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    gang_id_a INTEGER NOT NULL,
    gang_id_b INTEGER,
    ai_name TEXT,
    territory_id TEXT,
    status TEXT NOT NULL DEFAULT 'resolved',
    power_a REAL NOT NULL DEFAULT 0,
    power_b REAL NOT NULL DEFAULT 0,
    winner TEXT,
    cash_transfer INTEGER NOT NULL DEFAULT 0,
    declared_at INTEGER NOT NULL,
    resolved_at INTEGER
);

CREATE TABLE IF NOT EXISTS gang_diplomacy (
    gang_id_a INTEGER NOT NULL,
    gang_id_b INTEGER NOT NULL,
    relationship TEXT NOT NULL DEFAULT 'Neutral',
    trust INTEGER NOT NULL DEFAULT 50,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (gang_id_a, gang_id_b)
);

CREATE TABLE IF NOT EXISTS gang_agreements (
    agreement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id_a INTEGER NOT NULL,
    gang_id_b INTEGER NOT NULL,
    kind TEXT NOT NULL,
    terms TEXT,
    start_date INTEGER NOT NULL,
    duration INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    proposed_by_gang INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_factions (
    faction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Stable',
    tension INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_faction_members (
    faction_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    PRIMARY KEY (faction_id, user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS gang_history (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    gang_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gang_news (
    news_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    gang_id INTEGER,
    content TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS crypto_prices (
    symbol TEXT PRIMARY KEY,
    price REAL NOT NULL,
    prev_price REAL NOT NULL,
    last_update INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_crypto (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, guild_id, symbol)
);

CREATE TABLE IF NOT EXISTS user_traits (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    trait_name TEXT NOT NULL,
    acquired_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, guild_id, trait_name)
);

CREATE TABLE IF NOT EXISTS user_interviews (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    job_name TEXT NOT NULL,
    passed_at INTEGER NOT NULL,
    last_attempt INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, guild_id, job_name)
);

CREATE TABLE IF NOT EXISTS user_loans (
    loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    kind TEXT NOT NULL,           -- 'personal' or 'mortgage'
    principal INTEGER NOT NULL,
    balance REAL NOT NULL,
    apr REAL NOT NULL,
    created_at INTEGER NOT NULL,
    last_accrual INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS company_investments (
    investment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_entry_id INTEGER NOT NULL,
    investor_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    amount_invested INTEGER NOT NULL,
    share_pct REAL NOT NULL,
    invested_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_achievements (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    achievement_id TEXT NOT NULL,
    claimed_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, guild_id, achievement_id)
);

-- ------------------------------------------------------------------
-- PLAYER-CREATED COMPANIES (CORP)
-- Fully separate from the pre-built `user_companies` passive-income
-- system above; these are player-founded companies with their own
-- jobs, employees, products/services, stock, and government projects.
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS corp_companies (
    company_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    headquarters TEXT NOT NULL DEFAULT '',
    treasury INTEGER NOT NULL DEFAULT 0,
    revenue_total INTEGER NOT NULL DEFAULT 0,
    expenses_total INTEGER NOT NULL DEFAULT 0,
    profit_total INTEGER NOT NULL DEFAULT 0,
    value INTEGER NOT NULL DEFAULT 0,
    total_shares INTEGER NOT NULL DEFAULT 100000,
    employee_capacity INTEGER NOT NULL DEFAULT 5,
    expansion_level INTEGER NOT NULL DEFAULT 0,
    founded_at INTEGER NOT NULL,
    last_collect INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS corp_jobs (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    salary INTEGER NOT NULL,
    min_education INTEGER NOT NULL DEFAULT 0,
    slots_total INTEGER NOT NULL,
    slots_filled INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS corp_applications (
    application_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL,
    applicant_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    education_snapshot INTEGER NOT NULL DEFAULT 0,
    job_level_snapshot INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    applied_at INTEGER NOT NULL,
    resolved_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS corp_employees (
    employee_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    salary INTEGER NOT NULL,
    hired_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS corp_products (
    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'product',
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS corp_shares (
    shareholder_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    holder_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    shares INTEGER NOT NULL,
    acquired_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS corp_investment_requests (
    request_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    investor_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    shares_requested INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    requested_at INTEGER NOT NULL,
    resolved_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS corp_gov_projects (
    project_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    budget INTEGER NOT NULL,
    min_value INTEGER NOT NULL DEFAULT 0,
    min_employees INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    winner_company_id INTEGER,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS corp_gov_bids (
    bid_id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    bid_at INTEGER NOT NULL,
    UNIQUE(project_id, company_id)
);

CREATE TABLE IF NOT EXISTS corp_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    guild_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

-- Permissions a company owner (or the board) has delegated to a specific
-- employee, e.g. letting a trusted employee hire/fire, manage jobs or
-- products, collect revenue, or handle investment requests without being
-- the owner themselves.
CREATE TABLE IF NOT EXISTS corp_employee_perms (
    employee_id INTEGER NOT NULL,
    perm TEXT NOT NULL,
    granted_at INTEGER NOT NULL,
    PRIMARY KEY (employee_id, perm)
);
"""


# ------------------------------------------------------------------
# USER HELPERS
# ------------------------------------------------------------------
async def get_user(user_id: int, guild_id: int) -> aiosqlite.Row:
    uid, gid = str(user_id), _eg(guild_id)
    cur = await db().execute(
        "SELECT * FROM users WHERE user_id = ? AND guild_id = ?", (uid, gid)
    )
    row = await cur.fetchone()
    if row is None:
        await db().execute(
            "INSERT INTO users (user_id, guild_id, cash, bank_capacity) VALUES (?, ?, ?, ?)",
            (uid, gid, config.STARTING_CASH, config.STARTING_BANK_CAPACITY),
        )
        await db().commit()
        cur = await db().execute(
            "SELECT * FROM users WHERE user_id = ? AND guild_id = ?", (uid, gid)
        )
        row = await cur.fetchone()
    return row


async def update_user(user_id: int, guild_id: int, **fields):
    if not fields:
        return
    uid, gid = str(user_id), _eg(guild_id)
    await get_user(user_id, guild_id)  # ensure row exists
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [uid, gid]
    await db().execute(
        f"UPDATE users SET {cols} WHERE user_id = ? AND guild_id = ?", vals
    )
    await db().commit()


async def add_cash(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_cash = max(0, user["cash"] + amount)
    await update_user(user_id, guild_id, cash=new_cash)
    return new_cash


async def add_bank(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_bank = max(0, user["bank"] + amount)
    await update_user(user_id, guild_id, bank=new_bank)
    return new_bank


async def net_worth(user_id: int, guild_id: int) -> int:
    user = await get_user(user_id, guild_id)
    total = user["cash"] + user["bank"] + user["savings"]

    cur = await db().execute(
        "SELECT COALESCE(SUM(purchased_price),0) AS s FROM user_properties WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    total += (await cur.fetchone())["s"]

    cur = await db().execute(
        "SELECT COALESCE(SUM(purchased_price),0) AS s FROM user_vehicles WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    total += (await cur.fetchone())["s"]

    cur = await db().execute(
        "SELECT COALESCE(SUM(purchased_price),0) AS s FROM user_companies WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    total += (await cur.fetchone())["s"]

    # Player-founded corporations: founder equity (their retained shares)
    # plus the value of any shares held in *other* players' corporations.
    cur = await db().execute(
        "SELECT company_id, total_shares, value FROM corp_companies WHERE owner_id=? AND guild_id=? AND status='active'",
        (str(user_id), _eg(guild_id)),
    )
    owned_companies = await cur.fetchall()
    for c in owned_companies:
        if c["total_shares"]:
            founder_shares = await corp_founder_shares(c["company_id"])
            total += int((founder_shares / c["total_shares"]) * c["value"])

    cur = await db().execute(
        """SELECT s.shares, c.total_shares, c.value
           FROM corp_shares s JOIN corp_companies c ON c.company_id = s.company_id
           WHERE s.holder_id=? AND s.guild_id=? AND c.status='active'""",
        (str(user_id), _eg(guild_id)),
    )
    for row in await cur.fetchall():
        if row["total_shares"]:
            total += int((row["shares"] / row["total_shares"]) * row["value"])

    cur = await db().execute(
        """SELECT COALESCE(SUM(uc.amount * cp.price), 0) AS s
           FROM user_crypto uc JOIN crypto_prices cp ON uc.symbol = cp.symbol
           WHERE uc.user_id=? AND uc.guild_id=?""",
        (str(user_id), _eg(guild_id)),
    )
    total += int((await cur.fetchone())["s"])

    # debts count against net worth
    total -= user["credit_balance"]
    cur = await db().execute(
        "SELECT COALESCE(SUM(balance),0) AS s FROM user_loans WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    total -= (await cur.fetchone())["s"]

    return int(total)


# ------------------------------------------------------------------
# GUILD SETTINGS / PREFIX
# ------------------------------------------------------------------
async def get_prefix(guild_id: int) -> str:
    cur = await db().execute(
        "SELECT prefix FROM guild_settings WHERE guild_id = ?", (str(guild_id),)
    )
    row = await cur.fetchone()
    return row["prefix"] if row else "d"


async def set_prefix(guild_id: int, prefix: str):
    await db().execute(
        """INSERT INTO guild_settings (guild_id, prefix) VALUES (?, ?)
           ON CONFLICT(guild_id) DO UPDATE SET prefix = excluded.prefix""",
        (str(guild_id), prefix),
    )
    await db().commit()


# ------------------------------------------------------------------
# PER-CHANNEL BOT DISABLE
# ------------------------------------------------------------------
async def set_channel_disabled(guild_id: int, channel_id: int, disabled: bool):
    if disabled:
        await db().execute(
            "INSERT OR IGNORE INTO disabled_channels (guild_id, channel_id) VALUES (?, ?)",
            (str(guild_id), str(channel_id)),
        )
    else:
        await db().execute(
            "DELETE FROM disabled_channels WHERE guild_id = ? AND channel_id = ?",
            (str(guild_id), str(channel_id)),
        )
    await db().commit()


async def is_channel_disabled(guild_id: int, channel_id: int) -> bool:
    cur = await db().execute(
        "SELECT 1 FROM disabled_channels WHERE guild_id = ? AND channel_id = ?",
        (str(guild_id), str(channel_id)),
    )
    return (await cur.fetchone()) is not None


# ------------------------------------------------------------------
# PROPERTIES
# ------------------------------------------------------------------
async def buy_property(user_id: int, guild_id: int, property_id: int, price: int):
    await db().execute(
        """INSERT INTO user_properties (user_id, guild_id, property_id, purchased_price, purchased_at, last_collect)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (str(user_id), _eg(guild_id), property_id, price, int(time.time()), int(time.time())),
    )
    await db().commit()


async def get_user_properties(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM user_properties WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def sell_property(entry_id: int):
    await db().execute("DELETE FROM user_properties WHERE entry_id = ?", (entry_id,))
    await db().commit()


async def touch_property_collect(entry_id: int):
    await db().execute(
        "UPDATE user_properties SET last_collect = ? WHERE entry_id = ?",
        (int(time.time()), entry_id),
    )
    await db().commit()


# ------------------------------------------------------------------
# VEHICLES
# ------------------------------------------------------------------
async def buy_vehicle(user_id: int, guild_id: int, vehicle_id: int, price: int):
    await db().execute(
        """INSERT INTO user_vehicles (user_id, guild_id, vehicle_id, purchased_price, purchased_at)
           VALUES (?, ?, ?, ?, ?)""",
        (str(user_id), _eg(guild_id), vehicle_id, price, int(time.time())),
    )
    await db().commit()


async def get_user_vehicles(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM user_vehicles WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def sell_vehicle(entry_id: int):
    await db().execute("DELETE FROM user_vehicles WHERE entry_id = ?", (entry_id,))
    await db().commit()


# ------------------------------------------------------------------
# COMPANIES
# ------------------------------------------------------------------
async def buy_company(user_id: int, guild_id: int, company_id: int, price: int, custom_name: str = None):
    await db().execute(
        """INSERT INTO user_companies (user_id, guild_id, company_id, custom_name, purchased_price, purchased_at, last_collect)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (str(user_id), _eg(guild_id), company_id, custom_name, price, int(time.time()), int(time.time())),
    )
    await db().commit()


async def get_user_companies(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM user_companies WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def sell_company(entry_id: int):
    await db().execute("DELETE FROM user_companies WHERE entry_id = ?", (entry_id,))
    await db().commit()


async def touch_company_collect(entry_id: int):
    await db().execute(
        "UPDATE user_companies SET last_collect = ? WHERE entry_id = ?",
        (int(time.time()), entry_id),
    )
    await db().commit()


# ------------------------------------------------------------------
# GANGS — core
# ------------------------------------------------------------------
import json as _json


def _rank_dict(rank_row) -> dict:
    return {
        "name": rank_row["name"],
        "level": rank_row["level"],
        "salary": rank_row["salary"],
        "perm_manage_members": bool(rank_row["perm_manage_members"]),
        "perm_manage_ranks": bool(rank_row["perm_manage_ranks"]),
        "perm_treasury_view": bool(rank_row["perm_treasury_view"]),
        "perm_treasury_withdraw": bool(rank_row["perm_treasury_withdraw"]),
        "perm_manage_territory": bool(rank_row["perm_manage_territory"]),
        "perm_manage_diplomacy": bool(rank_row["perm_manage_diplomacy"]),
        "perm_manage_businesses": bool(rank_row["perm_manage_businesses"]),
        "perm_manage_army": bool(rank_row["perm_manage_army"]),
    }


async def create_gang(guild_id: int, name: str, owner_id: int, description: str = None):
    now = int(time.time())
    cur = await db().execute(
        "INSERT INTO gangs (guild_id, name, owner_id, created_at, description, last_payroll) VALUES (?, ?, ?, ?, ?, ?)",
        (_eg(guild_id), name, str(owner_id), now, description, now),
    )
    await db().commit()
    gang_id = cur.lastrowid

    leader_rank_id = None
    for rank in config.GANG_DEFAULT_RANKS:
        cur2 = await db().execute(
            """INSERT INTO gang_ranks (gang_id, name, level, salary, perm_manage_members, perm_manage_ranks,
               perm_treasury_view, perm_treasury_withdraw, perm_manage_territory, perm_manage_diplomacy,
               perm_manage_businesses, perm_manage_army)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (gang_id, rank["name"], rank["level"], rank["salary"], rank["perm_manage_members"],
             rank["perm_manage_ranks"], rank["perm_treasury_view"], rank["perm_treasury_withdraw"],
             rank["perm_manage_territory"], rank["perm_manage_diplomacy"], rank["perm_manage_businesses"],
             1 if rank["name"] == "Leader" else 0),
        )
        if rank["name"] == "Leader":
            leader_rank_id = cur2.lastrowid
    await db().commit()

    await db().execute(
        """INSERT INTO gang_members (gang_id, user_id, guild_id, rank_id, joined_at, loyalty, last_paid)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (gang_id, str(owner_id), _eg(guild_id), leader_rank_id, now, config.GANG_LOYALTY_START, now),
    )
    await update_user(owner_id, guild_id, gang_id=gang_id)
    await db().commit()
    await log_gang_history(gang_id, "founded", f"**{name}** was founded.")
    return gang_id


async def get_gang(gang_id: int):
    cur = await db().execute("SELECT * FROM gangs WHERE gang_id = ?", (gang_id,))
    return await cur.fetchone()


async def get_gang_by_name(guild_id: int, name: str):
    cur = await db().execute(
        "SELECT * FROM gangs WHERE guild_id = ? AND LOWER(name) = LOWER(?)",
        (_eg(guild_id), name),
    )
    return await cur.fetchone()


async def get_all_gangs(guild_id: int):
    cur = await db().execute("SELECT * FROM gangs WHERE guild_id = ? ORDER BY name", (_eg(guild_id),))
    return await cur.fetchall()


async def get_user_gang(user_id: int, guild_id: int):
    user = await get_user(user_id, guild_id)
    if not user["gang_id"]:
        return None
    return await get_gang(user["gang_id"])


async def get_gang_members(gang_id: int, guild_id: int):
    """Legacy: raw `users` rows for anyone whose users.gang_id points here."""
    cur = await db().execute(
        "SELECT * FROM users WHERE gang_id = ? AND guild_id = ?", (gang_id, _eg(guild_id))
    )
    return await cur.fetchall()


async def get_gang_member_rows(gang_id: int, guild_id: int):
    """Rich membership rows joined with their rank."""
    cur = await db().execute(
        """SELECT gm.* , gr.name AS rank_name, gr.level AS rank_level, gr.salary AS rank_salary,
                  gr.perm_manage_members, gr.perm_manage_ranks, gr.perm_treasury_view,
                  gr.perm_treasury_withdraw, gr.perm_manage_territory, gr.perm_manage_diplomacy,
                  gr.perm_manage_businesses, gr.perm_manage_army
           FROM gang_members gm JOIN gang_ranks gr ON gm.rank_id = gr.rank_id
           WHERE gm.gang_id = ? AND gm.guild_id = ? ORDER BY gr.level DESC""",
        (gang_id, _eg(guild_id)),
    )
    return await cur.fetchall()


async def get_gang_member(gang_id: int, user_id: int, guild_id: int):
    cur = await db().execute(
        """SELECT gm.*, gr.name AS rank_name, gr.level AS rank_level, gr.salary AS rank_salary,
                  gr.perm_manage_members, gr.perm_manage_ranks, gr.perm_treasury_view,
                  gr.perm_treasury_withdraw, gr.perm_manage_territory, gr.perm_manage_diplomacy,
                  gr.perm_manage_businesses, gr.perm_manage_army
           FROM gang_members gm JOIN gang_ranks gr ON gm.rank_id = gr.rank_id
           WHERE gm.gang_id = ? AND gm.user_id = ? AND gm.guild_id = ?""",
        (gang_id, str(user_id), _eg(guild_id)),
    )
    return await cur.fetchone()


async def gang_bank_add(gang_id: int, amount: int, kind: str = "deposit",
                         actor_id: int = None, description: str = None):
    """Adjusts treasury and logs the transaction. `amount` may be negative."""
    gang = await get_gang(gang_id)
    if gang is None:
        return None
    new_balance = max(0, gang["bank"] + amount)
    await db().execute("UPDATE gangs SET bank = ? WHERE gang_id = ?", (new_balance, gang_id))
    await db().execute(
        """INSERT INTO gang_transactions (gang_id, kind, amount, balance_after, actor_id, description, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (gang_id, kind, amount, new_balance, str(actor_id) if actor_id else None, description, int(time.time())),
    )
    await db().commit()
    return new_balance


async def get_gang_transactions(gang_id: int, limit: int = 10):
    cur = await db().execute(
        "SELECT * FROM gang_transactions WHERE gang_id = ? ORDER BY created_at DESC LIMIT ?",
        (gang_id, limit),
    )
    return await cur.fetchall()


async def disband_gang(gang_id: int, guild_id: int):
    gid = _eg(guild_id)
    await db().execute("UPDATE users SET gang_id = NULL WHERE gang_id = ? AND guild_id = ?", (gang_id, gid))
    for table in ("gang_members", "gang_ranks", "gang_applications", "gang_territory_influence",
                  "gang_businesses", "gang_hq", "gang_armory"):
        await db().execute(f"DELETE FROM {table} WHERE gang_id = ?", (gang_id,))
    faction_ids = [r["faction_id"] for r in await (await db().execute(
        "SELECT faction_id FROM gang_factions WHERE gang_id = ?", (gang_id,)
    )).fetchall()]
    for fid in faction_ids:
        await db().execute("DELETE FROM gang_faction_members WHERE faction_id = ?", (fid,))
    await db().execute("DELETE FROM gang_factions WHERE gang_id = ?", (gang_id,))
    await db().execute("DELETE FROM gang_diplomacy WHERE gang_id_a = ? OR gang_id_b = ?", (gang_id, gang_id))
    await db().execute("DELETE FROM gang_agreements WHERE gang_id_a = ? OR gang_id_b = ?", (gang_id, gang_id))
    await db().execute("DELETE FROM gangs WHERE gang_id = ?", (gang_id,))
    await db().commit()


# ------------------------------------------------------------------
# GANGS — membership, applications, ranks
# ------------------------------------------------------------------
async def add_gang_member(gang_id: int, user_id: int, guild_id: int, rank_id: int):
    now = int(time.time())
    await db().execute(
        """INSERT INTO gang_members (gang_id, user_id, guild_id, rank_id, joined_at, loyalty, last_paid)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (gang_id, str(user_id), _eg(guild_id), rank_id, now, config.GANG_LOYALTY_START, now),
    )
    await update_user(user_id, guild_id, gang_id=gang_id)
    await db().commit()


async def remove_gang_member(gang_id: int, user_id: int, guild_id: int):
    await db().execute(
        "DELETE FROM gang_members WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (gang_id, str(user_id), _eg(guild_id)),
    )
    await db().execute(
        """DELETE FROM gang_faction_members WHERE user_id = ? AND guild_id = ?
           AND faction_id IN (SELECT faction_id FROM gang_factions WHERE gang_id = ?)""",
        (str(user_id), _eg(guild_id), gang_id),
    )
    await update_user(user_id, guild_id, gang_id=None)
    await db().commit()


async def set_member_rank(gang_id: int, user_id: int, guild_id: int, rank_id: int):
    await db().execute(
        "UPDATE gang_members SET rank_id = ? WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (rank_id, gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def set_member_custom_salary(gang_id: int, user_id: int, guild_id: int, salary):
    await db().execute(
        "UPDATE gang_members SET custom_salary = ? WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (salary, gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def adjust_member_loyalty(gang_id: int, user_id, guild_id: int, delta: int):
    await db().execute(
        """UPDATE gang_members SET loyalty = MAX(0, MIN(100, loyalty + ?))
           WHERE gang_id = ? AND user_id = ? AND guild_id = ?""",
        (delta, gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def adjust_member_contribution(gang_id: int, user_id: int, guild_id: int, delta: int):
    await db().execute(
        "UPDATE gang_members SET contribution = contribution + ? WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (delta, gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def create_gang_application(gang_id: int, user_id: int, guild_id: int, message: str = None):
    try:
        await db().execute(
            "INSERT INTO gang_applications (gang_id, user_id, guild_id, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (gang_id, str(user_id), _eg(guild_id), message, int(time.time())),
        )
        await db().commit()
        return True
    except aiosqlite.IntegrityError:
        return False


async def get_gang_applications(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_applications WHERE gang_id = ? ORDER BY created_at", (gang_id,))
    return await cur.fetchall()


async def get_user_application(gang_id: int, user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM gang_applications WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (gang_id, str(user_id), _eg(guild_id)),
    )
    return await cur.fetchone()


async def delete_gang_application(gang_id: int, user_id: int, guild_id: int):
    await db().execute(
        "DELETE FROM gang_applications WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def get_gang_ranks(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_ranks WHERE gang_id = ? ORDER BY level DESC", (gang_id,))
    return await cur.fetchall()


async def get_gang_rank(rank_id: int):
    cur = await db().execute("SELECT * FROM gang_ranks WHERE rank_id = ?", (rank_id,))
    return await cur.fetchone()


async def get_gang_rank_by_name(gang_id: int, name: str):
    cur = await db().execute(
        "SELECT * FROM gang_ranks WHERE gang_id = ? AND LOWER(name) = LOWER(?)", (gang_id, name)
    )
    return await cur.fetchone()


async def create_gang_rank(gang_id: int, name: str, level: int, salary: int = 0, **perms):
    cols = ["gang_id", "name", "level", "salary"] + list(perms.keys())
    vals = [gang_id, name, level, salary] + [1 if v else 0 for v in perms.values()]
    placeholders = ", ".join("?" for _ in vals)
    cur = await db().execute(f"INSERT INTO gang_ranks ({', '.join(cols)}) VALUES ({placeholders})", vals)
    await db().commit()
    return cur.lastrowid


async def update_gang_rank(rank_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [rank_id]
    await db().execute(f"UPDATE gang_ranks SET {cols} WHERE rank_id = ?", vals)
    await db().commit()


async def delete_gang_rank(gang_id: int, rank_id: int, fallback_rank_id: int):
    await db().execute(
        "UPDATE gang_members SET rank_id = ? WHERE gang_id = ? AND rank_id = ?",
        (fallback_rank_id, gang_id, rank_id),
    )
    await db().execute("DELETE FROM gang_ranks WHERE rank_id = ? AND gang_id = ?", (rank_id, gang_id))
    await db().commit()


async def transfer_gang_leadership(gang_id: int, new_owner_id: int):
    await db().execute("UPDATE gangs SET owner_id = ? WHERE gang_id = ?", (str(new_owner_id), gang_id))
    await db().commit()


# ------------------------------------------------------------------
# GANGS — payroll
# ------------------------------------------------------------------
def effective_salary(member_row) -> int:
    if member_row["custom_salary"] is not None:
        return member_row["custom_salary"]
    return member_row["rank_salary"]


async def run_gang_payroll(gang_id: int):
    """Pays every member's salary out of the treasury. Members the treasury
    can't cover are marked unpaid (loyalty hit) rather than paid from
    nothing. Returns (paid_ids, unpaid_ids, total_paid)."""
    gang = await get_gang(gang_id)
    if gang is None:
        return [], [], 0
    members = await get_gang_member_rows(gang_id, gang["guild_id"])
    balance = gang["bank"]
    paid_ids, unpaid_ids, total_paid = [], [], 0
    now = int(time.time())
    for m in members:
        salary = effective_salary(m)
        if salary <= 0:
            continue
        if balance >= salary:
            balance -= salary
            total_paid += salary
            paid_ids.append((int(m["user_id"]), salary))
            await db().execute(
                "UPDATE gang_members SET last_paid = ? WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
                (now, gang_id, m["user_id"], m["guild_id"]),
            )
            await adjust_member_loyalty(gang_id, m["user_id"], gang["guild_id"], config.GANG_LOYALTY_PAID_BONUS)
        else:
            unpaid_ids.append((int(m["user_id"]), salary))
            await adjust_member_loyalty(gang_id, m["user_id"], gang["guild_id"], -config.GANG_LOYALTY_UNPAID_PENALTY)
    if total_paid:
        await gang_bank_add(gang_id, -total_paid, kind="payroll", description=f"Payroll ({len(paid_ids)} members)")
    await db().execute("UPDATE gangs SET last_payroll = ? WHERE gang_id = ?", (now, gang_id))
    await db().commit()
    if unpaid_ids:
        await adjust_gang_stability(gang_id, -min(15, 2 * len(unpaid_ids)))
        await adjust_gang_reputation(gang_id, "loyalty", -min(10, len(unpaid_ids)))
    return paid_ids, unpaid_ids, total_paid


# ------------------------------------------------------------------
# GANGS — territory
# ------------------------------------------------------------------
async def get_territory_influence(territory_id: str, guild_id: int):
    cur = await db().execute(
        """SELECT gti.*, g.name AS gang_name FROM gang_territory_influence gti
           JOIN gangs g ON gti.gang_id = g.gang_id
           WHERE gti.territory_id = ? AND g.guild_id = ? ORDER BY gti.influence DESC""",
        (territory_id, _eg(guild_id)),
    )
    return await cur.fetchall()


async def get_gang_territories(gang_id: int):
    cur = await db().execute(
        "SELECT * FROM gang_territory_influence WHERE gang_id = ? AND influence > 0 ORDER BY influence DESC",
        (gang_id,),
    )
    return await cur.fetchall()


async def set_territory_influence(gang_id: int, territory_id: str, influence: float):
    influence = max(0.0, min(100.0, influence))
    await db().execute(
        """INSERT INTO gang_territory_influence (gang_id, territory_id, influence) VALUES (?, ?, ?)
           ON CONFLICT(gang_id, territory_id) DO UPDATE SET influence = excluded.influence""",
        (gang_id, territory_id, influence),
    )
    await db().commit()


async def adjust_territory_influence(gang_id: int, territory_id: str, delta: float):
    cur = await db().execute(
        "SELECT influence FROM gang_territory_influence WHERE gang_id = ? AND territory_id = ?",
        (gang_id, territory_id),
    )
    row = await cur.fetchone()
    current = row["influence"] if row else 0.0
    await set_territory_influence(gang_id, territory_id, current + delta)


# ------------------------------------------------------------------
# GANGS — businesses & HQ
# ------------------------------------------------------------------
async def buy_gang_business(gang_id: int, business_id: str):
    await db().execute(
        "INSERT INTO gang_businesses (gang_id, business_id, purchased_at, last_collect) VALUES (?, ?, ?, ?)",
        (gang_id, business_id, int(time.time()), int(time.time())),
    )
    await db().commit()


async def get_gang_businesses(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_businesses WHERE gang_id = ?", (gang_id,))
    return await cur.fetchall()


async def touch_gang_business_collect(entry_id: int):
    await db().execute("UPDATE gang_businesses SET last_collect = ? WHERE entry_id = ?", (int(time.time()), entry_id))
    await db().commit()


async def set_gang_hq(gang_id: int, hq_id: str):
    await db().execute(
        """INSERT INTO gang_hq (gang_id, hq_id, purchased_at) VALUES (?, ?, ?)
           ON CONFLICT(gang_id) DO UPDATE SET hq_id = excluded.hq_id, purchased_at = excluded.purchased_at""",
        (gang_id, hq_id, int(time.time())),
    )
    await db().commit()


async def get_gang_hq(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_hq WHERE gang_id = ?", (gang_id,))
    return await cur.fetchone()


# ------------------------------------------------------------------
# GANGS — weapons shop & army
# ------------------------------------------------------------------
async def add_armory_weapons(gang_id: int, weapon_id: str, quantity: int):
    await db().execute(
        """INSERT INTO gang_armory (gang_id, weapon_id, quantity) VALUES (?, ?, ?)
           ON CONFLICT(gang_id, weapon_id) DO UPDATE SET quantity = quantity + excluded.quantity""",
        (gang_id, weapon_id, quantity),
    )
    await db().commit()


async def get_gang_armory(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_armory WHERE gang_id = ? AND quantity > 0", (gang_id,))
    return await cur.fetchall()


async def set_member_soldier(gang_id: int, user_id: int, guild_id: int, is_soldier: bool):
    await db().execute(
        "UPDATE gang_members SET is_soldier = ? WHERE gang_id = ? AND user_id = ? AND guild_id = ?",
        (1 if is_soldier else 0, gang_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def get_gang_soldiers(gang_id: int, guild_id: int, exclude_injured: bool = True):
    now = int(time.time())
    if exclude_injured:
        cur = await db().execute(
            "SELECT * FROM gang_members WHERE gang_id = ? AND guild_id = ? AND is_soldier = 1 AND injured_until <= ?",
            (gang_id, _eg(guild_id), now),
        )
    else:
        cur = await db().execute(
            "SELECT * FROM gang_members WHERE gang_id = ? AND guild_id = ? AND is_soldier = 1",
            (gang_id, _eg(guild_id)),
        )
    return await cur.fetchall()


async def injure_soldiers(gang_id: int, guild_id: int, seconds: int):
    until = int(time.time()) + seconds
    await db().execute(
        "UPDATE gang_members SET injured_until = ? WHERE gang_id = ? AND guild_id = ? AND is_soldier = 1",
        (until, gang_id, _eg(guild_id)),
    )
    await db().commit()


async def calculate_army_power(gang_id: int, guild_id: int) -> dict:
    """Soldier count + best-available armory gear (weapons roughly matched
    1-per-soldier, strongest first) + a stability/reputation modifier."""
    soldiers = await get_gang_soldiers(gang_id, guild_id)
    n = len(soldiers)
    armory = await get_gang_armory(gang_id)
    weapon_lookup = {w["id"]: w for w in config.GANG_WEAPONS}
    gear = []
    for row in armory:
        w = weapon_lookup.get(row["weapon_id"])
        if not w:
            continue
        gear.extend([w] * row["quantity"])
    gear.sort(key=lambda w: w["power"] + w.get("defense", 0), reverse=True)
    equipped = gear[:n]
    gear_power = sum(w["power"] for w in equipped)
    gear_defense = sum(w.get("defense", 0) for w in equipped)
    base_power = n * config.GANG_ARMY_BASE_POWER_PER_SOLDIER

    gang = await get_gang(gang_id)
    stability_mod = (gang["stability"] - 50) / 100 if gang else 0
    rep_mod = (gang_overall_reputation(gang) - 50) / 200 if gang else 0
    total = (base_power + gear_power + gear_defense) * (1 + stability_mod + rep_mod)
    return {
        "soldiers": n,
        "base_power": base_power,
        "gear_power": gear_power,
        "gear_defense": gear_defense,
        "total_power": max(0.0, total),
    }


# ------------------------------------------------------------------
# GANGS — wars
# ------------------------------------------------------------------
async def can_declare_war(gang_id: int) -> bool:
    gang = await get_gang(gang_id)
    if gang is None:
        return False
    return int(time.time()) - gang["last_war_declared"] >= config.GANG_WAR_COOLDOWN


async def record_war(guild_id: int, gang_id_a: int, gang_id_b, ai_name: str, territory_id: str,
                      power_a: float, power_b: float, winner: str, cash_transfer: int):
    now = int(time.time())
    await db().execute(
        """INSERT INTO gang_wars (guild_id, gang_id_a, gang_id_b, ai_name, territory_id, status,
           power_a, power_b, winner, cash_transfer, declared_at, resolved_at)
           VALUES (?, ?, ?, ?, ?, 'resolved', ?, ?, ?, ?, ?, ?)""",
        (_eg(guild_id), gang_id_a, gang_id_b, ai_name, territory_id, power_a, power_b, winner,
         cash_transfer, now, now),
    )
    await db().execute("UPDATE gangs SET last_war_declared = ? WHERE gang_id = ?", (now, gang_id_a))
    if gang_id_b:
        await db().execute("UPDATE gangs SET last_war_declared = ? WHERE gang_id = ?", (now, gang_id_b))
    await db().commit()


async def get_gang_wars(gang_id: int, limit: int = 10):
    cur = await db().execute(
        "SELECT * FROM gang_wars WHERE gang_id_a = ? OR gang_id_b = ? ORDER BY declared_at DESC LIMIT ?",
        (gang_id, gang_id, limit),
    )
    return await cur.fetchall()


# ------------------------------------------------------------------
# GANGS — diplomacy
# ------------------------------------------------------------------
def _diplo_key(gang_id_a: int, gang_id_b: int):
    return (gang_id_a, gang_id_b) if gang_id_a <= gang_id_b else (gang_id_b, gang_id_a)


async def get_diplomacy(gang_id_a: int, gang_id_b: int):
    a, b = _diplo_key(gang_id_a, gang_id_b)
    cur = await db().execute("SELECT * FROM gang_diplomacy WHERE gang_id_a = ? AND gang_id_b = ?", (a, b))
    return await cur.fetchone()


async def set_diplomacy(gang_id_a: int, gang_id_b: int, relationship: str = None, trust_delta: int = 0):
    a, b = _diplo_key(gang_id_a, gang_id_b)
    existing = await get_diplomacy(a, b)
    now = int(time.time())
    if existing is None:
        trust = max(0, min(100, config.GANG_TRUST_START + trust_delta))
        await db().execute(
            "INSERT INTO gang_diplomacy (gang_id_a, gang_id_b, relationship, trust, updated_at) VALUES (?, ?, ?, ?, ?)",
            (a, b, relationship or "Neutral", trust, now),
        )
    else:
        new_trust = max(0, min(100, existing["trust"] + trust_delta))
        new_rel = relationship if relationship else existing["relationship"]
        await db().execute(
            "UPDATE gang_diplomacy SET relationship = ?, trust = ?, updated_at = ? WHERE gang_id_a = ? AND gang_id_b = ?",
            (new_rel, new_trust, now, a, b),
        )
    await db().commit()


async def get_all_diplomacy(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_diplomacy WHERE gang_id_a = ? OR gang_id_b = ?", (gang_id, gang_id))
    return await cur.fetchall()


async def create_agreement(gang_id_a: int, gang_id_b: int, kind: str, terms: str, duration: int, proposed_by_gang: int):
    cur = await db().execute(
        """INSERT INTO gang_agreements (gang_id_a, gang_id_b, kind, terms, start_date, duration, status, proposed_by_gang)
           VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
        (gang_id_a, gang_id_b, kind, terms, int(time.time()), duration, proposed_by_gang),
    )
    await db().commit()
    return cur.lastrowid


async def get_agreement(agreement_id: int):
    cur = await db().execute("SELECT * FROM gang_agreements WHERE agreement_id = ?", (agreement_id,))
    return await cur.fetchone()


async def get_gang_agreements(gang_id: int):
    cur = await db().execute(
        "SELECT * FROM gang_agreements WHERE gang_id_a = ? OR gang_id_b = ? ORDER BY start_date DESC",
        (gang_id, gang_id),
    )
    return await cur.fetchall()


async def update_agreement_status(agreement_id: int, status: str):
    await db().execute("UPDATE gang_agreements SET status = ? WHERE agreement_id = ?", (status, agreement_id))
    await db().commit()


# ------------------------------------------------------------------
# GANGS — factions
# ------------------------------------------------------------------
async def create_faction(gang_id: int, name: str):
    cur = await db().execute(
        "INSERT INTO gang_factions (gang_id, name, created_at) VALUES (?, ?, ?)", (gang_id, name, int(time.time()))
    )
    await db().commit()
    return cur.lastrowid


async def get_gang_factions(gang_id: int):
    cur = await db().execute("SELECT * FROM gang_factions WHERE gang_id = ?", (gang_id,))
    return await cur.fetchall()


async def get_faction(faction_id: int):
    cur = await db().execute("SELECT * FROM gang_factions WHERE faction_id = ?", (faction_id,))
    return await cur.fetchone()


async def add_faction_member(faction_id: int, user_id: int, guild_id: int):
    await db().execute(
        "INSERT OR IGNORE INTO gang_faction_members (faction_id, user_id, guild_id) VALUES (?, ?, ?)",
        (faction_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def remove_faction_member(faction_id: int, user_id: int, guild_id: int):
    await db().execute(
        "DELETE FROM gang_faction_members WHERE faction_id = ? AND user_id = ? AND guild_id = ?",
        (faction_id, str(user_id), _eg(guild_id)),
    )
    await db().commit()


async def get_faction_members(faction_id: int):
    cur = await db().execute("SELECT * FROM gang_faction_members WHERE faction_id = ?", (faction_id,))
    return await cur.fetchall()


async def set_faction_tension(faction_id: int, tension: int, status: str = None):
    tension = max(0, min(100, tension))
    if status:
        await db().execute("UPDATE gang_factions SET tension = ?, status = ? WHERE faction_id = ?", (tension, status, faction_id))
    else:
        await db().execute("UPDATE gang_factions SET tension = ? WHERE faction_id = ?", (tension, faction_id))
    await db().commit()


async def delete_faction(faction_id: int):
    await db().execute("DELETE FROM gang_faction_members WHERE faction_id = ?", (faction_id,))
    await db().execute("DELETE FROM gang_factions WHERE faction_id = ?", (faction_id,))
    await db().commit()


# ------------------------------------------------------------------
# GANGS — reputation & stability
# ------------------------------------------------------------------
async def adjust_gang_reputation(gang_id: int, category: str, delta: int):
    if category not in config.GANG_REPUTATION_CATEGORIES:
        return
    col = f"reputation_{category}"
    await db().execute(f"UPDATE gangs SET {col} = MAX(0, MIN(100, {col} + ?)) WHERE gang_id = ?", (delta, gang_id))
    await db().commit()


def gang_overall_reputation(gang) -> int:
    cats = ["reputation_local", "reputation_business", "reputation_loyalty",
            "reputation_diplomatic", "reputation_rival", "reputation_community"]
    return round(sum(gang[c] for c in cats) / len(cats))


async def adjust_gang_stability(gang_id: int, delta: int):
    await db().execute("UPDATE gangs SET stability = MAX(0, MIN(100, stability + ?)) WHERE gang_id = ?", (delta, gang_id))
    await db().commit()


# ------------------------------------------------------------------
# GANGS — history & news
# ------------------------------------------------------------------
async def log_gang_history(gang_id: int, event_type: str, description: str):
    await db().execute(
        "INSERT INTO gang_history (gang_id, event_type, description, created_at) VALUES (?, ?, ?, ?)",
        (gang_id, event_type, description, int(time.time())),
    )
    await db().commit()


async def get_gang_history(gang_id: int, limit: int = 15):
    cur = await db().execute(
        "SELECT * FROM gang_history WHERE gang_id = ? ORDER BY created_at DESC LIMIT ?", (gang_id, limit)
    )
    return await cur.fetchall()


async def post_gang_news(guild_id: int, content: str, gang_id: int = None):
    await db().execute(
        "INSERT INTO gang_news (guild_id, gang_id, content, created_at) VALUES (?, ?, ?, ?)",
        (_eg(guild_id), gang_id, content, int(time.time())),
    )
    await db().commit()


async def get_gang_news(guild_id: int, limit: int = 10):
    cur = await db().execute(
        "SELECT * FROM gang_news WHERE guild_id = ? ORDER BY created_at DESC LIMIT ?", (_eg(guild_id), limit)
    )
    return await cur.fetchall()


# ------------------------------------------------------------------
# LEADERBOARD
# ------------------------------------------------------------------
async def leaderboard_cash_bank(guild_id: int, limit: int = 10):
    cur = await db().execute(
        """SELECT user_id, (cash + bank) AS total FROM users
           WHERE guild_id = ? ORDER BY total DESC LIMIT ?""",
        (_eg(guild_id), limit),
    )
    return await cur.fetchall()


# ------------------------------------------------------------------
# ADMIN / MODERATION HELPERS
# ------------------------------------------------------------------
async def set_blacklist(user_id: int, guild_id: int, blacklisted: bool):
    await update_user(user_id, guild_id, is_blacklisted=1 if blacklisted else 0)


async def is_blacklisted(user_id: int, guild_id: int) -> bool:
    user = await get_user(user_id, guild_id)
    return bool(user["is_blacklisted"])


async def set_job_level(user_id: int, guild_id: int, level: int):
    await update_user(user_id, guild_id, job_level=level, job_xp=0)


async def set_jail(user_id: int, guild_id: int, until_ts: int):
    await update_user(user_id, guild_id, jail_until=max(0, until_ts))


async def reset_user(user_id: int, guild_id: int):
    """Wipes a user's entire profile: balances, job, gang, and everything they own."""
    uid, gid = str(user_id), _eg(guild_id)

    cur = await db().execute(
        "SELECT gang_id FROM users WHERE user_id = ? AND guild_id = ?", (uid, gid)
    )
    row = await cur.fetchone()
    if row and row["gang_id"]:
        gang = await get_gang(row["gang_id"])
        if gang and gang["owner_id"] == uid:
            await disband_gang(row["gang_id"], guild_id)

    await db().execute("DELETE FROM user_properties WHERE user_id = ? AND guild_id = ?", (uid, gid))
    cur = await db().execute("SELECT entry_id FROM user_companies WHERE user_id = ? AND guild_id = ?", (uid, gid))
    owned_company_entries = [r["entry_id"] for r in await cur.fetchall()]
    for entry_id in owned_company_entries:
        await db().execute("DELETE FROM company_investments WHERE company_entry_id = ?", (entry_id,))
    await db().execute("DELETE FROM user_vehicles WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_companies WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_crypto WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_traits WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_interviews WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_loans WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM company_investments WHERE investor_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM user_achievements WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().execute("DELETE FROM users WHERE user_id = ? AND guild_id = ?", (uid, gid))
    await db().commit()


# ------------------------------------------------------------------
# CRYPTOCURRENCY
# ------------------------------------------------------------------
async def init_crypto_prices():
    """Seed the crypto_prices table with base prices for any coin not already tracked."""
    for coin in config.CRYPTO_COINS:
        cur = await db().execute("SELECT 1 FROM crypto_prices WHERE symbol = ?", (coin["symbol"],))
        if await cur.fetchone() is None:
            await db().execute(
                "INSERT INTO crypto_prices (symbol, price, prev_price, last_update) VALUES (?, ?, ?, ?)",
                (coin["symbol"], coin["base_price"], coin["base_price"], int(time.time())),
            )
    await db().commit()


async def get_crypto_price(symbol: str):
    cur = await db().execute("SELECT * FROM crypto_prices WHERE symbol = ?", (symbol.upper(),))
    return await cur.fetchone()


async def get_all_crypto_prices():
    cur = await db().execute("SELECT * FROM crypto_prices ORDER BY symbol")
    return await cur.fetchall()


async def update_crypto_price(symbol: str, new_price: float):
    row = await get_crypto_price(symbol)
    old_price = row["price"] if row else new_price
    await db().execute(
        "UPDATE crypto_prices SET prev_price = ?, price = ?, last_update = ? WHERE symbol = ?",
        (old_price, new_price, int(time.time()), symbol.upper()),
    )
    await db().commit()


async def get_user_crypto(user_id: int, guild_id: int):
    cur = await db().execute(
        """SELECT uc.symbol, uc.amount, cp.price FROM user_crypto uc
           JOIN crypto_prices cp ON uc.symbol = cp.symbol
           WHERE uc.user_id=? AND uc.guild_id=? AND uc.amount > 0
           ORDER BY uc.symbol""",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def get_user_crypto_amount(user_id: int, guild_id: int, symbol: str) -> float:
    cur = await db().execute(
        "SELECT amount FROM user_crypto WHERE user_id=? AND guild_id=? AND symbol=?",
        (str(user_id), _eg(guild_id), symbol.upper()),
    )
    row = await cur.fetchone()
    return row["amount"] if row else 0.0


async def adjust_user_crypto(user_id: int, guild_id: int, symbol: str, delta_amount: float):
    """Buy (positive delta) or sell (negative delta) a crypto holding. Clamped at 0."""
    uid, gid, sym = str(user_id), _eg(guild_id), symbol.upper()
    current = await get_user_crypto_amount(user_id, guild_id, sym)
    new_amount = max(0.0, current + delta_amount)
    await db().execute(
        """INSERT INTO user_crypto (user_id, guild_id, symbol, amount) VALUES (?, ?, ?, ?)
           ON CONFLICT(user_id, guild_id, symbol) DO UPDATE SET amount = excluded.amount""",
        (uid, gid, sym, new_amount),
    )
    await db().commit()
    return new_amount


# ------------------------------------------------------------------
# TAXES & LEGAL CONSEQUENCES
# ------------------------------------------------------------------
def tax_rate_for_net_worth(net_worth: int) -> float:
    rate = 0.0
    for threshold, bracket_rate in config.TAX_BRACKETS:
        if net_worth >= threshold:
            rate = bracket_rate
    return rate


async def assess_tax_if_due(user_id: int, guild_id: int):
    """
    Reassess tax owed if the assessment interval has elapsed. Returns the
    (possibly updated) user row. Newly assessed tax starts a grace period
    before legal consequences can apply.
    """
    user = await get_user(user_id, guild_id)
    now = int(time.time())
    if now - user["tax_assessed_at"] < config.TAX_ASSESSMENT_INTERVAL:
        return user

    net_worth_value = await net_worth(user_id, guild_id)
    rate = tax_rate_for_net_worth(net_worth_value)
    new_tax = int(net_worth_value * rate)

    await update_user(
        user_id, guild_id,
        tax_owed=user["tax_owed"] + new_tax,
        tax_assessed_at=now,
        tax_due_at=now + config.TAX_GRACE_PERIOD if new_tax > 0 else user["tax_due_at"],
    )
    return await get_user(user_id, guild_id)


async def pay_tax(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_owed = max(0, user["tax_owed"] - amount)
    await update_user(user_id, guild_id, tax_owed=new_owed, tax_due_at=0 if new_owed == 0 else user["tax_due_at"])
    return new_owed


async def apply_tax_evasion_penalty(user_id: int, guild_id: int):
    """
    Called when tax is overdue past the grace period. Fines the user (tax
    owed grows, then cash is docked what's available) and jails them —
    reusing the existing jail system as the 'legal consequences'.
    """
    user = await get_user(user_id, guild_id)
    fine_amount = int(user["tax_owed"] * (1 + config.TAX_EVASION_FINE_RATE))
    docked = min(fine_amount, user["cash"])
    await add_cash(user_id, guild_id, -docked)

    jail_time = random.randint(config.TAX_EVASION_JAIL_MIN, config.TAX_EVASION_JAIL_MAX)
    new_jail_until = int(time.time()) + jail_time
    await update_user(
        user_id, guild_id,
        tax_owed=max(0, fine_amount - docked),
        tax_due_at=int(time.time()) + config.TAX_GRACE_PERIOD,
        jail_until=new_jail_until,
    )
    return docked, jail_time


# ------------------------------------------------------------------
# PERSONAL TRAITS
# ------------------------------------------------------------------
async def get_user_traits(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT trait_name FROM user_traits WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return [r["trait_name"] for r in await cur.fetchall()]


async def add_trait(user_id: int, guild_id: int, trait_name: str):
    await db().execute(
        "INSERT OR IGNORE INTO user_traits (user_id, guild_id, trait_name, acquired_at) VALUES (?, ?, ?, ?)",
        (str(user_id), _eg(guild_id), trait_name, int(time.time())),
    )
    await db().commit()


def trait_modifier(trait_names: list[str], key: str) -> float:
    """Sum the numeric modifier for every owned trait matching `key`."""
    total = 0.0
    for t in config.TRAITS:
        if t["key"] == key and t["name"] in trait_names:
            total += t["value"]
    return total


# ------------------------------------------------------------------
# REPUTATION
# ------------------------------------------------------------------
def reputation_tier(rep: int) -> str:
    label = config.REPUTATION_TIERS[0][1]
    for threshold, tier_label in config.REPUTATION_TIERS:
        if rep >= threshold:
            label = tier_label
    return label


async def give_reputation(giver_id: int, target_id: int, guild_id: int, amount: int):
    target = await get_user(target_id, guild_id)
    await update_user(target_id, guild_id, reputation=target["reputation"] + amount)
    giver = await get_user(giver_id, guild_id)
    await update_user(giver_id, guild_id, last_rep_given=int(time.time()))
    return target["reputation"] + amount


# ------------------------------------------------------------------
# EDUCATION
# ------------------------------------------------------------------
async def enroll_education(user_id: int, guild_id: int, tier_level: int, duration: int):
    await update_user(
        user_id, guild_id,
        studying_tier=tier_level,
        studying_until=int(time.time()) + duration,
    )


async def graduate_education(user_id: int, guild_id: int):
    user = await get_user(user_id, guild_id)
    await update_user(
        user_id, guild_id,
        education_level=user["studying_tier"],
        studying_tier=0,
        studying_until=0,
    )


# ------------------------------------------------------------------
# JOB INTERVIEWS
# ------------------------------------------------------------------
async def get_interview(user_id: int, guild_id: int, job_name: str):
    cur = await db().execute(
        "SELECT * FROM user_interviews WHERE user_id=? AND guild_id=? AND job_name=?",
        (str(user_id), _eg(guild_id), job_name),
    )
    return await cur.fetchone()


async def record_interview_attempt(user_id: int, guild_id: int, job_name: str, passed: bool):
    now = int(time.time())
    existing = await get_interview(user_id, guild_id, job_name)
    passed_at = now if passed else (existing["passed_at"] if existing else 0)
    await db().execute(
        """INSERT INTO user_interviews (user_id, guild_id, job_name, passed_at, last_attempt)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(user_id, guild_id, job_name) DO UPDATE SET
               passed_at = excluded.passed_at, last_attempt = excluded.last_attempt""",
        (str(user_id), _eg(guild_id), job_name, passed_at, now),
    )
    await db().commit()


# ------------------------------------------------------------------
# VEHICLES: condition, fuel, mileage, insurance, theft
# ------------------------------------------------------------------
async def get_vehicle_entry(entry_id: int):
    cur = await db().execute("SELECT * FROM user_vehicles WHERE entry_id = ?", (entry_id,))
    return await cur.fetchone()


async def update_vehicle(entry_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [entry_id]
    await db().execute(f"UPDATE user_vehicles SET {cols} WHERE entry_id = ?", vals)
    await db().commit()


async def transfer_vehicle(entry_id: int, new_user_id: int, guild_id: int):
    """Used by carjacking — moves ownership without touching purchase history."""
    await db().execute(
        "UPDATE user_vehicles SET user_id = ? WHERE entry_id = ?",
        (str(new_user_id), entry_id),
    )
    await db().commit()


# ------------------------------------------------------------------
# STOCK MARKET (investing in another player's company)
# ------------------------------------------------------------------
async def get_company_investments(company_entry_id: int):
    cur = await db().execute(
        "SELECT * FROM company_investments WHERE company_entry_id = ?", (company_entry_id,)
    )
    return await cur.fetchall()


async def get_total_external_ownership(company_entry_id: int) -> float:
    cur = await db().execute(
        "SELECT COALESCE(SUM(share_pct), 0) AS s FROM company_investments WHERE company_entry_id = ?",
        (company_entry_id,),
    )
    return (await cur.fetchone())["s"]


async def add_investment(company_entry_id: int, investor_id: int, guild_id: int, amount: int, share_pct: float):
    cur = await db().execute(
        """INSERT INTO company_investments (company_entry_id, investor_id, guild_id, amount_invested, share_pct, invested_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_entry_id, str(investor_id), _eg(guild_id), amount, share_pct, int(time.time())),
    )
    await db().commit()
    return cur.lastrowid


async def get_user_investments(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM company_investments WHERE investor_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def get_investment(investment_id: int):
    cur = await db().execute("SELECT * FROM company_investments WHERE investment_id = ?", (investment_id,))
    return await cur.fetchone()


async def remove_investment(investment_id: int):
    await db().execute("DELETE FROM company_investments WHERE investment_id = ?", (investment_id,))
    await db().commit()


# ------------------------------------------------------------------
# BANKING: savings
# ------------------------------------------------------------------
async def accrue_savings_interest(user_id: int, guild_id: int):
    """Lazily compounds savings interest for every full interval elapsed since last check."""
    user = await get_user(user_id, guild_id)
    now = int(time.time())
    elapsed = now - user["last_savings_interest"] if user["last_savings_interest"] else 0
    if user["last_savings_interest"] == 0:
        await update_user(user_id, guild_id, last_savings_interest=now)
        return user
    periods = min(elapsed // config.SAVINGS_INTEREST_INTERVAL, config.SAVINGS_MAX_PERIODS_PER_TICK)
    if periods <= 0:
        return user
    new_savings = user["savings"] * ((1 + config.SAVINGS_INTEREST_RATE) ** periods)
    await update_user(
        user_id, guild_id,
        savings=int(new_savings),
        last_savings_interest=user["last_savings_interest"] + periods * config.SAVINGS_INTEREST_INTERVAL,
    )
    return await get_user(user_id, guild_id)


async def adjust_savings(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_savings = max(0, user["savings"] + amount)
    await update_user(user_id, guild_id, savings=new_savings)
    return new_savings


# ------------------------------------------------------------------
# BANKING: credit card & credit score
# ------------------------------------------------------------------
async def adjust_credit_score(user_id: int, guild_id: int, delta: int):
    user = await get_user(user_id, guild_id)
    new_score = max(config.CREDIT_MIN_SCORE, min(config.CREDIT_MAX_SCORE, user["credit_score"] + delta))
    new_limit = config.CREDIT_STARTING_LIMIT + max(0, new_score - config.CREDIT_MIN_SCORE) * config.CREDIT_LIMIT_PER_SCORE_POINT
    await update_user(user_id, guild_id, credit_score=new_score, credit_limit=int(new_limit))
    return new_score


async def accrue_credit_interest(user_id: int, guild_id: int):
    """Lazily compounds interest on any carried credit card balance."""
    user = await get_user(user_id, guild_id)
    now = int(time.time())
    if user["last_credit_interest"] == 0:
        await update_user(user_id, guild_id, last_credit_interest=now)
        return user
    elapsed = now - user["last_credit_interest"]
    periods = min(elapsed // config.CREDIT_INTEREST_INTERVAL, config.CREDIT_MAX_PERIODS_PER_TICK)
    if periods <= 0 or user["credit_balance"] <= 0:
        if periods > 0:
            await update_user(
                user_id, guild_id,
                last_credit_interest=user["last_credit_interest"] + periods * config.CREDIT_INTEREST_INTERVAL,
            )
        return await get_user(user_id, guild_id)
    daily_rate = config.CREDIT_APR / 365
    new_balance = user["credit_balance"] * ((1 + daily_rate) ** periods)
    await update_user(
        user_id, guild_id,
        credit_balance=int(new_balance),
        last_credit_interest=user["last_credit_interest"] + periods * config.CREDIT_INTEREST_INTERVAL,
    )
    if user["credit_limit"] > 0 and user["credit_balance"] / user["credit_limit"] >= config.CREDIT_HIGH_UTILIZATION_THRESHOLD:
        await adjust_credit_score(user_id, guild_id, config.CREDIT_SCORE_DELTA_HIGH_UTILIZATION)
    return await get_user(user_id, guild_id)


async def charge_credit_card(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_balance = user["credit_balance"] + amount
    await update_user(user_id, guild_id, credit_balance=new_balance)
    return new_balance


async def pay_credit_card(user_id: int, guild_id: int, amount: int):
    user = await get_user(user_id, guild_id)
    new_balance = max(0, user["credit_balance"] - amount)
    await update_user(user_id, guild_id, credit_balance=new_balance)
    return new_balance


# ------------------------------------------------------------------
# BANKING: loans & mortgages
# ------------------------------------------------------------------
def loan_apr_for_score(score: int, is_mortgage: bool = False) -> float:
    apr = config.LOAN_APR_TIERS[-1][1]
    for threshold, tier_apr in config.LOAN_APR_TIERS:
        if score >= threshold:
            apr = tier_apr
    if is_mortgage:
        apr = max(0.01, apr - config.MORTGAGE_APR_DISCOUNT)
    return apr


async def open_loan(user_id: int, guild_id: int, kind: str, principal: int, apr: float):
    now = int(time.time())
    cur = await db().execute(
        """INSERT INTO user_loans (user_id, guild_id, kind, principal, balance, apr, created_at, last_accrual)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (str(user_id), _eg(guild_id), kind, principal, float(principal), apr, now, now),
    )
    await db().commit()
    await adjust_credit_score(user_id, guild_id, config.CREDIT_SCORE_DELTA_NEW_LOAN)
    return cur.lastrowid


async def get_user_loans(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM user_loans WHERE user_id=? AND guild_id=? ORDER BY created_at",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def get_loan(loan_id: int):
    cur = await db().execute("SELECT * FROM user_loans WHERE loan_id = ?", (loan_id,))
    return await cur.fetchone()


async def accrue_loan_interest(loan_id: int):
    loan = await get_loan(loan_id)
    if loan is None:
        return None
    now = int(time.time())
    elapsed = now - loan["last_accrual"]
    periods = min(elapsed // config.LOAN_INTEREST_INTERVAL, config.LOAN_MAX_PERIODS_PER_TICK)
    if periods <= 0:
        return loan
    daily_rate = loan["apr"] / 365
    new_balance = loan["balance"] * ((1 + daily_rate) ** periods)
    await db().execute(
        "UPDATE user_loans SET balance = ?, last_accrual = ? WHERE loan_id = ?",
        (new_balance, loan["last_accrual"] + periods * config.LOAN_INTEREST_INTERVAL, loan_id),
    )
    await db().commit()
    return await get_loan(loan_id)


async def repay_loan(loan_id: int, amount: float, user_id: int, guild_id: int):
    loan = await get_loan(loan_id)
    if loan is None:
        return None
    new_balance = max(0.0, loan["balance"] - amount)
    if new_balance <= 0:
        await db().execute("DELETE FROM user_loans WHERE loan_id = ?", (loan_id,))
        await db().commit()
        await adjust_credit_score(user_id, guild_id, config.CREDIT_SCORE_DELTA_LOAN_PAID_OFF)
        return 0.0
    await db().execute("UPDATE user_loans SET balance = ? WHERE loan_id = ?", (new_balance, loan_id))
    await db().commit()
    return new_balance


# ------------------------------------------------------------------
# BANKING: bankruptcy
# ------------------------------------------------------------------
async def file_bankruptcy(user_id: int, guild_id: int):
    """Discharges all debt (loans + credit card balance), zeroes cash, and
    applies a heavy credit hit plus a cooldown before new credit is available."""
    uid, gid = str(user_id), _eg(guild_id)
    await db().execute("DELETE FROM user_loans WHERE user_id = ? AND guild_id = ?", (uid, gid))
    now = int(time.time())
    user = await get_user(user_id, guild_id)
    new_score = max(config.CREDIT_MIN_SCORE, user["credit_score"] - config.BANKRUPTCY_CREDIT_PENALTY)
    await update_user(
        user_id, guild_id,
        cash=0,
        credit_balance=0,
        credit_score=new_score,
        credit_limit=config.CREDIT_STARTING_LIMIT,
        bankrupt_until=now + config.BANKRUPTCY_COOLDOWN,
    )


# ------------------------------------------------------------------
# ACHIEVEMENTS
# ------------------------------------------------------------------
async def get_claimed_achievements(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT achievement_id FROM user_achievements WHERE user_id=? AND guild_id=?",
        (str(user_id), _eg(guild_id)),
    )
    return {r["achievement_id"] for r in await cur.fetchall()}


async def claim_achievement(user_id: int, guild_id: int, achievement_id: str):
    await db().execute(
        "INSERT OR IGNORE INTO user_achievements (user_id, guild_id, achievement_id, claimed_at) VALUES (?, ?, ?, ?)",
        (str(user_id), _eg(guild_id), achievement_id, int(time.time())),
    )
    await db().commit()


# ------------------------------------------------------------------
# PLAYER-CREATED COMPANIES (CORP)
# ------------------------------------------------------------------
async def corp_log(company_id: int, guild_id: int, event_type: str, description: str):
    await db().execute(
        "INSERT INTO corp_history (company_id, guild_id, event_type, description, created_at) VALUES (?, ?, ?, ?, ?)",
        (company_id, _eg(guild_id), event_type, description, int(time.time())),
    )
    await db().commit()


async def corp_history(company_id: int, limit: int = 10):
    cur = await db().execute(
        "SELECT * FROM corp_history WHERE company_id = ? ORDER BY created_at DESC LIMIT ?",
        (company_id, limit),
    )
    return await cur.fetchall()


async def corp_create(guild_id: int, owner_id: int, name: str, description: str, industry: str, headquarters: str, total_shares: int):
    now = int(time.time())
    cur = await db().execute(
        """INSERT INTO corp_companies
           (guild_id, owner_id, name, description, industry, headquarters, total_shares, founded_at, last_collect)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (_eg(guild_id), str(owner_id), name, description, industry, headquarters, total_shares, now, now),
    )
    await db().commit()
    company_id = cur.lastrowid
    await corp_log(company_id, guild_id, "founded", f"{name} was founded.")
    return company_id


async def corp_get(company_id: int):
    cur = await db().execute("SELECT * FROM corp_companies WHERE company_id = ?", (company_id,))
    return await cur.fetchone()


async def corp_get_by_name(guild_id: int, name: str):
    cur = await db().execute(
        "SELECT * FROM corp_companies WHERE guild_id = ? AND LOWER(name) = LOWER(?)",
        (_eg(guild_id), name),
    )
    return await cur.fetchone()


async def corp_list(guild_id: int, industry: str = None):
    if industry:
        cur = await db().execute(
            "SELECT * FROM corp_companies WHERE guild_id = ? AND status='active' AND LOWER(industry)=LOWER(?) ORDER BY value DESC",
            (_eg(guild_id), industry),
        )
    else:
        cur = await db().execute(
            "SELECT * FROM corp_companies WHERE guild_id = ? AND status='active' ORDER BY value DESC",
            (_eg(guild_id),),
        )
    return await cur.fetchall()


async def corp_owned_by(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_companies WHERE owner_id = ? AND guild_id = ? AND status='active'",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def corp_update(company_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [company_id]
    await db().execute(f"UPDATE corp_companies SET {cols} WHERE company_id = ?", vals)
    await db().commit()


async def corp_adjust_treasury(company_id: int, amount: int):
    company = await corp_get(company_id)
    new_treasury = max(0, company["treasury"] + amount)
    await corp_update(company_id, treasury=new_treasury)
    return new_treasury


async def corp_shareholdings(company_id: int):
    cur = await db().execute("SELECT * FROM corp_shares WHERE company_id = ?", (company_id,))
    return await cur.fetchall()


async def corp_shares_held_by(user_id: int, guild_id: int):
    """Every corp_shares row a user holds, across all companies in the
    guild — used for the 'Shareholder' achievement and similar checks."""
    cur = await db().execute(
        "SELECT * FROM corp_shares WHERE holder_id = ? AND guild_id = ? AND shares > 0",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def corp_founder_shares(company_id: int) -> int:
    company = await corp_get(company_id)
    holdings = await corp_shareholdings(company_id)
    external = sum(h["shares"] for h in holdings)
    return max(0, company["total_shares"] - external)


async def corp_add_shares(company_id: int, guild_id: int, holder_id: int, shares: int):
    cur = await db().execute(
        "SELECT * FROM corp_shares WHERE company_id = ? AND holder_id = ?",
        (company_id, str(holder_id)),
    )
    row = await cur.fetchone()
    if row:
        await db().execute(
            "UPDATE corp_shares SET shares = shares + ? WHERE shareholder_id = ?",
            (shares, row["shareholder_id"]),
        )
    else:
        await db().execute(
            "INSERT INTO corp_shares (company_id, holder_id, guild_id, shares, acquired_at) VALUES (?, ?, ?, ?, ?)",
            (company_id, str(holder_id), _eg(guild_id), shares, int(time.time())),
        )
    await db().commit()


def corp_recalc_value(company: dict) -> int:
    """Company value derives from treasury, cumulative profit, and revenue —
    can rise or fall with performance, never a fixed permanent level-up."""
    base = company["treasury"]
    performance = int(company["profit_total"] * 3) if company["profit_total"] > 0 else int(company["profit_total"] * 1.5)
    momentum = int(company["revenue_total"] * 0.5)
    value = base + performance + momentum
    return max(0, value)


async def corp_touch_value(company_id: int):
    company = await corp_get(company_id)
    new_value = corp_recalc_value(company)
    await corp_update(company_id, value=new_value)
    return new_value


# --- jobs ---
async def corp_add_job(company_id: int, title: str, description: str, salary: int, min_education: int, slots: int):
    cur = await db().execute(
        """INSERT INTO corp_jobs (company_id, title, description, salary, min_education, slots_total, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (company_id, title, description, salary, min_education, slots, int(time.time())),
    )
    await db().commit()
    return cur.lastrowid


async def corp_get_job(job_id: int):
    cur = await db().execute("SELECT * FROM corp_jobs WHERE job_id = ?", (job_id,))
    return await cur.fetchone()


async def corp_jobs_for_company(company_id: int, active_only: bool = True):
    if active_only:
        cur = await db().execute("SELECT * FROM corp_jobs WHERE company_id = ? AND active = 1", (company_id,))
    else:
        cur = await db().execute("SELECT * FROM corp_jobs WHERE company_id = ?", (company_id,))
    return await cur.fetchall()


async def corp_update_job(job_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [job_id]
    await db().execute(f"UPDATE corp_jobs SET {cols} WHERE job_id = ?", vals)
    await db().commit()


# --- applications ---
async def corp_apply(company_id: int, job_id: int, applicant_id: int, guild_id: int, education_snapshot: int, job_level_snapshot: int):
    cur = await db().execute(
        """INSERT INTO corp_applications
           (company_id, job_id, applicant_id, guild_id, education_snapshot, job_level_snapshot, applied_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (company_id, job_id, str(applicant_id), _eg(guild_id), education_snapshot, job_level_snapshot, int(time.time())),
    )
    await db().commit()
    return cur.lastrowid


async def corp_get_application(application_id: int):
    cur = await db().execute("SELECT * FROM corp_applications WHERE application_id = ?", (application_id,))
    return await cur.fetchone()


async def corp_pending_applications(company_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_applications WHERE company_id = ? AND status = 'pending' ORDER BY applied_at",
        (company_id,),
    )
    return await cur.fetchall()


async def corp_user_applications(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_applications WHERE applicant_id = ? AND guild_id = ? ORDER BY applied_at DESC LIMIT 10",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def corp_has_pending_application(job_id: int, applicant_id: int) -> bool:
    cur = await db().execute(
        "SELECT 1 FROM corp_applications WHERE job_id = ? AND applicant_id = ? AND status = 'pending'",
        (job_id, str(applicant_id)),
    )
    return (await cur.fetchone()) is not None


async def corp_resolve_application(application_id: int, status: str):
    await db().execute(
        "UPDATE corp_applications SET status = ?, resolved_at = ? WHERE application_id = ?",
        (status, int(time.time()), application_id),
    )
    await db().commit()


# --- employees ---
async def corp_hire(company_id: int, job_id: int, user_id: int, guild_id: int, salary: int):
    cur = await db().execute(
        """INSERT INTO corp_employees (company_id, job_id, user_id, guild_id, salary, hired_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_id, job_id, str(user_id), _eg(guild_id), salary, int(time.time())),
    )
    await db().commit()
    await db().execute("UPDATE corp_jobs SET slots_filled = slots_filled + 1 WHERE job_id = ?", (job_id,))
    await db().commit()
    return cur.lastrowid


async def corp_get_employee_by_user(user_id: int, guild_id: int):
    """A player can only actively work one corp job at a time."""
    cur = await db().execute(
        "SELECT * FROM corp_employees WHERE user_id = ? AND guild_id = ? AND status = 'active'",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchone()


async def corp_get_employee(employee_id: int):
    cur = await db().execute("SELECT * FROM corp_employees WHERE employee_id = ?", (employee_id,))
    return await cur.fetchone()


async def corp_employees_for_company(company_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_employees WHERE company_id = ? AND status = 'active'", (company_id,)
    )
    return await cur.fetchall()


async def corp_end_employment(employee_id: int, reason: str = "resigned"):
    employee = await corp_get_employee(employee_id)
    if employee is None:
        return
    await db().execute("UPDATE corp_employees SET status = ? WHERE employee_id = ?", (reason, employee_id))
    await db().execute(
        "UPDATE corp_jobs SET slots_filled = MAX(0, slots_filled - 1) WHERE job_id = ?", (employee["job_id"],)
    )
    await db().commit()


async def corp_end_all_employment(company_id: int):
    cur = await db().execute("SELECT employee_id FROM corp_employees WHERE company_id = ? AND status='active'", (company_id,))
    rows = await cur.fetchall()
    for r in rows:
        await corp_end_employment(r["employee_id"], reason="company_closed")


# --- products / services ---
async def corp_add_product(company_id: int, kind: str, name: str, description: str, price: int):
    cur = await db().execute(
        """INSERT INTO corp_products (company_id, kind, name, description, price, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_id, kind, name, description, price, int(time.time())),
    )
    await db().commit()
    return cur.lastrowid


async def corp_products_for_company(company_id: int, kind: str = None):
    if kind:
        cur = await db().execute("SELECT * FROM corp_products WHERE company_id = ? AND kind = ?", (company_id, kind))
    else:
        cur = await db().execute("SELECT * FROM corp_products WHERE company_id = ?", (company_id,))
    return await cur.fetchall()


# --- investment requests ---
async def corp_request_investment(company_id: int, investor_id: int, guild_id: int, amount: int, shares_requested: int):
    cur = await db().execute(
        """INSERT INTO corp_investment_requests
           (company_id, investor_id, guild_id, amount, shares_requested, requested_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_id, str(investor_id), _eg(guild_id), amount, shares_requested, int(time.time())),
    )
    await db().commit()
    return cur.lastrowid


async def corp_get_investment_request(request_id: int):
    cur = await db().execute("SELECT * FROM corp_investment_requests WHERE request_id = ?", (request_id,))
    return await cur.fetchone()


async def corp_pending_investment_requests(company_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_investment_requests WHERE company_id = ? AND status = 'pending' ORDER BY requested_at",
        (company_id,),
    )
    return await cur.fetchall()


async def corp_user_investment_requests(user_id: int, guild_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_investment_requests WHERE investor_id = ? AND guild_id = ? ORDER BY requested_at DESC LIMIT 10",
        (str(user_id), _eg(guild_id)),
    )
    return await cur.fetchall()


async def corp_resolve_investment_request(request_id: int, status: str):
    await db().execute(
        "UPDATE corp_investment_requests SET status = ?, resolved_at = ? WHERE request_id = ?",
        (status, int(time.time()), request_id),
    )
    await db().commit()


# --- government projects ---
async def corp_gov_create_project(guild_id: int, name: str, description: str, industry: str, budget: int, min_value: int, min_employees: int, duration: int):
    now = int(time.time())
    cur = await db().execute(
        """INSERT INTO corp_gov_projects
           (guild_id, name, description, industry, budget, min_value, min_employees, created_at, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (_eg(guild_id), name, description, industry, budget, min_value, min_employees, now, now + duration),
    )
    await db().commit()
    return cur.lastrowid


async def corp_gov_open_projects(guild_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_gov_projects WHERE guild_id = ? AND status = 'open' ORDER BY expires_at",
        (_eg(guild_id),),
    )
    return await cur.fetchall()


async def corp_gov_get_project(project_id: int):
    cur = await db().execute("SELECT * FROM corp_gov_projects WHERE project_id = ?", (project_id,))
    return await cur.fetchone()


async def corp_gov_bid(project_id: int, company_id: int):
    await db().execute(
        "INSERT OR IGNORE INTO corp_gov_bids (project_id, company_id, bid_at) VALUES (?, ?, ?)",
        (project_id, company_id, int(time.time())),
    )
    await db().commit()


async def corp_gov_bids_for_project(project_id: int):
    cur = await db().execute("SELECT * FROM corp_gov_bids WHERE project_id = ?", (project_id,))
    return await cur.fetchall()


async def corp_gov_has_bid(project_id: int, company_id: int) -> bool:
    cur = await db().execute(
        "SELECT 1 FROM corp_gov_bids WHERE project_id = ? AND company_id = ?", (project_id, company_id)
    )
    return (await cur.fetchone()) is not None


async def corp_gov_resolve_project(project_id: int, winner_company_id: int = None):
    await db().execute(
        "UPDATE corp_gov_projects SET status = 'awarded', winner_company_id = ? WHERE project_id = ?",
        (winner_company_id, project_id),
    )
    await db().commit()


async def corp_gov_expire_project(project_id: int):
    await db().execute("UPDATE corp_gov_projects SET status = 'expired' WHERE project_id = ?", (project_id,))
    await db().commit()


# --- jobs (guild-wide listing) ---
async def corp_all_open_jobs(guild_id: int, limit: int = 25):
    """Every open, unfilled job at any active company in the guild — this is
    what powers the global `jobs`/`joblist` command."""
    cur = await db().execute(
        """SELECT j.*, c.name AS company_name, c.company_id AS company_id
           FROM corp_jobs j
           JOIN corp_companies c ON c.company_id = j.company_id
           WHERE c.guild_id = ? AND c.status = 'active'
             AND j.active = 1 AND j.slots_filled < j.slots_total
           ORDER BY j.created_at DESC LIMIT ?""",
        (_eg(guild_id), limit),
    )
    return await cur.fetchall()


# --- shares / divesting ---
async def corp_get_shareholding(company_id: int, holder_id: int):
    cur = await db().execute(
        "SELECT * FROM corp_shares WHERE company_id = ? AND holder_id = ?",
        (company_id, str(holder_id)),
    )
    return await cur.fetchone()


async def corp_remove_shares(company_id: int, holder_id: int, shares: int):
    """Removes shares from a holder (used when divesting). Deletes the row
    if it would drop to zero or below."""
    row = await corp_get_shareholding(company_id, holder_id)
    if row is None:
        return
    remaining = row["shares"] - shares
    if remaining <= 0:
        await db().execute(
            "DELETE FROM corp_shares WHERE shareholder_id = ?", (row["shareholder_id"],)
        )
    else:
        await db().execute(
            "UPDATE corp_shares SET shares = ? WHERE shareholder_id = ?",
            (remaining, row["shareholder_id"]),
        )
    await db().commit()


# --- employee permissions (delegated by the owner/board) ---
async def corp_grant_perm(employee_id: int, perm: str):
    await db().execute(
        "INSERT OR IGNORE INTO corp_employee_perms (employee_id, perm, granted_at) VALUES (?, ?, ?)",
        (employee_id, perm, int(time.time())),
    )
    await db().commit()


async def corp_revoke_perm(employee_id: int, perm: str):
    await db().execute(
        "DELETE FROM corp_employee_perms WHERE employee_id = ? AND perm = ?", (employee_id, perm)
    )
    await db().commit()


async def corp_get_perms(employee_id: int):
    cur = await db().execute(
        "SELECT perm FROM corp_employee_perms WHERE employee_id = ?", (employee_id,)
    )
    rows = await cur.fetchall()
    return {r["perm"] for r in rows}


async def corp_has_perm(employee_id: int, perm: str) -> bool:
    cur = await db().execute(
        "SELECT 1 FROM corp_employee_perms WHERE employee_id = ? AND perm = ?", (employee_id, perm)
    )
    return (await cur.fetchone()) is not None
