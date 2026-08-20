import random
import asyncio
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt


def parse_bet(raw: str, reference: int):
    raw = raw.lower().strip()
    if raw == "all":
        return reference
    if raw == "half":
        return reference // 2
    try:
        return int(raw.replace(",", ""))
    except ValueError:
        return None


# ------------------------------------------------------------
# FLAVOR TEXT — varied suspense + outcome lines so games don't
# feel like the same canned message every round.
# ------------------------------------------------------------
COINFLIP_SUSPENSE = [
    "🪙 The coin spins high into the air...",
    "🪙 Flipping... it's tumbling end over end...",
    "🪙 Up it goes... everyone's watching...",
    "🪙 Thumb-flicked hard, it catches the light as it spins...",
]
COINFLIP_WIN_LINES = [
    "It clatters down and settles on **{result}**! Nice call — you won **{amount}**.",
    "It bounces twice and lands on **{result}**! You called it. **+{amount}**.",
    "**{result}**! The coin agrees with you. You walk away with **{amount}**.",
    "It rolls in a slow circle before flopping onto **{result}**. Good read — **+{amount}**.",
]
COINFLIP_LOSE_LINES = [
    "It lands on **{result}**. Not your side — you lost **{amount}**.",
    "**{result}**... so close, but no. You're down **{amount}**.",
    "It settles on **{result}**. The house takes **{amount}** this round.",
    "It skids off the table and lands on **{result}**. Rough beat — **-{amount}**.",
]

DICE_SUSPENSE = [
    "🎲 Both dice are rolling across the table...",
    "🎲 Shaking the cup... here it comes...",
    "🎲 Dice hit the felt and bounce...",
    "🎲 One last shake before the throw...",
]
DICE_WIN_LINES = [
    "You rolled higher! You edge it out and win **{amount}**. 🎉",
    "The dice favor you this time — **+{amount}**.",
    "Your roll holds up. The table pays out **{amount}**.",
]
DICE_LOSE_LINES = [
    "The house rolled higher. You lost **{amount}**.",
    "Bad numbers tonight — the house takes **{amount}**.",
    "The house edges you out. **-{amount}**.",
]

SLOTS_SUSPENSE = [
    "🎰 The reels are spinning...",
    "🎰 Clunk, clunk, clunk — reels tumbling...",
    "🎰 Pulling the lever... here we go...",
    "🎰 Reels blur past, slowing one by one...",
]
SLOTS_JACKPOT_LINES = [
    "**JACKPOT!** All three match! You won **{amount}** ({mult}x).",
    "Triple match — the machine lights up! **{amount}** ({mult}x) pours out.",
    "Bells and whistles — a clean sweep for **{amount}** ({mult}x)!",
]
SLOTS_PARTIAL_LINES = [
    "Two matched! You won **{amount}**.",
    "A near miss turns into a small win — **+{amount}**.",
    "Two symbols line up. You pocket **{amount}**.",
]
SLOTS_LOSE_LINES = [
    "No match. You lost **{amount}**.",
    "The reels don't cooperate. **-{amount}**.",
    "Nothing lines up this time — down **{amount}**.",
]

ROULETTE_SUSPENSE = [
    "🎡 The ball drops and the wheel spins...",
    "🎡 Round and round it goes...",
    "🎡 The croupier spins the wheel, ball clattering along the rim...",
    "🎡 The ball skips across the numbers, slowing down...",
]
ROULETTE_WIN_LINES = [
    "Ball landed on **{number} ({color})**. You won **{amount}**!",
    "It drops right into your pocket — **{number} ({color})**. **+{amount}**!",
    "The wheel favors you: **{number} ({color})** — **{amount}** banked.",
]
ROULETTE_LOSE_LINES = [
    "Ball landed on **{number} ({color})**. You lost **{amount}**.",
    "It settles on **{number} ({color})** — not your number. **-{amount}**.",
    "The house wins this spin: **{number} ({color})**. Down **{amount}**.",
]

BLACKJACK_SUSPENSE = [
    "🃏 Cards are being dealt around the table...",
    "🃏 Shuffling up and dealing you in...",
    "🃏 Two cards down for you, two for the dealer...",
]

CRASH_CLIMB_FRAMES = 3  # how many "climbing" edits before the final result

CARD_NAMES = {11: "J", 12: "Q", 13: "K", 14: "A"}
CARD_SUITS = ["♠️", "♥️", "♦️", "♣️"]

