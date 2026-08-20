"""
DisLife - Configuration & static data catalogs
"""

# ------------------------------------------------------------------
# CORE SETTINGS
# ------------------------------------------------------------------
OWNER_IDS = [1488073595400884345]        # only these users can use hidden admin commands
DEFAULT_PREFIXES = ["d", "D"]            # default prefix (per-guild overridable)
DATABASE_FILE = "dislife.db"

# Since August 2024, nekos.best requires every request to send a User-Agent in
# the form "APP_NAME/VERSION (WEBSITE_URL)" — generic/library-default agents
# get silently blocked, which is why reaction gifs were failing. Replace the
# URL with your bot's real invite link, repo, or top.gg page.
BOT_USER_AGENT = "DisLife-Bot/1.0 (https://github.com/your-username/dislife)"

CURRENCY = "$"
STARTING_CASH = 1000
STARTING_BANK_CAPACITY = 5000

# ------------------------------------------------------------------
# COOLDOWNS (in seconds)
# ------------------------------------------------------------------
COOLDOWN_WORK = 60 * 60          # 1 hour
COOLDOWN_DAILY = 60 * 60 * 24    # 24 hours
COOLDOWN_CRIME = 60 * 30         # 30 minutes
COOLDOWN_COLLECT = 60 * 60       # property/company income collection

DAILY_REWARD = 500               # base daily reward, before streak bonus
DAILY_STREAK_BONUS = 20          # extra cash added per consecutive daily streak day
DAILY_STREAK_GRACE = 60 * 60 * 24 * 2  # claim within this window of the last claim to keep the streak alive

# ------------------------------------------------------------------
# JAIL (failed crimes / robberies)
# ------------------------------------------------------------------
JAIL_TIME_MIN = 60 * 5            # 5 minutes
JAIL_TIME_MAX = 60 * 20           # 20 minutes
BAIL_COST_PER_SECOND = 8          # cash per second of remaining sentence to bail out early

# ------------------------------------------------------------------
# GAMBLING
# ------------------------------------------------------------------
MAX_BET = 250_000                # hard cap per round, across all gambling games

# ------------------------------------------------------------------
# JOBS
# ------------------------------------------------------------------
# There are no pre-defined jobs anymore. Every job in the game is created
# by a player through their own corporation (see cogs/corp.py — `corp job
# add`). This constant is kept only because XP_PER_LEVEL is still used to
# level up a player's job_level while working a corp job.
XP_PER_LEVEL = 100  # xp required per job level

# ------------------------------------------------------------------
# PROPERTIES
# ------------------------------------------------------------------
PROPERTIES = [
    {"id": 1, "name": "Studio Apartment",   "price": 15_000,    "income": 50,   "tier": "Starter"},
    {"id": 2, "name": "Suburban House",     "price": 75_000,    "income": 150,  "tier": "Mid"},
    {"id": 3, "name": "Townhouse",          "price": 180_000,   "income": 320,  "tier": "Mid"},
    {"id": 4, "name": "Beachfront Villa",   "price": 350_000,   "income": 600,  "tier": "Luxury"},
    {"id": 5, "name": "Downtown Penthouse", "price": 900_000,   "income": 1400, "tier": "Elite"},
    {"id": 6, "name": "Private Island",     "price": 5_000_000, "income": 6000, "tier": "Mythic"},
    {"id": 7, "name": "Mountain Cabin",     "price": 40_000,    "income": 90,   "tier": "Starter"},
    {"id": 8, "name": "City Loft",          "price": 130_000,   "income": 240,  "tier": "Mid"},
    {"id": 9, "name": "Ski Chalet",         "price": 260_000,   "income": 420,  "tier": "Mid"},
    {"id": 10, "name": "Countryside Estate","price": 420_000,   "income": 700,  "tier": "Luxury"},
    {"id": 11, "name": "Gated Mansion",     "price": 650_000,   "income": 1050, "tier": "Luxury"},
    {"id": 12, "name": "Skyscraper Suite",  "price": 1_800_000, "income": 3000, "tier": "Elite"},
    {"id": 13, "name": "Vineyard Estate",   "price": 2_600_000, "income": 4200, "tier": "Elite"},
    {"id": 14, "name": "Mountain Fortress", "price": 8_000_000, "income": 9500, "tier": "Mythic"},
]

