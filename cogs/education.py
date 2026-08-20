import time
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, human_time


def tier_by_level(level: int):
    return next((t for t in config.EDUCATION if t["level"] == level), None)


def tier_by_name(name: str):
    return next((t for t in config.EDUCATION if t["name"].lower() == name.lower()), None)


class Education(commands.Cog):
    """Earn degrees over time to unlock higher-paying, prestige jobs."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="education", aliases=["degrees"])
    async def education(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.get_user(member.id, ctx.guild.id)
        current = tier_by_level(user["education_level"])
        now = int(time.time())

        desc = f"Current: **{current['name'] if current else 'No degree yet'}**\n"
        if user["studying_tier"] and user["studying_until"] > now:
            tier = tier_by_level(user["studying_tier"])
            desc += f"📖 Studying for **{tier['name']}** — done in **{human_time(user['studying_until'] - now)}** (`graduate` when ready)\n"
        elif user["studying_tier"] and user["studying_until"] <= now:
            desc += "🎓 Your studies are complete — run `graduate` to finalize!\n"

        desc += "\n**Available tiers:**\n"
        for t in config.EDUCATION:
            mark = "✅" if user["education_level"] >= t["level"] else "🔒"
            desc += f"{mark} **{t['name']}** — {fmt(t['cost'])}, {human_time(t['duration'])} of study\n"

        e = make_embed(title=f"🎓 {member.display_name}'s Education", description=desc)
        e.set_footer(text=f"Enroll with: d enroll <degree name>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="enroll")
    async def enroll(self, ctx: commands.Context, *, tier_name: str):
        tier = tier_by_name(tier_name)
        if tier is None:
            await ctx.send(embed=error_embed("Unknown degree. Check `education` for the list."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        now = int(time.time())
        if user["studying_tier"] and user["studying_until"] > now:
            await ctx.send(embed=error_embed("You're already enrolled in something. Finish that first (`graduate`)."))
            return
        if user["education_level"] >= tier["level"]:
            await ctx.send(embed=error_embed("You already have that degree (or a higher one)."))
            return
        if tier["level"] - user["education_level"] > 1:
            prereq = tier_by_level(tier["level"] - 1)
            await ctx.send(embed=error_embed(f"You need **{prereq['name']}** first."))
            return
        if user["cash"] < tier["cost"]:
            await ctx.send(embed=error_embed(f"{tier['name']} costs {fmt(tier['cost'])}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -tier["cost"])
        await db.enroll_education(ctx.author.id, ctx.guild.id, tier["level"], tier["duration"])
        await ctx.send(embed=success_embed(
            f"Enrolled in **{tier['name']}**! Come back in **{human_time(tier['duration'])}** and run `graduate`."
        ))

    @commands.command(name="graduate")
    async def graduate(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        now = int(time.time())
        if not user["studying_tier"]:
            await ctx.send(embed=error_embed("You're not enrolled in anything. Check `education`."))
            return
        if user["studying_until"] > now:
            await ctx.send(embed=error_embed(f"Not done yet — **{human_time(user['studying_until'] - now)}** left."))
            return
        tier = tier_by_level(user["studying_tier"])
        await db.graduate_education(ctx.author.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"🎓 Congratulations, you earned your **{tier['name']}**!"))


async def setup(bot: commands.Bot):
    await bot.add_cog(Education(bot))
