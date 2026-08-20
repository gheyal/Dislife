import time
import random
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, cooldown_remaining, human_time, jail_remaining


def hustle_by_name(name: str):
    return next((h for h in config.SIDE_HUSTLES if h["name"].lower() == name.lower()), None)


class SideHustles(commands.Cog):
    """Quick gigs for extra cash between job shifts."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="hustles")
    async def hustles(self, ctx: commands.Context):
        lines = [
            f"**{h['name']}** — {fmt(h['min_pay'])}-{fmt(h['max_pay'])} "
            f"({int(h['fail_chance']*100)}% chance of a no-show)"
            for h in config.SIDE_HUSTLES
        ]
        e = make_embed(title="🧰 Side Hustles", description="\n".join(lines))
        e.set_footer(text=f"Run one with: d hustle <name> (or just d hustle for random)  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="hustle")
    async def hustle(self, ctx: commands.Context, *, name: str = None):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        jail_left = jail_remaining(user["jail_until"])
        if jail_left > 0:
            await ctx.send(embed=error_embed(f"🔒 You're in jail. You're free in **{human_time(jail_left)}**."))
            return
        remaining = cooldown_remaining(user["last_sidehustle"], config.SIDE_HUSTLE_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(
                f"You're still winding down from your last gig. Try again in **{human_time(remaining)}**."
            ))
            return

        hustle = hustle_by_name(name) if name else random.choice(config.SIDE_HUSTLES)
        if hustle is None:
            await ctx.send(embed=error_embed("That's not a side hustle. Check `hustles`."))
            return

        await db.update_user(ctx.author.id, ctx.guild.id, last_sidehustle=int(time.time()))
        if random.random() < hustle["fail_chance"]:
            await ctx.send(embed=error_embed(f"😕 No luck with **{hustle['name']}** this time — no gigs came through."))
            return
        pay = random.randint(hustle["min_pay"], hustle["max_pay"])
        await db.add_cash(ctx.author.id, ctx.guild.id, pay)
        await ctx.send(embed=success_embed(f"You picked up a **{hustle['name']}** gig and earned **{fmt(pay)}**!"))


async def setup(bot: commands.Bot):
    await bot.add_cog(SideHustles(bot))
