import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt


def company_by_id(cid: int):
    return next((c for c in config.COMPANIES if c["id"] == cid), None)


class Stocks(commands.Cog):
    """Invest cash in another player's business for a cut of its income."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="invest")
    async def invest(self, ctx: commands.Context, owner: discord.Member, entry_id: int, amount: int):
        if owner.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't invest in your own business."))
            return
        if owner.bot:
            await ctx.send(embed=error_embed("You can't invest in a bot's business."))
            return
        if amount < config.STOCK_MIN_INVESTMENT:
            await ctx.send(embed=error_embed(f"The minimum investment is {fmt(config.STOCK_MIN_INVESTMENT)}."))
            return

        owned = await db.get_user_companies(owner.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed(f"{owner.display_name} doesn't own a business with that ID. "
                                              f"Check `mycompanies @{owner.display_name}`."))
            return
        c = company_by_id(row["company_id"])

        investor = await db.get_user(ctx.author.id, ctx.guild.id)
        if investor["cash"] < amount:
            await ctx.send(embed=error_embed(f"You only have {fmt(investor['cash'])} cash."))
            return

        existing_pct = await db.get_total_external_ownership(entry_id)
        share_pct = amount / c["price"]
        if existing_pct + share_pct > config.STOCK_MAX_EXTERNAL_OWNERSHIP:
            room = max(0.0, config.STOCK_MAX_EXTERNAL_OWNERSHIP - existing_pct)
            max_amount = int(room * c["price"])
            if max_amount < config.STOCK_MIN_INVESTMENT:
                await ctx.send(embed=error_embed("That business is fully invested — no room left for outside investors."))
                return
            await ctx.send(embed=error_embed(
                f"That business only has room for **{fmt(max_amount)}** more in outside investment "
                f"(outside investors can never own more than {int(config.STOCK_MAX_EXTERNAL_OWNERSHIP*100)}% combined)."
            ))
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        await db.add_investment(entry_id, ctx.author.id, ctx.guild.id, amount, share_pct)
        await ctx.send(embed=success_embed(
            f"You invested **{fmt(amount)}** in {owner.display_name}'s **{c['name']}** for a "
            f"**{share_pct*100:.1f}%** cut of its income whenever they collect.",
            title="📈 Investment Made",
        ))

    @commands.command(name="myinvestments", aliases=["investments"])
    async def myinvestments(self, ctx: commands.Context):
        rows = await db.get_user_investments(ctx.author.id, ctx.guild.id)
        if not rows:
            await ctx.send(embed=make_embed(
                title="📈 Your Investments", description="You haven't invested in anyone's business yet."
            ))
            return
        lines = [
            f"`#{r['investment_id']}` company `#{r['company_entry_id']}` — {fmt(r['amount_invested'])} invested "
            f"({r['share_pct']*100:.1f}% of income)"
            for r in rows
        ]
        e = make_embed(title="📈 Your Investments", description="\n".join(lines))
        e.set_footer(text=f"Cash out with: d divest <investment id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="divest")
    async def divest(self, ctx: commands.Context, investment_id: int):
        inv = await db.get_investment(investment_id)
        if inv is None or inv["investor_id"] != str(ctx.author.id):
            await ctx.send(embed=error_embed("You don't have an investment with that ID. Check `myinvestments`."))
            return
        refund = int(inv["amount_invested"] * (1 - config.STOCK_EXIT_FEE_PCT))
        await db.remove_investment(investment_id)
        await db.add_cash(ctx.author.id, ctx.guild.id, refund)
        await ctx.send(embed=success_embed(
            f"You cashed out for **{fmt(refund)}** (a {int(config.STOCK_EXIT_FEE_PCT*100)}% exit fee applies)."
        ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Stocks(bot))
