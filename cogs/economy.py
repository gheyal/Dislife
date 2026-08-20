import random
import time
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time, fmt

# --- New feature tuning (local defaults so this works even if config.py
# hasn't been updated yet; move these into config.py if you'd like them
# to be configurable per-server). ---
BEG_COOLDOWN = 60 * 30            # 30 minutes
BEG_MIN, BEG_MAX = 20, 250


class Economy(commands.Cog):
    """Core economy: balance, daily rewards, net worth, and begging.
    (Note: robbing lives in cogs/fun.py alongside crime/jail/bail.)"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="balance", aliases=["bal", "wallet"])
    async def balance(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.get_user(member.id, ctx.guild.id)
        e = make_embed(title=f"💰 {member.display_name}'s Balance")
        e.add_field(name="Cash", value=fmt(user["cash"]), inline=True)
        e.add_field(name="Bank", value=f"{fmt(user['bank'])} / {fmt(user['bank_capacity'])}", inline=True)
        e.add_field(name="Net Worth", value=fmt(await db.net_worth(member.id, ctx.guild.id)), inline=True)
        e.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=e)

    @commands.command(name="daily")
    async def daily(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        remaining = cooldown_remaining(user["last_daily"], config.COOLDOWN_DAILY)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You already claimed your daily reward. Come back in **{human_time(remaining)}**."))
            return

        now = int(time.time())
        # Keep the streak alive if they claimed within the grace window; otherwise it resets.
        if user["last_daily"] and (now - user["last_daily"]) <= config.DAILY_STREAK_GRACE:
            streak = user["daily_streak"] + 1
        else:
            streak = 1

        reward = config.DAILY_REWARD + config.DAILY_STREAK_BONUS * (streak - 1)

        await db.add_cash(ctx.author.id, ctx.guild.id, reward)
        await db.update_user(ctx.author.id, ctx.guild.id, last_daily=now, daily_streak=streak)

        desc = f"You claimed your daily reward of **{fmt(reward)}**! 🎁\n🔥 Streak: **{streak}** day{'s' if streak != 1 else ''}"
        if streak > 1:
            desc += f" (+{fmt(config.DAILY_STREAK_BONUS * (streak - 1))} streak bonus)"
        await ctx.send(embed=success_embed(desc))

    @commands.command(name="give", aliases=["pay"])
    async def give(self, ctx: commands.Context, member: discord.Member, amount: int):
        if member.bot or member.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't send money to that user."))
            return
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        sender = await db.get_user(ctx.author.id, ctx.guild.id)
        if sender["cash"] < amount:
            await ctx.send(embed=error_embed(f"You don't have enough cash. Your cash: {fmt(sender['cash'])}"))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        await db.add_cash(member.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(f"{ctx.author.mention} sent **{fmt(amount)}** to {member.mention}!"))

    @commands.command(name="networth", aliases=["nw"])
    async def networth(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        total = await db.net_worth(member.id, ctx.guild.id)
        await ctx.send(embed=make_embed(
            title=f"📊 {member.display_name}'s Net Worth",
            description=f"Total value across cash, bank, properties, vehicles, and corporate equity:\n\n**{fmt(total)}**",
        ))

    @commands.command(name="beg")
    async def beg(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        remaining = cooldown_remaining(user.get("last_beg", 0), BEG_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"No one's in a giving mood right now. Try again in **{human_time(remaining)}**."))
            return

        amount = random.randint(BEG_MIN, BEG_MAX)
        lines = [
            "A stranger takes pity on you and hands over {amt}.",
            "You beg on the street corner and scrape together {amt}.",
            "Someone tosses you {amt} just to make you stop asking.",
            "You find {amt} in loose change while begging outside a store.",
        ]
        desc = random.choice(lines).format(amt=f"**{fmt(amount)}**")

        await db.add_cash(ctx.author.id, ctx.guild.id, amount)
        await db.update_user(ctx.author.id, ctx.guild.id, last_beg=int(time.time()))
        await ctx.send(embed=success_embed(f"🙏 {desc}"))


async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))
