import time
import random
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, cooldown_remaining, human_time, jail_remaining


def lawyer_by_name(name: str):
    return next((l for l in config.LAWYERS if l["name"].lower() == name.lower()), None)


class Lawyers(commands.Cog):
    """Hire a lawyer to fight jail time or negotiate down your tax bill."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="lawyers")
    async def lawyers(self, ctx: commands.Context):
        lines = [
            f"**{l['name']}** — {fmt(l['cost'])} • {int(l['jail_success_chance']*100)}% chance to beat jail time • "
            f"cuts tax bills by {int(l['tax_reduction_pct']*100)}%"
            for l in config.LAWYERS
        ]
        e = make_embed(title="⚖️ Lawyers For Hire", description="\n".join(lines))
        e.set_footer(text=f"Hire one with: d hirelawyer <name>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="hirelawyer")
    async def hirelawyer(self, ctx: commands.Context, *, name: str):
        lawyer = lawyer_by_name(name)
        if lawyer is None:
            await ctx.send(embed=error_embed("Unknown lawyer. Check `lawyers`."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        remaining = cooldown_remaining(user["last_lawyer"], config.LAWYER_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"Your last lawyer needs a break. Try again in **{human_time(remaining)}**."))
            return

        jail_left = jail_remaining(user["jail_until"])
        if jail_left == 0 and user["tax_owed"] == 0:
            await ctx.send(embed=error_embed("You're not in jail and owe no tax — nothing for a lawyer to help with right now."))
            return
        if user["cash"] < lawyer["cost"]:
            await ctx.send(embed=error_embed(f"{lawyer['name']} costs {fmt(lawyer['cost'])}, you have {fmt(user['cash'])}."))
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -lawyer["cost"])
        await db.update_user(ctx.author.id, ctx.guild.id, last_lawyer=int(time.time()))

        if jail_left > 0:
            traits = await db.get_user_traits(ctx.author.id, ctx.guild.id)
            chance = min(0.98, lawyer["jail_success_chance"] + db.trait_modifier(traits, "lawyer_success_pct"))
            if random.random() < chance:
                await db.set_jail(ctx.author.id, ctx.guild.id, 0)
                await ctx.send(embed=success_embed(f"🎉 **{lawyer['name']}** got you released early!", title="⚖️ Case Won"))
            else:
                await ctx.send(embed=error_embed(
                    f"😬 **{lawyer['name']}** couldn't convince the judge. You're still locked up for "
                    f"**{human_time(jail_left)}**."
                ))
            return

        reduction = int(user["tax_owed"] * lawyer["tax_reduction_pct"])
        new_owed = await db.pay_tax(ctx.author.id, ctx.guild.id, reduction)
        await ctx.send(embed=success_embed(
            f"**{lawyer['name']}** negotiated your tax bill down by **{fmt(reduction)}**. You now owe {fmt(new_owed)}.",
            title="⚖️ Tax Negotiated",
        ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Lawyers(bot))