# ------------------------------------------------------------------
# VEHICLES (cars, bikes, boats, planes)
# ------------------------------------------------------------------
VEHICLES = [
    # Bikes
    {"id": 101, "name": "Mountain Bike",      "type": "bike",  "price": 300},
    {"id": 102, "name": "Sport Motorcycle",   "type": "bike",  "price": 8_000},
    {"id": 103, "name": "Superbike",          "type": "bike",  "price": 45_000},
    {"id": 104, "name": "Chopper Cruiser",    "type": "bike",  "price": 22_000},
    # Cars
    {"id": 201, "name": "Used Sedan",         "type": "car",   "price": 5_000},
    {"id": 202, "name": "Family SUV",         "type": "car",   "price": 28_000},
    {"id": 203, "name": "Sports Car",         "type": "car",   "price": 85_000},
    {"id": 204, "name": "Luxury SUV",         "type": "car",   "price": 150_000},
    {"id": 205, "name": "Hypercar",           "type": "car",   "price": 1_200_000},
    {"id": 206, "name": "Pickup Truck",       "type": "car",   "price": 18_000},
    {"id": 207, "name": "Muscle Car",         "type": "car",   "price": 60_000},
    {"id": 208, "name": "Electric Supercar",  "type": "car",   "price": 400_000},
    # Boats
    {"id": 301, "name": "Fishing Boat",       "type": "boat",  "price": 25_000},
    {"id": 302, "name": "Speedboat",          "type": "boat",  "price": 120_000},
    {"id": 303, "name": "Yacht",              "type": "boat",  "price": 2_000_000},
    {"id": 304, "name": "Catamaran",          "type": "boat",  "price": 400_000},
    {"id": 305, "name": "Superyacht",         "type": "boat",  "price": 6_000_000},
    # Planes
    {"id": 401, "name": "Helicopter",         "type": "plane", "price": 1_500_000},
    {"id": 402, "name": "Private Jet",        "type": "plane", "price": 8_000_000},
    {"id": 403, "name": "Turboprop Plane",    "type": "plane", "price": 3_000_000},
    {"id": 404, "name": "Private Airliner",   "type": "plane", "price": 20_000_000},
]

VEHICLE_TYPE_EMOJI = {
    "bike": "🚲",
    "car": "🚗",
    "boat": "🚤",
    "plane": "✈️",
}

# ------------------------------------------------------------------
# COMPANIES
# ------------------------------------------------------------------
# There is no catalog of pre-built companies to buy anymore. Every company
# in the game is founded by a player with `corp create` (see cogs/corp.py).
# Company value rises and falls with treasury, revenue, and profit instead
# of being picked off a fixed list.

# ------------------------------------------------------------------
# GANGS
# ------------------------------------------------------------------
GANG_CREATE_COST = 50_000
GANG_MAX_MEMBERS = 25
GANG_SALARY_INTERVAL = 60 * 60 * 24 * 7   # 7 days in seconds