MINES_BUST_LINES = [
    "💥 Boom — that tile was mined. Your run ends here, down **{amount}**.",
    "💥 Wrong step. The tile detonates and takes your **{amount}** with it.",
    "💥 That one was live. You lose your **{amount}** stake.",
]
MINES_CASHOUT_LINES = [
    "You pulled out at **{mult}x** and banked **{payout}** (**+{profit}** profit). Smart stop.",
    "Cashed out at **{mult}x** for **{payout}** — **+{profit}** locked in before your luck ran out.",
    "You walked away at **{mult}x**, collecting **{payout}** (**+{profit}**). No regrets.",
]

HILO_CASHOUT_LINES = [
    "You cashed out at **{mult}x** for **{payout}** (**+{profit}** profit). Streak banked.",
    "Called it quits at **{mult}x** — **{payout}** total, **+{profit}** ahead.",
    "You stopped while ahead: **{mult}x** for **{payout}** (**+{profit}**).",
]

PLINKO_SUSPENSE = [
    "🔴 Dropping the ball into the pegs...",
    "🔴 It bounces off the first peg, tumbling down...",
    "🔴 Ricocheting left and right through the board...",
]
PLINKO_WIN_LINES = [
    "The ball settles in the **{mult}x** slot — **{payout}** paid out!",
    "It bounces one last time into **{mult}x** — you take home **{payout}**.",
    "Landed clean in the **{mult}x** bucket for **{payout}**.",
]
PLINKO_LOSE_LINES = [
    "The ball drops into the **{mult}x** slot — not enough to cover the bet.",
    "It settles in a low **{mult}x** pocket near the middle. Tough drop.",
    "Landed in the **{mult}x** slot — the house keeps the difference.",
]

KENO_SUSPENSE = [
    "🔢 The drum is spinning, numbers tumbling inside...",
    "🔢 Balls dropping one by one into the drawn tray...",
    "🔢 The machine rattles through its draw...",
]
KENO_WIN_LINES = [
    "**{matches}/{picks}** matched — a solid hit! You won **{payout}**.",
    "**{matches}/{picks}** numbers hit — the draw pays out **{payout}**.",
    "**{matches}/{picks}** matches land you **{payout}**.",
]
KENO_LOSE_LINES = [
    "Only **{matches}/{picks}** matched — not enough to pay out.",
    "**{matches}/{picks}** hits, short of the payline. No win this round.",
    "**{matches}/{picks}** matched — the drum wasn't kind this time.",
]


def _card_label(value: int) -> str:
    rank = CARD_NAMES.get(value, str(value))
    return f"{rank}{random.choice(CARD_SUITS)}"


def mines_multiplier(total_tiles: int, mines: int, revealed: int, house_edge: float = 0.97) -> float:
    """Fair hypergeometric odds for clearing `revealed` safe tiles in a row,
    scaled down by a house edge so the game stays profitable for the house
    long-run while still paying out real odds round to round."""
    if revealed <= 0:
        return 1.0
    mult = 1.0
    for i in range(revealed):
        remaining_total = total_tiles - i
        remaining_safe = total_tiles - mines - i
        mult *= remaining_total / remaining_safe
    return mult * house_edge


async def _suspense_edit(ctx: commands.Context, suspense_pool: list[str], final_embed: discord.Embed, delay: float = 1.3):
    """Send a short 'in progress' message, pause briefly, then edit it into the real result.
    Makes outcomes feel less instant/canned. Falls back gracefully if the edit fails."""
    msg = await ctx.send(embed=make_embed(description=random.choice(suspense_pool)))
    await asyncio.sleep(delay + random.uniform(-0.2, 0.3))
    try:
        await msg.edit(embed=final_embed)
    except discord.HTTPException:
        await ctx.send(embed=final_embed)


# ==================================================================
# MINES — pick 3 or 6 hidden mines among 20 tiles, reveal gems to
# build a multiplier, cash out any time before you hit a mine.
# ==================================================================
class MineTileButton(discord.ui.Button):
    def __init__(self, index: int):
        super().__init__(style=discord.ButtonStyle.secondary, emoji="⬜", row=index // 3)
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        await self.view.handle_tile(interaction, self)


class MinesCashOutButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.success, label="💰 Cash Out", row=3)

    async def callback(self, interaction: discord.Interaction):
        await self.view.handle_cashout(interaction)


