"""
DisLife - Court System cog
Full in-game civil legal system: filing, response, evidence, arguments,
witnesses, hearings, judgments, enforcement, settlements, appeals, records,
precedents, and a lightweight in-game lawyer role.

INTEGRATION NOTES
------------------
- Self-contained: creates its own tables on cog load via idempotent
  `CREATE TABLE IF NOT EXISTS` statements against the existing db.db()
  connection. No changes to database.py or config.py required.
- Reuses only functions already used elsewhere in the bot: db.get_user(),
  db.add_cash(), db.db(). If your db.db() connection is NOT autocommit,
  this cog explicitly calls conn.commit() after every write, so it is
  safe either way.
- Uses the bot's existing command prefix automatically (no new prefix).
- Add to your cog/extension load list the same way lawyers/tax/stocks
  are loaded, e.g. `await bot.load_extension("cogs.court")`.
- Judge permission: a member is treated as a judge if they have a role
  named "Judge" or "Court Judge" (case-insensitive), OR have the
  Manage Guild permission (admin override), OR their ID is in
  COURT_JUDGE_IDS below (add trusted judge IDs there if you don't want
  to use roles).
- All court-specific tunables (fees, deadlines, case types) live at the
  top of this file so you can edit them without touching config.py.
"""

import time
import discord
from discord.ext import commands

import database as db
from .utils import make_embed, error_embed, success_embed, fmt, human_time


# ─────────────────────────────────────────────────────────────────────────
# COURT CONFIG (edit here — kept local so config.py doesn't need changes)
# ─────────────────────────────────────────────────────────────────────────

COURT_JUDGE_IDS: set[int] = {1488073595400884345}  # add trusted Discord user IDs here if desired
COURT_JUDGE_ROLE_NAMES = {"judge", "court judge"}

COURT_FILING_FEE = 500
COURT_APPEAL_FEE = 1000
COURT_SETTLEMENT_FEE = 0  # no fee on settlements by default

COURT_RESPONSE_DEADLINE_SECS = 24 * 3600
COURT_APPEAL_DEADLINE_SECS = 24 * 3600
COURT_MAX_APPEALS_PER_CASE = 1  # prevents endless appeal loops

COURT_CASE_TYPES = {
    "contract": "Contract Dispute",
    "debt": "Debt Dispute",
    "property": "Property Dispute",
    "business": "Business Dispute",
    "employment": "Employment Dispute",
    "investment": "Investment Dispute",
    "financial": "Financial Dispute",
    "ownership": "Ownership Dispute",
    "document": "Document Dispute",
    "other": "Other Civil Dispute",
}

COURT_TYPE_TO_COURT = {
    "contract": "Commercial Court",
    "debt": "Civil Court",
    "property": "Property Court",
    "business": "Commercial Court",
    "employment": "Employment Court",
    "investment": "Commercial Court",
    "financial": "Civil Court",
    "ownership": "Property Court",
    "document": "Civil Court",
    "other": "Civil Court",
}

STATUS_FILED = "Filed"
STATUS_UNDER_REVIEW = "Under Review"
STATUS_AWAITING_RESPONSE = "Awaiting Response"
STATUS_EVIDENCE = "Evidence Phase"
STATUS_HEARING_SCHEDULED = "Hearing Scheduled"
STATUS_HEARING = "Hearing"
STATUS_AWAITING_JUDGMENT = "Awaiting Judgment"
STATUS_JUDGMENT_ISSUED = "Judgment Issued"
STATUS_SETTLED = "Settled"
STATUS_DISMISSED = "Dismissed"
STATUS_APPEALED = "Appealed"
STATUS_FINAL = "Final"
STATUS_CLOSED = "Closed"

OPEN_STATUSES = {
    STATUS_FILED, STATUS_UNDER_REVIEW, STATUS_AWAITING_RESPONSE, STATUS_EVIDENCE,
    STATUS_HEARING_SCHEDULED, STATUS_HEARING, STATUS_AWAITING_JUDGMENT, STATUS_APPEALED,
}
CLOSED_STATUSES = {STATUS_SETTLED, STATUS_DISMISSED, STATUS_FINAL, STATUS_CLOSED}


