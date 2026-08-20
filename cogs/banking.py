import time
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, human_time


def credit_score_label(score: int) -> str:
    if score >= 800:
        return "Exceptional"
    if score >= 740:
        return "Very Good"
    if score >= 670:
        return "Good"
    if score >= 580:
        return "Fair"
    return "Poor"


class Banking(commands.Cog):
    """Checking, savings, credit cards, credit score, loans, mortgages, and bankruptcy."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ---------------- checking account ----------------
    @commands.command(name="deposit", aliases=["dep"])
    async def deposit(self, ctx: commands.Context, amount: str):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, user["cash"])
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return
        space = user["bank_capacity"] - user["bank"]
        if space <= 0:
            await ctx.send(embed=error_embed("Your bank is full! Upgrade it with `bankupgrade`."))
            return
        amt = min(amt, space)
        await db.add_cash(ctx.author.id, ctx.guild.id, -amt)
        await db.add_bank(ctx.author.id, ctx.guild.id, amt)
        await ctx.send(embed=success_embed(f"Deposited **{fmt(amt)}** into your bank."))

    @commands.command(name="withdraw", aliases=["with"])
    async def withdraw(self, ctx: commands.Context, amount: str):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, user["bank"])
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["bank"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['bank'])} in the bank."))
            return
        await db.add_bank(ctx.author.id, ctx.guild.id, -amt)
        await db.add_cash(ctx.author.id, ctx.guild.id, amt)
        await ctx.send(embed=success_embed(f"Withdrew **{fmt(amt)}** from your bank."))

    @commands.command(name="bankupgrade", aliases=["bankup"])
    async def bankupgrade(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        traits = await db.get_user_traits(ctx.author.id, ctx.guild.id)
        cost_mult = max(0.1, 1 + db.trait_modifier(traits, "bank_upgrade_cost_pct"))
        cost = int(user["bank_capacity"] * config.BANK_UPGRADE_COST_MULTIPLIER * cost_mult)
        if user["cash"] < cost:
            await ctx.send(embed=error_embed(
                f"Upgrading your bank costs **{fmt(cost)}** cash. You have {fmt(user['cash'])}."
            ))
            return
        new_capacity = int(user["bank_capacity"] * config.BANK_UPGRADE_CAPACITY_MULTIPLIER)
        await db.add_cash(ctx.author.id, ctx.guild.id, -cost)
        await db.update_user(ctx.author.id, ctx.guild.id, bank_capacity=new_capacity)
        await ctx.send(embed=success_embed(
            f"Bank upgraded! New capacity: **{fmt(new_capacity)}** (cost: {fmt(cost)})"
        ))

    # ---------------- savings account ----------------
    @commands.command(name="savings")
    async def savings(self, ctx: commands.Context):
        user = await db.accrue_savings_interest(ctx.author.id, ctx.guild.id)
        e = make_embed(
            title="🏦 Savings Account",
            description=(
                f"Balance: **{fmt(user['savings'])}**\n"
                f"Interest: **{config.SAVINGS_INTEREST_RATE * 100:.2f}%** every {human_time(config.SAVINGS_INTEREST_INTERVAL)}, "
                f"compounding automatically."
            ),
        )
        e.set_footer(text=f"savingsdeposit/savingswithdraw <amount>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="savingsdeposit", aliases=["savedep"])
    async def savings_deposit(self, ctx: commands.Context, amount: str):
        await db.accrue_savings_interest(ctx.author.id, ctx.guild.id)
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, user["cash"])
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -amt)
        new_savings = await db.adjust_savings(ctx.author.id, ctx.guild.id, amt)
        await ctx.send(embed=success_embed(f"Moved **{fmt(amt)}** into savings. New balance: {fmt(new_savings)}."))

    @commands.command(name="savingswithdraw", aliases=["savewith"])
    async def savings_withdraw(self, ctx: commands.Context, amount: str):
        user = await db.accrue_savings_interest(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, user["savings"])
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["savings"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['savings'])} in savings."))
            return
        await db.adjust_savings(ctx.author.id, ctx.guild.id, -amt)
        await db.add_cash(ctx.author.id, ctx.guild.id, amt)
        await ctx.send(embed=success_embed(f"Moved **{fmt(amt)}** from savings back to cash."))

    # ---------------- credit card & credit score ----------------
    @commands.command(name="creditcard", aliases=["card"])
    async def creditcard(self, ctx: commands.Context):
        user = await db.accrue_credit_interest(ctx.author.id, ctx.guild.id)
        available = max(0, user["credit_limit"] - user["credit_balance"])
        e = make_embed(
            title="💳 Credit Card",
            description=(
                f"Balance owed: **{fmt(user['credit_balance'])}**\n"
                f"Limit: **{fmt(user['credit_limit'])}** (available: {fmt(available)})\n"
                f"APR: **{config.CREDIT_APR * 100:.0f}%**\n"
                f"Credit score: **{user['credit_score']}** ({credit_score_label(user['credit_score'])})"
            ),
        )
        e.set_footer(text=f"chargecard/paycard <amount>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="chargecard")
    async def chargecard(self, ctx: commands.Context, amount: int):
        user = await db.accrue_credit_interest(ctx.author.id, ctx.guild.id)
        if user["bankrupt_until"] > int(time.time()):
            await ctx.send(embed=error_embed(
                f"You filed for bankruptcy recently — no new credit until **{human_time(user['bankrupt_until'] - int(time.time()))}**."
            ))
            return
        if amount <= 0:
            await ctx.send(embed=error_embed("Enter a positive amount."))
            return
        available = user["credit_limit"] - user["credit_balance"]
        if amount > available:
            await ctx.send(embed=error_embed(f"You only have {fmt(available)} of credit available."))
            return
        await db.charge_credit_card(ctx.author.id, ctx.guild.id, amount)
        await db.add_cash(ctx.author.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(f"Charged **{fmt(amount)}** to your card and added it to your cash."))

    @commands.command(name="paycard")
    async def paycard(self, ctx: commands.Context, amount: str):
        user = await db.accrue_credit_interest(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, min(user["cash"], user["credit_balance"]))
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return
        amt = min(amt, user["credit_balance"])
        await db.add_cash(ctx.author.id, ctx.guild.id, -amt)
        new_balance = await db.pay_credit_card(ctx.author.id, ctx.guild.id, amt)
        await ctx.send(embed=success_embed(f"Paid **{fmt(amt)}** toward your card. Remaining balance: {fmt(new_balance)}."))

    # ---------------- loans & mortgages ----------------
    @commands.command(name="loans")
    async def loans(self, ctx: commands.Context):
        rows = await db.get_user_loans(ctx.author.id, ctx.guild.id)
        if not rows:
            await ctx.send(embed=make_embed(title="📄 Your Loans", description="You have no outstanding loans."))
            return
        lines = []
        for r in rows:
            r = await db.accrue_loan_interest(r["loan_id"])
            kind_label = "Mortgage" if r["kind"] == "mortgage" else "Personal Loan"
            lines.append(f"`#{r['loan_id']}` {kind_label} — balance **{fmt(int(r['balance']))}** at {r['apr']*100:.1f}% APR")
        await ctx.send(embed=make_embed(title="📄 Your Loans", description="\n".join(lines)))

    @commands.command(name="borrow")
    async def borrow(self, ctx: commands.Context, amount: int):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["bankrupt_until"] > int(time.time()):
            await ctx.send(embed=error_embed(
                f"You filed for bankruptcy recently — no new loans until **{human_time(user['bankrupt_until'] - int(time.time()))}**."
            ))
            return
        max_amount = user["credit_score"] * config.LOAN_MAX_MULTIPLIER
        if amount < config.LOAN_MIN_AMOUNT:
            await ctx.send(embed=error_embed(f"The minimum personal loan is {fmt(config.LOAN_MIN_AMOUNT)}."))
            return
        if amount > max_amount:
            await ctx.send(embed=error_embed(
                f"With a credit score of **{user['credit_score']}**, you can borrow up to {fmt(max_amount)}."
            ))
            return
        apr = db.loan_apr_for_score(user["credit_score"])
        loan_id = await db.open_loan(ctx.author.id, ctx.guild.id, "personal", amount, apr)
        await db.add_cash(ctx.author.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(
            f"Loan **#{loan_id}** approved for **{fmt(amount)}** at **{apr*100:.1f}%** APR. Repay with `repayloan {loan_id} <amount>`."
        ))

    @commands.command(name="mortgage")
    async def mortgage(self, ctx: commands.Context, amount: int):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["bankrupt_until"] > int(time.time()):
            await ctx.send(embed=error_embed(
                f"You filed for bankruptcy recently — no new credit until **{human_time(user['bankrupt_until'] - int(time.time()))}**."
            ))
            return
        max_amount = user["credit_score"] * config.MORTGAGE_MAX_MULTIPLIER
        if amount < config.MORTGAGE_MIN_AMOUNT:
            await ctx.send(embed=error_embed(f"The minimum mortgage is {fmt(config.MORTGAGE_MIN_AMOUNT)}."))
            return
        if amount > max_amount:
            await ctx.send(embed=error_embed(
                f"With a credit score of **{user['credit_score']}**, you can mortgage up to {fmt(max_amount)}."
            ))
            return
        apr = db.loan_apr_for_score(user["credit_score"], is_mortgage=True)
        loan_id = await db.open_loan(ctx.author.id, ctx.guild.id, "mortgage", amount, apr)
        await db.add_cash(ctx.author.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(
            f"Mortgage **#{loan_id}** approved for **{fmt(amount)}** at **{apr*100:.1f}%** APR. Repay with `repayloan {loan_id} <amount>`."
        ))

    @commands.command(name="repayloan", aliases=["payloan"])
    async def repayloan(self, ctx: commands.Context, loan_id: int, amount: str):
        loan = await db.get_loan(loan_id)
        if loan is None or loan["user_id"] != str(ctx.author.id):
            await ctx.send(embed=error_embed("You don't have a loan with that ID. Check `loans`."))
            return
        loan = await db.accrue_loan_interest(loan_id)
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        amt = self._parse_amount(amount, min(user["cash"], loan["balance"]))
        if amt is None or amt <= 0:
            await ctx.send(embed=error_embed("Enter a valid amount, or `all`/`half`."))
            return
        if amt > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return
        amt = min(amt, loan["balance"])
        await db.add_cash(ctx.author.id, ctx.guild.id, -int(amt))
        new_balance = await db.repay_loan(loan_id, amt, ctx.author.id, ctx.guild.id)
        if new_balance == 0.0:
            await ctx.send(embed=success_embed(f"Loan **#{loan_id}** fully repaid! Your credit score got a boost. 🎉"))
        else:
            await ctx.send(embed=success_embed(f"Paid **{fmt(int(amt))}** toward loan **#{loan_id}**. Remaining: {fmt(int(new_balance))}."))

    # ---------------- bankruptcy ----------------
    @commands.command(name="bankruptcy")
    async def bankruptcy(self, ctx: commands.Context, confirm: str = None):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["bankrupt_until"] > int(time.time()):
            await ctx.send(embed=error_embed(
                f"You already filed recently. Eligible again in **{human_time(user['bankrupt_until'] - int(time.time()))}**."
            ))
            return
        if confirm != "confirm":
            await ctx.send(embed=make_embed(
                title="⚠️ Declare Bankruptcy?",
                description=(
                    "This will:\n"
                    "• Wipe all cash to $0\n"
                    "• Discharge every loan and mortgage balance\n"
                    "• Zero out your credit card balance\n"
                    f"• Drop your credit score by **{config.BANKRUPTCY_CREDIT_PENALTY}**\n"
                    f"• Block new loans/credit for **{human_time(config.BANKRUPTCY_COOLDOWN)}**\n\n"
                    "This does **not** touch your bank, savings, properties, vehicles, or businesses.\n"
                    "Run `bankruptcy confirm` to proceed."
                ),
                color=config.EMBED_COLOR_ERROR,
            ))
            return
        await db.file_bankruptcy(ctx.author.id, ctx.guild.id)
        await ctx.send(embed=success_embed(
            "Bankruptcy filed. Your debts are discharged, but your credit score will need time to recover.",
            title="📉 Bankruptcy Filed",
        ))

    @staticmethod
    def _parse_amount(raw, reference):
        raw = str(raw).lower().strip()
        if raw == "all":
            return reference
        if raw == "half":
            return reference // 2 if isinstance(reference, int) else reference / 2
        try:
            return int(raw.replace(",", ""))
        except ValueError:
            return None


async def setup(bot: commands.Bot):
    await bot.add_cog(Banking(bot))