GANG_DEFAULT_RANKS = [
    {"name": "Leader",    "level": 100, "salary": 5000, "perm_manage_members": 1, "perm_manage_ranks": 1, "perm_treasury_view": 1, "perm_treasury_withdraw": 1, "perm_manage_territory": 1, "perm_manage_diplomacy": 1, "perm_manage_businesses": 1},
    {"name": "Underboss", "level": 80,  "salary": 3000, "perm_manage_members": 1, "perm_manage_ranks": 0, "perm_treasury_view": 1, "perm_treasury_withdraw": 1, "perm_manage_territory": 1, "perm_manage_diplomacy": 1, "perm_manage_businesses": 1},
    {"name": "Captain",   "level": 60,  "salary": 1800, "perm_manage_members": 1, "perm_manage_ranks": 0, "perm_treasury_view": 1, "perm_treasury_withdraw": 0, "perm_manage_territory": 1, "perm_manage_diplomacy": 0, "perm_manage_businesses": 0},
    {"name": "Enforcer",  "level": 40,  "salary": 1000, "perm_manage_members": 0, "perm_manage_ranks": 0, "perm_treasury_view": 1, "perm_treasury_withdraw": 0, "perm_manage_territory": 0, "perm_manage_diplomacy": 0, "perm_manage_businesses": 0},
    {"name": "Member",    "level": 20,  "salary": 500,  "perm_manage_members": 0, "perm_manage_ranks": 0, "perm_treasury_view": 1, "perm_treasury_withdraw": 0, "perm_manage_territory": 0, "perm_manage_diplomacy": 0, "perm_manage_businesses": 0},
    {"name": "Recruit",   "level": 1,   "salary": 200,  "perm_manage_members": 0, "perm_manage_ranks": 0, "perm_treasury_view": 1, "perm_treasury_withdraw": 0, "perm_manage_territory": 0, "perm_manage_diplomacy": 0, "perm_manage_businesses": 0},
]

GANG_TERRITORIES = [
    {"id": "downtown",      "name": "Downtown",             "type": "Financial District",       "description": "High revenue commercial zone.", "contest_cost": 10000, "base_income": 2500},
    {"id": "commercial",    "name": "Commercial Hub",       "type": "Retail & Shopping",        "description": "Bustling retail area with steady cash flow.", "contest_cost": 7500,  "base_income": 1800},
    {"id": "industrial",    "name": "Industrial District",  "type": "Manufacturing & Shipping", "description": "Heavy industry hub for logistics.", "contest_cost": 6000,  "base_income": 1500},
    {"id": "residential",   "name": "Residential Quarter",  "type": "Neighborhoods",            "description": "Local presence and community influence.", "contest_cost": 4000,  "base_income": 1000},
    {"id": "waterfront",    "name": "Waterfront Docks",     "type": "Shipping & Import/Export",  "description": "Prime location for trade and operations.", "contest_cost": 12000, "base_income": 3000},
    {"id": "entertainment", "name": "Entertainment Strip", "type": "Nightlife & Clubs",        "description": "Lucrative nightlife district.", "contest_cost": 15000, "base_income": 4000},
]

GANG_BUSINESS_CATALOG = [
    {"id": "nightclub",    "name": "Nightclub",          "price": 75000,  "weekly_income": 3500},
    {"id": "security",     "name": "Security Firm",      "price": 120000, "weekly_income": 6000},
    {"id": "logistics",    "name": "Logistics Agency",   "price": 250000, "weekly_income": 12500},
    {"id": "construction", "name": "Construction Corp",  "price": 500000, "weekly_income": 28000},
    {"id": "restaurant",   "name": "Restaurant Chain",   "price": 180000, "weekly_income": 8500},
    {"id": "private_club", "name": "Private VIP Lounge", "price": 350000, "weekly_income": 18000},
]

GANG_HQ_CATALOG = [
    {"id": "underground", "name": "Underground Clubroom", "price": 50000,   "description": "Discreet underground meeting place."},
    {"id": "warehouse",   "name": "Warehouse HQ",         "price": 150000,  "description": "Spacious industrial facility."},
    {"id": "highrise",    "name": "Highrise Office",      "price": 450000,  "description": "Luxurious corporate suite in downtown."},
    {"id": "compound",    "name": "Fortified Compound",   "price": 1200000, "description": "High-security compound with maximum protection."},
]

