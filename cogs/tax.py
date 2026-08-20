"""
DisLife - Tax & legal consequences cog
Net worth is reassessed once a day (config.TAX_ASSESSMENT_INTERVAL) using a
progressive bracket system (config.TAX_BRACKETS) — the richer you are, the
higher the rate on the tax that gets assessed. You then have a grace period
(config.TAX_GRACE_PERIOD) to pay it off with `paytax` before a background
sweep treats it as evasion: a fine plus jail time, reusing the existing
jail/bail system as the "legal consequences".
"""

import time
import discord
from discord.ext import commands, tasks

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, human_time, jail_remaining


class Tax(commands.Cog):
    """Wealth tax, assessed automatically and enforced with real consequences."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._evasion_sweep.start()

    def cog_unload(self):
        self._evasion_sweep.cancel()

    @tasks.loop(minutes=15)
    async def _evasion_sweep(self):
        """Periodically checks every known user for overdue unpaid tax and applies
        legal consequences. Runs independently of anyone using a command."""
        try:
            rows = await db.db().execute(
                "SELECT user_id, guild_id FROM users WHERE tax_owed > 0 AND tax_due_at > 0 AND tax_due_at < ?",
                (int(time.time()),),
            )
            overdue = await rows.fetchall()
            for row in overdue:
                # guild_id is the shared "global" economy key now, not a real
                # guild snowflake — pass it through as-is rather than int()'ing it.
                await db.apply_tax_evasion_penalty(int(row["user_id"]), row["guild_id"])
        except Exception:
            pass  # never let a background hiccup take the bot down

    @_evasion_sweep.before_loop
    async def _before_sweep(self):
        await self.bot.wait_until_ready()

    @commands.command(name="tax", aliases=["taxes"])
    async def tax(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.assess_tax_if_due(member.id, ctx.guild.id)
        net_worth_value = await db.net_worth(member.id, ctx.guild.id)
        rate = db.tax_rate_for_net_worth(net_worth_value)

        desc_lines = [
            f"Net worth: **{fmt(net_worth_value)}**",
            f"Current bracket rate: **{rate * 100:.0f}%**",
            f"Tax owed: **{fmt(user['tax_owed'])}**",
        ]
        if user["tax_owed"] > 0 and user["tax_due_at"] > 0:
            remaining = user["tax_due_at"] - int(time.time())
            if remaining > 0:
                desc_lines.append(f"Pay within **{human_time(remaining)}** or face legal consequences.")
            else:
                desc_lines.append("⚠️ Overdue — legal consequences may apply at any time.")
        if member.id == ctx.author.id and user["tax_owed"] > 0:
            desc_lines.append(f"\nUse `{ctx.prefix}paytax` to settle up.")

        await ctx.send(embed=make_embed(title=f"🧾 {member.display_name}'s Tax Status", description="\n".join(desc_lines)))

    @commands.command(name="paytax")
    async def paytax(self, ctx: commands.Context, amount: str = "all"):
        user = await db.assess_tax_if_due(ctx.author.id, ctx.guild.id)
        if user["tax_owed"] <= 0:
            await ctx.send(embed=error_embed("You don't owe any tax right now."))
            return

        if amount.lower() == "all":
            pay_amount = min(user["tax_owed"], user["cash"])
        else:
            try:
                pay_amount = int(amount.replace(",", ""))
            except ValueError:
                await ctx.send(embed=error_embed("Enter a valid amount, or `all`."))
                return
            pay_amount = min(pay_amount, user["tax_owed"])

        if pay_amount <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`."))
            return
        if pay_amount > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -pay_amount)
        remaining_owed = await db.pay_tax(ctx.author.id, ctx.guild.id, pay_amount)

        if remaining_owed == 0:
            await ctx.send(embed=success_embed(f"Paid **{fmt(pay_amount)}** in tax. You're all settled up. ✅"))
        else:
            await ctx.send(embed=success_embed(
                f"Paid **{fmt(pay_amount)}** in tax. Remaining balance: **{fmt(remaining_owed)}**."
            ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Tax(bot))
