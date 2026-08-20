"""
DisLife - Cryptocurrency cog
A simple simulated crypto market: prices drift on their own (a background
task nudges every coin every few minutes) and also whenever someone checks
in on the market. Fully in-DB so prices persist across restarts and are
shared across every guild the bot is in — one global market, like the real
crypto market. Holdings are per-user/per-guild.
"""

import time
import random
import discord
from discord.ext import commands, tasks

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt


def _fmt_price(price: float) -> str:
    """Cheap coins (e.g. Dogecoin) get more decimal places so the price isn't just '$0'."""
    if price >= 1:
        return f"{config.CURRENCY}{price:,.2f}"
    return f"{config.CURRENCY}{price:,.4f}"


def _coin_config(symbol: str):
    for coin in config.CRYPTO_COINS:
        if coin["symbol"] == symbol.upper():
            return coin
    return None


class Crypto(commands.Cog):
    """Buy, sell, and track a small simulated crypto market."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._price_loop.start()

    def cog_unload(self):
        self._price_loop.cancel()

    @tasks.loop(seconds=config.CRYPTO_PRICE_UPDATE_INTERVAL)
    async def _price_loop(self):
        """Drift every coin's price a little, independent of anyone checking in."""
        try:
            for coin in config.CRYPTO_COINS:
                await self._roll_price(coin)
        except Exception:
            pass  # never let a background hiccup take the bot down

    @_price_loop.before_loop
    async def _before_price_loop(self):
        await self.bot.wait_until_ready()

    async def _roll_price(self, coin: dict):
        row = await db.get_crypto_price(coin["symbol"])
        current = row["price"] if row else coin["base_price"]
        change_pct = random.uniform(-coin["volatility"], coin["volatility"])
        new_price = current * (1 + change_pct)
        floor = coin["base_price"] * config.CRYPTO_MIN_PRICE_FRACTION
        new_price = max(new_price, floor)
        await db.update_crypto_price(coin["symbol"], round(new_price, 4))

    async def _refresh_stale_prices(self):
        """Catch-up roll for any coin the background loop hasn't touched recently
        (e.g. right after a restart), so prices don't look frozen."""
        for coin in config.CRYPTO_COINS:
            row = await db.get_crypto_price(coin["symbol"])
            if row is None or (time.time() - row["last_update"]) >= config.CRYPTO_PRICE_UPDATE_INTERVAL:
                await self._roll_price(coin)

    def _change_line(self, symbol: str, price: float, prev_price: float) -> str:
        if prev_price <= 0:
            return f"{_fmt_price(price)}"
        pct = ((price - prev_price) / prev_price) * 100
        arrow = "📈" if pct > 0 else ("📉" if pct < 0 else "➖")
        sign = "+" if pct >= 0 else ""
        return f"{_fmt_price(price)}  {arrow} {sign}{pct:.2f}%"

    # ------------------------------------------------------------
    # MARKET OVERVIEW
    # ------------------------------------------------------------
    @commands.command(name="crypto", aliases=["market", "cryptoprices"])
    async def crypto(self, ctx: commands.Context):
        await self._refresh_stale_prices()
        rows = await db.get_all_crypto_prices()
        e = make_embed(title="🪙 Crypto Market", description="Prices drift constantly — buy low, sell high.")
        for row in rows:
            coin = _coin_config(row["symbol"])
            name = coin["name"] if coin else row["symbol"]
            e.add_field(
                name=f"{row['symbol']} — {name}",
                value=self._change_line(row["symbol"], row["price"], row["prev_price"]),
                inline=True,
            )
        await ctx.send(embed=e)

    # ------------------------------------------------------------
    # PORTFOLIO
    # ------------------------------------------------------------
    @commands.command(name="portfolio", aliases=["mycrypto", "holdings"])
    async def portfolio(self, ctx: commands.Context, member: discord.Member = None):
        await self._refresh_stale_prices()
        member = member or ctx.author
        holdings = await db.get_user_crypto(member.id, ctx.guild.id)
        if not holdings:
            await ctx.send(embed=make_embed(
                title=f"🪙 {member.display_name}'s Portfolio",
                description="No crypto holdings yet. Try `buycrypto <coin> <cash amount>`.",
            ))
            return
        lines, total_value = [], 0.0
        for h in holdings:
            value = h["amount"] * h["price"]
            total_value += value
            lines.append(f"**{h['symbol']}**: {h['amount']:.6f} ≈ {fmt(int(value))}")
        e = make_embed(
            title=f"🪙 {member.display_name}'s Portfolio",
            description="\n".join(lines) + f"\n\n**Total value:** {fmt(int(total_value))}",
        )
        await ctx.send(embed=e)

    # ------------------------------------------------------------
    # BUY
    # ------------------------------------------------------------
    @commands.command(name="buycrypto", aliases=["cbuy"])
    async def buycrypto(self, ctx: commands.Context, symbol: str = None, spend: str = None):
        coin = _coin_config(symbol) if symbol else None
        if coin is None:
            valid = ", ".join(c["symbol"] for c in config.CRYPTO_COINS)
            await ctx.send(embed=error_embed(f"Unknown coin. Choose from: `{valid}`."))
            return
        if spend is None:
            await ctx.send(embed=error_embed(f"How much cash do you want to spend? e.g. `{ctx.prefix}buycrypto {coin['symbol']} 500` or `all`/`half`."))
            return

        await self._refresh_stale_prices()
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        spend_raw = spend.lower().strip()
        if spend_raw == "all":
            cash_amount = user["cash"]
        elif spend_raw == "half":
            cash_amount = user["cash"] // 2
        else:
            try:
                cash_amount = int(spend_raw.replace(",", ""))
            except ValueError:
                await ctx.send(embed=error_embed("Enter a valid cash amount, or `all`/`half`."))
                return

        if cash_amount <= 0:
            await ctx.send(embed=error_embed("Enter a valid cash amount, or `all`/`half`."))
            return
        if cash_amount > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return

        price_row = await db.get_crypto_price(coin["symbol"])
        after_fee = cash_amount * (1 - config.CRYPTO_TRADING_FEE)
        coin_amount = after_fee / price_row["price"]

        await db.add_cash(ctx.author.id, ctx.guild.id, -cash_amount)
        await db.adjust_user_crypto(ctx.author.id, ctx.guild.id, coin["symbol"], coin_amount)

        fee_paid = cash_amount - after_fee
        await ctx.send(embed=success_embed(
            f"Bought **{coin_amount:.6f} {coin['symbol']}** for **{fmt(cash_amount)}** "
            f"(fee: {fmt(int(fee_paid))}) at {_fmt_price(price_row['price'])}/coin."
        ))

    # ------------------------------------------------------------
    # SELL
    # ------------------------------------------------------------
    @commands.command(name="sellcrypto", aliases=["csell"])
    async def sellcrypto(self, ctx: commands.Context, symbol: str = None, amount: str = None):
        coin = _coin_config(symbol) if symbol else None
        if coin is None:
            valid = ", ".join(c["symbol"] for c in config.CRYPTO_COINS)
            await ctx.send(embed=error_embed(f"Unknown coin. Choose from: `{valid}`."))
            return

        await self._refresh_stale_prices()
        held = await db.get_user_crypto_amount(ctx.author.id, ctx.guild.id, coin["symbol"])
        if held <= 0:
            await ctx.send(embed=error_embed(f"You don't hold any {coin['symbol']}."))
            return

        if amount is None:
            await ctx.send(embed=error_embed(f"How much {coin['symbol']} do you want to sell? e.g. `{ctx.prefix}sellcrypto {coin['symbol']} 0.5` or `all`."))
            return

        amount_raw = amount.lower().strip()
        if amount_raw == "all":
            coin_amount = held
        else:
            try:
                coin_amount = float(amount_raw)
            except ValueError:
                await ctx.send(embed=error_embed("Enter a valid coin amount, or `all`."))
                return

        if coin_amount <= 0:
            await ctx.send(embed=error_embed("Enter a valid coin amount, or `all`."))
            return
        if coin_amount > held:
            await ctx.send(embed=error_embed(f"You only hold {held:.6f} {coin['symbol']}."))
            return

        price_row = await db.get_crypto_price(coin["symbol"])
        gross = coin_amount * price_row["price"]
        after_fee = int(gross * (1 - config.CRYPTO_TRADING_FEE))
        fee_paid = int(gross) - after_fee

        await db.adjust_user_crypto(ctx.author.id, ctx.guild.id, coin["symbol"], -coin_amount)
        await db.add_cash(ctx.author.id, ctx.guild.id, after_fee)

        await ctx.send(embed=success_embed(
            f"Sold **{coin_amount:.6f} {coin['symbol']}** for **{fmt(after_fee)}** "
            f"(fee: {fmt(fee_paid)}) at {_fmt_price(price_row['price'])}/coin."
        ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Crypto(bot))