# ------------------------------------------------------------------
# GANG APPLICATIONS / PAYROLL TIMING
# ------------------------------------------------------------------
GANG_MAX_PAYROLL_PERIODS_PER_TICK = 4
GANG_TICK_INTERVAL = 60 * 15   # background loop cadence: territory drift, payroll checks, tension checks

# Loyalty (0-100 per member): unpaid salaries and neglect drag it down,
# paid salaries and gang success bring it back up.
GANG_LOYALTY_START = 60
GANG_LOYALTY_UNPAID_PENALTY = 8
GANG_LOYALTY_PAID_BONUS = 2

GANG_INFLUENCE_MAX_SHIFT_PER_TICK = 2.5
GANG_TERRITORY_INVEST_MIN = 1000

# ------------------------------------------------------------------
# GANG DIPLOMACY
# ------------------------------------------------------------------
GANG_RELATIONSHIP_STATES = ["Neutral", "Friendly", "Allied", "Non-Aggression", "Rival", "Hostile"]
GANG_TRUST_START = 50
GANG_TRUST_BREAK_PENALTY = 25
GANG_TRUST_HONOR_BONUS = 10
GANG_AGREEMENT_KINDS = ["alliance", "non_aggression", "territory", "business_partnership", "mutual_support", "peace"]

# ------------------------------------------------------------------
# GANG FACTIONS
# ------------------------------------------------------------------
GANG_FACTION_MIN_MEMBERS = 3
GANG_FACTION_SPLIT_INFLUENCE_THRESHOLD = 35
GANG_FACTION_SPLIT_TENSION_THRESHOLD = 80

# ------------------------------------------------------------------
# GANG REPUTATION
# ------------------------------------------------------------------
GANG_REPUTATION_CATEGORIES = ["local", "business", "loyalty", "diplomatic", "rival", "community"]
GANG_REPUTATION_START = 50

# ------------------------------------------------------------------
# GANG WEAPONS SHOP & ARMY
# ------------------------------------------------------------------
# Purely abstract stat items for the war-power calculation below — flavor
# text only, no real-world specifics. Bought in bulk with treasury funds
# and stockpiled in the gang armory; "power" and "defense" are just numbers
# fed into the war resolution formula.
GANG_WEAPONS = [
    {"id": "brass_knuckles", "name": "Brass Knuckles",     "price": 2_000,   "power": 5,   "defense": 0},
    {"id": "bat",            "name": "Baseball Bat",       "price": 4_000,   "power": 10,  "defense": 0},
    {"id": "knife",          "name": "Combat Knife",       "price": 8_000,   "power": 18,  "defense": 0},
    {"id": "armor_vest",     "name": "Body Armor",         "price": 15_000,  "power": 0,   "defense": 20},
    {"id": "pistol",         "name": "Pistol",             "price": 25_000,  "power": 35,  "defense": 0},
    {"id": "smg",            "name": "SMG",                "price": 60_000,  "power": 60,  "defense": 5},
    {"id": "riot_gear",      "name": "Riot Gear",          "price": 80_000,  "power": 5,   "defense": 55},
    {"id": "rifle",          "name": "Assault Rifle",      "price": 140_000, "power": 100, "defense": 0},
    {"id": "armored_vehicle","name": "Armored Vehicle",    "price": 400_000, "power": 160, "defense": 90},
]
GANG_ARMY_BASE_POWER_PER_SOLDIER = 10   # every enlisted soldier contributes this much on top of their gear
GANG_ARMY_MIN_RANK_LEVEL = 20           # must hold at least this rank level to be enlisted (config'd via rank "level")