class MinesView(discord.ui.View):
    TOTAL_TILES = 9

    def __init__(self, ctx: commands.Context, amount: int, mine_count: int):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.amount = amount
        self.mine_count = mine_count
        self.mines = set(random.sample(range(self.TOTAL_TILES), mine_count))
        self.revealed = 0
        self.resolved = False
        self.message: discord.Message | None = None
        for i in range(self.TOTAL_TILES):
            self.add_item(MineTileButton(i))
        self.add_item(MinesCashOutButton())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "This isn't your game — start your own with `d mines`.", ephemeral=True
            )
            return False
        return True

    def current_multiplier(self) -> float:
        return mines_multiplier(self.TOTAL_TILES, self.mine_count, self.revealed)

    def _lock_board(self):
        for item in self.children:
            item.disabled = True
            if isinstance(item, MineTileButton) and item.index in self.mines:
                item.style = discord.ButtonStyle.danger
                item.emoji = "💣"

    async def handle_tile(self, interaction: discord.Interaction, btn: MineTileButton):
        if self.resolved or btn.disabled:
            return
        if btn.index in self.mines:
            self.resolved = True
            btn.style = discord.ButtonStyle.danger
            btn.emoji = "💥"
            self._lock_board()
            desc = random.choice(MINES_BUST_LINES).format(amount=fmt(self.amount))
            e = make_embed(title="💣 Mines — Boom!", description=desc, color=config.EMBED_COLOR_ERROR)
            e.add_field(name="Mines", value=str(self.mine_count))
            e.add_field(name="Tiles cleared", value=str(self.revealed))
            await interaction.response.edit_message(embed=e, view=self)
            self.stop()
            return

        self.revealed += 1
        btn.style = discord.ButtonStyle.success
        btn.emoji = "💎"
        btn.disabled = True

        if self.revealed >= self.TOTAL_TILES - self.mine_count:
            await self._finish_cashout(interaction, auto=True)
            return

        mult = self.current_multiplier()
        payout = int(self.amount * mult)
        e = make_embed(
            title="💣 Mines",
            description=(
                f"**{self.revealed}** tile(s) cleared. Current multiplier: **{mult:.2f}x**\n"
                f"Cash out any time for **{fmt(payout)}**, or push for more."
            ),
            color=config.EMBED_COLOR_WARN,
        )
        e.add_field(name="Mines remaining", value=str(self.mine_count))
        await interaction.response.edit_message(embed=e, view=self)

    async def handle_cashout(self, interaction: discord.Interaction):
        if self.resolved:
            return
        if self.revealed == 0:
            await interaction.response.send_message(
                "Reveal at least one tile before cashing out.", ephemeral=True
            )
            return
        await self._finish_cashout(interaction, auto=False)

    async def _finish_cashout(self, interaction: discord.Interaction, auto: bool):
        self.resolved = True
        mult = self.current_multiplier()
        payout = int(self.amount * mult)
        await db.add_cash(self.ctx.author.id, self.ctx.guild.id, payout)
        self._lock_board()
        profit = payout - self.amount
        if auto:
            desc = (
                f"Every safe tile is cleared — max multiplier **{mult:.2f}x**! "
                f"Auto cashed out for **{fmt(payout)}** (**+{fmt(profit)}** profit)."
            )
        else:
            desc = random.choice(MINES_CASHOUT_LINES).format(
                mult=f"{mult:.2f}", payout=fmt(payout), profit=fmt(profit)
            )
        e = make_embed(title="💣 Mines — Cashed Out", description=desc, color=config.EMBED_COLOR_SUCCESS)
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    async def on_timeout(self):
        if self.resolved:
            return
        self.resolved = True
        mult = self.current_multiplier()
        payout = int(self.amount * mult)
        await db.add_cash(self.ctx.author.id, self.ctx.guild.id, payout)
        self._lock_board()
        if self.message:
            desc = (
                f"You went quiet, so the table cashed you out automatically at **{mult:.2f}x** "
                f"for **{fmt(payout)}**."
            )
            try:
                await self.message.edit(
                    embed=make_embed(title="💣 Mines — Timed Out", description=desc, color=config.EMBED_COLOR_WARN),
                    view=self,
                )
            except discord.HTTPException:
                pass