SCHEMA = """
CREATE TABLE IF NOT EXISTS court_cases (
    case_id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id TEXT NOT NULL,
    plaintiff_id TEXT NOT NULL,
    defendant_id TEXT NOT NULL,
    case_type TEXT NOT NULL,
    court TEXT NOT NULL,
    claim_amount INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Filed',
    privacy TEXT NOT NULL DEFAULT 'public',
    judge_id TEXT,
    filed_at INTEGER NOT NULL,
    response_deadline INTEGER NOT NULL DEFAULT 0,
    responded INTEGER NOT NULL DEFAULT 0,
    closed_at INTEGER,
    locked INTEGER NOT NULL DEFAULT 0,
    appeal_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS case_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    event_text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS case_evidence (
    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    submitted_by TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    description TEXT NOT NULL,
    submitted_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS case_arguments (
    argument_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    side TEXT NOT NULL,
    submitted_by TEXT NOT NULL,
    content TEXT NOT NULL,
    submitted_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS case_witnesses (
    witness_entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    witness_id TEXT NOT NULL,
    statement TEXT NOT NULL,
    submitted_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS case_hearings (
    hearing_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    scheduled_by TEXT NOT NULL,
    scheduled_at INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS case_judgments (
    judgment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    judge_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    compensation INTEGER NOT NULL DEFAULT 0,
    enforced_amount INTEGER NOT NULL DEFAULT 0,
    ruled_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS case_appeals (
    appeal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    appellant_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    filed_at INTEGER NOT NULL,
    outcome TEXT,
    decided_by TEXT,
    decided_at INTEGER
);

CREATE TABLE IF NOT EXISTS case_settlements (
    settlement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    proposed_by TEXT NOT NULL,
    offer_amount INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'proposed',
    created_at INTEGER NOT NULL,
    resolved_at INTEGER
);

CREATE TABLE IF NOT EXISTS court_lawyers (
    user_id TEXT NOT NULL,
    guild_id TEXT NOT NULL,
    cases_handled INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    settlements INTEGER NOT NULL DEFAULT 0,
    appeals INTEGER NOT NULL DEFAULT 0,
    reputation INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS legal_precedents (
    precedent_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL,
    case_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""


def case_type_key(raw: str):
    raw = raw.lower().strip()
    if raw in COURT_CASE_TYPES:
        return raw
    for key, label in COURT_CASE_TYPES.items():
        if raw == label.lower():
            return key
    return None


def is_judge(member: discord.Member) -> bool:
    if member.id in COURT_JUDGE_IDS:
        return True
    if member.guild_permissions.manage_guild:
        return True
    return any(r.name.lower() in COURT_JUDGE_ROLE_NAMES for r in member.roles)


class Court(commands.Cog):
    """A persistent in-game civil court: file cases, submit evidence, hold hearings, and get judgments enforced."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        conn = db.db()
        await conn.executescript(SCHEMA)
        await conn.commit()

    # ── internal helpers ────────────────────────────────────────────────

    async def _log_event(self, case_id: int, text: str):
        conn = db.db()
        await conn.execute(
            "INSERT INTO case_events (case_id, event_text, created_at) VALUES (?, ?, ?)",
            (case_id, text, int(time.time())),
        )
        await conn.commit()

    async def _get_case(self, case_id: int):
        conn = db.db()
        cur = await conn.execute("SELECT * FROM court_cases WHERE case_id = ?", (case_id,))
        return await cur.fetchone()

    async def _set_status(self, case_id: int, status: str):
        conn = db.db()
        await conn.execute("UPDATE court_cases SET status = ? WHERE case_id = ?", (status, case_id))
        await conn.commit()

    async def _is_party(self, case, user_id: int) -> bool:
        return str(user_id) in (case["plaintiff_id"], case["defendant_id"])

    async def _side_of(self, case, user_id: int):
        if str(user_id) == case["plaintiff_id"]:
            return "plaintiff"
        if str(user_id) == case["defendant_id"]:
            return "defendant"
        return None

    async def _touch_lawyer_stats(self, user_id: int, guild_id, **deltas):
        conn = db.db()
        await conn.execute(
            "INSERT OR IGNORE INTO court_lawyers (user_id, guild_id) VALUES (?, ?)",
            (str(user_id), str(guild_id)),
        )
        for col, amount in deltas.items():
            await conn.execute(
                f"UPDATE court_lawyers SET {col} = {col} + ? WHERE user_id = ? AND guild_id = ?",
                (amount, str(user_id), str(guild_id)),
            )
        await conn.commit()

    async def _notify(self, member: discord.Member, embed: discord.Embed):
        try:
            await member.send(embed=embed)
        except discord.Forbidden:
            pass
        except discord.HTTPException:
            pass

    # ── 1 & 2 & 3 & 4: FILING ───────────────────────────────────────────

    @commands.command(name="filecase")
    async def filecase(self, ctx: commands.Context, defendant: discord.Member, case_type: str,
                        claim_amount: int, *, description: str):
        if defendant.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't file a case against yourself."))
            return
        if defendant.bot:
            await ctx.send(embed=error_embed("You can't file a case against a bot."))
            return
        key = case_type_key(case_type)
        if key is None:
            options = ", ".join(f"`{k}`" for k in COURT_CASE_TYPES)
            await ctx.send(embed=error_embed(f"Unknown case type. Choose one of: {options}"))
            return
        if claim_amount < 0:
            await ctx.send(embed=error_embed("Claim amount can't be negative."))
            return

        plaintiff = await db.get_user(ctx.author.id, ctx.guild.id)
        if plaintiff["cash"] < COURT_FILING_FEE:
            await ctx.send(embed=error_embed(f"Filing a case costs {fmt(COURT_FILING_FEE)}. You have {fmt(plaintiff['cash'])}."))
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -COURT_FILING_FEE)

        now = int(time.time())
        deadline = now + COURT_RESPONSE_DEADLINE_SECS
        court = COURT_TYPE_TO_COURT.get(key, "Civil Court")

        conn = db.db()
        cur = await conn.execute(
            """INSERT INTO court_cases
               (guild_id, plaintiff_id, defendant_id, case_type, court, claim_amount,
                description, status, filed_at, response_deadline)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(ctx.guild.id), str(ctx.author.id), str(defendant.id), key, court, claim_amount,
             description, STATUS_UNDER_REVIEW, now, deadline),
        )
        await conn.commit()
        case_id = cur.lastrowid

        await self._log_event(case_id, "Case filed")
        await self._log_event(case_id, "Defendant notified")

        e = success_embed(
            f"**Case #{case_id}** filed against {defendant.mention} in the **{court}**.\n"
            f"Type: **{COURT_CASE_TYPES[key]}**\n"
            f"Claim: **{fmt(claim_amount)}**\n"
            f"Defendant must respond within **{human_time(COURT_RESPONSE_DEADLINE_SECS)}**.",
            title="⚖️ Case Filed",
        )
        await ctx.send(embed=e)

        dm = make_embed(
            title=f"⚖️ You've been named in Case #{case_id}",
            description=(
                f"**{ctx.author.display_name}** has filed a **{COURT_CASE_TYPES[key]}** against you "
                f"in the **{court}**.\n\n"
                f"**Claim:** {fmt(claim_amount)}\n"
                f"**Details:** {description}\n\n"
                f"Respond within **{human_time(COURT_RESPONSE_DEADLINE_SECS)}** using "
                f"`{ctx.prefix}respond {case_id} <your response>`, or a default judgment may be entered against you."
            ),
        )
        await self._notify(defendant, dm)

    # ── 6: DEFENDANT RESPONSE ───────────────────────────────────────────

    @commands.command(name="respond")
    async def respond(self, ctx: commands.Context, case_id: int, *, text: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if str(ctx.author.id) != case["defendant_id"]:
            await ctx.send(embed=error_embed("Only the defendant can submit a formal response."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_arguments (case_id, side, submitted_by, content, submitted_at) VALUES (?, ?, ?, ?, ?)",
            (case_id, "defendant", str(ctx.author.id), text, int(time.time())),
        )
        await conn.execute("UPDATE court_cases SET responded = 1 WHERE case_id = ?", (case_id,))
        await conn.commit()

        if case["status"] in (STATUS_UNDER_REVIEW, STATUS_AWAITING_RESPONSE):
            await self._set_status(case_id, STATUS_EVIDENCE)
        await self._log_event(case_id, "Defendant response submitted")
        await ctx.send(embed=success_embed(f"Your response to **Case #{case_id}** has been recorded."))

    # ── 9: LEGAL ARGUMENTS ──────────────────────────────────────────────

    @commands.command(name="argue")
    async def argue(self, ctx: commands.Context, case_id: int, *, text: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        side = await self._side_of(case, ctx.author.id)
        if side is None:
            await ctx.send(embed=error_embed("Only the plaintiff or defendant can submit arguments on this case."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_arguments (case_id, side, submitted_by, content, submitted_at) VALUES (?, ?, ?, ?, ?)",
            (case_id, side, str(ctx.author.id), text, int(time.time())),
        )
        await conn.commit()
        await self._log_event(case_id, f"{side.capitalize()} submitted an argument")
        await ctx.send(embed=success_embed(f"Your argument was added to **Case #{case_id}**."))

    # ── 7: EVIDENCE SYSTEM ──────────────────────────────────────────────

    @commands.command(name="submitevidence", aliases=["evidence"])
    async def submitevidence(self, ctx: commands.Context, case_id: int, evidence_type: str, *, description: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if await self._side_of(case, ctx.author.id) is None and not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only case parties (or a judge) can submit evidence."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        cur = await conn.execute(
            "INSERT INTO case_evidence (case_id, submitted_by, evidence_type, description, submitted_at) VALUES (?, ?, ?, ?, ?)",
            (case_id, str(ctx.author.id), evidence_type, description, int(time.time())),
        )
        await conn.commit()
        evidence_id = cur.lastrowid

        if case["status"] in (STATUS_UNDER_REVIEW, STATUS_AWAITING_RESPONSE):
            await self._set_status(case_id, STATUS_EVIDENCE)
        await self._log_event(case_id, f"Evidence #{evidence_id} submitted ({evidence_type})")
        await ctx.send(embed=success_embed(f"Evidence #{evidence_id} added to **Case #{case_id}**."))

    # ── 10: WITNESS SYSTEM ──────────────────────────────────────────────

    @commands.command(name="addwitness", aliases=["witness"])
    async def addwitness(self, ctx: commands.Context, case_id: int, *, statement: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_witnesses (case_id, witness_id, statement, submitted_at) VALUES (?, ?, ?, ?)",
            (case_id, str(ctx.author.id), statement, int(time.time())),
        )
        await conn.commit()
        await self._log_event(case_id, f"Witness statement submitted by {ctx.author.display_name}")
        await ctx.send(embed=success_embed(f"Your witness statement was added to **Case #{case_id}**."))

    # ── 11 & 12: HEARINGS / JUDGE SCHEDULING ────────────────────────────

    @commands.command(name="schedulehearing")
    async def schedulehearing(self, ctx: commands.Context, case_id: int, *, notes: str = ""):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can schedule a hearing."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if str(ctx.author.id) in (case["plaintiff_id"], case["defendant_id"]):
            await ctx.send(embed=error_embed("You have a conflict of interest and can't preside over this case."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_hearings (case_id, scheduled_by, scheduled_at, notes) VALUES (?, ?, ?, ?)",
            (case_id, str(ctx.author.id), int(time.time()), notes),
        )
        await conn.execute("UPDATE court_cases SET judge_id = ? WHERE case_id = ?", (str(ctx.author.id), case_id))
        await conn.commit()
        await self._set_status(case_id, STATUS_HEARING_SCHEDULED)
        await self._log_event(case_id, f"Hearing scheduled by Judge {ctx.author.display_name}")
        await ctx.send(embed=success_embed(f"Hearing scheduled for **Case #{case_id}**. Judge: {ctx.author.mention}"))

    @commands.command(name="hearingcase", aliases=["holdhearing"])
    async def hearingcase(self, ctx: commands.Context, case_id: int):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can conduct a hearing."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["judge_id"] and case["judge_id"] != str(ctx.author.id):
            await ctx.send(embed=error_embed(f"This case is already assigned to another judge."))
            return

        conn = db.db()
        args_cur = await conn.execute(
            "SELECT * FROM case_arguments WHERE case_id = ? ORDER BY submitted_at", (case_id,)
        )
        arguments = await args_cur.fetchall()
        ev_cur = await conn.execute(
            "SELECT * FROM case_evidence WHERE case_id = ? ORDER BY submitted_at", (case_id,)
        )
        evidence = await ev_cur.fetchall()
        wit_cur = await conn.execute(
            "SELECT * FROM case_witnesses WHERE case_id = ? ORDER BY submitted_at", (case_id,)
        )
        witnesses = await wit_cur.fetchall()

        await self._set_status(case_id, STATUS_HEARING)
        await self._log_event(case_id, "Hearing completed")

        e = make_embed(
            title=f"🏛️ Hearing — Case #{case_id}",
            description=(
                f"**Type:** {COURT_CASE_TYPES.get(case['case_type'], case['case_type'])} | "
                f"**Court:** {case['court']}\n**Claim:** {fmt(case['claim_amount'])}\n"
                f"**Plaintiff:** <@{case['plaintiff_id']}> | **Defendant:** <@{case['defendant_id']}>"
            ),
        )
        if arguments:
            arg_lines = [f"**{a['side'].capitalize()}** ({a['submitted_by']}): {a['content'][:150]}" for a in arguments[:8]]
            e.add_field(name="Arguments", value="\n".join(arg_lines)[:1024], inline=False)
        if evidence:
            ev_lines = [f"`#{ev['evidence_id']}` [{ev['evidence_type']}] {ev['description'][:100]}" for ev in evidence[:8]]
            e.add_field(name="Evidence", value="\n".join(ev_lines)[:1024], inline=False)
        if witnesses:
            w_lines = [f"<@{w['witness_id']}>: {w['statement'][:100]}" for w in witnesses[:5]]
            e.add_field(name="Witness Statements", value="\n".join(w_lines)[:1024], inline=False)
        e.set_footer(text=f"Rule with: {ctx.prefix}judge {case_id} <plaintiff_wins|defendant_wins|partial|dismiss> <amount> <reason>")
        await ctx.send(embed=e)

    # ── 13, 14, 15, 16: JUDGMENT + ENFORCEMENT ──────────────────────────

    @commands.command(name="judge")
    async def judge_case(self, ctx: commands.Context, case_id: int, decision: str, amount: int = 0, *, reason: str = "No reason given."):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can issue a judgment."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if str(ctx.author.id) in (case["plaintiff_id"], case["defendant_id"]):
            await ctx.send(embed=error_embed("You have a conflict of interest and can't rule on this case."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        decision = decision.lower()
        valid = {"plaintiff_wins", "defendant_wins", "partial", "dismiss"}
        if decision not in valid:
            await ctx.send(embed=error_embed(f"Decision must be one of: {', '.join(valid)}"))
            return

        plaintiff_id = int(case["plaintiff_id"])
        defendant_id = int(case["defendant_id"])
        enforced = 0

        if decision == "dismiss":
            await self._finalize_case(case_id, STATUS_DISMISSED)
            outcome_p, outcome_d = "loss", "win"
        else:
            compensation = amount if decision in ("plaintiff_wins", "partial") else 0
            if compensation > 0:
                # Atomic-enough: re-fetch defendant balance right before transfer,
                # never create currency — only move what actually exists.
                defendant_user = await db.get_user(defendant_id, ctx.guild.id)
                enforced = min(compensation, defendant_user["cash"])
                if enforced > 0:
                    await db.add_cash(defendant_id, ctx.guild.id, -enforced)
                    await db.add_cash(plaintiff_id, ctx.guild.id, enforced)

            conn = db.db()
            await conn.execute(
                """INSERT INTO case_judgments (case_id, judge_id, decision, reason, compensation, enforced_amount, ruled_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (case_id, str(ctx.author.id), decision, reason, compensation, enforced, int(time.time())),
            )
            await conn.commit()

            await self._finalize_case(case_id, STATUS_JUDGMENT_ISSUED)
            outcome_p = "win" if decision in ("plaintiff_wins", "partial") else "loss"
            outcome_d = "loss" if decision in ("plaintiff_wins", "partial") else "win"

        await self._touch_lawyer_stats(ctx.author.id, ctx.guild.id, cases_handled=1)
        await self._log_event(case_id, f"Judgment issued by Judge {ctx.author.display_name}: {decision}")

        desc = f"**Decision:** {decision.replace('_', ' ').title()}\n**Reason:** {reason}"
        if decision != "dismiss" and amount > 0:
            desc += f"\n**Ordered compensation:** {fmt(amount)}"
            if enforced < amount:
                desc += f"\n⚠️ Only **{fmt(enforced)}** could be enforced — defendant lacked full funds. Remainder unenforced."
            else:
                desc += f"\n✅ **{fmt(enforced)}** transferred to the plaintiff."

        e = make_embed(title=f"⚖️ Judgment — Case #{case_id}", description=desc)
        e.set_footer(text=f"Either party may appeal within {human_time(COURT_APPEAL_DEADLINE_SECS)} with: {ctx.prefix}appeal {case_id} <reason>")
        await ctx.send(embed=e)

    @commands.command(name="dismisscase")
    async def dismisscase(self, ctx: commands.Context, case_id: int, *, reason: str):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can dismiss a case."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return

        conn = db.db()
        await conn.execute(
            """INSERT INTO case_judgments (case_id, judge_id, decision, reason, compensation, enforced_amount, ruled_at)
               VALUES (?, ?, 'dismiss', ?, 0, 0, ?)""",
            (case_id, str(ctx.author.id), reason, int(time.time())),
        )
        await conn.commit()
        await self._finalize_case(case_id, STATUS_DISMISSED)
        await self._log_event(case_id, f"Case dismissed by Judge {ctx.author.display_name}: {reason}")
        await ctx.send(embed=success_embed(f"**Case #{case_id}** dismissed. Reason: {reason}"))

    async def _finalize_case(self, case_id: int, status: str):
        conn = db.db()
        await conn.execute(
            "UPDATE court_cases SET status = ?, closed_at = ? WHERE case_id = ?",
            (status, int(time.time()), case_id),
        )
        await conn.commit()

    # ── 17: SETTLEMENTS ──────────────────────────────────────────────────

    @commands.command(name="proposesettlement", aliases=["settle"])
    async def proposesettlement(self, ctx: commands.Context, case_id: int, amount: int):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if await self._side_of(case, ctx.author.id) is None:
            await ctx.send(embed=error_embed("Only case parties can propose a settlement."))
            return
        if case["status"] in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("This case is already closed."))
            return
        if amount < 0:
            await ctx.send(embed=error_embed("Amount can't be negative."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_settlements (case_id, proposed_by, offer_amount, created_at) VALUES (?, ?, ?, ?)",
            (case_id, str(ctx.author.id), amount, int(time.time())),
        )
        await conn.commit()
        await self._log_event(case_id, f"Settlement proposed: {fmt(amount)}")

        other_id = case["defendant_id"] if str(ctx.author.id) == case["plaintiff_id"] else case["plaintiff_id"]
        other = ctx.guild.get_member(int(other_id))
        await ctx.send(embed=success_embed(
            f"Settlement of **{fmt(amount)}** proposed on **Case #{case_id}**. "
            f"Waiting on the other party to `{ctx.prefix}acceptsettlement {case_id}` or `{ctx.prefix}rejectsettlement {case_id}`."
        ))
        if other:
            await self._notify(other, make_embed(
                title=f"⚖️ Settlement Proposed — Case #{case_id}",
                description=f"The other party proposed a settlement of **{fmt(amount)}**.",
            ))

    @commands.command(name="acceptsettlement")
    async def acceptsettlement(self, ctx: commands.Context, case_id: int):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        side = await self._side_of(case, ctx.author.id)
        if side is None:
            await ctx.send(embed=error_embed("Only case parties can respond to a settlement."))
            return

        conn = db.db()
        cur = await conn.execute(
            "SELECT * FROM case_settlements WHERE case_id = ? AND status = 'proposed' ORDER BY created_at DESC LIMIT 1",
            (case_id,),
        )
        settlement = await cur.fetchone()
        if settlement is None:
            await ctx.send(embed=error_embed("There's no pending settlement offer on this case."))
            return
        if settlement["proposed_by"] == str(ctx.author.id):
            await ctx.send(embed=error_embed("You can't accept your own offer — the other party needs to accept it."))
            return

        plaintiff_id = int(case["plaintiff_id"])
        defendant_id = int(case["defendant_id"])
        amount = settlement["offer_amount"]

        enforced = 0
        if amount > 0:
            defendant_user = await db.get_user(defendant_id, ctx.guild.id)
            enforced = min(amount, defendant_user["cash"])
            if enforced > 0:
                await db.add_cash(defendant_id, ctx.guild.id, -enforced)
                await db.add_cash(plaintiff_id, ctx.guild.id, enforced)

        await conn.execute(
            "UPDATE case_settlements SET status = 'accepted', resolved_at = ? WHERE settlement_id = ?",
            (int(time.time()), settlement["settlement_id"]),
        )
        await conn.commit()
        await self._finalize_case(case_id, STATUS_SETTLED)
        await self._log_event(case_id, f"Settlement accepted: {fmt(amount)}")

        for uid in (plaintiff_id, defendant_id):
            await self._touch_lawyer_stats(uid, ctx.guild.id, settlements=1)

        msg = f"Settlement of **{fmt(amount)}** accepted. **Case #{case_id}** is now closed."
        if amount > 0 and enforced < amount:
            msg += f"\n⚠️ Only **{fmt(enforced)}** could be transferred — defendant lacked full funds."
        await ctx.send(embed=success_embed(msg, title="🤝 Settlement Reached"))

    @commands.command(name="rejectsettlement")
    async def rejectsettlement(self, ctx: commands.Context, case_id: int):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if await self._side_of(case, ctx.author.id) is None:
            await ctx.send(embed=error_embed("Only case parties can respond to a settlement."))
            return

        conn = db.db()
        cur = await conn.execute(
            "SELECT * FROM case_settlements WHERE case_id = ? AND status = 'proposed' ORDER BY created_at DESC LIMIT 1",
            (case_id,),
        )
        settlement = await cur.fetchone()
        if settlement is None:
            await ctx.send(embed=error_embed("There's no pending settlement offer on this case."))
            return

        await conn.execute(
            "UPDATE case_settlements SET status = 'rejected', resolved_at = ? WHERE settlement_id = ?",
            (int(time.time()), settlement["settlement_id"]),
        )
        await conn.commit()
        await self._log_event(case_id, "Settlement offer rejected")
        await ctx.send(embed=success_embed(f"Settlement offer on **Case #{case_id}** rejected. The case continues."))

    # ── 19, 20, 21: APPEALS ──────────────────────────────────────────────

    @commands.command(name="appeal")
    async def appeal(self, ctx: commands.Context, case_id: int, *, reason: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if await self._side_of(case, ctx.author.id) is None:
            await ctx.send(embed=error_embed("Only a case party can appeal."))
            return
        if case["status"] != STATUS_JUDGMENT_ISSUED:
            await ctx.send(embed=error_embed("Only a case with a judgment already issued can be appealed."))
            return
        if case["appeal_count"] >= COURT_MAX_APPEALS_PER_CASE:
            await ctx.send(embed=error_embed("This case has already used its allowed appeal."))
            return

        appellant = await db.get_user(ctx.author.id, ctx.guild.id)
        if appellant["cash"] < COURT_APPEAL_FEE:
            await ctx.send(embed=error_embed(f"Filing an appeal costs {fmt(COURT_APPEAL_FEE)}. You have {fmt(appellant['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -COURT_APPEAL_FEE)

        conn = db.db()
        await conn.execute(
            "INSERT INTO case_appeals (case_id, appellant_id, reason, filed_at) VALUES (?, ?, ?, ?)",
            (case_id, str(ctx.author.id), reason, int(time.time())),
        )
        await conn.execute(
            "UPDATE court_cases SET status = ?, appeal_count = appeal_count + 1, judge_id = NULL WHERE case_id = ?",
            (STATUS_APPEALED, case_id),
        )
        await conn.commit()
        await self._log_event(case_id, f"Appeal filed by {ctx.author.display_name}")
        await self._touch_lawyer_stats(ctx.author.id, ctx.guild.id, appeals=1)

        await ctx.send(embed=success_embed(
            f"Appeal filed on **Case #{case_id}**. It now moves to the **Appeals Court**.\n"
            f"A different judge must rule using `{ctx.prefix}ruleappeal {case_id} <uphold|modify|reverse> <amount> <reason>`.",
            title="📜 Appeal Filed",
        ))

    @commands.command(name="ruleappeal")
    async def ruleappeal(self, ctx: commands.Context, case_id: int, outcome: str, amount: int = 0, *, reason: str = "No reason given."):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can rule on an appeal."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["status"] != STATUS_APPEALED:
            await ctx.send(embed=error_embed("This case doesn't have a pending appeal."))
            return
        if str(ctx.author.id) in (case["plaintiff_id"], case["defendant_id"]):
            await ctx.send(embed=error_embed("You have a conflict of interest and can't rule on this appeal."))
            return

        conn = db.db()
        # Prevent the same judge who issued the original judgment from ruling the appeal
        cur = await conn.execute(
            "SELECT judge_id FROM case_judgments WHERE case_id = ? ORDER BY ruled_at DESC LIMIT 1", (case_id,)
        )
        prior = await cur.fetchone()
        if prior and prior["judge_id"] == str(ctx.author.id):
            await ctx.send(embed=error_embed("The original judge can't also rule on the appeal — a different judge is required."))
            return

        outcome = outcome.lower()
        if outcome not in {"uphold", "modify", "reverse"}:
            await ctx.send(embed=error_embed("Outcome must be one of: uphold, modify, reverse"))
            return

        cur2 = await conn.execute(
            "SELECT appeal_id FROM case_appeals WHERE case_id = ? AND outcome IS NULL ORDER BY filed_at DESC LIMIT 1",
            (case_id,),
        )
        appeal_row = await cur2.fetchone()

        enforced = 0
        if outcome in ("modify", "reverse") and amount != 0:
            plaintiff_id = int(case["plaintiff_id"])
            defendant_id = int(case["defendant_id"])
            defendant_user = await db.get_user(defendant_id, ctx.guild.id)
            enforced = min(amount, defendant_user["cash"]) if amount > 0 else 0
            if enforced > 0:
                await db.add_cash(defendant_id, ctx.guild.id, -enforced)
                await db.add_cash(plaintiff_id, ctx.guild.id, enforced)

        if appeal_row:
            await conn.execute(
                "UPDATE case_appeals SET outcome = ?, decided_by = ?, decided_at = ? WHERE appeal_id = ?",
                (outcome, str(ctx.author.id), int(time.time()), appeal_row["appeal_id"]),
            )
        await conn.commit()

        await self._finalize_case(case_id, STATUS_FINAL)
        conn2 = db.db()
        await conn2.execute("UPDATE court_cases SET locked = 1 WHERE case_id = ?", (case_id,))
        await conn2.commit()

        await self._log_event(case_id, f"Appeal decided by Judge {ctx.author.display_name}: {outcome}")

        desc = f"**Outcome:** {outcome.title()} original judgment\n**Reason:** {reason}"
        if enforced:
            desc += f"\n**Additional enforcement:** {fmt(enforced)} transferred."
        desc += "\n\nThis is a **Final Judgment** — the case is now locked and archived."
        await ctx.send(embed=make_embed(title=f"📜 Appeal Decision — Case #{case_id}", description=desc))

    # ── 22 & 23: RECORDS + PRECEDENTS ────────────────────────────────────

    @commands.command(name="case")
    async def view_case(self, ctx: commands.Context, case_id: int):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["privacy"] == "private" and not (await self._is_party(case, ctx.author.id) or is_judge(ctx.author)):
            await ctx.send(embed=error_embed("This case is private."))
            return

        conn = db.db()
        cur = await conn.execute(
            "SELECT event_text, created_at FROM case_events WHERE case_id = ? ORDER BY created_at DESC LIMIT 10",
            (case_id,),
        )
        events = await cur.fetchall()

        e = make_embed(
            title=f"⚖️ Case #{case_id} — {COURT_CASE_TYPES.get(case['case_type'], case['case_type'])}",
            description=(
                f"**Court:** {case['court']}\n"
                f"**Plaintiff:** <@{case['plaintiff_id']}>\n"
                f"**Defendant:** <@{case['defendant_id']}>\n"
                f"**Claim:** {fmt(case['claim_amount'])}\n"
                f"**Status:** {case['status']}\n"
                f"**Details:** {case['description'][:300]}"
            ),
        )
        if events:
            timeline = "\n".join(f"<t:{ev['created_at']}:R> — {ev['event_text']}" for ev in reversed(events))
            e.add_field(name="Recent Timeline", value=timeline[:1024], inline=False)
        await ctx.send(embed=e)

    @commands.command(name="mycases", aliases=["cases"])
    async def mycases(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        conn = db.db()
        cur = await conn.execute(
            "SELECT case_id, status, case_type, claim_amount FROM court_cases "
            "WHERE guild_id = ? AND (plaintiff_id = ? OR defendant_id = ?) ORDER BY case_id DESC LIMIT 15",
            (str(ctx.guild.id), str(member.id), str(member.id)),
        )
        rows = await cur.fetchall()
        if not rows:
            await ctx.send(embed=make_embed(title="⚖️ Court Cases", description=f"{member.display_name} has no court cases."))
            return
        lines = [f"`#{r['case_id']}` {COURT_CASE_TYPES.get(r['case_type'], r['case_type'])} — {fmt(r['claim_amount'])} — **{r['status']}**" for r in rows]
        await ctx.send(embed=make_embed(title=f"⚖️ {member.display_name}'s Cases", description="\n".join(lines)))

    @commands.command(name="courtrecords")
    async def courtrecords(self, ctx: commands.Context):
        conn = db.db()
        cur = await conn.execute(
            "SELECT case_id, status, case_type, claim_amount FROM court_cases "
            "WHERE guild_id = ? AND privacy = 'public' ORDER BY case_id DESC LIMIT 15",
            (str(ctx.guild.id),),
        )
        rows = await cur.fetchall()
        if not rows:
            await ctx.send(embed=make_embed(title="🏛️ Public Court Records", description="No public cases on record."))
            return
        lines = [f"`#{r['case_id']}` {COURT_CASE_TYPES.get(r['case_type'], r['case_type'])} — {fmt(r['claim_amount'])} — **{r['status']}**" for r in rows]
        await ctx.send(embed=make_embed(title="🏛️ Public Court Records", description="\n".join(lines)))

    @commands.command(name="courtstats")
    async def courtstats(self, ctx: commands.Context):
        conn = db.db()
        cur = await conn.execute("SELECT status FROM court_cases WHERE guild_id = ?", (str(ctx.guild.id),))
        rows = await cur.fetchall()
        total = len(rows)
        active = sum(1 for r in rows if r["status"] in OPEN_STATUSES)
        completed = total - active

        cur2 = await conn.execute(
            "SELECT COUNT(*) c FROM case_settlements WHERE status = 'accepted' AND case_id IN "
            "(SELECT case_id FROM court_cases WHERE guild_id = ?)", (str(ctx.guild.id),)
        )
        settlements = (await cur2.fetchone())["c"]

        cur3 = await conn.execute(
            "SELECT COUNT(*) c FROM court_cases WHERE guild_id = ? AND status = ?", (str(ctx.guild.id), STATUS_DISMISSED)
        )
        dismissals = (await cur3.fetchone())["c"]

        cur4 = await conn.execute(
            "SELECT COUNT(*) c FROM case_appeals a JOIN court_cases c ON a.case_id = c.case_id WHERE c.guild_id = ?",
            (str(ctx.guild.id),),
        )
        appeals = (await cur4.fetchone())["c"]

        cur5 = await conn.execute(
            "SELECT COALESCE(SUM(enforced_amount),0) s FROM case_judgments j JOIN court_cases c ON j.case_id = c.case_id WHERE c.guild_id = ?",
            (str(ctx.guild.id),),
        )
        total_comp = (await cur5.fetchone())["s"]

        desc = (
            f"**Total cases:** {total}\n**Active:** {active}\n**Completed:** {completed}\n"
            f"**Settlements:** {settlements}\n**Dismissals:** {dismissals}\n**Appeals:** {appeals}\n"
            f"**Total compensation awarded:** {fmt(total_comp)}"
        )
        await ctx.send(embed=make_embed(title="📊 Court Statistics", description=desc))

    @commands.command(name="precedents")
    async def precedents(self, ctx: commands.Context, case_type: str = None):
        conn = db.db()
        if case_type:
            key = case_type_key(case_type)
            if key is None:
                await ctx.send(embed=error_embed("Unknown case type."))
                return
            cur = await conn.execute(
                "SELECT * FROM legal_precedents WHERE case_type = ? ORDER BY created_at DESC LIMIT 10", (key,)
            )
        else:
            cur = await conn.execute("SELECT * FROM legal_precedents ORDER BY created_at DESC LIMIT 10")
        rows = await cur.fetchall()
        if not rows:
            await ctx.send(embed=make_embed(title="📚 Legal Precedents", description="No precedents recorded yet."))
            return
        lines = [f"**Case #{r['case_id']}** ({COURT_CASE_TYPES.get(r['case_type'], r['case_type'])}): {r['summary'][:150]}" for r in rows]
        await ctx.send(embed=make_embed(title="📚 Legal Precedents", description="\n".join(lines)))

    @commands.command(name="setprecedent")
    async def setprecedent(self, ctx: commands.Context, case_id: int, *, summary: str):
        if not is_judge(ctx.author):
            await ctx.send(embed=error_embed("Only a judge can mark a case as precedent."))
            return
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if case["status"] not in CLOSED_STATUSES:
            await ctx.send(embed=error_embed("Only a closed/finalized case can become a precedent."))
            return

        conn = db.db()
        await conn.execute(
            "INSERT INTO legal_precedents (case_id, case_type, summary, created_at) VALUES (?, ?, ?, ?)",
            (case_id, case["case_type"], summary, int(time.time())),
        )
        await conn.commit()
        await ctx.send(embed=success_embed(f"**Case #{case_id}** recorded as legal precedent."))

    # ── 24: LAWYER SYSTEM (in-game representation role) ─────────────────

    @commands.command(name="registerlawyer")
    async def registerlawyer(self, ctx: commands.Context):
        await self._touch_lawyer_stats(ctx.author.id, ctx.guild.id, cases_handled=0)
        await ctx.send(embed=success_embed(f"{ctx.author.display_name} is now registered as an in-game court lawyer. Track record with `{ctx.prefix}lawyerstats`."))

    @commands.command(name="lawyerstats")
    async def lawyerstats(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        conn = db.db()
        cur = await conn.execute(
            "SELECT * FROM court_lawyers WHERE user_id = ? AND guild_id = ?", (str(member.id), str(ctx.guild.id))
        )
        row = await cur.fetchone()
        if row is None:
            await ctx.send(embed=error_embed(f"{member.display_name} isn't registered as a court lawyer. Use `{ctx.prefix}registerlawyer`."))
            return
        desc = (
            f"**Cases handled:** {row['cases_handled']}\n**Wins:** {row['wins']}\n**Losses:** {row['losses']}\n"
            f"**Settlements:** {row['settlements']}\n**Appeals:** {row['appeals']}\n**Reputation:** {row['reputation']}"
        )
        await ctx.send(embed=make_embed(title=f"⚖️ {member.display_name}'s Lawyer Record", description=desc))

    # ── PRIVACY TOGGLE ───────────────────────────────────────────────────

    @commands.command(name="setcaseprivacy")
    async def setcaseprivacy(self, ctx: commands.Context, case_id: int, privacy: str):
        case = await self._get_case(case_id)
        if case is None:
            await ctx.send(embed=error_embed("No case with that ID."))
            return
        if await self._side_of(case, ctx.author.id) is None:
            await ctx.send(embed=error_embed("Only a case party can change its privacy."))
            return
        privacy = privacy.lower()
        if privacy not in {"public", "private"}:
            await ctx.send(embed=error_embed("Privacy must be `public` or `private`."))
            return
        conn = db.db()
        await conn.execute("UPDATE court_cases SET privacy = ? WHERE case_id = ?", (privacy, case_id))
        await conn.commit()
        await ctx.send(embed=success_embed(f"**Case #{case_id}** is now **{privacy}**."))


async def setup(bot: commands.Bot):
    await bot.add_cog(Court(bot))