# ------------------------------------------------------------------
# GANG WARS
# ------------------------------------------------------------------
GANG_WAR_COOLDOWN = 60 * 60 * 6          # 6h between wars a single gang can declare
GANG_WAR_STAKES_PCT = 0.15               # loser pays this fraction of their treasury to the winner (capped)
GANG_WAR_MAX_STAKES = 250_000
GANG_WAR_TERRITORY_SHIFT = 15.0          # influence points transferred in a contested territory on a win
GANG_WAR_INJURY_TIME = 60 * 30           # losing soldiers can't fight again for this long
GANG_WAR_REP_WIN = 4
GANG_WAR_REP_LOSS = -6
GANG_WAR_STABILITY_LOSS = 5              # both sides take a stability hit from any war, winner less than loser
GANG_WAR_RANDOMNESS = 0.25               # +/- this fraction of power is randomized so it's never a sure thing

# AI rival gangs: generated on demand for gangs with no willing human target.
# Their power scales off the attacker's own power so it's never a guaranteed
# stomp in either direction.
GANG_WAR_AI_NAMES = [
    "The Iron Wolves", "Crimson Serpents", "The Ashfall Crew", "Night Market Syndicate",
    "The Rustbelt Kings", "Silver Fang Outfit", "The Hollow Point Boys", "Copperline Cartel",
]
GANG_WAR_AI_POWER_VARIANCE = 0.35   # AI power = your power * (1 +/- this)

# ------------------------------------------------------------------
# BANK
# ------------------------------------------------------------------
BANK_UPGRADE_COST_MULTIPLIER = 2.2  # each upgrade costs current_capacity * multiplier
BANK_UPGRADE_CAPACITY_MULTIPLIER = 1.75

# ------------------------------------------------------------------
# EMBED THEME
# ------------------------------------------------------------------
EMBED_COLOR = 0x8B5CF6       # violet
EMBED_COLOR_SUCCESS = 0x57F287
EMBED_COLOR_ERROR = 0xED4245
EMBED_COLOR_WARN = 0xFEE75C
FOOTER_TEXT = "DisLife • Live a whole life, one command at a time"

# ------------------------------------------------------------------
# CRYPTOCURRENCY
# ------------------------------------------------------------------
CRYPTO_COINS = [
    {"symbol": "BTC",  "name": "Bitcoin",   "base_price": 60_000, "volatility": 0.06},
    {"symbol": "ETH",  "name": "Ethereum",  "base_price": 3_200,  "volatility": 0.07},
    {"symbol": "SOL",  "name": "Solana",    "base_price": 140,    "volatility": 0.10},
    {"symbol": "DOGE", "name": "Dogecoin",  "base_price": 0.15,   "volatility": 0.15},
    {"symbol": "XRP",  "name": "Ripple",    "base_price": 0.60,   "volatility": 0.09},
]
CRYPTO_TRADING_FEE = 0.015              # 1.5% fee taken on every buy/sell
CRYPTO_PRICE_UPDATE_INTERVAL = 300      # seconds between price re-rolls (5 min)
CRYPTO_MIN_PRICE_FRACTION = 0.10        # price can never fall below 10% of its base price

# ------------------------------------------------------------------
# TAXES & LEGAL CONSEQUENCES
# ------------------------------------------------------------------
# (net worth threshold, tax rate applied when assessed at/above that tier)
TAX_BRACKETS = [
    (0,           0.00),
    (100_000,     0.05),
    (500_000,     0.10),
    (2_000_000,   0.15),
    (10_000_000,  0.25),
]
TAX_ASSESSMENT_INTERVAL = 60 * 60 * 24   # net worth is reassessed for tax once every 24h
TAX_GRACE_PERIOD = 60 * 60 * 12          # hours to pay before legal consequences hit
TAX_EVASION_FINE_RATE = 0.5              # unpaid tax owed grows by this fraction as a fine
TAX_EVASION_JAIL_MIN = 60 * 10           # 10 minutes
TAX_EVASION_JAIL_MAX = 60 * 45           # 45 minutes