# ==================================================================
# HI-LO — call higher or lower on each new card, chain correct calls
# to build a multiplier, cash out any time before you're wrong.
# ==================================================================
class HiloView(discord.ui.View):
    def __init__(self, ctx: commands.Context, amount: int):
        super().__init__(timeout=90)
        self.ctx = ctx
        self.amount = amount
        self.multiplier = 1.0
        self.current_card = random.randint(2, 14)
        self.rounds = 0
        self.resolved = False
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "This isn't your game — start your own with `d hilo`.", ephemeral=True
            )
            return False
        return True

    def _prob(self, guess: str) -> float:
        if guess == "higher":
            return (14 - self.current_card) / 13
        return (self.current_card - 2) / 13

    def _lock(self):
        for item in self.children:
            item.disabled = True

    @discord.ui.button(label="⬆️ Higher", style=discord.ButtonStyle.success, row=0)
    async def higher_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._guess(interaction, "higher")

    @discord.ui.button(label="⬇️ Lower", style=discord.ButtonStyle.danger, row=0)
    async def lower_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._guess(interaction, "lower")

    @discord.ui.button(label="💰 Cash Out", style=discord.ButtonStyle.primary, row=1)
    async def cashout_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.resolved:
            return
        if self.rounds == 0:
            await interaction.response.send_message(
                "Make at least one call before cashing out.", ephemeral=True
            )
            return
        await self._finish(interaction, cashout=True)

    async def _guess(self, interaction: discord.Interaction, guess: str):
        if self.resolved:
            return
        p = self._prob(guess)
        if p <= 0:
            await interaction.response.send_message(
                f"Can't call **{guess}** off {_card_label(self.current_card)} — that's physically impossible. "
                f"Try the other call.",
                ephemeral=True,
            )
            return

        next_card = random.randint(2, 14)
        if next_card == self.current_card:
            desc = (
                f"**{_card_label(self.current_card)} → {_card_label(next_card)}** — exact tie, push!\n"
                f"Multiplier holds at **{self.multiplier:.2f}x**. Call again."
            )
            self.current_card = next_card
            e = make_embed(title="🃏 Hi-Lo", description=desc, color=config.EMBED_COLOR_WARN)
            await interaction.response.edit_message(embed=e, view=self)
            return

        correct = (next_card > self.current_card and guess == "higher") or (
            next_card < self.current_card and guess == "lower"
        )
        old_card = self.current_card
        self.current_card = next_card

        if not correct:
            await self._finish(interaction, cashout=False, prev_card=old_card, next_card=next_card)
            return

        self.multiplier *= (1 / p) * 0.95
        self.rounds += 1
        payout = int(self.amount * self.multiplier)
        desc = (
            f"**{_card_label(old_card)} → {_card_label(next_card)}** — correct call!\n"
            f"Multiplier: **{self.multiplier:.2f}x**. Cash out for **{fmt(payout)}**, or push further."
        )
        e = make_embed(title="🃏 Hi-Lo", description=desc, color=config.EMBED_COLOR_SUCCESS)
        await interaction.response.edit_message(embed=e, view=self)

    async def _finish(self, interaction: discord.Interaction, cashout: bool, prev_card: int = None, next_card: int = None):
        self.resolved = True
        self._lock()
        if cashout:
            payout = int(self.amount * self.multiplier)
            profit = payout - self.amount
            await db.add_cash(self.ctx.author.id, self.ctx.guild.id, payout)
            desc = random.choice(HILO_CASHOUT_LINES).format(
                mult=f"{self.multiplier:.2f}", payout=fmt(payout), profit=fmt(profit)
            )
            e = make_embed(title="🃏 Hi-Lo — Cashed Out", description=desc, color=config.EMBED_COLOR_SUCCESS)
        else:
            desc = (
                f"**{_card_label(prev_card)} → {_card_label(next_card)}** — wrong call.\n"
                f"Streak broken after **{self.rounds}** correct pick(s). You lost **{fmt(self.amount)}**."
            )
            e = make_embed(title="🃏 Hi-Lo — Busted", description=desc, color=config.EMBED_COLOR_ERROR)
        await interaction.response.edit_message(embed=e, view=self)
        self.stop()

    async def on_timeout(self):
        if self.resolved:
            return
        self.resolved = True
        self._lock()
        if self.rounds > 0:
            payout = int(self.amount * self.multiplier)
            await db.add_cash(self.ctx.author.id, self.ctx.guild.id, payout)
            desc = f"Went quiet, so the table cashed you out at **{self.multiplier:.2f}x** for **{fmt(payout)}**."
        else:
            await db.add_cash(self.ctx.author.id, self.ctx.guild.id, self.amount)
            desc = "Went quiet before your first call — your bet was refunded."
        if self.message:
            try:
                await self.message.edit(
                    embed=make_embed(title="🃏 Hi-Lo — Timed Out", description=desc, color=config.EMBED_COLOR_WARN),
                    view=self,
                )
            except discord.HTTPException:
                pass


