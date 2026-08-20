import time
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time, fmt, jail_remaining


class Jobs(commands.Cog):
    """Work your shift at whatever player corporation employs you.

    Every job in the game is created by a player through their own
    corporation — see `d help corp` (or `d corp`) to found one and open
    positions. This cog just handles the job board and clocking in.
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="joblist", aliases=["jobs"])
    async def joblist(self, ctx: commands.Context):
        jobs = await db.corp_all_open_jobs(ctx.guild.id)
        if not jobs:
            await ctx.send(embed=error_embed(
                "No open jobs right now. Found a corporation with `corp create` and open one with `corp job add`."
            ))
            return
        lines = []
        for j in jobs:
            open_slots = j["slots_total"] - j["slots_filled"]
            edu = "no formal education" if j["min_education"] <= 0 else config.EDUCATION[j["min_education"] - 1]["name"]
            lines.append(
                f"`{j['job_id']}` **{j['title']}** @ {j['company_name']} (`#{j['company_id']}`) — "
                f"{fmt(j['salary'])}/shift, {open_slots} open, requires {edu}"
            )
        e = make_embed(title="💼 Open Jobs", description="\n".join(lines))
        e.set_footer(text=f"Apply with: corp apply <job_id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="apply")
    async def apply(self, ctx: commands.Context, job_id: int):
        """Shortcut for `corp apply <job_id>`."""
        corp_cog = self.bot.get_cog("Corp")
        if corp_cog is None:
            await ctx.send(embed=error_embed("The corp system isn't loaded."))
            return
        await ctx.invoke(corp_cog.corp_apply, job_id=job_id)

    @commands.command(name="work")
    async def work(self, ctx: commands.Context):
        user = await db.get_user(ctx.author.id, ctx.guild.id)

        corp_employee = await db.corp_get_employee_by_user(ctx.author.id, ctx.guild.id)
        if not corp_employee:
            await ctx.send(embed=error_embed(
                "You don't have a job yet. Use `jobs` to see open positions, then `corp apply <job_id>`."
            ))
            return

        jail_left = jail_remaining(user["jail_until"])
        if jail_left > 0:
            await ctx.send(embed=error_embed(
                f"🔒 You're in jail and can't work. You're free in **{human_time(jail_left)}** (or use `bail` to pay your way out)."
            ))
            return
        remaining = cooldown_remaining(user["last_work"], config.COOLDOWN_WORK)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You're still on shift cooldown. Try again in **{human_time(remaining)}**."))
            return

        company = await db.corp_get(corp_employee["company_id"])
        corp_job = await db.corp_get_job(corp_employee["job_id"])
        if company is None or company["status"] != "active":
            await db.corp_end_employment(corp_employee["employee_id"], reason="company_closed")
            await ctx.send(embed=error_embed("Your employer no longer exists. You've been let go — check `jobs` for a new one."))
            return

        pay = corp_employee["salary"]
        await db.add_cash(ctx.author.id, ctx.guild.id, pay)
        await db.corp_adjust_treasury(company["company_id"], -pay)
        company = await db.corp_get(company["company_id"])
        await db.corp_update(
            company["company_id"],
            expenses_total=company["expenses_total"] + pay,
            profit_total=company["profit_total"] - pay,
        )

        xp_gain = 10
        new_xp = user["job_xp"] + xp_gain
        new_level = user["job_level"]
        leveled_up = False
        while new_xp >= config.XP_PER_LEVEL:
            new_xp -= config.XP_PER_LEVEL
            new_level += 1
            leveled_up = True

        await db.update_user(
            ctx.author.id, ctx.guild.id,
            last_work=int(time.time()), job_xp=new_xp, job_level=new_level,
        )

        desc = (
            f"You worked a shift as **{corp_job['title']}** at **{company['name']}** and earned **{fmt(pay)}**.\n"
            f"(Added to {company['name']}'s payroll expenses.)"
        )
        if leveled_up:
            desc += f"\n\n🌟 You leveled up! You're now job level **{new_level}**."
        await ctx.send(embed=success_embed(desc, title="💼 Work Complete"))

    @commands.command(name="quit")
    async def quit_job(self, ctx: commands.Context):
        """Shortcut for `corp quit`."""
        corp_cog = self.bot.get_cog("Corp")
        if corp_cog is None:
            await ctx.send(embed=error_embed("The corp system isn't loaded."))
            return
        await ctx.invoke(corp_cog.corp_quit)


async def setup(bot: commands.Bot):
    await bot.add_cog(Jobs(bot))