# ------------------------------------------------------------------
# PERSONAL TRAITS
# ------------------------------------------------------------------
TRAITS = [
    {"name": "Lucky",         "key": "work_pay_pct",        "value": 0.05,
     "description": "Fortune favors you.", "display": "+5% cash from `work` shifts"},
    {"name": "Unlucky",       "key": "work_pay_pct",        "value": -0.05,
     "description": "Murphy's Law follows you around.", "display": "-5% cash from `work` shifts"},
    {"name": "Diligent",      "key": "work_xp_pct",         "value": 0.10,
     "description": "You put in the extra hours.", "display": "+10% job XP from `work` shifts"},
    {"name": "Frugal",        "key": "bank_upgrade_cost_pct", "value": -0.10,
     "description": "You know how to pinch a penny.", "display": "-10% bank upgrade cost"},
    {"name": "Charismatic",   "key": "interview_pass_pct",  "value": 0.10,
     "description": "People warm to you fast.", "display": "+10% job interview pass chance"},
    {"name": "Silver Tongue", "key": "lawyer_success_pct",  "value": 0.10,
     "description": "You can talk your way out of almost anything.", "display": "+10% lawyer success chance"},
    {"name": "Reckless",      "key": "vehicle_incident_pct", "value": 0.15,
     "description": "You drive like you've got something to prove.", "display": "+15% vehicle incident chance"},
    {"name": "Cautious",      "key": "vehicle_incident_pct", "value": -0.15,
     "description": "You always play it safe.", "display": "-15% vehicle incident chance"},
]
TRAIT_ROLL_COST = 2_000
TRAIT_ROLL_COOLDOWN = 60 * 60 * 6   # 6 hours
MAX_TRAITS = 3

# ------------------------------------------------------------------
# REPUTATION
# ------------------------------------------------------------------
REPUTATION_GIVE_AMOUNT = 1
REPUTATION_GIVE_COOLDOWN = 60 * 60 * 20   # 20 hours
REPUTATION_TIERS = [
    (0,   "Newcomer"),
    (10,  "Trusted"),
    (30,  "Respected"),
    (75,  "Renowned"),
    (150, "Legendary"),
]
REPUTATION_INTERVIEW_BONUS_PER_POINT = 0.002   # small nudge toward interview success
REPUTATION_INTERVIEW_BONUS_CAP = 0.10

# ------------------------------------------------------------------
# JOB INTERVIEWS
# ------------------------------------------------------------------
INTERVIEW_BASE_CHANCE = 0.45
INTERVIEW_MARGIN_BONUS_PER_LEVEL = 0.03   # per job level above the job's requirement
INTERVIEW_MARGIN_BONUS_CAP = 0.35
INTERVIEW_MIN_CHANCE = 0.05
INTERVIEW_MAX_CHANCE = 0.95
INTERVIEW_COOLDOWN = 60 * 30              # 30 minutes between attempts for the same job

# ------------------------------------------------------------------
# SIDE HUSTLES
# ------------------------------------------------------------------
SIDE_HUSTLES = [
    {"name": "Rideshare Driving",     "min_pay": 40, "max_pay": 90,  "fail_chance": 0.10},
    {"name": "Food Delivery",         "min_pay": 30, "max_pay": 70,  "fail_chance": 0.08},
    {"name": "Freelance Writing",     "min_pay": 50, "max_pay": 120, "fail_chance": 0.15},
    {"name": "Dog Walking",           "min_pay": 20, "max_pay": 45,  "fail_chance": 0.05},
    {"name": "Selling Crafts Online", "min_pay": 35, "max_pay": 100, "fail_chance": 0.20},
    {"name": "Busking",               "min_pay": 15, "max_pay": 80,  "fail_chance": 0.25},
]
SIDE_HUSTLE_COOLDOWN = 60 * 20   # 20 minutes — shorter than a full `work` shift

