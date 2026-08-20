import random
import time

import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt


PERM_LABELS = {
    "perm_manage_members": "Manage Members",
    "perm_manage_ranks": "Manage Ranks",
    "perm_treasury_view": "View Treasury",
    "perm_treasury_withdraw": "Withdraw Treasury",
    "perm_manage_territory": "Manage Territory",
    "perm_manage_diplomacy": "Manage Diplomacy",
    "perm_manage_businesses": "Manage Businesses",
    "perm_manage_army": "Manage Army",
}


def _find_catalog(catalog, key):
    for entry in catalog:
        if entry["id"] == key or entry["id"] == str(key).lower() or entry["name"].lower() == str(key).lower():
            return entry
    return None


def _find_territory(key):
    return _find_catalog(config.GANG_TERRITORIES, key)


def _find_weapon(key):
    return _find_catalog(config.GANG_WEAPONS, key)


def _find_business(key):
    return _find_catalog(config.GANG_BUSINESS_CATALOG, key)


def _find_hq(key):
    return _find_catalog(config.GANG_HQ_CATALOG, key)


class Gangs(commands.Cog):
    """Player-founded gangs: leadership, ranks, salaries, treasury, territory,
    businesses, a weapons armory, wars, diplomacy, factions, and history."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    async def _member_and_gang(self, ctx: commands.Context):
        """Returns (gang_row, member_row) for ctx.author, or (None, None)
        and sends an error if they're not in a gang."""
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if not user["gang_id"]:
            await ctx.send(embed=error_embed("You're not in a gang. Use `gangcreate <name>` or `gangapply <name>`."))
            return None, None
        gang = await db.get_gang(user["gang_id"])
        member = await db.get_gang_member(gang["gang_id"], ctx.author.id, ctx.guild.id)
        return gang, member

    def _has_perm(self, member_row, perm: str) -> bool:
        if member_row is None:
            return False
        return bool(member_row[perm])

    async def _resolve_gang(self, ctx, name: str = None):
        if name:
            gang = await db.get_gang_by_name(ctx.guild.id, name)
            if gang is None:
                await ctx.send(embed=error_embed("No gang with that name."))
                return None
            return gang
        gang, _ = await self._member_and_gang(ctx)
        return gang

    async def _maybe_payroll(self, gang):
        """Lazily runs payroll if the interval has elapsed, then pays cash
        out to members' personal balances and posts news for big misses."""
        if int(time.time()) - gang["last_payroll"] < config.GANG_SALARY_INTERVAL:
            return None
        paid_ids, unpaid_ids, total_paid = await db.run_gang_payroll(gang["gang_id"])
        for uid, amount in paid_ids:
            await db.add_cash(uid, gang["guild_id"], amount)
        if unpaid_ids:
            await db.log_gang_history(
                gang["gang_id"], "payroll_missed",
                f"{len(unpaid_ids)} member(s) went unpaid — the treasury couldn't cover payroll."
            )
            if len(unpaid_ids) >= 3:
                await db.post_gang_news(
                    gang["guild_id"],
                    f"📰 **{gang['name']}** failed to pay {len(unpaid_ids)} members this cycle. Loyalty is slipping.",
                    gang["gang_id"],
                )
        elif paid_ids:
            await db.log_gang_history(gang["gang_id"], "payroll", f"Payroll paid to {len(paid_ids)} members.")
        return paid_ids, unpaid_ids, total_paid

    # ------------------------------------------------------------------
    # CORE — info, creation, membership, applications
    # ------------------------------------------------------------------
    @commands.command(name="ganginfo", aliases=["gang"])
    async def ganginfo(self, ctx: commands.Context, *, name: str = None):
        gang = await self._resolve_gang(ctx, name)
        if gang is None:
            return
        await self._maybe_payroll(gang)
        gang = await db.get_gang(gang["gang_id"])

        members = await db.get_gang_member_rows(gang["gang_id"], ctx.guild.id)
        owner = ctx.guild.get_member(int(gang["owner_id"]))
        territories = await db.get_gang_territories(gang["gang_id"])
        diplomacy = await db.get_all_diplomacy(gang["gang_id"])
        allies = sum(1 for d in diplomacy if d["relationship"] in ("Allied", "Friendly"))
        rivals = sum(1 for d in diplomacy if d["relationship"] in ("Rival", "Hostile"))
        hq = await db.get_gang_hq(gang["gang_id"])
        hq_entry = _find_hq(hq["hq_id"]) if hq else None
        overall_rep = db.gang_overall_reputation(gang)
        weekly_payroll = sum(db.effective_salary(m) for m in members)

        e = make_embed(title=f"⚔️ {gang['name']}", description=gang["description"] or "*No description set.*")
        e.add_field(name="Leader", value=owner.mention if owner else "Unknown", inline=True)
        e.add_field(name="Members", value=f"{len(members)}/{config.GANG_MAX_MEMBERS}", inline=True)
        e.add_field(name="Treasury", value=fmt(gang["bank"]), inline=True)
        e.add_field(name="Reputation", value=f"{overall_rep}/100", inline=True)
        e.add_field(name="Stability", value=f"{gang['stability']}%", inline=True)
        e.add_field(name="Weekly Payroll", value=fmt(weekly_payroll), inline=True)
        e.add_field(name="Territory", value=f"{len(territories)} district(s)", inline=True)
        e.add_field(name="Allies / Rivals", value=f"{allies} / {rivals}", inline=True)
        e.add_field(name="Headquarters", value=hq_entry["name"] if hq_entry else "*None*", inline=True)
        await ctx.send(embed=e)

    @commands.command(name="ganglist")
    async def ganglist(self, ctx: commands.Context):
        gangs = await db.get_all_gangs(ctx.guild.id)
        if not gangs:
            await ctx.send(embed=error_embed("No gangs have been founded yet."))
            return
        e = make_embed(title="⚔️ Gangs")
        lines = []
        for g in gangs[:25]:
            members = await db.get_gang_member_rows(g["gang_id"], ctx.guild.id)
            lines.append(f"**{g['name']}** — {len(members)} members, rep {db.gang_overall_reputation(g)}/100")
        e.description = "\n".join(lines)
        await ctx.send(embed=e)

    @commands.command(name="gangcreate")
    async def gangcreate(self, ctx: commands.Context, *, name: str):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["gang_id"]:
            await ctx.send(embed=error_embed("You're already in a gang. Leave it first with `gangleave`."))
            return
        if len(name) > 32:
            await ctx.send(embed=error_embed("Gang name must be 32 characters or fewer."))
            return
        if await db.get_gang_by_name(ctx.guild.id, name):
            await ctx.send(embed=error_embed("A gang with that name already exists."))
            return
        if user["cash"] < config.GANG_CREATE_COST:
            await ctx.send(embed=error_embed(f"Creating a gang costs {fmt(config.GANG_CREATE_COST)}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -config.GANG_CREATE_COST)
        gang_id = await db.create_gang(ctx.guild.id, name, ctx.author.id)
        await ctx.send(embed=success_embed(f"You founded the gang **{name}**! ⚔️ Use `gangranks` and `gangweapons` to start building it out."))

    @commands.command(name="gangapply")
    async def gangapply(self, ctx: commands.Context, *, name: str):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["gang_id"]:
            await ctx.send(embed=error_embed("You're already in a gang."))
            return
        gang = await db.get_gang_by_name(ctx.guild.id, name)
        if gang is None:
            await ctx.send(embed=error_embed("No gang with that name."))
            return
        members = await db.get_gang_member_rows(gang["gang_id"], ctx.guild.id)
        if len(members) >= config.GANG_MAX_MEMBERS:
            await ctx.send(embed=error_embed("That gang is full."))
            return
        if await db.get_user_application(gang["gang_id"], ctx.author.id, ctx.guild.id):
            await ctx.send(embed=error_embed("You've already applied to this gang."))
            return
        await db.create_gang_application(gang["gang_id"], ctx.author.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"Application sent to **{gang['name']}**. A leader or authorized rank can accept it with `gangaccept`."))

    @commands.command(name="gangapplications", aliases=["gangapps"])
    async def gangapplications(self, ctx: commands.Context):
        gang, member = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(member, "perm_manage_members"):
            await ctx.send(embed=error_embed("You don't have permission to view applications."))
            return
        apps = await db.get_gang_applications(gang["gang_id"])
        if not apps:
            await ctx.send(embed=make_embed(title="📋 Applications", description="No pending applications."))
            return
        lines = []
        for a in apps[:20]:
            applicant = ctx.guild.get_member(int(a["user_id"]))
            lines.append(f"{applicant.mention if applicant else a['user_id']}")
        e = make_embed(title=f"📋 Applications ({len(apps)})", description="\n".join(lines))
        await ctx.send(embed=e)

    @commands.command(name="gangaccept")
    async def gangaccept(self, ctx: commands.Context, member: discord.Member):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_members"):
            await ctx.send(embed=error_embed("You don't have permission to accept members."))
            return
        application = await db.get_user_application(gang["gang_id"], member.id, ctx.guild.id)
        if application is None:
            await ctx.send(embed=error_embed("That user hasn't applied to your gang."))
            return
        target_user = await db.get_user(member.id, ctx.guild.id)
        if target_user["gang_id"]:
            await ctx.send(embed=error_embed("That user is already in a gang."))
            return
        members = await db.get_gang_member_rows(gang["gang_id"], ctx.guild.id)
        if len(members) >= config.GANG_MAX_MEMBERS:
            await ctx.send(embed=error_embed("Your gang is full."))
            return
        ranks = await db.get_gang_ranks(gang["gang_id"])
        recruit_rank = min(ranks, key=lambda r: r["level"])
        await db.add_gang_member(gang["gang_id"], member.id, ctx.guild.id, recruit_rank["rank_id"])
        await db.delete_gang_application(gang["gang_id"], member.id, ctx.guild.id)
        await db.log_gang_history(gang["gang_id"], "member_joined", f"{member.display_name} joined the gang.")
        await ctx.send(embed=success_embed(f"{member.mention} has joined **{gang['name']}** as {recruit_rank['name']}."))

    @commands.command(name="gangreject")
    async def gangreject(self, ctx: commands.Context, member: discord.Member):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_members"):
            await ctx.send(embed=error_embed("You don't have permission to manage applications."))
            return
        await db.delete_gang_application(gang["gang_id"], member.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"Rejected {member.mention}'s application."))

    @commands.command(name="gangkick")
    async def gangkick(self, ctx: commands.Context, member: discord.Member):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_members"):
            await ctx.send(embed=error_embed("You don't have permission to remove members."))
            return
        if str(member.id) == gang["owner_id"]:
            await ctx.send(embed=error_embed("You can't kick the gang leader."))
            return
        target = await db.get_gang_member(gang["gang_id"], member.id, ctx.guild.id)
        if target is None:
            await ctx.send(embed=error_embed("That user isn't in your gang."))
            return
        await db.remove_gang_member(gang["gang_id"], member.id, ctx.guild.id)
        await db.log_gang_history(gang["gang_id"], "member_removed", f"{member.display_name} was removed from the gang.")
        await ctx.send(embed=success_embed(f"Removed {member.mention} from **{gang['name']}**."))

    @commands.command(name="gangleave")
    async def gangleave(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        if str(ctx.author.id) == gang["owner_id"]:
            await ctx.send(embed=error_embed(
                "You own this gang. Use `gangdisband` or `gangtransfer <member>` first."
            ))
            return
        await db.remove_gang_member(gang["gang_id"], ctx.author.id, ctx.guild.id)
        await db.log_gang_history(gang["gang_id"], "member_left", f"{ctx.author.display_name} left the gang.")
        await ctx.send(embed=success_embed(f"You left **{gang['name']}**."))

    @commands.command(name="gangdisband")
    async def gangdisband(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        if str(ctx.author.id) != gang["owner_id"]:
            await ctx.send(embed=error_embed("Only the gang leader can disband it."))
            return
        await db.disband_gang(gang["gang_id"], ctx.guild.id)
        await db.post_gang_news(ctx.guild.id, f"📰 **{gang['name']}** has disbanded.")
        await ctx.send(embed=success_embed(f"**{gang['name']}** has been disbanded."))

    @commands.command(name="gangtransfer")
    async def gangtransfer(self, ctx: commands.Context, member: discord.Member):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        if str(ctx.author.id) != gang["owner_id"]:
            await ctx.send(embed=error_embed("Only the gang leader can transfer leadership."))
            return
        target = await db.get_gang_member(gang["gang_id"], member.id, ctx.guild.id)
        if target is None:
            await ctx.send(embed=error_embed("That user isn't in your gang."))
            return
        ranks = await db.get_gang_ranks(gang["gang_id"])
        leader_rank = max(ranks, key=lambda r: r["level"])
        await db.set_member_rank(gang["gang_id"], member.id, ctx.guild.id, leader_rank["rank_id"])
        await db.transfer_gang_leadership(gang["gang_id"], member.id)
        await db.log_gang_history(gang["gang_id"], "leader_changed", f"Leadership passed to {member.display_name}.")
        await db.post_gang_news(ctx.guild.id, f"📰 **{gang['name']}** has a new leader: {member.display_name}.", gang["gang_id"])
        await ctx.send(embed=success_embed(f"{member.mention} is now the leader of **{gang['name']}**."))

    @commands.command(name="gangdescription", aliases=["gangdesc"])
    async def gangdescription(self, ctx: commands.Context, *, description: str):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        if str(ctx.author.id) != gang["owner_id"]:
            await ctx.send(embed=error_embed("Only the gang leader can edit the description."))
            return
        description = description[:300]
        await db.db().execute("UPDATE gangs SET description = ? WHERE gang_id = ?", (description, gang["gang_id"]))
        await db.db().commit()
        await ctx.send(embed=success_embed("Gang description updated."))

    # ------------------------------------------------------------------
    # RANKS
    # ------------------------------------------------------------------
    @commands.command(name="gangranks")
    async def gangranks(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        ranks = await db.get_gang_ranks(gang["gang_id"])
        e = make_embed(title=f"🎖️ {gang['name']} — Ranks")
        for r in ranks:
            perms = [PERM_LABELS[k] for k in PERM_LABELS if r[k]]
            e.add_field(
                name=f"{r['name']} (level {r['level']})",
                value=f"Salary: {fmt(r['salary'])}/wk\nPerms: {', '.join(perms) if perms else 'None'}",
                inline=False,
            )
        await ctx.send(embed=e)

    @commands.command(name="gangrankcreate")
    async def gangrankcreate(self, ctx: commands.Context, level: int, salary: int, *, name: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_ranks"):
            await ctx.send(embed=error_embed("You don't have permission to manage ranks."))
            return
        if await db.get_gang_rank_by_name(gang["gang_id"], name):
            await ctx.send(embed=error_embed("A rank with that name already exists."))
            return
        await db.create_gang_rank(gang["gang_id"], name, level, salary)
        await ctx.send(embed=success_embed(f"Created rank **{name}** (level {level}, {fmt(salary)}/wk)."))

    @commands.command(name="gangrankperm")
    async def gangrankperm(self, ctx: commands.Context, rank_name: str, permission: str, value: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_ranks"):
            await ctx.send(embed=error_embed("You don't have permission to manage ranks."))
            return
        rank = await db.get_gang_rank_by_name(gang["gang_id"], rank_name)
        if rank is None:
            await ctx.send(embed=error_embed("No rank with that name."))
            return
        col = f"perm_{permission.lower()}"
        if col not in PERM_LABELS:
            await ctx.send(embed=error_embed(f"Unknown permission. Options: {', '.join(k[5:] for k in PERM_LABELS)}"))
            return
        on = value.lower() in ("on", "true", "yes", "1")
        await db.update_gang_rank(rank["rank_id"], **{col: 1 if on else 0})
        await ctx.send(embed=success_embed(f"Set **{PERM_LABELS[col]}** to `{on}` for {rank['name']}."))

    @commands.command(name="gangranksalary")
    async def gangranksalary(self, ctx: commands.Context, rank_name: str, amount: int):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_ranks"):
            await ctx.send(embed=error_embed("You don't have permission to manage ranks."))
            return
        rank = await db.get_gang_rank_by_name(gang["gang_id"], rank_name)
        if rank is None:
            await ctx.send(embed=error_embed("No rank with that name."))
            return
        await db.update_gang_rank(rank["rank_id"], salary=max(0, amount))
        await ctx.send(embed=success_embed(f"{rank['name']} now earns {fmt(amount)}/wk."))

    @commands.command(name="gangrankdelete")
    async def gangrankdelete(self, ctx: commands.Context, *, rank_name: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_ranks"):
            await ctx.send(embed=error_embed("You don't have permission to manage ranks."))
            return
        rank = await db.get_gang_rank_by_name(gang["gang_id"], rank_name)
        if rank is None:
            await ctx.send(embed=error_embed("No rank with that name."))
            return
        if rank["name"] == "Leader":
            await ctx.send(embed=error_embed("The Leader rank can't be deleted."))
            return
        ranks = await db.get_gang_ranks(gang["gang_id"])
        fallback = min((r for r in ranks if r["rank_id"] != rank["rank_id"]), key=lambda r: r["level"])
        await db.delete_gang_rank(gang["gang_id"], rank["rank_id"], fallback["rank_id"])
        await ctx.send(embed=success_embed(f"Deleted rank **{rank['name']}**. Its members moved to {fallback['name']}."))

    @commands.command(name="gangsetrank")
    async def gangsetrank(self, ctx: commands.Context, member: discord.Member, *, rank_name: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_members"):
            await ctx.send(embed=error_embed("You don't have permission to change ranks."))
            return
        target = await db.get_gang_member(gang["gang_id"], member.id, ctx.guild.id)
        if target is None:
            await ctx.send(embed=error_embed("That user isn't in your gang."))
            return
        rank = await db.get_gang_rank_by_name(gang["gang_id"], rank_name)
        if rank is None:
            await ctx.send(embed=error_embed("No rank with that name."))
            return
        await db.set_member_rank(gang["gang_id"], member.id, ctx.guild.id, rank["rank_id"])
        await db.log_gang_history(gang["gang_id"], "member_promoted", f"{member.display_name} is now {rank['name']}.")
        await ctx.send(embed=success_embed(f"{member.mention} is now **{rank['name']}**."))

    # ------------------------------------------------------------------
    # SALARY / TREASURY
    # ------------------------------------------------------------------
    @commands.command(name="gangsetsalary")
    async def gangsetsalary(self, ctx: commands.Context, member: discord.Member, amount: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_ranks"):
            await ctx.send(embed=error_embed("You don't have permission to set salaries."))
            return
        target = await db.get_gang_member(gang["gang_id"], member.id, ctx.guild.id)
        if target is None:
            await ctx.send(embed=error_embed("That user isn't in your gang."))
            return
        if amount.lower() == "clear":
            await db.set_member_custom_salary(gang["gang_id"], member.id, ctx.guild.id, None)
            await ctx.send(embed=success_embed(f"{member.mention} now earns their rank's default salary."))
            return
        try:
            value = max(0, int(amount))
        except ValueError:
            await ctx.send(embed=error_embed("Amount must be a number, or `clear`."))
            return
        await db.set_member_custom_salary(gang["gang_id"], member.id, ctx.guild.id, value)
        await ctx.send(embed=success_embed(f"{member.mention} now earns {fmt(value)}/wk."))

    @commands.command(name="gangdeposit")
    async def gangdeposit(self, ctx: commands.Context, amount: int):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if amount <= 0 or amount > user["cash"]:
            await ctx.send(embed=error_embed("Invalid amount, or you don't have enough cash."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        await db.gang_bank_add(gang["gang_id"], amount, kind="deposit", actor_id=ctx.author.id,
                                description=f"Deposit by {ctx.author.display_name}")
        await db.adjust_member_contribution(gang["gang_id"], ctx.author.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(f"You deposited **{fmt(amount)}** into the gang bank."))

    @commands.command(name="gangwithdraw")
    async def gangwithdraw(self, ctx: commands.Context, amount: int):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_treasury_withdraw"):
            await ctx.send(embed=error_embed("You don't have permission to withdraw from the treasury."))
            return
        if amount <= 0 or amount > gang["bank"]:
            await ctx.send(embed=error_embed("Invalid amount, or the treasury doesn't have that much."))
            return
        await db.gang_bank_add(gang["gang_id"], -amount, kind="withdrawal", actor_id=ctx.author.id,
                                description=f"Withdrawal by {ctx.author.display_name}")
        await db.add_cash(ctx.author.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(f"You withdrew **{fmt(amount)}** from the gang bank."))

    @commands.command(name="gangtreasury")
    async def gangtreasury(self, ctx: commands.Context):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_treasury_view"):
            await ctx.send(embed=error_embed("You don't have permission to view the treasury."))
            return
        txns = await db.get_gang_transactions(gang["gang_id"], limit=8)
        e = make_embed(title=f"💰 {gang['name']} — Treasury", description=f"Balance: **{fmt(gang['bank'])}**")
        if txns:
            lines = []
            for t in txns:
                sign = "+" if t["amount"] >= 0 else ""
                lines.append(f"`{sign}{fmt(t['amount'])}` — {t['kind']}" + (f" ({t['description']})" if t["description"] else ""))
            e.add_field(name="Recent Activity", value="\n".join(lines), inline=False)
        await ctx.send(embed=e)

    @commands.command(name="gangpayroll")
    async def gangpayroll(self, ctx: commands.Context):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_treasury_view"):
            await ctx.send(embed=error_embed("You don't have permission to view payroll."))
            return
        members = await db.get_gang_member_rows(gang["gang_id"], ctx.guild.id)
        total = sum(db.effective_salary(m) for m in members)
        next_due = gang["last_payroll"] + config.GANG_SALARY_INTERVAL
        e = make_embed(title=f"📋 {gang['name']} — Payroll")
        e.add_field(name="Weekly Total", value=fmt(total), inline=True)
        e.add_field(name="Next Cycle", value=f"<t:{next_due}:R>", inline=True)
        for m in sorted(members, key=lambda r: -r["rank_level"])[:15]:
            member = ctx.guild.get_member(int(m["user_id"]))
            e.add_field(name=member.display_name if member else m["user_id"],
                        value=f"{m['rank_name']} — {fmt(db.effective_salary(m))}/wk", inline=True)
        await ctx.send(embed=e)

    # ------------------------------------------------------------------
    # TERRITORY
    # ------------------------------------------------------------------
    @commands.command(name="gangterritories")
    async def gangterritories(self, ctx: commands.Context):
        e = make_embed(title="🗺️ Territories")
        for t in config.GANG_TERRITORIES:
            influence = await db.get_territory_influence(t["id"], ctx.guild.id)
            if influence:
                lines = [f"{row['gang_name']}: {row['influence']:.1f}%" for row in influence[:3]]
                held = sum(row["influence"] for row in influence)
                lines.append(f"Independent: {max(0, 100 - held):.1f}%")
            else:
                lines = ["Independent: 100%"]
            e.add_field(name=f"{t['name']} ({t['type']})", value="\n".join(lines), inline=True)
        await ctx.send(embed=e)

    @commands.command(name="ganginvest")
    async def ganginvest(self, ctx: commands.Context, territory: str, amount: int):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_territory"):
            await ctx.send(embed=error_embed("You don't have permission to manage territory."))
            return
        entry = _find_territory(territory)
        if entry is None:
            names = ", ".join(t["name"] for t in config.GANG_TERRITORIES)
            await ctx.send(embed=error_embed(f"No such territory. Options: {names}"))
            return
        if amount < config.GANG_TERRITORY_INVEST_MIN or amount > gang["bank"]:
            await ctx.send(embed=error_embed(
                f"Investment must be at least {fmt(config.GANG_TERRITORY_INVEST_MIN)} and the treasury must cover it."
            ))
            return
        await db.gang_bank_add(gang["gang_id"], -amount, kind="territory_investment",
                                actor_id=ctx.author.id, description=f"Invested in {entry['name']}")
        gain = min(config.GANG_INFLUENCE_MAX_SHIFT_PER_TICK * 3, (amount / entry["contest_cost"]) * 5)
        await db.adjust_territory_influence(gang["gang_id"], entry["id"], gain)
        await db.log_gang_history(gang["gang_id"], "territory_invested", f"Invested {fmt(amount)} in {entry['name']}.")
        await ctx.send(embed=success_embed(f"Invested {fmt(amount)} in **{entry['name']}** — influence +{gain:.1f}%."))

    # ------------------------------------------------------------------
    # BUSINESSES & HQ
    # ------------------------------------------------------------------
    @commands.command(name="gangbusinesses")
    async def gangbusinesses(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        owned = await db.get_gang_businesses(gang["gang_id"])
        owned_ids = {o["business_id"] for o in owned}
        e = make_embed(title=f"🏢 {gang['name']} — Businesses")
        for b in config.GANG_BUSINESS_CATALOG:
            tag = " ✅ Owned" if b["id"] in owned_ids else ""
            e.add_field(name=b["name"] + tag, value=f"{fmt(b['price'])} • {fmt(b['weekly_income'])}/wk", inline=True)
        await ctx.send(embed=e)

    @commands.command(name="gangbuybusiness")
    async def gangbuybusiness(self, ctx: commands.Context, *, business: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_businesses"):
            await ctx.send(embed=error_embed("You don't have permission to manage businesses."))
            return
        entry = _find_business(business)
        if entry is None:
            await ctx.send(embed=error_embed("No such business."))
            return
        owned = await db.get_gang_businesses(gang["gang_id"])
        if any(o["business_id"] == entry["id"] for o in owned):
            await ctx.send(embed=error_embed("Your gang already owns that business."))
            return
        if gang["bank"] < entry["price"]:
            await ctx.send(embed=error_embed(f"The treasury needs {fmt(entry['price'])} for this."))
            return
        await db.gang_bank_add(gang["gang_id"], -entry["price"], kind="business_purchase", description=entry["name"])
        await db.buy_gang_business(gang["gang_id"], entry["id"])
        await db.log_gang_history(gang["gang_id"], "business_acquired", f"Acquired **{entry['name']}**.")
        await db.adjust_gang_reputation(gang["gang_id"], "business", 3)
        await ctx.send(embed=success_embed(f"Purchased **{entry['name']}** for {fmt(entry['price'])}."))

    @commands.command(name="gangcollect")
    async def gangcollect(self, ctx: commands.Context):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_treasury_view"):
            await ctx.send(embed=error_embed("You don't have permission to collect income."))
            return
        owned = await db.get_gang_businesses(gang["gang_id"])
        if not owned:
            await ctx.send(embed=error_embed("Your gang doesn't own any businesses."))
            return
        now = int(time.time())
        total = 0
        for o in owned:
            entry = _find_business(o["business_id"])
            if entry is None:
                continue
            elapsed = now - o["last_collect"]
            periods = min(elapsed / config.GANG_SALARY_INTERVAL, 4)
            income = int(entry["weekly_income"] * periods)
            if income > 0:
                total += income
                await db.touch_gang_business_collect(o["entry_id"])
        if total <= 0:
            await ctx.send(embed=error_embed("Nothing to collect yet."))
            return
        await db.gang_bank_add(gang["gang_id"], total, kind="business_income", description="Business income collected")
        await ctx.send(embed=success_embed(f"Collected **{fmt(total)}** in business income."))

    @commands.command(name="ganghq")
    async def ganghq(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        hq = await db.get_gang_hq(gang["gang_id"])
        e = make_embed(title=f"🏛️ {gang['name']} — Headquarters")
        if hq:
            entry = _find_hq(hq["hq_id"])
            e.description = f"**{entry['name']}**\n{entry['description']}"
        else:
            e.description = "No headquarters yet. Buy one with `gangbuyhq <name>`."
            e.add_field(name="Available", value="\n".join(f"{h['name']} — {fmt(h['price'])}" for h in config.GANG_HQ_CATALOG), inline=False)
        await ctx.send(embed=e)

    @commands.command(name="gangbuyhq")
    async def gangbuyhq(self, ctx: commands.Context, *, hq_name: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_businesses"):
            await ctx.send(embed=error_embed("You don't have permission to manage properties."))
            return
        entry = _find_hq(hq_name)
        if entry is None:
            await ctx.send(embed=error_embed("No such headquarters."))
            return
        if gang["bank"] < entry["price"]:
            await ctx.send(embed=error_embed(f"The treasury needs {fmt(entry['price'])} for this."))
            return
        await db.gang_bank_add(gang["gang_id"], -entry["price"], kind="hq_purchase", description=entry["name"])
        await db.set_gang_hq(gang["gang_id"], entry["id"])
        await db.log_gang_history(gang["gang_id"], "hq_purchased", f"Moved into **{entry['name']}**.")
        await ctx.send(embed=success_embed(f"Your gang moved into **{entry['name']}**."))

    # ------------------------------------------------------------------
    # WEAPONS SHOP & ARMY
    # ------------------------------------------------------------------
    @commands.command(name="gangweapons")
    async def gangweapons(self, ctx: commands.Context):
        e = make_embed(title="🔫 Weapons Shop", description="Bought in bulk with treasury funds and stockpiled in the armory.")
        for w in config.GANG_WEAPONS:
            stats = f"PWR {w['power']}"
            if w.get("defense"):
                stats += f" / DEF {w['defense']}"
            e.add_field(name=w["name"], value=f"{fmt(w['price'])} • {stats}", inline=True)
        await ctx.send(embed=e)

    @commands.command(name="gangbuyweapon")
    async def gangbuyweapon(self, ctx: commands.Context, quantity: int, *, weapon: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_army"):
            await ctx.send(embed=error_embed("You don't have permission to manage the armory."))
            return
        if quantity <= 0:
            await ctx.send(embed=error_embed("Quantity must be positive."))
            return
        entry = _find_weapon(weapon)
        if entry is None:
            await ctx.send(embed=error_embed("No such weapon. Check `gangweapons`."))
            return
        cost = entry["price"] * quantity
        if gang["bank"] < cost:
            await ctx.send(embed=error_embed(f"The treasury needs {fmt(cost)} for {quantity}x {entry['name']}."))
            return
        await db.gang_bank_add(gang["gang_id"], -cost, kind="weapon_purchase", description=f"{quantity}x {entry['name']}")
        await db.add_armory_weapons(gang["gang_id"], entry["id"], quantity)
        await db.log_gang_history(gang["gang_id"], "weapons_acquired", f"Bought {quantity}x {entry['name']}.")
        await ctx.send(embed=success_embed(f"Bought **{quantity}x {entry['name']}** for {fmt(cost)}."))

    @commands.command(name="gangarmory")
    async def gangarmory(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        stock = await db.get_gang_armory(gang["gang_id"])
        if not stock:
            await ctx.send(embed=error_embed("Your armory is empty. Buy gear with `gangbuyweapon`."))
            return
        lookup = {w["id"]: w for w in config.GANG_WEAPONS}
        lines = [f"{lookup[s['weapon_id']]['name']} x{s['quantity']}" for s in stock if s["weapon_id"] in lookup]
        await ctx.send(embed=make_embed(title=f"🔫 {gang['name']} — Armory", description="\n".join(lines)))

    @commands.command(name="gangenlist")
    async def gangenlist(self, ctx: commands.Context):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if gm["rank_level"] < config.GANG_ARMY_MIN_RANK_LEVEL:
            await ctx.send(embed=error_embed("You need a higher rank to enlist in the army."))
            return
        await db.set_member_soldier(gang["gang_id"], ctx.author.id, ctx.guild.id, True)
        await ctx.send(embed=success_embed(f"You enlisted in **{gang['name']}**'s army."))

    @commands.command(name="gangdischarge")
    async def gangdischarge(self, ctx: commands.Context, member: discord.Member = None):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        target = member or ctx.author
        if target.id != ctx.author.id and not self._has_perm(gm, "perm_manage_army"):
            await ctx.send(embed=error_embed("You don't have permission to discharge other members."))
            return
        await db.set_member_soldier(gang["gang_id"], target.id, ctx.guild.id, False)
        await ctx.send(embed=success_embed(f"{target.mention} was discharged from the army."))

    @commands.command(name="gangarmy")
    async def gangarmy(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        power = await db.calculate_army_power(gang["gang_id"], ctx.guild.id)
        e = make_embed(title=f"🪖 {gang['name']} — Army")
        e.add_field(name="Soldiers", value=str(power["soldiers"]), inline=True)
        e.add_field(name="Base Power", value=f"{power['base_power']:.0f}", inline=True)
        e.add_field(name="Gear Power", value=f"{power['gear_power']:.0f}", inline=True)
        e.add_field(name="Gear Defense", value=f"{power['gear_defense']:.0f}", inline=True)
        e.add_field(name="Total War Power", value=f"**{power['total_power']:.0f}**", inline=True)
        await ctx.send(embed=e)

    # ------------------------------------------------------------------
    # WARS
    # ------------------------------------------------------------------
    @commands.command(name="gangwar")
    async def gangwar(self, ctx: commands.Context, target: str, *, territory: str = None):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_army"):
            await ctx.send(embed=error_embed("You don't have permission to declare war."))
            return
        if not await db.can_declare_war(gang["gang_id"]):
            await ctx.send(embed=error_embed("Your gang is still recovering from its last war. Try again later."))
            return

        my_power_info = await db.calculate_army_power(gang["gang_id"], ctx.guild.id)
        my_power = my_power_info["total_power"]
        if my_power_info["soldiers"] == 0:
            await ctx.send(embed=error_embed("You have no soldiers enlisted. Use `gangenlist` first."))
            return

        territory_entry = _find_territory(territory) if territory else None

        if target.lower() in ("ai", "rival", "npc"):
            ai_name = random.choice(config.GANG_WAR_AI_NAMES)
            variance = random.uniform(-config.GANG_WAR_AI_POWER_VARIANCE, config.GANG_WAR_AI_POWER_VARIANCE)
            enemy_power = max(10.0, my_power * (1 + variance))
            enemy_gang = None
        else:
            enemy_gang = await db.get_gang_by_name(ctx.guild.id, target)
            if enemy_gang is None:
                await ctx.send(embed=error_embed("No gang with that name — use `gangwar ai` to fight an AI rival instead."))
                return
            if enemy_gang["gang_id"] == gang["gang_id"]:
                await ctx.send(embed=error_embed("You can't declare war on your own gang."))
                return
            enemy_info = await db.calculate_army_power(enemy_gang["gang_id"], ctx.guild.id)
            enemy_power = enemy_info["total_power"]
            ai_name = None

        my_roll = my_power * (1 + random.uniform(-config.GANG_WAR_RANDOMNESS, config.GANG_WAR_RANDOMNESS))
        enemy_roll = enemy_power * (1 + random.uniform(-config.GANG_WAR_RANDOMNESS, config.GANG_WAR_RANDOMNESS))
        i_won = my_roll >= enemy_roll

        cash_transfer = 0
        if i_won:
            await db.adjust_gang_reputation(gang["gang_id"], "rival", config.GANG_WAR_REP_WIN)
            await db.adjust_gang_stability(gang["gang_id"], -max(1, config.GANG_WAR_STABILITY_LOSS // 2))
            if enemy_gang:
                cash_transfer = min(config.GANG_WAR_MAX_STAKES, int(enemy_gang["bank"] * config.GANG_WAR_STAKES_PCT))
                if cash_transfer > 0:
                    await db.gang_bank_add(enemy_gang["gang_id"], -cash_transfer, kind="war_reparations", description=f"Lost to {gang['name']}")
                    await db.gang_bank_add(gang["gang_id"], cash_transfer, kind="war_spoils", description=f"Won against {enemy_gang['name']}")
                await db.adjust_gang_reputation(enemy_gang["gang_id"], "rival", config.GANG_WAR_REP_LOSS)
                await db.adjust_gang_stability(enemy_gang["gang_id"], -config.GANG_WAR_STABILITY_LOSS)
                await db.injure_soldiers(enemy_gang["gang_id"], ctx.guild.id, config.GANG_WAR_INJURY_TIME)
                if territory_entry:
                    await db.adjust_territory_influence(gang["gang_id"], territory_entry["id"], config.GANG_WAR_TERRITORY_SHIFT)
                    await db.adjust_territory_influence(enemy_gang["gang_id"], territory_entry["id"], -config.GANG_WAR_TERRITORY_SHIFT)
                await db.log_gang_history(enemy_gang["gang_id"], "war_lost", f"Lost a war against {gang['name']}.")
            await db.log_gang_history(gang["gang_id"], "war_won", f"Won a war against {enemy_gang['name'] if enemy_gang else ai_name}.")
        else:
            await db.adjust_gang_reputation(gang["gang_id"], "rival", config.GANG_WAR_REP_LOSS)
            await db.adjust_gang_stability(gang["gang_id"], -config.GANG_WAR_STABILITY_LOSS)
            await db.injure_soldiers(gang["gang_id"], ctx.guild.id, config.GANG_WAR_INJURY_TIME)
            if enemy_gang:
                await db.adjust_gang_reputation(enemy_gang["gang_id"], "rival", config.GANG_WAR_REP_WIN)
                cash_transfer = min(config.GANG_WAR_MAX_STAKES, int(gang["bank"] * config.GANG_WAR_STAKES_PCT))
                if cash_transfer > 0:
                    await db.gang_bank_add(gang["gang_id"], -cash_transfer, kind="war_reparations", description=f"Lost to {enemy_gang['name']}")
                    await db.gang_bank_add(enemy_gang["gang_id"], cash_transfer, kind="war_spoils", description=f"Won against {gang['name']}")
                if territory_entry:
                    await db.adjust_territory_influence(enemy_gang["gang_id"], territory_entry["id"], config.GANG_WAR_TERRITORY_SHIFT)
                    await db.adjust_territory_influence(gang["gang_id"], territory_entry["id"], -config.GANG_WAR_TERRITORY_SHIFT)
                await db.log_gang_history(enemy_gang["gang_id"], "war_won", f"Won a war against {gang['name']}.")
            await db.log_gang_history(gang["gang_id"], "war_lost", f"Lost a war against {enemy_gang['name'] if enemy_gang else ai_name}.")

        await db.record_war(
            ctx.guild.id, gang["gang_id"], enemy_gang["gang_id"] if enemy_gang else None, ai_name,
            territory_entry["id"] if territory_entry else None,
            my_roll, enemy_roll, "a" if i_won else "b", cash_transfer,
        )

        enemy_label = enemy_gang["name"] if enemy_gang else ai_name
        result_line = f"**{gang['name']}** {'won against' if i_won else 'lost to'} **{enemy_label}**!"
        await db.post_gang_news(ctx.guild.id, f"📰 {result_line}", gang["gang_id"])

        e = make_embed(title="⚔️ War Report", description=result_line)
        e.add_field(name=gang["name"], value=f"Power: {my_roll:.0f}", inline=True)
        e.add_field(name=enemy_label, value=f"Power: {enemy_roll:.0f}", inline=True)
        if cash_transfer:
            e.add_field(name="Reparations", value=fmt(cash_transfer), inline=True)
        if territory_entry:
            e.add_field(name="Territory", value=f"{territory_entry['name']} influence shifted", inline=True)
        await ctx.send(embed=e)

    @commands.command(name="gangwars")
    async def gangwars(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        wars = await db.get_gang_wars(gang["gang_id"])
        if not wars:
            await ctx.send(embed=error_embed("No war history yet."))
            return
        lines = []
        for w in wars:
            if w["gang_id_a"] == gang["gang_id"]:
                won = w["winner"] == "a"
                opp = w["ai_name"]
                if w["gang_id_b"]:
                    opp_gang = await db.get_gang(w["gang_id_b"])
                    opp = opp_gang["name"] if opp_gang else "Unknown"
            else:
                won = w["winner"] == "b"
                opp_gang = await db.get_gang(w["gang_id_a"])
                opp = opp_gang["name"] if opp_gang else "Unknown"
            lines.append(f"{'✅ Won' if won else '❌ Lost'} vs **{opp}** — <t:{w['declared_at']}:R>")
        await ctx.send(embed=make_embed(title=f"⚔️ {gang['name']} — War History", description="\n".join(lines[:10])))

    # ------------------------------------------------------------------
    # DIPLOMACY
    # ------------------------------------------------------------------
    @commands.command(name="gangdiplomacy")
    async def gangdiplomacy(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        relations = await db.get_all_diplomacy(gang["gang_id"])
        if not relations:
            await ctx.send(embed=error_embed("No diplomatic relationships yet."))
            return
        lines = []
        for r in relations:
            other_id = r["gang_id_b"] if r["gang_id_a"] == gang["gang_id"] else r["gang_id_a"]
            other = await db.get_gang(other_id)
            if other is None:
                continue
            lines.append(f"**{other['name']}** — {r['relationship']} (trust {r['trust']}/100)")
        await ctx.send(embed=make_embed(title=f"🤝 {gang['name']} — Diplomacy", description="\n".join(lines) or "None"))

    @commands.command(name="gangpropose")
    async def gangpropose(self, ctx: commands.Context, target: str, kind: str, *, terms: str = None):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_diplomacy"):
            await ctx.send(embed=error_embed("You don't have permission to manage diplomacy."))
            return
        kind = kind.lower()
        if kind not in config.GANG_AGREEMENT_KINDS:
            await ctx.send(embed=error_embed(f"Invalid kind. Options: {', '.join(config.GANG_AGREEMENT_KINDS)}"))
            return
        enemy = await db.get_gang_by_name(ctx.guild.id, target)
        if enemy is None or enemy["gang_id"] == gang["gang_id"]:
            await ctx.send(embed=error_embed("No such gang."))
            return
        agreement_id = await db.create_agreement(gang["gang_id"], enemy["gang_id"], kind, terms, 0, gang["gang_id"])
        await ctx.send(embed=success_embed(f"Proposed **{kind}** to **{enemy['name']}** (agreement #{agreement_id}). They can accept with `gangagreementaccept {agreement_id}`."))

    @commands.command(name="gangagreements")
    async def gangagreements(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        agreements = await db.get_gang_agreements(gang["gang_id"])
        if not agreements:
            await ctx.send(embed=error_embed("No agreements on record."))
            return
        lines = []
        for a in agreements[:10]:
            other_id = a["gang_id_b"] if a["gang_id_a"] == gang["gang_id"] else a["gang_id_a"]
            other = await db.get_gang(other_id)
            lines.append(f"#{a['agreement_id']} {a['kind']} with **{other['name'] if other else 'Unknown'}** — {a['status']}")
        await ctx.send(embed=make_embed(title=f"📜 {gang['name']} — Agreements", description="\n".join(lines)))

    @commands.command(name="gangagreementaccept")
    async def gangagreementaccept(self, ctx: commands.Context, agreement_id: int):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_diplomacy"):
            await ctx.send(embed=error_embed("You don't have permission to manage diplomacy."))
            return
        agreement = await db.get_agreement(agreement_id)
        if agreement is None or gang["gang_id"] not in (agreement["gang_id_a"], agreement["gang_id_b"]):
            await ctx.send(embed=error_embed("No such agreement for your gang."))
            return
        if agreement["proposed_by_gang"] == gang["gang_id"]:
            await ctx.send(embed=error_embed("You can't accept your own proposal."))
            return
        await db.update_agreement_status(agreement_id, "active")
        relation_map = {
            "alliance": "Allied", "non_aggression": "Non-Aggression", "peace": "Friendly",
            "mutual_support": "Allied", "business_partnership": "Friendly", "territory": "Non-Aggression",
        }
        await db.set_diplomacy(agreement["gang_id_a"], agreement["gang_id_b"],
                                relationship=relation_map.get(agreement["kind"], "Friendly"),
                                trust_delta=config.GANG_TRUST_HONOR_BONUS)
        await db.log_gang_history(gang["gang_id"], "agreement_accepted", f"Accepted a {agreement['kind']} agreement.")
        await ctx.send(embed=success_embed("Agreement accepted."))

    @commands.command(name="gangagreementreject")
    async def gangagreementreject(self, ctx: commands.Context, agreement_id: int):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_diplomacy"):
            await ctx.send(embed=error_embed("You don't have permission to manage diplomacy."))
            return
        agreement = await db.get_agreement(agreement_id)
        if agreement is None or gang["gang_id"] not in (agreement["gang_id_a"], agreement["gang_id_b"]):
            await ctx.send(embed=error_embed("No such agreement for your gang."))
            return
        await db.update_agreement_status(agreement_id, "rejected")
        await ctx.send(embed=success_embed("Agreement rejected."))

    @commands.command(name="gangrival")
    async def gangrival(self, ctx: commands.Context, *, target: str):
        gang, gm = await self._member_and_gang(ctx)
        if gang is None:
            return
        if not self._has_perm(gm, "perm_manage_diplomacy"):
            await ctx.send(embed=error_embed("You don't have permission to manage diplomacy."))
            return
        enemy = await db.get_gang_by_name(ctx.guild.id, target)
        if enemy is None or enemy["gang_id"] == gang["gang_id"]:
            await ctx.send(embed=error_embed("No such gang."))
            return
        await db.set_diplomacy(gang["gang_id"], enemy["gang_id"], relationship="Rival",
                                trust_delta=-config.GANG_TRUST_BREAK_PENALTY)
        await db.log_gang_history(gang["gang_id"], "rivalry_declared", f"Declared **{enemy['name']}** a rival.")
        await db.post_gang_news(ctx.guild.id, f"📰 **{gang['name']}** has declared **{enemy['name']}** a rival.", gang["gang_id"])
        await ctx.send(embed=success_embed(f"**{enemy['name']}** is now a rival."))

    # ------------------------------------------------------------------
    # FACTIONS
    # ------------------------------------------------------------------
    @commands.command(name="gangfactions")
    async def gangfactions(self, ctx: commands.Context):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        factions = await db.get_gang_factions(gang["gang_id"])
        if not factions:
            await ctx.send(embed=error_embed("No factions have formed. Use `gangfactioncreate <name>` to start one."))
            return
        members = await db.get_gang_member_rows(gang["gang_id"], ctx.guild.id)
        total = max(1, len(members))
        e = make_embed(title=f"🧭 {gang['name']} — Factions")
        for f in factions:
            fm = await db.get_faction_members(f["faction_id"])
            share = (len(fm) / total) * 100
            e.add_field(name=f"{f['name']} ({f['status']})", value=f"{len(fm)} members ({share:.0f}%)\nTension: {f['tension']}/100", inline=True)
        await ctx.send(embed=e)

    @commands.command(name="gangfactioncreate")
    async def gangfactioncreate(self, ctx: commands.Context, *, name: str):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        faction_id = await db.create_faction(gang["gang_id"], name[:32])
        await db.add_faction_member(faction_id, ctx.author.id, ctx.guild.id)
        await db.log_gang_history(gang["gang_id"], "faction_created", f"A new faction, **{name}**, has formed.")
        await ctx.send(embed=success_embed(f"Faction **{name}** created. Others can join with `gangfactionjoin {name}`."))

    @commands.command(name="gangfactionjoin")
    async def gangfactionjoin(self, ctx: commands.Context, *, name: str):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        factions = await db.get_gang_factions(gang["gang_id"])
        faction = next((f for f in factions if f["name"].lower() == name.lower()), None)
        if faction is None:
            await ctx.send(embed=error_embed("No faction with that name."))
            return
        await db.add_faction_member(faction["faction_id"], ctx.author.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"You joined **{faction['name']}**."))

    @commands.command(name="gangfactionleave")
    async def gangfactionleave(self, ctx: commands.Context, *, name: str):
        gang, _ = await self._member_and_gang(ctx)
        if gang is None:
            return
        factions = await db.get_gang_factions(gang["gang_id"])
        faction = next((f for f in factions if f["name"].lower() == name.lower()), None)
        if faction is None:
            await ctx.send(embed=error_embed("No faction with that name."))
            return
        await db.remove_faction_member(faction["faction_id"], ctx.author.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"You left **{faction['name']}**."))

    # ------------------------------------------------------------------
    # HISTORY & NEWS
    # ------------------------------------------------------------------
    @commands.command(name="ganghistory")
    async def ganghistory(self, ctx: commands.Context, *, name: str = None):
        gang = await self._resolve_gang(ctx, name)
        if gang is None:
            return
        events = await db.get_gang_history(gang["gang_id"], limit=12)
        if not events:
            await ctx.send(embed=error_embed("No recorded history yet."))
            return
        lines = [f"<t:{e['created_at']}:d> — {e['description']}" for e in events]
        await ctx.send(embed=make_embed(title=f"📜 {gang['name']} — History", description="\n".join(lines)))

    @commands.command(name="gangnews")
    async def gangnews(self, ctx: commands.Context):
        news = await db.get_gang_news(ctx.guild.id, limit=8)
        if not news:
            await ctx.send(embed=error_embed("No gang news yet."))
            return
        lines = [f"<t:{n['created_at']}:R> {n['content']}" for n in news]
        await ctx.send(embed=make_embed(title="📰 Gang News", description="\n\n".join(lines)))


async def setup(bot: commands.Bot):
    await bot.add_cog(Gangs(bot))
