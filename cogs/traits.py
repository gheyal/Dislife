import time
import random
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, cooldown_remaining, human_time


class Traits(commands.Cog):
    """Personal traits that give small, permanent bonuses (and quirks)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="traits")
    async def traits(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        owned = await db.get_user_traits(member.id, ctx.guild.id)
        lines = []
        for t in config.TRAITS:
            owned_mark = "✅" if t["name"] in owned else "▫️"
            lines.append(f"{owned_mark} **{t['name']}** — {t['description']} ({t['display']})")
        e = make_embed(
            title=f"🎭 {member.display_name}'s Traits ({len(owned)}/{config.MAX_TRAITS})",
            description="\n".join(lines),
        )
        e.set_footer(text=f"Roll a new one with: d traitroll  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="traitroll", aliases=["rolltrait"])
    async def traitroll(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        owned = await db.get_user_traits(ctx.author.id, ctx.guild.id)
        if len(owned) >= config.MAX_TRAITS:
            await ctx.send(embed=error_embed(f"You already have the max of **{config.MAX_TRAITS}** traits."))
            return
        remaining = cooldown_remaining(user["last_trait_roll"], config.TRAIT_ROLL_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You can roll again in **{human_time(remaining)}**."))
            return
        if user["cash"] < config.TRAIT_ROLL_COST:
            await ctx.send(embed=error_embed(
                f"Rolling a trait costs {fmt(config.TRAIT_ROLL_COST)}, you have {fmt(user['cash'])}."
            ))
            return

        available = [t for t in config.TRAITS if t["name"] not in owned]
        if not available:
            await ctx.send(embed=error_embed("You already have every trait!"))
            return
        chosen = random.choice(available)
        await db.add_cash(ctx.author.id, ctx.guild.id, -config.TRAIT_ROLL_COST)
        await db.add_trait(ctx.author.id, ctx.guild.id, chosen["name"])
        await db.update_user(ctx.author.id, ctx.guild.id, last_trait_roll=int(time.time()))
        await ctx.send(embed=success_embed(
            f"🎲 You rolled **{chosen['name']}**! {chosen['description']}\nEffect: {chosen['display']}",
            title="🎭 New Trait Acquired",
        ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Traits(bot))
