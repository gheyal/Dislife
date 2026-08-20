import time
import random
import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, cooldown_remaining, human_time, fmt

# --- Local tuning for the player-created corporation system. Move into
# config.py later if you want these configurable per-server. ---
CORP_CREATION_COST = 5000
CORP_DEFAULT_SHARES = 100_000
CORP_MAX_EXTERNAL_OWNERSHIP = 0.49          # founder never auto-loses control below 51%
CORP_COLLECT_COOLDOWN = 60 * 60 * 6          # 6 hours between revenue collections
CORP_BASE_EMPLOYEE_CAP = 5
CORP_EXPAND_BASE_COST = 10_000
CORP_EXPAND_SLOTS_PER_LEVEL = 5
CORP_EXPAND_VALUE_BOOST = 0.10
CORP_DEMAND_MIN, CORP_DEMAND_MAX = 0.6, 1.3   # random demand swing per collection
CORP_MAX_COLLECT_REVENUE = 100_000            # hard cap on revenue earned in a single collection
CORP_GOV_PROJECT_COUNT = 3
CORP_GOV_PROJECT_DURATION = 60 * 60 * 24 * 3  # 3 days to bid
CORP_BOARD_SEAT_MIN_PCT = 0.05                # need >=5% to get a board seat
CORP_DIVEST_FEE_PCT = 0.10                    # fee taken out of a divest payout

# Permissions an owner can hand out to a trusted employee. The owner can
# always do everything regardless of these flags.
CORP_PERMS = {
    "hire":     "Review applications, hire, and fire employees",
    "jobs":     "Open, close, and edit job listings",
    "products": "Add and manage products & services",
    "collect":  "Collect company revenue",
    "invest":   "Accept or reject investment requests",
    "expand":   "Spend treasury funds to expand the company",
}


def _edu_name(level: int) -> str:
    if level <= 0:
        return "no formal education"
    try:
        return config.EDUCATION[level - 1]["name"]
    except (IndexError, AttributeError):
        return f"education level {level}"


async def _company_or_error(ctx, company_id: int):
    company = await db.corp_get(company_id)
    if company is None or company["status"] != "active":
        await ctx.send(embed=error_embed("No active corporation with that ID. Check `corp list`."))
        return None
    return company


async def _authorized(ctx, company, perm: str = None) -> bool:
    """True if the caller is the owner, or an employee who's been granted
    `perm` by the owner. Sends an error and returns False otherwise."""
    if str(ctx.author.id) == company["owner_id"]:
        return True
    if perm:
        employee = await db.corp_get_employee_by_user(ctx.author.id, ctx.guild.id)
        if employee and employee["company_id"] == company["company_id"]:
            if await db.corp_has_perm(employee["employee_id"], perm):
                return True
    await ctx.send(embed=error_embed(
        "Only the owner — or an employee with the right permission — can do that. "
        "See `corp perms` and `corp permit`."
    ))
    return False