# ------------------------------------------------------------------
# EDUCATION (affects corp job eligibility — set as min_education on a job)
# ------------------------------------------------------------------
EDUCATION = [
    {"level": 1,  "name": "High School Diploma",        "cost": 0,          "duration": 60 * 30},
    {"level": 2,  "name": "Trade Certification",         "cost": 2_500,      "duration": 60 * 60 * 2},
    {"level": 3,  "name": "Associate Degree",             "cost": 5_000,      "duration": 60 * 60 * 3},
    {"level": 4,  "name": "Bachelor's Degree",            "cost": 20_000,     "duration": 60 * 60 * 8},
    {"level": 5,  "name": "Professional Certification",   "cost": 35_000,     "duration": 60 * 60 * 12},
    {"level": 6,  "name": "Master's Degree",              "cost": 60_000,     "duration": 60 * 60 * 20},
    {"level": 7,  "name": "MBA",                          "cost": 100_000,    "duration": 60 * 60 * 30},
    {"level": 8,  "name": "Doctorate",                    "cost": 150_000,    "duration": 60 * 60 * 48},
    {"level": 9,  "name": "Postdoctoral Fellowship",      "cost": 250_000,    "duration": 60 * 60 * 72},
    {"level": 10, "name": "Executive Leadership Program",  "cost": 400_000,    "duration": 60 * 60 * 96},
]

# ------------------------------------------------------------------
# LAWYERS
# ------------------------------------------------------------------
LAWYERS = [
    {"name": "Public Defender",  "cost": 500,    "jail_success_chance": 0.35, "tax_reduction_pct": 0.10},
    {"name": "Private Attorney", "cost": 2_500,  "jail_success_chance": 0.60, "tax_reduction_pct": 0.25},
    {"name": "Elite Lawyer",     "cost": 10_000, "jail_success_chance": 0.85, "tax_reduction_pct": 0.45},
]
LAWYER_COOLDOWN = 60 * 15   # 15 minutes between hires, win or lose

# ------------------------------------------------------------------
# STOCK MARKET (investing in another player's business)
# ------------------------------------------------------------------
STOCK_MAX_EXTERNAL_OWNERSHIP = 0.49   # combined outside investors can never outvote the founder
STOCK_MIN_INVESTMENT = 100
STOCK_EXIT_FEE_PCT = 0.10             # paid on divest, out of the original principal

# ------------------------------------------------------------------
# VEHICLE SYSTEMS: fuel, maintenance, mileage, damage, insurance, theft
# ------------------------------------------------------------------
VEHICLE_FUEL_CAPACITY = 100
VEHICLE_FUEL_PRICE_PER_UNIT = 3
VEHICLE_FUEL_PER_DRIVE = 12
VEHICLE_CONDITION_MAX = 100
VEHICLE_MILEAGE_PER_DRIVE = (20, 80)          # random range added per `drive`
VEHICLE_INCIDENT_CHANCE = 0.18                # base chance something goes wrong per `drive`
VEHICLE_DAMAGE_MIN = 5
VEHICLE_DAMAGE_MAX = 25
VEHICLE_REPAIR_COST_PCT_PER_POINT = 0.006     # repairing 1 condition point costs this % of vehicle price

VEHICLE_INSURANCE_PLANS = [
    {"name": "Basic",    "cost_pct": 0.010, "duration": 60 * 60 * 24 * 7, "payout_pct": 0.50},
    {"name": "Standard", "cost_pct": 0.020, "duration": 60 * 60 * 24 * 7, "payout_pct": 0.75},
    {"name": "Premium",  "cost_pct": 0.035, "duration": 60 * 60 * 24 * 7, "payout_pct": 0.95},
]
VEHICLE_INSURANCE_CLAIM_COOLDOWN = 60 * 60 * 24   # 1 claim per vehicle per day, max

VEHICLE_THEFT_BASE_CHANCE = 0.35     # modified by the target vehicle's price tier
VEHICLE_THEFT_COOLDOWN = 60 * 60 * 2
VEHICLE_THEFT_JAIL_MIN = 60 * 5
VEHICLE_THEFT_JAIL_MAX = 60 * 25

