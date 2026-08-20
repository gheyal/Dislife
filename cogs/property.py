import time
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time, fmt


def property_by_id(pid: int):
    return next((p for p in config.PROPERTIES if p["id"] == pid), None)


class Property(commands.Cog):
    """Buy, sell, and collect income from real estate."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="properties", aliases=["realestate", "houses"])
    async def properties(self, ctx: commands.Context):
        lines = [
            f"`{p['id']}` **{p['name']}** ({p['tier']}) — {fmt(p['price'])} • {fmt(p['income'])}/hr income"
            for p in config.PROPERTIES
        ]
        e = make_embed(title="🏠 Property Market", description="\n".join(lines))
        e.set_footer(text=f"Buy with: d buyproperty <id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="buyproperty", aliases=["buyhouse"])
    async def buyproperty(self, ctx: commands.Context, property_id: int):
        prop = property_by_id(property_id)
        if prop is None:
            await ctx.send(embed=error_embed("Invalid property ID. Check `properties`."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < prop["price"]:
            await ctx.send(embed=error_embed(f"You need {fmt(prop['price'])}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -prop["price"])
        await db.buy_property(ctx.author.id, ctx.guild.id, prop["id"], prop["price"])
        await ctx.send(embed=success_embed(f"You bought a **{prop['name']}** for {fmt(prop['price'])}! 🏠"))

    @commands.command(name="myproperties", aliases=["myhouses"])
    async def myproperties(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        owned = await db.get_user_properties(member.id, ctx.guild.id)
        if not owned:
            await ctx.send(embed=error_embed(f"{member.display_name} doesn't own any property."))
            return
        lines = []
        for row in owned:
            prop = property_by_id(row["property_id"])
            lines.append(f"`#{row['entry_id']}` **{prop['name']}** — bought for {fmt(row['purchased_price'])}")
        await ctx.send(embed=make_embed(title=f"🏘️ {member.display_name}'s Properties", description="\n".join(lines)))

    @commands.command(name="sellproperty", aliases=["sellhouse"])
    async def sellproperty(self, ctx: commands.Context, entry_id: int):
        owned = await db.get_user_properties(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a property with that ID. Check `myproperties`."))
            return
        prop = property_by_id(row["property_id"])
        sale_price = int(row["purchased_price"] * 0.75)
        await db.sell_property(entry_id)
        await db.add_cash(ctx.author.id, ctx.guild.id, sale_price)
        await ctx.send(embed=success_embed(f"You sold your **{prop['name']}** for {fmt(sale_price)} (75% resale value)."))

    @commands.command(name="collect", aliases=["collectincome"])
    async def collect(self, ctx: commands.Context):
        owned = await db.get_user_properties(ctx.author.id, ctx.guild.id)
        if not owned:
            await ctx.send(embed=error_embed("You don't own any income-generating property."))
            return
        total = 0
        collected_any = False
        for row in owned:
            remaining = cooldown_remaining(row["last_collect"], config.COOLDOWN_COLLECT)
            if remaining == 0:
                prop = property_by_id(row["property_id"])
                total += prop["income"]
                await db.touch_property_collect(row["entry_id"])
                collected_any = True
        if not collected_any:
            await ctx.send(embed=error_embed("Your properties aren't ready to pay out yet. Try again later."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, total)
        await ctx.send(embed=success_embed(f"You collected **{fmt(total)}** in rental income! 💵"))


async def setup(bot: commands.Bot):
    await bot.add_cog(Property(bot))