class Corp(commands.Cog):
    """Found and run your own player corporation — jobs, employees, products, stock, and government contracts.

    Every corp command lives under `corp <action> ...`, e.g. `corp create`, `corp job add`, `corp collect`.
    Run `corp` on its own for a quick command map.
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ----------------------------------------------------------------
    # ROOT
    # ----------------------------------------------------------------
    @commands.group(name="corp", invoke_without_command=True)
    async def corp(self, ctx: commands.Context):
        e = make_embed(
            title="🏭 Corporations — Quick Guide",
            description=(
                "**Starting out**\n"
                f"`corp create <name> | <description> | <industry> | <hq>` — found a company (costs {fmt(CORP_CREATION_COST)})\n"
                "`corp job add <id> <salary> <slots> <min_education> <title>` — open a position\n"
                "`corp product add` / `corp service add` — add something to sell (needed to earn revenue)\n"
                f"`corp collect <id>` — collect revenue on a cooldown (capped at {fmt(CORP_MAX_COLLECT_REVENUE)}/collection)\n"
                "*(losses drain the treasury, then the owner's own cash — if neither can cover it, the company goes bankrupt)*\n\n"
                "**Working there**\n"
                "`jobs` — see every open job across the server\n"
                "`corp apply <job_id>` → owner runs `corp hire <application_id>`\n"
                "`work` — work your shift  •  `corp quit` — resign\n\n"
                "**Ownership & investing**\n"
                "`corp fund <id> <amount>` — owner tops up their own company's treasury\n"
                "`corp invest <id> <amount>` → owner runs `corp acceptinvest <id>`\n"
                "`corp shares <id>` / `corp board <id>` — see who owns what\n"
                "`corp divest <id> <shares>` — cash out shares you hold\n\n"
                "**Delegating**\n"
                "`corp permit <employee_id> <perm>` — let an employee hire, manage jobs/products, "
                "collect, review investments, or expand on your behalf\n\n"
                "Run `corp info <id>` for a full snapshot of any company."
            ),
        )
        e.set_footer(text=f"{config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    # ----------------------------------------------------------------
    # COMPANY CREATION & INFO
    # ----------------------------------------------------------------
    @corp.command(name="create")
    async def corp_create(self, ctx: commands.Context, *, details: str):
        """corp create <name> | <description> | <industry> | <headquarters>"""
        parts = [p.strip() for p in details.split("|")]
        if len(parts) < 4 or not all(parts[:4]):
            await ctx.send(embed=error_embed(
                "Format: `corp create <name> | <description> | <industry> | <headquarters>`"
            ))
            return
        name, description, industry, hq = parts[0], parts[1], parts[2], parts[3]
        if len(name) > 60:
            await ctx.send(embed=error_embed("Company name is too long (max 60 characters)."))
            return
        existing = await db.corp_get_by_name(ctx.guild.id, name)
        if existing:
            await ctx.send(embed=error_embed("A company with that name already exists."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < CORP_CREATION_COST:
            await ctx.send(embed=error_embed(
                f"Founding a company costs {fmt(CORP_CREATION_COST)}. You have {fmt(user['cash'])}."
            ))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -CORP_CREATION_COST)
        company_id = await db.corp_create(
            ctx.guild.id, ctx.author.id, name, description, industry, hq, CORP_DEFAULT_SHARES
        )
        await db.corp_update(company_id, treasury=CORP_CREATION_COST, employee_capacity=CORP_BASE_EMPLOYEE_CAP)
        await ctx.send(embed=success_embed(
            f"🏭 **{name}** is founded! You're the owner. ({fmt(CORP_CREATION_COST)} was deducted from your cash.)\n"
            f"Add a job with `corp job add {company_id} <salary> <slots> <min_education> <title>`.",
            title="Corporation Founded",
        ))

    @corp.command(name="list", aliases=["companies"])
    async def corp_list(self, ctx: commands.Context, *, industry: str = None):
        companies = await db.corp_list(ctx.guild.id, industry)
        if not companies:
            await ctx.send(embed=error_embed("No corporations exist yet. Be the first with `corp create`."))
            return
        lines = [
            f"`{c['company_id']}` **{c['name']}** ({c['industry']}) — value {fmt(c['value'])}"
            for c in companies[:20]
        ]
        e = make_embed(title="🏭 Player Corporations", description="\n".join(lines))
        e.set_footer(text=f"Details: corp info <id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @corp.command(name="info")
    async def corp_info(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        employees = await db.corp_employees_for_company(company_id)
        products = await db.corp_products_for_company(company_id, "product")
        services = await db.corp_products_for_company(company_id, "service")
        founder_shares = await db.corp_founder_shares(company_id)
        founder_pct = founder_shares / company["total_shares"] * 100 if company["total_shares"] else 0

        e = make_embed(title=f"🏭 {company['name']}", description=company["description"] or "No description.")
        e.add_field(name="Industry", value=company["industry"] or "—", inline=True)
        e.add_field(name="Headquarters", value=company["headquarters"] or "—", inline=True)
        e.add_field(name="Owner", value=f"<@{company['owner_id']}>", inline=True)
        e.add_field(name="Company Value", value=fmt(company["value"]), inline=True)
        e.add_field(name="Treasury", value=fmt(company["treasury"]), inline=True)
        e.add_field(name="Founder Ownership", value=f"{founder_pct:.1f}%", inline=True)
        e.add_field(name="Revenue (lifetime)", value=fmt(company["revenue_total"]), inline=True)
        e.add_field(name="Expenses (lifetime)", value=fmt(company["expenses_total"]), inline=True)
        e.add_field(name="Profit (lifetime)", value=fmt(company["profit_total"]), inline=True)
        e.add_field(name="Employees", value=f"{len(employees)} / {company['employee_capacity']}", inline=True)
        e.add_field(name="Products / Services", value=f"{len(products)} / {len(services)}", inline=True)
        e.add_field(name="Status", value=company["status"].title(), inline=True)
        e.set_footer(text=f"corp job list {company_id} • corp shares {company_id} • corp board {company_id}")
        await ctx.send(embed=e)

    @corp.command(name="mine")
    async def corp_mine(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        owned = await db.corp_owned_by(member.id, ctx.guild.id)
        employee = await db.corp_get_employee_by_user(member.id, ctx.guild.id)
        lines = []
        if owned:
            lines.append("**Owned:**")
            for c in owned:
                lines.append(f"`{c['company_id']}` **{c['name']}** — value {fmt(c['value'])}")
        if employee:
            company = await db.corp_get(employee["company_id"])
            job = await db.corp_get_job(employee["job_id"])
            lines.append("\n**Employed at:**")
            lines.append(f"`{company['company_id']}` **{company['name']}** as {job['title']} ({fmt(employee['salary'])}/shift)")
        if not lines:
            await ctx.send(embed=error_embed(f"{member.display_name} doesn't own or work at any corporation."))
            return
        await ctx.send(embed=make_embed(title=f"🧑‍💼 {member.display_name}'s Corporations", description="\n".join(lines)))

    @corp.command(name="close")
    async def corp_close(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        if str(ctx.author.id) != company["owner_id"]:
            await ctx.send(embed=error_embed("Only the owner can close the company."))
            return
        await db.corp_end_all_employment(company_id)
        await db.corp_update(company_id, status="closed")
        await db.corp_log(company_id, ctx.guild.id, "closed", f"{company['name']} was closed by its owner.")
        await ctx.send(embed=success_embed(f"**{company['name']}** has been closed. All employees were let go."))

    # ----------------------------------------------------------------
    # JOBS
    # ----------------------------------------------------------------
    @corp.group(name="job", invoke_without_command=True)
    async def corp_job(self, ctx: commands.Context, company_id: int = None):
        if company_id is None:
            await ctx.send(embed=error_embed("Use `corp job add <...>` or `corp job list <company_id>`."))
            return
        await ctx.invoke(self.corp_job_list, company_id=company_id)

    @corp_job.command(name="add")
    async def corp_job_add(self, ctx: commands.Context, company_id: int, salary: int, slots: int, min_education: int, *, title_desc: str):
        """corp job add <company_id> <salary> <slots> <min_education> <title> [| description]"""
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "jobs"):
            return
        if salary <= 0 or slots <= 0:
            await ctx.send(embed=error_embed("Salary and slots must be positive."))
            return
        if min_education < 0 or min_education > len(getattr(config, "EDUCATION", [])):
            await ctx.send(embed=error_embed("Invalid min_education tier."))
            return
        parts = title_desc.split("|", 1)
        title = parts[0].strip()
        description = parts[1].strip() if len(parts) > 1 else ""
        current_jobs = await db.corp_jobs_for_company(company_id)
        current_slots = sum(j["slots_total"] for j in current_jobs)
        if current_slots + slots > company["employee_capacity"]:
            await ctx.send(embed=error_embed(
                f"That would exceed your employee capacity ({company['employee_capacity']}). "
                f"Use `corp expand {company_id}` to grow it."
            ))
            return
        job_id = await db.corp_add_job(company_id, title, description, salary, min_education, slots)
        await db.corp_log(company_id, ctx.guild.id, "job_created", f"Opened '{title}' ({slots} slot(s)).")
        await ctx.send(embed=success_embed(
            f"Created job **{title}** (`#{job_id}`) — {fmt(salary)}/shift, {slots} slot(s), "
            f"requires {_edu_name(min_education)}."
        ))

    @corp_job.command(name="list")
    async def corp_job_list(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        jobs = await db.corp_jobs_for_company(company_id)
        if not jobs:
            await ctx.send(embed=error_embed("This company has no open positions yet."))
            return
        lines = []
        for j in jobs:
            open_slots = j["slots_total"] - j["slots_filled"]
            lines.append(
                f"`{j['job_id']}` **{j['title']}** — {fmt(j['salary'])}/shift, "
                f"{open_slots}/{j['slots_total']} open, requires {_edu_name(j['min_education'])}"
            )
        e = make_embed(title=f"💼 Jobs at {company['name']}", description="\n".join(lines))
        e.set_footer(text=f"Apply with: corp apply <job_id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    # ----------------------------------------------------------------
    # APPLICATIONS & HIRING
    # ----------------------------------------------------------------
    @corp.command(name="apply")
    async def corp_apply(self, ctx: commands.Context, job_id: int):
        job = await db.corp_get_job(job_id)
        if job is None or not job["active"]:
            await ctx.send(embed=error_embed("That job doesn't exist or isn't open anymore."))
            return
        company = await db.corp_get(job["company_id"])
        if company is None or company["status"] != "active":
            await ctx.send(embed=error_embed("That company is no longer active."))
            return
        if job["slots_filled"] >= job["slots_total"]:
            await ctx.send(embed=error_embed("All slots for that position are filled."))
            return
        existing_employee = await db.corp_get_employee_by_user(ctx.author.id, ctx.guild.id)
        if existing_employee:
            await ctx.send(embed=error_embed("You already work at a company. `corp quit` first if you want to switch."))
            return
        if await db.corp_has_pending_application(job_id, ctx.author.id):
            await ctx.send(embed=error_embed("You already have a pending application for this job."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["education_level"] < job["min_education"]:
            await ctx.send(embed=error_embed(
                f"**{job['title']}** requires **{_edu_name(job['min_education'])}**. "
                f"You currently have **{_edu_name(user['education_level'])}** — you can still apply, "
                f"but you'll be marked as underqualified to the owner."
            ))
        application_id = await db.corp_apply(
            job["company_id"], job_id, ctx.author.id, ctx.guild.id, user["education_level"], user["job_level"]
        )
        await ctx.send(embed=success_embed(
            f"Application submitted for **{job['title']}** at **{company['name']}** (`#{application_id}`). "
            f"The owner will review it."
        ))

    @corp.command(name="applications", aliases=["apps"])
    async def corp_applications(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "hire"):
            return
        apps = await db.corp_pending_applications(company_id)
        if not apps:
            await ctx.send(embed=error_embed("No pending applications."))
            return
        lines = []
        for a in apps[:15]:
            job = await db.corp_get_job(a["job_id"])
            qualified = "✅" if a["education_snapshot"] >= job["min_education"] else "⚠️ underqualified"
            lines.append(
                f"`{a['application_id']}` <@{a['applicant_id']}> → **{job['title']}** "
                f"({_edu_name(a['education_snapshot'])}, job lvl {a['job_level_snapshot']}) {qualified}"
            )
        e = make_embed(title=f"📋 Applications — {company['name']}", description="\n".join(lines))
        e.set_footer(text="corp hire <id> to accept, corp reject <id> to decline")
        await ctx.send(embed=e)

    @corp.command(name="hire")
    async def corp_hire(self, ctx: commands.Context, application_id: int):
        application = await db.corp_get_application(application_id)
        if application is None or application["status"] != "pending":
            await ctx.send(embed=error_embed("No pending application with that ID."))
            return
        company = await db.corp_get(application["company_id"])
        if not await _authorized(ctx, company, "hire"):
            return
        job = await db.corp_get_job(application["job_id"])
        if job["slots_filled"] >= job["slots_total"]:
            await ctx.send(embed=error_embed("That position's slots are already full."))
            return
        existing_employee = await db.corp_get_employee_by_user(int(application["applicant_id"]), ctx.guild.id)
        if existing_employee:
            await ctx.send(embed=error_embed("That applicant already works at another company."))
            return
        await db.corp_resolve_application(application_id, "accepted")
        await db.corp_hire(company["company_id"], job["job_id"], int(application["applicant_id"]), ctx.guild.id, job["salary"])
        await db.corp_log(
            company["company_id"], ctx.guild.id, "employee_hired",
            f"<@{application['applicant_id']}> was hired as {job['title']}.",
        )
        await ctx.send(embed=success_embed(f"<@{application['applicant_id']}> was hired as **{job['title']}**! 🎉"))

    @corp.command(name="reject")
    async def corp_reject(self, ctx: commands.Context, application_id: int):
        application = await db.corp_get_application(application_id)
        if application is None or application["status"] != "pending":
            await ctx.send(embed=error_embed("No pending application with that ID."))
            return
        company = await db.corp_get(application["company_id"])
        if not await _authorized(ctx, company, "hire"):
            return
        await db.corp_resolve_application(application_id, "rejected")
        await ctx.send(embed=success_embed("Application rejected."))

    @corp.command(name="myapplications", aliases=["myapps"])
    async def corp_myapplications(self, ctx: commands.Context):
        apps = await db.corp_user_applications(ctx.author.id, ctx.guild.id)
        if not apps:
            await ctx.send(embed=error_embed("You haven't applied to any corp jobs."))
            return
        lines = []
        for a in apps:
            job = await db.corp_get_job(a["job_id"])
            company = await db.corp_get(a["company_id"])
            lines.append(f"`#{a['application_id']}` **{job['title']}** @ {company['name']} — {a['status']}")
        await ctx.send(embed=make_embed(title="📋 Your Applications", description="\n".join(lines)))

    @corp.command(name="employees")
    async def corp_employees(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        employees = await db.corp_employees_for_company(company_id)
        if not employees:
            await ctx.send(embed=error_embed("This company has no employees yet."))
            return
        lines = []
        for emp in employees:
            job = await db.corp_get_job(emp["job_id"])
            perms = await db.corp_get_perms(emp["employee_id"])
            perm_note = f" — perms: {', '.join(sorted(perms))}" if perms else ""
            lines.append(f"`{emp['employee_id']}` <@{emp['user_id']}> — {job['title']} ({fmt(emp['salary'])}/shift){perm_note}")
        await ctx.send(embed=make_embed(title=f"👥 Employees — {company['name']}", description="\n".join(lines)))

    @corp.command(name="quit")
    async def corp_quit(self, ctx: commands.Context):
        employee = await db.corp_get_employee_by_user(ctx.author.id, ctx.guild.id)
        if not employee:
            await ctx.send(embed=error_embed("You don't work at a corporation."))
            return
        company = await db.corp_get(employee["company_id"])
        await db.corp_end_employment(employee["employee_id"], reason="resigned")
        await db.corp_log(company["company_id"], ctx.guild.id, "employee_left", f"<@{ctx.author.id}> resigned.")
        await ctx.send(embed=success_embed(f"You resigned from **{company['name']}**."))

    @corp.command(name="fire")
    async def corp_fire(self, ctx: commands.Context, employee_id: int):
        employee = await db.corp_get_employee(employee_id)
        if employee is None or employee["status"] != "active":
            await ctx.send(embed=error_embed("No active employee with that ID."))
            return
        company = await db.corp_get(employee["company_id"])
        if not await _authorized(ctx, company, "hire"):
            return
        await db.corp_end_employment(employee_id, reason="fired")
        await db.corp_log(company["company_id"], ctx.guild.id, "employee_fired", f"<@{employee['user_id']}> was fired.")
        await ctx.send(embed=success_embed(f"<@{employee['user_id']}> was removed from **{company['name']}**."))

    # ----------------------------------------------------------------
    # EMPLOYEE PERMISSIONS (delegation)
    # ----------------------------------------------------------------
    @corp.command(name="permissions", aliases=["perms"])
    async def corp_permissions(self, ctx: commands.Context, employee_id: int = None):
        if employee_id is None:
            lines = [f"`{key}` — {desc}" for key, desc in CORP_PERMS.items()]
            await ctx.send(embed=make_embed(
                title="🔑 Available Corp Permissions",
                description="\n".join(lines) + "\n\nGrant with `corp permit <employee_id> <perm>`.",
            ))
            return
        employee = await db.corp_get_employee(employee_id)
        if employee is None or employee["status"] != "active":
            await ctx.send(embed=error_embed("No active employee with that ID."))
            return
        perms = await db.corp_get_perms(employee_id)
        desc = ", ".join(f"`{p}`" for p in sorted(perms)) if perms else "No permissions granted."
        await ctx.send(embed=make_embed(title=f"🔑 Permissions — Employee #{employee_id}", description=desc))

    @corp.command(name="permit", aliases=["grant"])
    async def corp_permit(self, ctx: commands.Context, employee_id: int, permission: str):
        employee = await db.corp_get_employee(employee_id)
        if employee is None or employee["status"] != "active":
            await ctx.send(embed=error_embed("No active employee with that ID."))
            return
        company = await db.corp_get(employee["company_id"])
        if str(ctx.author.id) != company["owner_id"]:
            await ctx.send(embed=error_embed("Only the owner can grant permissions."))
            return
        permission = permission.lower()
        if permission not in CORP_PERMS:
            await ctx.send(embed=error_embed("Unknown permission. Check `corp permissions` for the list."))
            return
        await db.corp_grant_perm(employee_id, permission)
        await db.corp_log(
            company["company_id"], ctx.guild.id, "permission_granted",
            f"<@{employee['user_id']}> was granted the `{permission}` permission.",
        )
        await ctx.send(embed=success_embed(f"<@{employee['user_id']}> can now **{CORP_PERMS[permission]}**."))

    @corp.command(name="unpermit", aliases=["ungrant"])
    async def corp_unpermit(self, ctx: commands.Context, employee_id: int, permission: str):
        employee = await db.corp_get_employee(employee_id)
        if employee is None:
            await ctx.send(embed=error_embed("No employee with that ID."))
            return
        company = await db.corp_get(employee["company_id"])
        if str(ctx.author.id) != company["owner_id"]:
            await ctx.send(embed=error_embed("Only the owner can revoke permissions."))
            return
        permission = permission.lower()
        await db.corp_revoke_perm(employee_id, permission)
        await ctx.send(embed=success_embed(f"Revoked `{permission}` from <@{employee['user_id']}>."))

    # ----------------------------------------------------------------
    # PRODUCTS / SERVICES
    # ----------------------------------------------------------------
    async def _add_product(self, ctx, company_id, price, name_desc, kind):
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "products"):
            return
        if price <= 0:
            await ctx.send(embed=error_embed("Price must be positive."))
            return
        parts = name_desc.split("|", 1)
        name = parts[0].strip()
        description = parts[1].strip() if len(parts) > 1 else ""
        await db.corp_add_product(company_id, kind, name, description, price)
        await db.corp_log(company_id, ctx.guild.id, f"{kind}_created", f"Added {kind} '{name}' at {fmt(price)}.")
        await ctx.send(embed=success_embed(f"Added {kind} **{name}** at {fmt(price)} to **{company['name']}**."))

    @corp.group(name="product", invoke_without_command=True)
    async def corp_product(self, ctx: commands.Context, company_id: int = None):
        if company_id is None:
            await ctx.send(embed=error_embed("Use `corp product add <...>` or `corp products <company_id>`."))
            return
        await ctx.invoke(self.corp_products, company_id=company_id)

    @corp_product.command(name="add")
    async def corp_product_add(self, ctx: commands.Context, company_id: int, price: int, *, name_desc: str):
        """corp product add <company_id> <price> <name> [| description]"""
        await self._add_product(ctx, company_id, price, name_desc, "product")

    @corp.group(name="service", invoke_without_command=True)
    async def corp_service(self, ctx: commands.Context, company_id: int = None):
        if company_id is None:
            await ctx.send(embed=error_embed("Use `corp service add <...>` or `corp products <company_id>`."))
            return
        await ctx.invoke(self.corp_products, company_id=company_id)

    @corp_service.command(name="add")
    async def corp_service_add(self, ctx: commands.Context, company_id: int, price: int, *, name_desc: str):
        """corp service add <company_id> <price> <name> [| description]"""
        await self._add_product(ctx, company_id, price, name_desc, "service")

    @corp.command(name="products")
    async def corp_products(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        products = await db.corp_products_for_company(company_id)
        if not products:
            await ctx.send(embed=error_embed("No products or services yet."))
            return
        lines = [f"`{p['product_id']}` **{p['name']}** ({p['kind']}) — {fmt(p['price'])}" for p in products]
        await ctx.send(embed=make_embed(title=f"📦 Products & Services — {company['name']}", description="\n".join(lines)))

    # ----------------------------------------------------------------
    # REVENUE / COLLECTION / EXPANSION
    # ----------------------------------------------------------------
    @corp.command(name="collect")
    async def corp_collect(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "collect"):
            return
        remaining = cooldown_remaining(company["last_collect"], CORP_COLLECT_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"Revenue isn't ready to collect yet. Try again in **{human_time(remaining)}**."))
            return

        products = await db.corp_products_for_company(company_id)
        employees = await db.corp_employees_for_company(company_id)
        if not products:
            await ctx.send(embed=error_embed("You need at least one product or service before you can generate revenue."))
            return

        demand = random.uniform(CORP_DEMAND_MIN, CORP_DEMAND_MAX)
        employee_factor = 1 + (len(employees) * 0.08)
        base_catalog_value = sum(p["price"] for p in products)
        revenue = int(base_catalog_value * demand * employee_factor * 0.15)
        revenue = min(revenue, CORP_MAX_COLLECT_REVENUE)
        payroll_expense = sum(e["salary"] for e in employees) * 2  # approximate upkeep since the last collection
        operating_expense = int(revenue * 0.10)
        expenses = payroll_expense + operating_expense
        profit = revenue - expenses

        raw_treasury = company["treasury"] + revenue - expenses
        owner_id = int(company["owner_id"])
        owner_covered = 0
        bankrupt = False

        if raw_treasury >= 0:
            new_treasury = raw_treasury
        else:
            # Losses exceed what's in the treasury — the shortfall comes out
            # of the owner's own pocket to keep the company running.
            shortfall = -raw_treasury
            owner = await db.get_user(owner_id, ctx.guild.id)
            owner_covered = min(owner["cash"], shortfall)
            if owner_covered > 0:
                await db.add_cash(owner_id, ctx.guild.id, -owner_covered)
            if owner_covered < shortfall:
                # Even the owner's full cash balance couldn't cover the loss —
                # the corporation is bankrupt.
                bankrupt = True
                new_treasury = 0
            else:
                new_treasury = 0

        await db.corp_update(
            company_id,
            treasury=new_treasury,
            revenue_total=company["revenue_total"] + revenue,
            expenses_total=company["expenses_total"] + expenses,
            profit_total=company["profit_total"] + profit,
            last_collect=int(time.time()),
        )

        if bankrupt:
            await db.corp_end_all_employment(company_id)
            await db.corp_wipe_shares(company_id)
            await db.corp_update(company_id, status="bankrupt", value=0, treasury=0)
            await db.corp_log(
                company_id, ctx.guild.id, "bankrupt",
                f"Went bankrupt after a {fmt(profit)} loss the owner couldn't cover. "
                f"All employees were let go and shareholder equity was wiped out.",
            )
            desc = (
                f"**Revenue:** {fmt(revenue)}\n**Expenses:** {fmt(expenses)}\n**Profit:** {fmt(profit)}\n\n"
                f"💥 The loss wiped out the treasury, and even draining <@{owner_id}>'s "
                f"entire cash balance ({fmt(owner_covered)}) wasn't enough to cover it.\n"
                f"**{company['name']} has gone bankrupt.** All employees were let go and "
                f"shareholders lost their stake."
            )
            await ctx.send(embed=make_embed(title=f"💥 {company['name']} — Bankrupt", description=desc, color=config.EMBED_COLOR_ERROR))
            return

        new_value = await db.corp_touch_value(company_id)
        value_change = new_value - company["value"]
        trend = "📈 up" if value_change > 0 else ("📉 down" if value_change < 0 else "flat")

        holdings = await db.corp_shareholdings(company_id)
        payout_note = ""
        if holdings and profit > 0:
            total_external_shares = sum(h["shares"] for h in holdings)
            external_pct = min(CORP_MAX_EXTERNAL_OWNERSHIP, total_external_shares / company["total_shares"])
            dividend_pool = int(profit * external_pct)
            if dividend_pool > 0:
                for h in holdings:
                    share_of_pool = h["shares"] / total_external_shares if total_external_shares else 0
                    cut = int(dividend_pool * share_of_pool)
                    if cut > 0:
                        await db.add_cash(int(h["holder_id"]), ctx.guild.id, cut)
                payout_note = f"\n**{fmt(dividend_pool)}** was paid out to shareholders as dividends."

        await db.corp_log(
            company_id, ctx.guild.id, "revenue_collected",
            f"Collected {fmt(revenue)} revenue, {fmt(expenses)} expenses, {fmt(profit)} profit.",
        )

        owner_note = ""
        if owner_covered > 0:
            owner_note = f"\n⚠️ <@{owner_id}> covered a **{fmt(owner_covered)}** loss out of pocket to keep the treasury above zero."
        cap_note = f"\n📊 Revenue is capped at {fmt(CORP_MAX_COLLECT_REVENUE)} per collection." if revenue >= CORP_MAX_COLLECT_REVENUE else ""

        desc = (
            f"**Revenue:** {fmt(revenue)}\n**Expenses:** {fmt(expenses)}\n**Profit:** {fmt(profit)}\n"
            f"**New Treasury:** {fmt(new_treasury)}\n**New Value:** {fmt(new_value)} ({trend} {fmt(abs(value_change))}){payout_note}{owner_note}{cap_note}"
        )
        await ctx.send(embed=success_embed(desc, title=f"💵 {company['name']} — Collection Report"))

    @corp.command(name="expand")
    async def corp_expand(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "expand"):
            return
        cost = CORP_EXPAND_BASE_COST * (company["expansion_level"] + 1)
        if company["treasury"] < cost:
            await ctx.send(embed=error_embed(
                f"Expansion costs {fmt(cost)} from the company treasury. Treasury: {fmt(company['treasury'])}. "
                f"Use `corp collect {company_id}` to build up funds."
            ))
            return
        new_level = company["expansion_level"] + 1
        new_capacity = company["employee_capacity"] + CORP_EXPAND_SLOTS_PER_LEVEL
        new_treasury = company["treasury"] - cost
        await db.corp_update(
            company_id,
            treasury=new_treasury,
            expansion_level=new_level,
            employee_capacity=new_capacity,
        )
        company = await db.corp_get(company_id)
        boosted_value = int(company["value"] * (1 + CORP_EXPAND_VALUE_BOOST))
        await db.corp_update(company_id, value=boosted_value)
        await db.corp_log(company_id, ctx.guild.id, "expanded", f"Expanded to level {new_level} (cost {fmt(cost)}).")
        await ctx.send(embed=success_embed(
            f"**{company['name']}** expanded! Employee capacity is now **{new_capacity}**. "
            f"Cost: {fmt(cost)}."
        ))

    # ----------------------------------------------------------------
    # STOCK / OWNERSHIP / BOARD OF DIRECTORS
    # ----------------------------------------------------------------
    @corp.command(name="shares")
    async def corp_shares(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        holdings = await db.corp_shareholdings(company_id)
        founder_shares = await db.corp_founder_shares(company_id)
        total = company["total_shares"]
        lines = [f"**Founder** <@{company['owner_id']}> — {founder_shares / total * 100:.1f}% ({founder_shares} shares)"]
        for h in sorted(holdings, key=lambda r: -r["shares"]):
            lines.append(f"<@{h['holder_id']}> — {h['shares'] / total * 100:.1f}% ({h['shares']} shares)")
        e = make_embed(title=f"📈 Ownership — {company['name']}", description="\n".join(lines))
        e.set_footer(text=f"Total shares: {total:,}  •  Share value: {fmt(company['value'] / total if total else 0)}")
        await ctx.send(embed=e)

    @corp.command(name="board")
    async def corp_board(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        holdings = await db.corp_shareholdings(company_id)
        founder_shares = await db.corp_founder_shares(company_id)
        total = company["total_shares"] or 1
        board = [{"holder": f"<@{company['owner_id']}>", "pct": founder_shares / total}]
        for h in holdings:
            pct = h["shares"] / total
            if pct >= CORP_BOARD_SEAT_MIN_PCT:
                board.append({"holder": f"<@{h['holder_id']}>", "pct": pct})
        board.sort(key=lambda b: -b["pct"])
        lines = [f"{b['holder']} — {b['pct']*100:.1f}% voting power" for b in board]
        e = make_embed(
            title=f"🪑 Board of Directors — {company['name']}",
            description="\n".join(lines) if lines else "No board members yet.",
        )
        e.set_footer(text=f"Board seats require ≥{CORP_BOARD_SEAT_MIN_PCT*100:.0f}% ownership, earned by investing")
        await ctx.send(embed=e)

    @corp.command(name="invest")
    async def corp_invest(self, ctx: commands.Context, company_id: int, amount: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        if str(ctx.author.id) == company["owner_id"]:
            await ctx.send(embed=error_embed(
                "You already own this company, so you can't request shares in it. "
                f"To put your own cash into it, use `corp fund {company_id} {amount}` instead."
            ))
            return
        if amount <= 0:
            await ctx.send(embed=error_embed("Investment amount must be positive."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < amount:
            await ctx.send(embed=error_embed(f"You don't have enough cash. Your cash: {fmt(user['cash'])}"))
            return
        if company["value"] <= 0:
            await ctx.send(embed=error_embed("This company has no measurable value yet — nothing to invest in."))
            return
        holdings = await db.corp_shareholdings(company_id)
        total_external = sum(h["shares"] for h in holdings)
        proposed_shares = int((amount / company["value"]) * company["total_shares"])
        proposed_shares = max(1, proposed_shares)
        if (total_external + proposed_shares) / company["total_shares"] > CORP_MAX_EXTERNAL_OWNERSHIP:
            await ctx.send(embed=error_embed(
                f"That investment would push outside ownership above the {CORP_MAX_EXTERNAL_OWNERSHIP*100:.0f}% cap. Try a smaller amount."
            ))
            return
        request_id = await db.corp_request_investment(company_id, ctx.author.id, ctx.guild.id, amount, proposed_shares)
        await ctx.send(embed=success_embed(
            f"Investment request `#{request_id}` submitted: {fmt(amount)} for ~{proposed_shares / company['total_shares'] * 100:.2f}% "
            f"of **{company['name']}**. Awaiting owner (or a permitted employee's) approval."
        ))

    @corp.command(name="fund")
    async def corp_fund(self, ctx: commands.Context, company_id: int, amount: int):
        """corp fund <company_id> <amount> — owner puts their own cash into the company treasury.
        No shares are issued (you already own the company); this just grows the treasury and,
        in turn, the company's value."""
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        if str(ctx.author.id) != company["owner_id"]:
            await ctx.send(embed=error_embed(
                f"Only the owner can self-fund the company. Did you mean `corp invest {company_id} {amount}`?"
            ))
            return
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < amount:
            await ctx.send(embed=error_embed(f"You don't have enough cash. Your cash: {fmt(user['cash'])}"))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -amount)
        await db.corp_adjust_treasury(company_id, amount)
        new_value = await db.corp_touch_value(company_id)
        await db.corp_log(
            company_id, ctx.guild.id, "owner_funded",
            f"Owner injected {fmt(amount)} of personal cash into the treasury.",
        )
        await ctx.send(embed=success_embed(
            f"You put **{fmt(amount)}** of your own cash into **{company['name']}**'s treasury.\n"
            f"New treasury: {fmt(company['treasury'] + amount)}  •  New value: {fmt(new_value)}"
        ))

    @corp.command(name="divest")
    async def corp_divest(self, ctx: commands.Context, company_id: int, shares: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        holding = await db.corp_get_shareholding(company_id, ctx.author.id)
        if holding is None or holding["shares"] <= 0:
            await ctx.send(embed=error_embed("You don't hold any shares in that company."))
            return
        if shares <= 0 or shares > holding["shares"]:
            await ctx.send(embed=error_embed(f"You hold {holding['shares']} shares. Enter a valid amount to sell."))
            return
        share_value = company["value"] / company["total_shares"] if company["total_shares"] else 0
        gross = int(share_value * shares)
        fee = int(gross * CORP_DIVEST_FEE_PCT)
        payout = max(0, gross - fee)
        if payout > company["treasury"]:
            await ctx.send(embed=error_embed(
                f"The company treasury ({fmt(company['treasury'])}) can't cover a {fmt(payout)} payout right now. Try fewer shares."
            ))
            return
        await db.corp_remove_shares(company_id, ctx.author.id, shares)
        await db.corp_adjust_treasury(company_id, -payout)
        await db.add_cash(ctx.author.id, ctx.guild.id, payout)
        await db.corp_touch_value(company_id)
        await db.corp_log(
            company_id, ctx.guild.id, "divested",
            f"<@{ctx.author.id}> sold {shares} shares back for {fmt(payout)}.",
        )
        await ctx.send(embed=success_embed(
            f"Sold **{shares}** shares of **{company['name']}** for {fmt(payout)} "
            f"(a {int(CORP_DIVEST_FEE_PCT*100)}% exit fee applies)."
        ))

    @corp.command(name="investments")
    async def corp_investments(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "invest"):
            return
        requests = await db.corp_pending_investment_requests(company_id)
        if not requests:
            await ctx.send(embed=error_embed("No pending investment requests."))
            return
        lines = [
            f"`{r['request_id']}` <@{r['investor_id']}> — {fmt(r['amount'])} for "
            f"{r['shares_requested'] / company['total_shares'] * 100:.2f}%"
            for r in requests
        ]
        e = make_embed(title=f"💰 Investment Requests — {company['name']}", description="\n".join(lines))
        e.set_footer(text="corp acceptinvest <id> / corp rejectinvest <id>")
        await ctx.send(embed=e)

    @corp.command(name="acceptinvest")
    async def corp_acceptinvest(self, ctx: commands.Context, request_id: int):
        request = await db.corp_get_investment_request(request_id)
        if request is None or request["status"] != "pending":
            await ctx.send(embed=error_embed("No pending investment request with that ID."))
            return
        company = await db.corp_get(request["company_id"])
        if not await _authorized(ctx, company, "invest"):
            return
        investor = await db.get_user(int(request["investor_id"]), ctx.guild.id)
        if investor["cash"] < request["amount"]:
            await db.corp_resolve_investment_request(request_id, "rejected")
            await ctx.send(embed=error_embed("Investor no longer has sufficient funds. Request auto-rejected."))
            return
        holdings = await db.corp_shareholdings(request["company_id"])
        total_external = sum(h["shares"] for h in holdings)
        if (total_external + request["shares_requested"]) / company["total_shares"] > CORP_MAX_EXTERNAL_OWNERSHIP:
            await db.corp_resolve_investment_request(request_id, "rejected")
            await ctx.send(embed=error_embed("Accepting this would exceed the external ownership cap. Request auto-rejected."))
            return

        await db.add_cash(int(request["investor_id"]), ctx.guild.id, -request["amount"])
        await db.corp_adjust_treasury(company["company_id"], request["amount"])
        await db.corp_add_shares(company["company_id"], ctx.guild.id, int(request["investor_id"]), request["shares_requested"])
        await db.corp_resolve_investment_request(request_id, "accepted")
        await db.corp_touch_value(company["company_id"])
        await db.corp_log(
            company["company_id"], ctx.guild.id, "investment_accepted",
            f"<@{request['investor_id']}> invested {fmt(request['amount'])} for "
            f"{request['shares_requested'] / company['total_shares'] * 100:.2f}%.",
        )
        await ctx.send(embed=success_embed(
            f"Accepted <@{request['investor_id']}>'s investment of {fmt(request['amount'])}. Shares issued."
        ))

    @corp.command(name="rejectinvest")
    async def corp_rejectinvest(self, ctx: commands.Context, request_id: int):
        request = await db.corp_get_investment_request(request_id)
        if request is None or request["status"] != "pending":
            await ctx.send(embed=error_embed("No pending investment request with that ID."))
            return
        company = await db.corp_get(request["company_id"])
        if not await _authorized(ctx, company, "invest"):
            return
        await db.corp_resolve_investment_request(request_id, "rejected")
        await db.corp_log(
            company["company_id"], ctx.guild.id, "investment_rejected",
            f"Investment request from <@{request['investor_id']}> was rejected.",
        )
        await ctx.send(embed=success_embed("Investment request rejected. No money or shares changed hands."))

    @corp.command(name="myinvestments")
    async def corp_myinvestments(self, ctx: commands.Context):
        requests = await db.corp_user_investment_requests(ctx.author.id, ctx.guild.id)
        if not requests:
            await ctx.send(embed=error_embed("You haven't requested to invest in any company."))
            return
        lines = []
        for r in requests:
            company = await db.corp_get(r["company_id"])
            lines.append(f"`#{r['request_id']}` {fmt(r['amount'])} in **{company['name']}** — {r['status']}")
        await ctx.send(embed=make_embed(title="💼 Your Investment Requests", description="\n".join(lines)))

    # ----------------------------------------------------------------
    # GOVERNMENT PROJECTS
    # ----------------------------------------------------------------
    @corp.command(name="govlist", aliases=["govprojects"])
    async def corp_govlist(self, ctx: commands.Context):
        projects = await db.corp_gov_open_projects(ctx.guild.id)
        if not projects:
            projects = await self._seed_gov_projects(ctx.guild.id)
        lines = []
        for p in projects:
            lines.append(
                f"`{p['project_id']}` **{p['name']}** ({p['industry']}) — budget {fmt(p['budget'])}, "
                f"needs value ≥{fmt(p['min_value'])} & {p['min_employees']}+ employees"
            )
        e = make_embed(title="🏛️ Government Projects", description="\n".join(lines))
        e.set_footer(text="First company that meets the requirements wins instantly: corp govbid <project_id> <company_id>")
        await ctx.send(embed=e)

    async def _seed_gov_projects(self, guild_id: int):
        templates = [
            ("City Transit Upgrade", "Modernize public transit infrastructure.", "Transportation"),
            ("Municipal Cloud Migration", "Migrate city services to the cloud.", "Technology"),
            ("Downtown Housing Development", "Build affordable public housing.", "Construction"),
            ("Public Water Treatment Expansion", "Expand the water treatment plant.", "Infrastructure"),
            ("Community Health Initiative", "Roll out public health services.", "Public Services"),
        ]
        chosen = random.sample(templates, min(CORP_GOV_PROJECT_COUNT, len(templates)))
        created = []
        for name, desc, industry in chosen:
            budget = random.randint(20_000, 150_000)
            min_value = random.randint(5_000, 40_000)
            min_employees = random.randint(1, 5)
            project_id = await db.corp_gov_create_project(
                guild_id, name, desc, industry, budget, min_value, min_employees, CORP_GOV_PROJECT_DURATION
            )
            created.append(await db.corp_gov_get_project(project_id))
        return created

    @corp.command(name="govbid")
    async def corp_govbid(self, ctx: commands.Context, project_id: int, company_id: int):
        """corp govbid <project_id> <company_id> — bid on a government project.
        If your company meets the requirements, it wins the project immediately —
        no waiting for a bidding window to close."""
        project = await db.corp_gov_get_project(project_id)
        if project is None or project["status"] != "open":
            await ctx.send(embed=error_embed("No open government project with that ID."))
            return
        company = await _company_or_error(ctx, company_id)
        if not company or not await _authorized(ctx, company, "expand"):
            return
        employees = await db.corp_employees_for_company(company_id)
        if company["value"] < project["min_value"] or len(employees) < project["min_employees"]:
            await ctx.send(embed=error_embed(
                f"**{company['name']}** doesn't meet the requirements "
                f"(needs value ≥{fmt(project['min_value'])} and {project['min_employees']}+ employees)."
            ))
            return

        # Requirements met — the project starts right away, awarded to this company.
        await db.corp_gov_bid(project_id, company_id)
        await db.corp_gov_resolve_project(project_id, company_id)
        await db.corp_adjust_treasury(company_id, project["budget"])
        company = await db.corp_get(company_id)
        await db.corp_update(
            company_id,
            revenue_total=company["revenue_total"] + project["budget"],
            profit_total=company["profit_total"] + project["budget"],
        )
        await db.corp_touch_value(company_id)
        await db.corp_log(
            company_id, ctx.guild.id, "government_project_won",
            f"Won government project '{project['name']}' worth {fmt(project['budget'])}.",
        )
        await ctx.send(embed=success_embed(
            f"🏛️ **{company['name']}** met the requirements and won **{project['name']}** on the spot! "
            f"Awarded {fmt(project['budget'])}."
        ))

    # ----------------------------------------------------------------
    # HISTORY
    # ----------------------------------------------------------------
    @corp.command(name="history")
    async def corp_history(self, ctx: commands.Context, company_id: int):
        company = await _company_or_error(ctx, company_id)
        if not company:
            return
        events = await db.corp_history(company_id, limit=15)
        if not events:
            await ctx.send(embed=error_embed("No history recorded yet."))
            return
        lines = [f"<t:{e['created_at']}:R> — {e['description']}" for e in events]
        await ctx.send(embed=make_embed(title=f"📜 History — {company['name']}", description="\n".join(lines)))


async def setup(bot: commands.Bot):
    await bot.add_cog(Corp(bot))