# ------------------------------------------------------------------
# BANKING: savings, credit cards, credit score, loans, mortgages, bankruptcy
# ------------------------------------------------------------------
SAVINGS_INTEREST_RATE = 0.0007        # per interval, simple compounding
SAVINGS_INTEREST_INTERVAL = 60 * 60   # 1 hour
SAVINGS_MAX_PERIODS_PER_TICK = 24 * 30  # bound the catch-up math if untouched a long time

CREDIT_STARTING_SCORE = 650
CREDIT_MIN_SCORE = 300
CREDIT_MAX_SCORE = 850
CREDIT_STARTING_LIMIT = 1_000
CREDIT_LIMIT_PER_SCORE_POINT = 20     # limit scales with score above the minimum
CREDIT_APR = 0.22
CREDIT_INTEREST_INTERVAL = 60 * 60 * 24
CREDIT_MAX_PERIODS_PER_TICK = 90
CREDIT_SCORE_DELTA_NEW_LOAN = -5
CREDIT_SCORE_DELTA_LOAN_PAID_OFF = 15
CREDIT_SCORE_DELTA_HIGH_UTILIZATION = -3   # applied when card utilization is checked above 80%
CREDIT_HIGH_UTILIZATION_THRESHOLD = 0.80

LOAN_APR_TIERS = [
    (750, 0.06),
    (650, 0.10),
    (550, 0.16),
    (300, 0.28),
]
LOAN_MAX_MULTIPLIER = 50       # max personal loan = credit_score * multiplier
LOAN_MIN_AMOUNT = 500
LOAN_INTEREST_INTERVAL = 60 * 60 * 24
LOAN_MAX_PERIODS_PER_TICK = 90

MORTGAGE_APR_DISCOUNT = 0.03   # mortgages get a lower rate than a personal loan at the same score
MORTGAGE_MAX_MULTIPLIER = 400
MORTGAGE_MIN_AMOUNT = 20_000

BANKRUPTCY_CREDIT_PENALTY = 200
BANKRUPTCY_COOLDOWN = 60 * 60 * 24 * 30   # 30 days before filing again or taking new credit

# ------------------------------------------------------------------
# ACHIEVEMENTS
# ------------------------------------------------------------------
ACHIEVEMENTS = [
    {"id": "first_job",       "name": "First Paycheck",   "description": "Apply for your first job.",              "reward": 500},
    {"id": "net_worth_100k",  "name": "Six Figures",      "description": "Reach $100,000 net worth.",              "reward": 2_000},
    {"id": "net_worth_1m",    "name": "Millionaire",      "description": "Reach $1,000,000 net worth.",            "reward": 15_000},
    {"id": "property_owner",  "name": "Homeowner",        "description": "Own a property.",                       "reward": 1_000},
    {"id": "vehicle_owner",   "name": "First Ride",       "description": "Own a vehicle.",                        "reward": 500},
    {"id": "business_owner",  "name": "Entrepreneur",     "description": "Found a corporation.",                   "reward": 2_500},
    {"id": "job_level_10",    "name": "Career Climber",   "description": "Reach job level 10.",                   "reward": 3_000},
    {"id": "gang_member",     "name": "Squad Up",         "description": "Join or found a gang.",                 "reward": 500},
    {"id": "crypto_trader",   "name": "To The Moon",      "description": "Hold any cryptocurrency.",              "reward": 500},
    {"id": "educated",        "name": "Graduate",         "description": "Earn any degree.",                      "reward": 1_500},
    {"id": "trait_collector", "name": "Well Rounded",     "description": "Acquire 3 personal traits.",            "reward": 1_000},
    {"id": "investor",        "name": "Shareholder",      "description": "Invest in another player's corporation.",  "reward": 1_000},
]