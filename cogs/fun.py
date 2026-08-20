import time
import random
import asyncio
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time, fmt, jail_remaining


CRIME_SCENARIOS_WIN = [
    "You pickpocketed a distracted tourist",
    "You hacked a vending machine",
    "You ran a slick street hustle",
    "You sold counterfeit sneakers",
    "You cracked a small safe",
]
CRIME_SCENARIOS_LOSE = [
    "You got caught shoplifting",
    "The police spotted you mid-heist",
    "Your hustle fell apart in front of witnesses",
    "You tripped the store alarm",
    "A security guard chased you down",
]

EIGHT_BALL_RESPONSES = [
    "It is certain.", "Without a doubt.", "You may rely on it.", "Yes, definitely.",
    "As I see it, yes.", "Most likely.", "Outlook good.", "Signs point to yes.",
    "Reply hazy, try again.", "Ask again later.", "Better not tell you now.",
    "Cannot predict now.", "Don't count on it.", "My reply is no.",
    "My sources say no.", "Outlook not so good.", "Very doubtful.",
]

RPS_CHOICES = {
    "rock": "🪨", "paper": "📄", "scissors": "✂️",
    "r": "🪨", "p": "📄", "s": "✂️",
}
RPS_BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
RPS_NORMALIZE = {"r": "rock", "p": "paper", "s": "scissors", "rock": "rock", "paper": "paper", "scissors": "scissors"}
RPS_WIN_LINES = [
    "{p} crushes {b}. You win!",
    "{p} smoothly beats {b}. Nice one!",
    "{p} takes it against {b}. You've got this down.",
]
RPS_LOSE_LINES = [
    "{p} loses to {b}. Better luck next time.",
    "{b} beats {p}. Tough break.",
    "{b} takes the round over {p}.",
]

TRIVIA_QUESTIONS = [
    {"q": "What is the capital of France?", "a": ["paris"]},
    {"q": "How many continents are there on Earth?", "a": ["7", "seven"]},
    {"q": "What planet is known as the Red Planet?", "a": ["mars"]},
    {"q": "What's the largest ocean on Earth?", "a": ["pacific", "pacific ocean"]},
    {"q": "How many legs does a spider have?", "a": ["8", "eight"]},
    {"q": "What language is primarily used to build Discord bots in this project?", "a": ["python"]},
    {"q": "What's the chemical symbol for gold?", "a": ["au"]},
    {"q": "How many minutes are in a full day?", "a": ["1440"]},
    {"q": "What's the smallest prime number?", "a": ["2", "two"]},
    {"q": "In Islam, how many daily prayers (salah) are obligatory?", "a": ["5", "five"]},
]
TRIVIA_REWARD_MIN = 150
TRIVIA_REWARD_MAX = 500
TRIVIA_TIMEOUT_SECONDS = 20
TRIVIA_COOLDOWN_SECONDS = 45


