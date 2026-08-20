import discord
from discord.ext import commands

import config
import database as db
from .utils import make_embed, error_embed, success_embed, fmt, is_owner_check


def owner_only():
    async def predicate(ctx: commands.Context):
        return is_owner_check(ctx.author.id)
    return commands.check(predicate)


def _property_by_id(pid: int):
    return next((p for p in config.PROPERTIES if p["id"] == pid), None)


def _vehicle_by_id(vid: int):
    return next((v for v in config.VEHICLES if v["id"] == vid), None)


def _company_by_id(cid: int):
    return next((c for c in config.COMPANIES if c["id"] == cid), None)


class Admin(commands.Cog):
    """Bot-owner tools and per-server configuration. Owner commands are hidden from help."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ------------------------------------------------------------
    # OWNER-ONLY MONEY COMMANDS (hidden, restricted to config.OWNER_IDS)
    # Usage: d add money @user amount   |   d add bank @user amount
    #        d remove money @user amount |  d remove bank @user amount
    # ------------------------------------------------------------
    @commands.group(name="add", invoke_without_command=True, hidden=True)
    @owner_only()
    async def add(self, ctx: commands.Context):
        await ctx.send(embed=error_embed("Usage: `add money @user <amount>` or `add bank @user <amount>`"))

    @add.command(name="money", hidden=True)
    @owner_only()
    async def add_money(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        new_balance = await db.add_cash(member.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(
            f"Added **{fmt(amount)}** cash to {member.mention}. New cash balance: {fmt(new_balance)}"
        ))

    @add.command(name="bank", hidden=True)
    @owner_only()
    async def add_bank(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        new_balance = await db.add_bank(member.id, ctx.guild.id, amount)
        await ctx.send(embed=success_embed(
            f"Added **{fmt(amount)}** to {member.mention}'s bank. New bank balance: {fmt(new_balance)}"
        ))

    @commands.group(name="remove", invoke_without_command=True, hidden=True)
    @owner_only()
    async def remove(self, ctx: commands.Context):
        await ctx.send(embed=error_embed("Usage: `remove money @user <amount>` or `remove bank @user <amount>`"))

    @remove.command(name="money", hidden=True)
    @owner_only()
    async def remove_money(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        new_balance = await db.add_cash(member.id, ctx.guild.id, -amount)
        await ctx.send(embed=success_embed(
            f"Removed **{fmt(amount)}** cash from {member.mention}. New cash balance: {fmt(new_balance)}"
        ))

    @remove.command(name="bank", hidden=True)
    @owner_only()
    async def remove_bank(self, ctx: commands.Context, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send(embed=error_embed("Amount must be positive."))
            return
        new_balance = await db.add_bank(member.id, ctx.guild.id, -amount)
        await ctx.send(embed=success_embed(
            f"Removed **{fmt(amount)}** from {member.mention}'s bank. New bank balance: {fmt(new_balance)}"
        ))

    # ------------------------------------------------------------
    # RESET A USER'S ENTIRE PROFILE
    # Usage: d resetuser @user confirm
    # ------------------------------------------------------------
    @commands.command(name="resetuser", hidden=True)
    @owner_only()
    async def resetuser(self, ctx: commands.Context, member: discord.Member, confirm: str = None):
        if confirm != "confirm":
            await ctx.send(embed=error_embed(
                f"This will **permanently wipe** {member.mention}'s entire profile — cash, bank, job, "
                f"gang, properties, vehicles, and businesses. This can't be undone.\n\n"
                f"Run `resetuser @user confirm` to proceed."
            ))
            return
        await db.reset_user(member.id, ctx.guild.id)
        await ctx.send(embed=success_embed(f"{member.mention}'s profile has been completely wiped."))

    # ------------------------------------------------------------
    # SET A USER'S JOB LEVEL
    # Usage: d setlevel @user <level>
    # ------------------------------------------------------------
    @commands.command(name="setlevel", hidden=True)
    @owner_only()
    async def setlevel(self, ctx: commands.Context, member: discord.Member, level: int):
        if level < 0:
            await ctx.send(embed=error_embed("Level can't be negative."))
            return
        await db.set_job_level(member.id, ctx.guild.id, level)
        await ctx.send(embed=success_embed(f"Set {member.mention}'s job level to **{level}** (job XP reset)."))

    # ------------------------------------------------------------
    # GIVE A PROPERTY / VEHICLE / BUSINESS TO A USER, FREE OF CHARGE
    # Renamed to "adgive" to avoid clashing with economy.py's "give" (money) command
    # Usage: d adgive property @user <id>
    #        d adgive vehicle @user <id>
    #        d adgive company @user <id> [custom name]
    # ------------------------------------------------------------
    @commands.group(name="adgive", invoke_without_command=True, hidden=True)
    @owner_only()
    async def give(self, ctx: commands.Context):
        await ctx.send(embed=error_embed(
            "Usage: `adgive property @user <id>`, `adgive vehicle @user <id>`, or `adgive company @user <id> [name]`"
        ))

    @give.command(name="property", hidden=True)
    @owner_only()
    async def give_property(self, ctx: commands.Context, member: discord.Member, property_id: int):
        prop = _property_by_id(property_id)
        if prop is None:
            await ctx.send(embed=error_embed("Invalid property ID. Check `properties`."))
            return
        await db.buy_property(member.id, ctx.guild.id, prop["id"], prop["price"])
        await ctx.send(embed=success_embed(f"Gave {member.mention} a **{prop['name']}** 🏠 (free of charge)."))

    @give.command(name="vehicle", hidden=True)
    @owner_only()
    async def give_vehicle(self, ctx: commands.Context, member: discord.Member, vehicle_id: int):
        v = _vehicle_by_id(vehicle_id)
        if v is None:
            await ctx.send(embed=error_embed("Invalid vehicle ID. Check `dealership`."))
            return
        await db.buy_vehicle(member.id, ctx.guild.id, v["id"], v["price"])
        emoji = config.VEHICLE_TYPE_EMOJI[v["type"]]
        await ctx.send(embed=success_embed(f"Gave {member.mention} a **{v['name']}** {emoji} (free of charge)."))

    @give.command(name="company", hidden=True)
    @owner_only()
    async def give_company(self, ctx: commands.Context, member: discord.Member, company_id: int, *, custom_name: str = None):
        c = _company_by_id(company_id)
        if c is None:
            await ctx.send(embed=error_embed("Invalid business ID. Check `businesses`."))
            return
        await db.buy_company(member.id, ctx.guild.id, c["id"], c["price"], custom_name)
        display_name = custom_name or c["name"]
        await ctx.send(embed=success_embed(f"Gave {member.mention} **{display_name}** ({c['name']}) 🏢 (free of charge)."))

    # ------------------------------------------------------------
    # BLACKLIST / UNBLACKLIST A USER FROM THE BOT
    # ------------------------------------------------------------
    @commands.command(name="blacklist", hidden=True)
    @owner_only()
    async def blacklist_cmd(self, ctx: commands.Context, member: discord.Member):
        if is_owner_check(member.id):
            await ctx.send(embed=error_embed("You can't blacklist a bot owner."))
            return
        await db.set_blacklist(member.id, ctx.guild.id, True)
        await ctx.send(embed=success_embed(f"{member.mention} has been blacklisted and can no longer use the bot."))

    @commands.command(name="unblacklist", hidden=True)
    @owner_only()
    async def unblacklist_cmd(self, ctx: commands.Context, member: discord.Member):
        await db.set_blacklist(member.id, ctx.guild.id, False)
        await ctx.send(embed=success_embed(f"{member.mention} has been removed from the blacklist."))

    # ------------------------------------------------------------
    # PER-SERVER PREFIX (server admins/manage_guild only)
    # ------------------------------------------------------------
    @commands.command(name="setprefix")
    @commands.has_permissions(manage_guild=True)
    async def setprefix(self, ctx: commands.Context, new_prefix: str):
        if len(new_prefix) > 5:
            await ctx.send(embed=error_embed("Prefix must be 5 characters or fewer."))
            return
        await db.set_prefix(ctx.guild.id, new_prefix)
        self.bot.invalidate_prefix_cache(ctx.guild.id)
        await ctx.send(embed=success_embed(
            f"Prefix updated to `{new_prefix}` (both cases work automatically)."
        ))

    # ------------------------------------------------------------
    # PER-CHANNEL BOT DISABLE (server admins/manage_guild only)
    # Usage: d disable all   (in the channel you want to silence)
    #        d enable        (in that channel, to turn it back on)
    # ------------------------------------------------------------
    @commands.group(name="disable", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def disable(self, ctx: commands.Context):
        await ctx.send(embed=error_embed("Usage: `disable all` — disables all bot commands in this channel."))

    @disable.command(name="all")
    @commands.has_permissions(manage_guild=True)
    async def disable_all(self, ctx: commands.Context):
        await db.set_channel_disabled(ctx.guild.id, ctx.channel.id, True)
        await ctx.send(embed=success_embed(
            f"🚫 Bot commands are now disabled in {ctx.channel.mention}. Run `enable` here to turn it back on."
        ))

    @commands.command(name="enable")
    @commands.has_permissions(manage_guild=True)
    async def enable(self, ctx: commands.Context):
        await db.set_channel_disabled(ctx.guild.id, ctx.channel.id, False)
        await ctx.send(embed=success_embed(f"✅ Bot commands are enabled again in {ctx.channel.mention}."))

    # ------------------------------------------------------------
    # SHARED ERROR HANDLING FOR THE WHOLE COG
    # ------------------------------------------------------------
    async def cog_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if isinstance(error, commands.CheckFailure):
            if isinstance(error, commands.MissingPermissions):
                await ctx.send(embed=error_embed("You need `Manage Server` permission to change the prefix."))
                return
            if ctx.command is not None and ctx.command.hidden:
                return  # silently ignore — these commands are hidden, don't reveal they exist
            await ctx.send(embed=error_embed("🚫 You don't have permission to use that."))
            return
        raise error


async def setup(bot: commands.Bot):
    await bot.add_cog(Admin(bot))