class Gambling(commands.Cog):
    """Games of chance. All bets are capped per round (see config.MAX_BET)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def _validate_bet(self, ctx: commands.Context, raw_bet: str):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        bet = parse_bet(raw_bet, user["cash"])
        if bet is None or bet <= 0:
            await ctx.send(embed=error_embed("Enter a valid bet amount, or `all`/`half`."))
            return None
        if bet > config.MAX_BET:
            await ctx.send(embed=error_embed(
                f"Bets are capped at **{fmt(config.MAX_BET)}** per round."
            ))
            return None
        if bet > user["cash"]:
            await ctx.send(embed=error_embed(f"You only have {fmt(user['cash'])} cash."))
            return None
        return bet

    # ------------------------------------------------------------
    # COINFLIP
    # ------------------------------------------------------------
    @commands.command(name="coinflip", aliases=["cf"])
    async def coinflip(self, ctx: commands.Context, bet: str, side: str = "heads"):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        side = side.lower()
        if side not in ("heads", "tails"):
            await ctx.send(embed=error_embed("Choose `heads` or `tails`."))
            return
        result = random.choice(["heads", "tails"])
        if result == side:
            await db.add_cash(ctx.author.id, ctx.guild.id, amount)
            desc = random.choice(COINFLIP_WIN_LINES).format(result=result, amount=fmt(amount))
            e = make_embed(title="🪙 Coinflip", description=desc, color=config.EMBED_COLOR_SUCCESS)
        else:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            desc = random.choice(COINFLIP_LOSE_LINES).format(result=result, amount=fmt(amount))
            e = make_embed(title="🪙 Coinflip", description=desc, color=config.EMBED_COLOR_ERROR)
        await _suspense_edit(ctx, COINFLIP_SUSPENSE, e)

    # ------------------------------------------------------------
    # DICE
    # ------------------------------------------------------------
    @commands.command(name="dice", aliases=["roll"])
    async def dice(self, ctx: commands.Context, bet: str):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        player_roll = random.randint(1, 6)
        bot_roll = random.randint(1, 6)
        if player_roll > bot_roll:
            await db.add_cash(ctx.author.id, ctx.guild.id, amount)
            outcome = random.choice(DICE_WIN_LINES).format(amount=fmt(amount))
            color = config.EMBED_COLOR_SUCCESS
        elif player_roll < bot_roll:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            outcome = random.choice(DICE_LOSE_LINES).format(amount=fmt(amount))
            color = config.EMBED_COLOR_ERROR
        else:
            outcome = "It's a tie — your bet is safe."
            color = config.EMBED_COLOR_WARN
        e = make_embed(title="🎲 Dice Roll", description=outcome, color=color)
        e.add_field(name="Your roll", value=str(player_roll))
        e.add_field(name="House roll", value=str(bot_roll))
        await _suspense_edit(ctx, DICE_SUSPENSE, e)

    # ------------------------------------------------------------
    # SLOTS
    # ------------------------------------------------------------
    @commands.command(name="slots", aliases=["slot"])
    async def slots(self, ctx: commands.Context, bet: str):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        symbols = ["🍒", "🍋", "🍇", "💎", "🔔", "7️⃣"]
        weights = [30, 25, 20, 10, 10, 5]
        reels = random.choices(symbols, weights=weights, k=3)

        if reels[0] == reels[1] == reels[2]:
            multiplier = {"🍒": 2, "🍋": 3, "🍇": 4, "🔔": 6, "💎": 10, "7️⃣": 20}[reels[0]]
            winnings = amount * multiplier
            await db.add_cash(ctx.author.id, ctx.guild.id, winnings)
            desc = random.choice(SLOTS_JACKPOT_LINES).format(amount=fmt(winnings), mult=multiplier)
            color = config.EMBED_COLOR_SUCCESS
        elif len(set(reels)) == 2:
            winnings = int(amount * 0.5)
            await db.add_cash(ctx.author.id, ctx.guild.id, winnings)
            desc = random.choice(SLOTS_PARTIAL_LINES).format(amount=fmt(winnings))
            color = config.EMBED_COLOR_WARN
        else:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            desc = random.choice(SLOTS_LOSE_LINES).format(amount=fmt(amount))
            color = config.EMBED_COLOR_ERROR

        e = make_embed(title="🎰 Slots", description=f"[ {' | '.join(reels)} ]\n\n{desc}", color=color)
        await _suspense_edit(ctx, SLOTS_SUSPENSE, e)

    # ------------------------------------------------------------
    # ROULETTE
    # ------------------------------------------------------------
    RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

    @commands.command(name="roulette", aliases=["rl"])
    async def roulette(self, ctx: commands.Context, bet: str, choice: str):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        choice_raw = choice.lower()
        # "green" is just shorthand for betting straight on 0 — route it through
        # the same number-bet path so the payout logic isn't duplicated/inconsistent.
        if choice_raw == "green":
            choice_raw = "0"

        number = random.randint(0, 36)
        color = "green" if number == 0 else ("red" if number in self.RED_NUMBERS else "black")

        won = False
        multiplier = 0
        if choice_raw in ("red", "black"):
            won = choice_raw == color
            multiplier = 2
        elif choice_raw in ("even", "odd"):
            if number != 0:
                won = (number % 2 == 0) == (choice_raw == "even")
            multiplier = 2
        elif choice_raw.isdigit() and 0 <= int(choice_raw) <= 36:
            won = int(choice_raw) == number
            multiplier = 36
        else:
            await ctx.send(embed=error_embed(
                "Choose `red`, `black`, `green`, `even`, `odd`, or a number 0-36."
            ))
            return

        if won:
            winnings = amount * multiplier
            await db.add_cash(ctx.author.id, ctx.guild.id, winnings)
            desc = random.choice(ROULETTE_WIN_LINES).format(number=number, color=color, amount=fmt(winnings))
            embed_color = config.EMBED_COLOR_SUCCESS
        else:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            desc = random.choice(ROULETTE_LOSE_LINES).format(number=number, color=color, amount=fmt(amount))
            embed_color = config.EMBED_COLOR_ERROR

        e = make_embed(title="🎡 Roulette", description=desc, color=embed_color)
        await _suspense_edit(ctx, ROULETTE_SUSPENSE, e, delay=1.6)

    # ------------------------------------------------------------
    # BLACKJACK (simplified, single round, dealer stands on 17)
    # ------------------------------------------------------------
    @commands.command(name="blackjack", aliases=["bj"])
    async def blackjack(self, ctx: commands.Context, bet: str):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return

        def draw():
            return random.randint(1, 11)

        def hand_value(cards):
            total = sum(cards)
            aces = cards.count(11)
            while total > 21 and aces:
                total -= 10
                aces -= 1
            return total

        player = [draw(), draw()]
        dealer = [draw(), draw()]

        while hand_value(player) < 17:
            player.append(draw())
            if hand_value(player) > 21:
                break

        while hand_value(dealer) < 17:
            dealer.append(draw())

        p_val, d_val = hand_value(player), hand_value(dealer)

        if p_val > 21:
            result = f"You busted with **{p_val}**. You lost **{fmt(amount)}**."
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            color = config.EMBED_COLOR_ERROR
        elif d_val > 21 or p_val > d_val:
            winnings = amount if p_val != 21 or len(player) != 2 else int(amount * 1.5)
            await db.add_cash(ctx.author.id, ctx.guild.id, winnings)
            result = f"You won with **{p_val}** vs dealer's **{d_val}**! You won **{fmt(winnings)}**."
            color = config.EMBED_COLOR_SUCCESS
        elif p_val == d_val:
            result = f"Push — both have **{p_val}**. Your bet is safe."
            color = config.EMBED_COLOR_WARN
        else:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            result = f"Dealer wins with **{d_val}** vs your **{p_val}**. You lost **{fmt(amount)}**."
            color = config.EMBED_COLOR_ERROR

        e = make_embed(title="🃏 Blackjack", description=result, color=color)
        e.add_field(name="Your hand", value=f"{player} = {p_val}")
        e.add_field(name="Dealer hand", value=f"{dealer} = {d_val}")
        await _suspense_edit(ctx, BLACKJACK_SUSPENSE, e, delay=1.4)

    # ------------------------------------------------------------
    # CRASH — pick a target multiplier, the rocket climbs and can
    # crash at any point. Cash out point >= your target = win.
    # Usage: d crash <bet> <target_multiplier>   e.g. d crash 1000 2.5
    # ------------------------------------------------------------
    @commands.command(name="crash")
    async def crash(self, ctx: commands.Context, bet: str, target: str = "2.0"):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        try:
            target_mult = round(float(target), 2)
        except ValueError:
            await ctx.send(embed=error_embed("Give a target multiplier, e.g. `d crash 1000 2.5`."))
            return
        if target_mult < 1.1 or target_mult > 50:
            await ctx.send(embed=error_embed("Target multiplier must be between `1.1` and `50`."))
            return

        r = random.random()
        if r < 0.03:
            crash_point = 1.00
        else:
            crash_point = min(round(0.97 / (1 - r), 2), 75.0)

        won = crash_point >= target_mult

        display_points = [
            round(1.0 + (crash_point - 1.0) * i / (CRASH_CLIMB_FRAMES + 1), 2)
            for i in range(1, CRASH_CLIMB_FRAMES + 1)
        ]
        display_points = [p for p in display_points if p < crash_point]

        msg = await ctx.send(embed=make_embed(
            title="🚀 Crash",
            description=f"Target: **{target_mult}x**\n\nLaunching...",
            color=config.EMBED_COLOR_WARN,
        ))
        for point in display_points:
            await asyncio.sleep(0.6)
            try:
                await msg.edit(embed=make_embed(
                    title="🚀 Crash",
                    description=f"Target: **{target_mult}x**\n\nClimbing... currently at **{point}x**",
                    color=config.EMBED_COLOR_WARN,
                ))
            except discord.HTTPException:
                pass

        await asyncio.sleep(0.6)
        if won:
            total_payout = int(amount * target_mult)
            profit = total_payout - amount
            await db.add_cash(ctx.author.id, ctx.guild.id, profit)
            desc = (
                f"💥 It crashed at **{crash_point}x** — right after your **{target_mult}x** cash-out!\n"
                f"You banked **{fmt(total_payout)}** total (**+{fmt(profit)}** profit)."
            )
            color = config.EMBED_COLOR_SUCCESS
        else:
            await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
            desc = (
                f"💥 It crashed at **{crash_point}x**, before your **{target_mult}x** target.\n"
                f"You lost **{fmt(amount)}**."
            )
            color = config.EMBED_COLOR_ERROR

        try:
            await msg.edit(embed=make_embed(title="🚀 Crash", description=desc, color=color))
        except discord.HTTPException:
            await ctx.send(embed=make_embed(title="🚀 Crash", description=desc, color=color))

    # ------------------------------------------------------------
    # MINES — 3 or 6 mines hidden among 20 tiles, reveal gems to
    # build a multiplier, cash out any time before hitting one.
    # Usage: d mines <bet> <3|6>
    # ------------------------------------------------------------
    @commands.command(name="mines")
    async def mines(self, ctx: commands.Context, bet: str, mine_count: int = 3):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        if mine_count not in (3, 6):
            await ctx.send(embed=error_embed("Choose `3` or `6` mines, e.g. `d mines 1000 6`."))
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        view = MinesView(ctx, amount, mine_count)
        e = make_embed(
            title="💣 Mines",
            description=(
                f"**{mine_count}** mines hidden among **{MinesView.TOTAL_TILES}** tiles. "
                f"Reveal gems to build your multiplier, or cash out any time before you hit one.\n\n"
                f"Current multiplier: **1.00x**"
            ),
            color=config.EMBED_COLOR_WARN,
        )
        view.message = await ctx.send(embed=e, view=view)

    # ------------------------------------------------------------
    # HI-LO — call higher/lower on each new card, chain correct
    # calls to grow a multiplier, cash out any time.
    # Usage: d hilo <bet>
    # ------------------------------------------------------------
    @commands.command(name="hilo", aliases=["hl"])
    async def hilo(self, ctx: commands.Context, bet: str):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return

        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        view = HiloView(ctx, amount)
        e = make_embed(
            title="🃏 Hi-Lo",
            description=(
                f"Your card: **{_card_label(view.current_card)}**\n\n"
                "Call whether the next card is higher or lower. Chain correct calls to grow "
                "your multiplier, and cash out whenever you like."
            ),
            color=config.EMBED_COLOR_WARN,
        )
        view.message = await ctx.send(embed=e, view=view)

    # ------------------------------------------------------------
    # PLINKO — drop a ball through 8 rows of pegs into a multiplier
    # slot. Higher risk = wider spread between edge and center payouts.
    # Usage: d plinko <bet> [low|medium|high]
    # ------------------------------------------------------------
    PLINKO_ROWS = 8
    PLINKO_MULTIPLIERS = {
        "low": [5.6, 2.1, 1.4, 1.1, 1.0, 1.1, 1.4, 2.1, 5.6],
        "medium": [13.0, 3.0, 1.3, 0.7, 0.4, 0.7, 1.3, 3.0, 13.0],
        "high": [29.0, 4.0, 1.5, 0.3, 0.2, 0.3, 1.5, 4.0, 29.0],
    }

    @commands.command(name="plinko")
    async def plinko(self, ctx: commands.Context, bet: str, risk: str = "medium"):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return
        risk = risk.lower()
        if risk not in self.PLINKO_MULTIPLIERS:
            await ctx.send(embed=error_embed("Choose a risk level: `low`, `medium`, or `high`."))
            return

        table = self.PLINKO_MULTIPLIERS[risk]
        path = [random.randint(0, 1) for _ in range(self.PLINKO_ROWS)]
        slot = sum(path)
        multiplier = table[slot]
        payout = int(amount * multiplier)
        net = payout - amount
        await db.add_cash(ctx.author.id, ctx.guild.id, net)

        path_display = " ".join("↘️" if step else "↙️" for step in path)
        slots_display = " ".join(
            f"**[{m}x]**" if i == slot else f"{m}x" for i, m in enumerate(table)
        )

        if net > 0:
            desc = random.choice(PLINKO_WIN_LINES).format(mult=multiplier, payout=fmt(payout))
            color = config.EMBED_COLOR_SUCCESS
        elif net == 0:
            desc = f"Landed in the **{multiplier}x** slot — you get your **{fmt(amount)}** bet back."
            color = config.EMBED_COLOR_WARN
        else:
            desc = random.choice(PLINKO_LOSE_LINES).format(mult=multiplier, payout=fmt(payout))
            color = config.EMBED_COLOR_ERROR

        e = make_embed(title=f"🔴 Plinko — {risk.title()} risk", description=f"{path_display}\n\n{desc}", color=color)
        e.add_field(name="Slot", value=f"{slot + 1}/{len(table)}", inline=True)
        e.add_field(name="Multiplier", value=f"{multiplier}x", inline=True)
        e.add_field(name="Payout ladder", value=slots_display, inline=False)
        await _suspense_edit(ctx, PLINKO_SUSPENSE, e, delay=1.5)

    # ------------------------------------------------------------
    # KENO — pick 1-10 numbers from 1-40, 10 are drawn, matches pay
    # out on a picks-size paytable.
    # Usage: d keno <bet> <numbers...>   e.g. d keno 1000 3 12 27 40
    # ------------------------------------------------------------
    KENO_POOL = 40
    KENO_DRAWN = 10
    KENO_MAX_PICKS = 10
    KENO_PAYTABLES = {
        1: {1: 2.5},
        2: {2: 5},
        3: {2: 1, 3: 25},
        4: {2: 1, 3: 5, 4: 60},
        5: {3: 2, 4: 15, 5: 150},
        6: {3: 1, 4: 5, 5: 60, 6: 500},
        7: {3: 1, 4: 3, 5: 20, 6: 150, 7: 1000},
        8: {4: 2, 5: 10, 6: 50, 7: 300, 8: 2000},
        9: {4: 1, 5: 5, 6: 25, 7: 150, 8: 750, 9: 5000},
        10: {5: 3, 6: 15, 7: 50, 8: 300, 9: 2500, 10: 10000},
    }

    @commands.command(name="keno")
    async def keno(self, ctx: commands.Context, bet: str, *picks: int):
        amount = await self._validate_bet(ctx, bet)
        if amount is None:
            return

        picks = list(dict.fromkeys(picks))  # dedupe, keep order
        if not (1 <= len(picks) <= self.KENO_MAX_PICKS):
            await ctx.send(embed=error_embed(
                f"Pick between 1 and {self.KENO_MAX_PICKS} numbers from 1-{self.KENO_POOL}, "
                f"e.g. `d keno 1000 3 17 29 40`."
            ))
            return
        if any(p < 1 or p > self.KENO_POOL for p in picks):
            await ctx.send(embed=error_embed(f"Numbers must be between 1 and {self.KENO_POOL}."))
            return

        drawn = set(random.sample(range(1, self.KENO_POOL + 1), self.KENO_DRAWN))
        matches = sum(1 for p in picks if p in drawn)
        paytable = self.KENO_PAYTABLES[len(picks)]
        multiplier = paytable.get(matches, 0)
        payout = int(amount * multiplier)
        net = payout - amount
        await db.add_cash(ctx.author.id, ctx.guild.id, net)

        drawn_display = ", ".join(str(n) for n in sorted(drawn))
        picks_display = ", ".join(f"**{p}**" if p in drawn else str(p) for p in picks)

        if net > 0:
            desc = random.choice(KENO_WIN_LINES).format(matches=matches, picks=len(picks), payout=fmt(payout))
            color = config.EMBED_COLOR_SUCCESS
        else:
            desc = random.choice(KENO_LOSE_LINES).format(matches=matches, picks=len(picks))
            color = config.EMBED_COLOR_ERROR

        e = make_embed(title="🔢 Keno", description=desc, color=color)
        e.add_field(name="Your picks", value=picks_display, inline=False)
        e.add_field(name="Drawn numbers", value=drawn_display, inline=False)
        e.add_field(name="Matches", value=f"{matches}/{len(picks)}", inline=True)
        e.add_field(name="Multiplier", value=f"{multiplier}x", inline=True)
        await _suspense_edit(ctx, KENO_SUSPENSE, e, delay=1.6)


async def setup(bot: commands.Bot):
    await bot.add_cog(Gambling(bot))