class Fun(commands.Cog):
    """Crime, robbery, and other flavor commands to round out your DisLife."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._trivia_cooldowns: dict[int, float] = {}  # user_id -> last trivia answer time

    @commands.command(name="crime")
    async def crime(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        jail_left = jail_remaining(user["jail_until"])
        if jail_left > 0:
            await ctx.send(embed=error_embed(
                f"🔒 You're in jail and can't pull off another job. Free in **{human_time(jail_left)}** (or use `bail`)."
            ))
            return
        remaining = cooldown_remaining(user["last_crime"], config.COOLDOWN_CRIME)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"Lay low a bit longer. Try again in **{human_time(remaining)}**."))
            return

        await db.update_user(ctx.author.id, ctx.guild.id, last_crime=int(time.time()))
        success = random.random() < 0.55

        if success:
            amount = random.randint(200, 3000)
            await db.add_cash(ctx.author.id, ctx.guild.id, amount)
            scenario = random.choice(CRIME_SCENARIOS_WIN)
            await ctx.send(embed=success_embed(f"{scenario} and made **{fmt(amount)}**! 🕶️"))
        else:
            fine = random.randint(150, 2000)
            user = await db.get_user(ctx.author.id, ctx.guild.id)
            fine = min(fine, user["cash"])
            await db.add_cash(ctx.author.id, ctx.guild.id, -fine)
            jail_time = random.randint(config.JAIL_TIME_MIN, config.JAIL_TIME_MAX)
            await db.set_jail(ctx.author.id, ctx.guild.id, int(time.time()) + jail_time)
            scenario = random.choice(CRIME_SCENARIOS_LOSE)
            await ctx.send(embed=error_embed(
                f"{scenario}. You paid a **{fmt(fine)}** fine and got locked up for **{human_time(jail_time)}**. 🚔"
            ))

    @commands.command(name="rob")
    async def rob(self, ctx: commands.Context, member: discord.Member):
        if member.bot or member.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't rob that person."))
            return
        robber = await db.get_user(ctx.author.id, ctx.guild.id)
        jail_left = jail_remaining(robber["jail_until"])
        if jail_left > 0:
            await ctx.send(embed=error_embed(
                f"🔒 You're in jail and can't rob anyone. Free in **{human_time(jail_left)}** (or use `bail`)."
            ))
            return
        remaining = cooldown_remaining(robber["last_crime"], config.COOLDOWN_CRIME)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You need to lay low. Try again in **{human_time(remaining)}**."))
            return
        target = await db.get_user(member.id, ctx.guild.id)
        if target["cash"] < 500:
            await ctx.send(embed=error_embed(f"{member.display_name} doesn't have enough cash on hand to rob."))
            return

        await db.update_user(ctx.author.id, ctx.guild.id, last_crime=int(time.time()))
        success = random.random() < 0.4

        if success:
            stolen = random.randint(int(target["cash"] * 0.05), int(target["cash"] * 0.25))
            stolen = max(stolen, 1)
            await db.add_cash(member.id, ctx.guild.id, -stolen)
            await db.add_cash(ctx.author.id, ctx.guild.id, stolen)
            await ctx.send(embed=success_embed(f"You robbed **{fmt(stolen)}** from {member.display_name}! 💸"))
        else:
            fine = random.randint(200, 1500)
            fine = min(fine, robber["cash"])
            await db.add_cash(ctx.author.id, ctx.guild.id, -fine)
            jail_time = random.randint(config.JAIL_TIME_MIN, config.JAIL_TIME_MAX)
            await db.set_jail(ctx.author.id, ctx.guild.id, int(time.time()) + jail_time)
            await ctx.send(embed=error_embed(
                f"You got caught robbing {member.display_name}, paid **{fmt(fine)}** in fines, and got locked up for **{human_time(jail_time)}**. 🚔"
            ))

    @commands.command(name="jail")
    async def jail_status(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.get_user(member.id, ctx.guild.id)
        remaining = jail_remaining(user["jail_until"])
        if remaining <= 0:
            await ctx.send(embed=success_embed(f"{member.display_name} isn't in jail. 🔓"))
            return
        cost = remaining * config.BAIL_COST_PER_SECOND
        desc = f"🔒 {member.display_name} is locked up for **{human_time(remaining)}** more."
        if member.id == ctx.author.id:
            desc += f"\n\nUse `bail` to pay **{fmt(cost)}** and get out now."
        await ctx.send(embed=error_embed(desc))

    @commands.command(name="bail")
    async def bail(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        remaining = jail_remaining(user["jail_until"])
        if remaining <= 0:
            await ctx.send(embed=error_embed("You're not in jail."))
            return
        cost = remaining * config.BAIL_COST_PER_SECOND
        if user["cash"] < cost:
            await ctx.send(embed=error_embed(
                f"Bailing out costs **{fmt(cost)}** and you only have {fmt(user['cash'])}. Wait it out or earn more cash."
            ))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -cost)
        await db.set_jail(ctx.author.id, ctx.guild.id, 0)
        await ctx.send(embed=success_embed(f"You paid **{fmt(cost)}** bail and walked free. 🔓"))

    @commands.command(name="8ball")
    async def eight_ball(self, ctx: commands.Context, *, question: str):
        answer = random.choice(EIGHT_BALL_RESPONSES)
        e = make_embed(title="🎱 Magic 8-Ball", description=f"**Q:** {question}\n**A:** {answer}")
        await ctx.send(embed=e)

    @commands.command(name="lifestatus", aliases=["life"])
    async def lifestatus(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        user = await db.get_user(member.id, ctx.guild.id)
        properties = await db.get_user_properties(member.id, ctx.guild.id)
        vehicles = await db.get_user_vehicles(member.id, ctx.guild.id)
        companies = await db.get_user_companies(member.id, ctx.guild.id)
        net = await db.net_worth(member.id, ctx.guild.id)

        e = make_embed(title=f"🧬 {member.display_name}'s Life")
        e.add_field(name="Job", value=user["job"] or "Unemployed", inline=True)
        e.add_field(name="Job Level", value=str(user["job_level"]), inline=True)
        e.add_field(name="Gang", value="In a gang" if user["gang_id"] else "None", inline=True)
        e.add_field(name="Properties Owned", value=str(len(properties)), inline=True)
        e.add_field(name="Vehicles Owned", value=str(len(vehicles)), inline=True)
        e.add_field(name="Businesses Owned", value=str(len(companies)), inline=True)
        jail_left = jail_remaining(user["jail_until"])
        e.add_field(name="Jail Status", value=f"🔒 {human_time(jail_left)} left" if jail_left > 0 else "🔓 Free", inline=True)
        e.add_field(name="Daily Streak", value=f"🔥 {user['daily_streak']} day(s)", inline=True)
        e.add_field(name="Net Worth", value=fmt(net), inline=False)
        e.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=e)


    @commands.command(name="rps")
    async def rps(self, ctx: commands.Context, choice: str = None):
        if choice is None or choice.lower() not in RPS_NORMALIZE:
            await ctx.send(embed=error_embed("Choose `rock`, `paper`, or `scissors` — e.g. `d rps rock`."))
            return
        player = RPS_NORMALIZE[choice.lower()]
        bot_choice = random.choice(["rock", "paper", "scissors"])
        p_emoji, b_emoji = RPS_CHOICES[player], RPS_CHOICES[bot_choice]

        if player == bot_choice:
            desc = f"You: {p_emoji}  vs  Me: {b_emoji}\n\nIt's a tie — great minds think alike."
            color = config.EMBED_COLOR_WARN
        elif RPS_BEATS[player] == bot_choice:
            line = random.choice(RPS_WIN_LINES).format(p=p_emoji, b=b_emoji)
            desc = f"You: {p_emoji}  vs  Me: {b_emoji}\n\n{line}"
            color = config.EMBED_COLOR_SUCCESS
        else:
            line = random.choice(RPS_LOSE_LINES).format(p=p_emoji, b=b_emoji)
            desc = f"You: {p_emoji}  vs  Me: {b_emoji}\n\n{line}"
            color = config.EMBED_COLOR_ERROR

        await ctx.send(embed=make_embed(title="✊ Rock Paper Scissors", description=desc, color=color))

    @commands.command(name="trivia")
    async def trivia(self, ctx: commands.Context):
        last = self._trivia_cooldowns.get(ctx.author.id, 0)
        remaining = TRIVIA_COOLDOWN_SECONDS - (time.time() - last)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"Catch your breath. Try again in **{int(remaining)}s**."))
            return

        question = random.choice(TRIVIA_QUESTIONS)
        await ctx.send(embed=make_embed(
            title="🧠 Trivia",
            description=f"{question['q']}\n\nYou have **{TRIVIA_TIMEOUT_SECONDS}s** to answer in this channel.",
        ))

        def check(m: discord.Message):
            return m.author.id == ctx.author.id and m.channel.id == ctx.channel.id

        self._trivia_cooldowns[ctx.author.id] = time.time()

        try:
            reply = await self.bot.wait_for("message", check=check, timeout=TRIVIA_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            await ctx.send(embed=error_embed(f"Time's up! The answer was **{question['a'][0]}**."))
            return

        if reply.content.strip().lower() in question["a"]:
            reward = random.randint(TRIVIA_REWARD_MIN, TRIVIA_REWARD_MAX)
            await db.add_cash(ctx.author.id, ctx.guild.id, reward)
            await ctx.send(embed=success_embed(f"Correct! You earned **{fmt(reward)}**. 🧠💰"))
        else:
            await ctx.send(embed=error_embed(f"Not quite — the answer was **{question['a'][0]}**."))


async def setup(bot: commands.Bot):
    await bot.add_cog(Fun(bot))
