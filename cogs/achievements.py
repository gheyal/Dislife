import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, fmt


async def _meets(achievement_id: str, user, guild_id: int, user_id: int) -> bool:
    if achievement_id == "first_job":
        employee = await db.corp_get_employee_by_user(user_id, guild_id)
        return employee is not None or user["job_level"] > 1
    if achievement_id == "net_worth_100k":
        return await db.net_worth(user_id, guild_id) >= 100_000
    if achievement_id == "net_worth_1m":
        return await db.net_worth(user_id, guild_id) >= 1_000_000
    if achievement_id == "property_owner":
        return len(await db.get_user_properties(user_id, guild_id)) > 0
    if achievement_id == "vehicle_owner":
        return len(await db.get_user_vehicles(user_id, guild_id)) > 0
    if achievement_id == "business_owner":
        return len(await db.corp_owned_by(user_id, guild_id)) > 0
    if achievement_id == "job_level_10":
        return user["job_level"] >= 10
    if achievement_id == "gang_member":
        return user["gang_id"] is not None
    if achievement_id == "crypto_trader":
        return len(await db.get_user_crypto(user_id, guild_id)) > 0
    if achievement_id == "educated":
        return user["education_level"] > 0
    if achievement_id == "trait_collector":
        return len(await db.get_user_traits(user_id, guild_id)) >= 3
    if achievement_id == "investor":
        return len(await db.corp_shares_held_by(user_id, guild_id)) > 0
    return False


class Achievements(commands.Cog):
    """Track milestones and claim one-time cash rewards."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="achievements", aliases=["achievement"])
    async def achievements(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        is_self = member.id == ctx.author.id
        user = await db.get_user(member.id, ctx.guild.id)
        claimed = await db.get_claimed_achievements(member.id, ctx.guild.id)

        newly_claimed = []
        lines = []
        for a in config.ACHIEVEMENTS:
            already = a["id"] in claimed
            if not already and is_self:
                if await _meets(a["id"], user, ctx.guild.id, ctx.author.id):
                    await db.claim_achievement(ctx.author.id, ctx.guild.id, a["id"])
                    await db.add_cash(ctx.author.id, ctx.guild.id, a["reward"])
                    newly_claimed.append(a)
                    already = True
            mark = "✅" if already else "🔒"
            lines.append(f"{mark} **{a['name']}** — {a['description']} (reward: {fmt(a['reward'])})")

        e = make_embed(title=f"🏆 {member.display_name}'s Achievements", description="\n".join(lines))
        if newly_claimed:
            reward_total = sum(a["reward"] for a in newly_claimed)
            names = ", ".join(a["name"] for a in newly_claimed)
            e.add_field(name="🎉 Newly unlocked!", value=f"{names} — {fmt(reward_total)} awarded", inline=False)
        await ctx.send(embed=e)


async def setup(bot: commands.Bot):
    await bot.add_cog(Achievements(bot))
