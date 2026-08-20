import time
import random
import discord
from discord.ext import commands

import config
import database as db
from .utils import (
    make_embed, error_embed, success_embed, fmt,
    cooldown_remaining, human_time, jail_remaining,
)


def vehicle_by_id(vid: int):
    return next((v for v in config.VEHICLES if v["id"] == vid), None)


def insurance_plan_by_name(name: str):
    return next((p for p in config.VEHICLE_INSURANCE_PLANS if p["name"].lower() == name.lower()), None)


class Vehicles(commands.Cog):
    """Buy, sell, drive, fuel, repair, insure — and steal — cars, bikes, boats, and planes."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="dealership", aliases=["vehicles", "garage_shop"])
    async def dealership(self, ctx: commands.Context, vtype: str = None):
        vtype = vtype.lower() if vtype else None
        valid_types = {"bike", "car", "boat", "plane"}
        if vtype and vtype not in valid_types:
            await ctx.send(embed=error_embed("Type must be one of: bike, car, boat, plane."))
            return

        items = [v for v in config.VEHICLES if not vtype or v["type"] == vtype]
        lines = []
        current_type = None
        for v in items:
            if v["type"] != current_type:
                current_type = v["type"]
                emoji = config.VEHICLE_TYPE_EMOJI[current_type]
                lines.append(f"\n{emoji} **{current_type.title()}s**")
            lines.append(f"`{v['id']}` {v['name']} — {fmt(v['price'])}")

        e = make_embed(title="🚘 Vehicle Dealership", description="\n".join(lines))
        e.set_footer(text=f"Buy with: d buyvehicle <id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="buyvehicle", aliases=["buycar"])
    async def buyvehicle(self, ctx: commands.Context, vehicle_id: int):
        v = vehicle_by_id(vehicle_id)
        if v is None:
            await ctx.send(embed=error_embed("Invalid vehicle ID. Check `dealership`."))
            return
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < v["price"]:
            await ctx.send(embed=error_embed(f"You need {fmt(v['price'])}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -v["price"])
        await db.buy_vehicle(ctx.author.id, ctx.guild.id, v["id"], v["price"])
        emoji = config.VEHICLE_TYPE_EMOJI[v["type"]]
        await ctx.send(embed=success_embed(f"You bought a **{v['name']}** {emoji} for {fmt(v['price'])}!"))

    @commands.command(name="garage")
    async def garage(self, ctx: commands.Context, member: discord.Member = None):
        member = member or ctx.author
        owned = await db.get_user_vehicles(member.id, ctx.guild.id)
        if not owned:
            await ctx.send(embed=error_embed(f"{member.display_name}'s garage is empty."))
            return
        now = int(time.time())
        lines = []
        for row in owned:
            v = vehicle_by_id(row["vehicle_id"])
            emoji = config.VEHICLE_TYPE_EMOJI[v["type"]]
            insured = f"🛡️ {row['insurance_plan']}" if row["insured_until"] and row["insured_until"] > now else "no insurance"
            lines.append(
                f"`#{row['entry_id']}` {emoji} **{v['name']}** — bought for {fmt(row['purchased_price'])}\n"
                f"　⛽ {row['fuel']}/{config.VEHICLE_FUEL_CAPACITY} · 🔧 {row['condition']}/{config.VEHICLE_CONDITION_MAX} · "
                f"🛣️ {row['mileage']:,} mi · {insured}"
            )
        e = make_embed(title=f"🏎️ {member.display_name}'s Garage", description="\n".join(lines))
        e.set_footer(text=f"drive/refuel/repair/insure/claim <id>  •  {config.FOOTER_TEXT}")
        await ctx.send(embed=e)

    @commands.command(name="sellvehicle", aliases=["sellcar"])
    async def sellvehicle(self, ctx: commands.Context, entry_id: int):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        condition_factor = row["condition"] / config.VEHICLE_CONDITION_MAX
        sale_price = int(row["purchased_price"] * 0.7 * condition_factor)
        await db.sell_vehicle(entry_id)
        await db.add_cash(ctx.author.id, ctx.guild.id, sale_price)
        await ctx.send(embed=success_embed(
            f"You sold your **{v['name']}** for {fmt(sale_price)} (70% resale, adjusted for condition)."
        ))

    @commands.command(name="drive")
    async def drive(self, ctx: commands.Context, entry_id: int):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        if row["fuel"] < config.VEHICLE_FUEL_PER_DRIVE:
            await ctx.send(embed=error_embed(
                f"Your **{v['name']}** is too low on fuel ({row['fuel']}/{config.VEHICLE_FUEL_CAPACITY}). Use `refuel {entry_id}`."
            ))
            return

        new_fuel = max(0, row["fuel"] - config.VEHICLE_FUEL_PER_DRIVE)
        miles = random.randint(*config.VEHICLE_MILEAGE_PER_DRIVE)
        new_mileage = row["mileage"] + miles
        new_condition = row["condition"]
        desc = f"You took your **{v['name']}** out for a drive — **{miles} miles**, -{config.VEHICLE_FUEL_PER_DRIVE} fuel."

        traits = await db.get_user_traits(ctx.author.id, ctx.guild.id)
        incident_chance = max(0.0, config.VEHICLE_INCIDENT_CHANCE + db.trait_modifier(traits, "vehicle_incident_pct"))
        if random.random() < incident_chance:
            damage = random.randint(config.VEHICLE_DAMAGE_MIN, config.VEHICLE_DAMAGE_MAX)
            new_condition = max(0, row["condition"] - damage)
            desc += (
                f"\n\n⚠️ Fender bender! Condition dropped **{damage}** points "
                f"(now {new_condition}/{config.VEHICLE_CONDITION_MAX})."
            )
            if row["insured_until"] and row["insured_until"] > int(time.time()):
                plan = insurance_plan_by_name(row["insurance_plan"] or "")
                if plan:
                    repair_estimate = int(v["price"] * config.VEHICLE_REPAIR_COST_PCT_PER_POINT * damage)
                    payout = int(repair_estimate * plan["payout_pct"])
                    if payout > 0:
                        await db.add_cash(ctx.author.id, ctx.guild.id, payout)
                        desc += f"\n🛡️ Your **{plan['name']}** insurance covered {fmt(payout)} automatically."

        await db.update_vehicle(entry_id, fuel=new_fuel, mileage=new_mileage, condition=new_condition)
        await ctx.send(embed=success_embed(desc, title="🚗 Drive Complete"))

    @commands.command(name="refuel")
    async def refuel(self, ctx: commands.Context, entry_id: int, amount: int = None):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        missing = config.VEHICLE_FUEL_CAPACITY - row["fuel"]
        if missing <= 0:
            await ctx.send(embed=error_embed("That vehicle's tank is already full."))
            return
        amount = missing if amount is None else max(1, min(amount, missing))
        cost = amount * config.VEHICLE_FUEL_PRICE_PER_UNIT
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < cost:
            await ctx.send(embed=error_embed(f"Adding {amount} fuel costs {fmt(cost)}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -cost)
        await db.update_vehicle(entry_id, fuel=row["fuel"] + amount)
        await ctx.send(embed=success_embed(
            f"Refueled your **{v['name']}** by **{amount}** for {fmt(cost)}. "
            f"Tank: {row['fuel'] + amount}/{config.VEHICLE_FUEL_CAPACITY}."
        ))

    @commands.command(name="repair")
    async def repair(self, ctx: commands.Context, entry_id: int, amount: int = None):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        missing = config.VEHICLE_CONDITION_MAX - row["condition"]
        if missing <= 0:
            await ctx.send(embed=error_embed("That vehicle is already in perfect condition."))
            return
        amount = missing if amount is None else max(1, min(amount, missing))
        cost = int(v["price"] * config.VEHICLE_REPAIR_COST_PCT_PER_POINT * amount)
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < cost:
            await ctx.send(embed=error_embed(f"Repairing {amount} points costs {fmt(cost)}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -cost)
        await db.update_vehicle(entry_id, condition=row["condition"] + amount)
        await ctx.send(embed=success_embed(
            f"Repaired your **{v['name']}** by **{amount}** points for {fmt(cost)}. "
            f"Condition: {row['condition'] + amount}/{config.VEHICLE_CONDITION_MAX}."
        ))

    @commands.command(name="insure")
    async def insure(self, ctx: commands.Context, entry_id: int, *, plan_name: str = None):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        if plan_name is None:
            lines = [
                f"**{p['name']}** — {fmt(int(v['price'] * p['cost_pct']))}/week, "
                f"covers {int(p['payout_pct'] * 100)}% of damage or theft loss"
                for p in config.VEHICLE_INSURANCE_PLANS
            ]
            e = make_embed(title=f"🛡️ Insurance Plans — {v['name']}", description="\n".join(lines))
            e.set_footer(text=f"insure {entry_id} <plan name>  •  {config.FOOTER_TEXT}")
            await ctx.send(embed=e)
            return
        plan = insurance_plan_by_name(plan_name)
        if plan is None:
            await ctx.send(embed=error_embed("Unknown plan. Run `insure <id>` with no plan name to see options."))
            return
        cost = int(v["price"] * plan["cost_pct"])
        user = await db.get_user(ctx.author.id, ctx.guild.id)
        if user["cash"] < cost:
            await ctx.send(embed=error_embed(f"{plan['name']} coverage costs {fmt(cost)}, you have {fmt(user['cash'])}."))
            return
        await db.add_cash(ctx.author.id, ctx.guild.id, -cost)
        await db.update_vehicle(entry_id, insurance_plan=plan["name"], insured_until=int(time.time()) + plan["duration"])
        await ctx.send(embed=success_embed(
            f"Your **{v['name']}** is covered by **{plan['name']}** insurance for {human_time(plan['duration'])}."
        ))

    @commands.command(name="claim")
    async def claim(self, ctx: commands.Context, entry_id: int):
        owned = await db.get_user_vehicles(ctx.author.id, ctx.guild.id)
        row = next((r for r in owned if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed("You don't own a vehicle with that ID. Check `garage`."))
            return
        v = vehicle_by_id(row["vehicle_id"])
        if not row["insured_until"] or row["insured_until"] < int(time.time()):
            await ctx.send(embed=error_embed(f"Your **{v['name']}** isn't currently insured. Use `insure {entry_id}`."))
            return
        if row["condition"] >= config.VEHICLE_CONDITION_MAX:
            await ctx.send(embed=error_embed("No damage to claim on — that vehicle is in perfect condition."))
            return
        remaining = cooldown_remaining(row["last_claim"], config.VEHICLE_INSURANCE_CLAIM_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"You already filed a claim recently. Try again in **{human_time(remaining)}**."))
            return

        plan = insurance_plan_by_name(row["insurance_plan"] or "")
        damage_points = config.VEHICLE_CONDITION_MAX - row["condition"]
        repair_estimate = int(v["price"] * config.VEHICLE_REPAIR_COST_PCT_PER_POINT * damage_points)
        payout = int(repair_estimate * plan["payout_pct"])
        await db.add_cash(ctx.author.id, ctx.guild.id, payout)
        await db.update_vehicle(entry_id, condition=config.VEHICLE_CONDITION_MAX, last_claim=int(time.time()))
        await ctx.send(embed=success_embed(
            f"Claim approved! You received **{fmt(payout)}** and your **{v['name']}** is fully repaired.",
            title="🛡️ Insurance Claim",
        ))

    @commands.command(name="stealcar", aliases=["carjack"])
    async def stealcar(self, ctx: commands.Context, member: discord.Member, entry_id: int):
        if member.id == ctx.author.id:
            await ctx.send(embed=error_embed("You can't steal your own car."))
            return
        if member.bot:
            await ctx.send(embed=error_embed("You can't steal from a bot."))
            return

        thief = await db.get_user(ctx.author.id, ctx.guild.id)
        jail_left = jail_remaining(thief["jail_until"])
        if jail_left > 0:
            await ctx.send(embed=error_embed(f"🔒 You're in jail. You're free in **{human_time(jail_left)}**."))
            return
        remaining = cooldown_remaining(thief["last_theft_attempt"], config.VEHICLE_THEFT_COOLDOWN)
        if remaining > 0:
            await ctx.send(embed=error_embed(f"Lay low a while — try again in **{human_time(remaining)}**."))
            return

        target_vehicles = await db.get_user_vehicles(member.id, ctx.guild.id)
        row = next((r for r in target_vehicles if r["entry_id"] == entry_id), None)
        if row is None:
            await ctx.send(embed=error_embed(f"{member.display_name} doesn't own a vehicle with that ID."))
            return

        v = vehicle_by_id(row["vehicle_id"])
        # pricier vehicles have better security and are harder to steal
        price_factor = min(0.9, row["purchased_price"] / 200_000)
        chance = max(0.05, config.VEHICLE_THEFT_BASE_CHANCE - price_factor * 0.3)

        await db.update_user(ctx.author.id, ctx.guild.id, last_theft_attempt=int(time.time()))

        if random.random() < chance:
            await db.transfer_vehicle(entry_id, ctx.author.id, ctx.guild.id)
            desc = f"🚗💨 You successfully stole {member.display_name}'s **{v['name']}**!"
            if row["insured_until"] and row["insured_until"] > int(time.time()):
                plan = insurance_plan_by_name(row["insurance_plan"] or "")
                if plan:
                    payout = int(row["purchased_price"] * plan["payout_pct"])
                    await db.add_cash(member.id, ctx.guild.id, payout)
                    desc += f"\n\n🛡️ {member.display_name} was insured and received a **{fmt(payout)}** payout."
            await ctx.send(embed=success_embed(desc, title="🕶️ Carjacking Successful"))
        else:
            jail_time = random.randint(config.VEHICLE_THEFT_JAIL_MIN, config.VEHICLE_THEFT_JAIL_MAX)
            await db.set_jail(ctx.author.id, ctx.guild.id, int(time.time()) + jail_time)
            await ctx.send(embed=error_embed(
                f"🚨 You got caught trying to steal {member.display_name}'s **{v['name']}**! "
                f"You're in jail for **{human_time(jail_time)}**."
            ))


async def setup(bot: commands.Bot):
    await bot.add_cog(Vehicles(bot))
