import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time


class Reputation(commands.Cog):
    """Vouch for other players and track community standing."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="reputation", aliases=["rep"])
    async def reputation(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.get_user(member.id, ctx.guild.id)
        tier = db.reputation_tier(user["reputation"])
        e = make_embed(
            title=f"⭐ {member.display_name}'s Reputation",
            description=f"**{user['reputation']}** reputation — *{tier}*",
        )
        e.set_footer(text=f"Give reputation with: d giverep @user  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="giverep", aliases=["vouch"])
    async def giverep(self, ctx: commands.Context, member: discord.Member):
        if member.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't give yourself reputation."))
            return
        if member.bot:
            await ctx.send(embed=error_embed("You can't give reputation to a bot."))
            return
        giver = await db.get_user(ctx.author.id, ctx.guild.id)
        remaining = cooldown_remaining(giver["last_rep_given"], config.REPUTATION_GIVE_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You can give reputation again in **{human_time(remaining)}**."))
            return
        new_rep = await db.give_reputation(ctx.author.id, member.id, ctx.guild.id, config.REPUTATION_GIVE_AMOUNT)
        await ctx.send(embed=success_embed(
            f"You gave **{member.display_name}** +{config.REPUTATION_GIVE_AMOUNT} reputation! "
            f"They're now at **{new_rep}** (*{db.reputation_tier(new_rep)}*)."
        ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Reputation(bot))
