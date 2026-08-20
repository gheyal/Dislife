"""
DisLife - Main entry point
A full Python life-simulator Discord bot: jobs, businesses, property,
vehicles, banking, gambling, gangs, and more.
"""

import os
import asyncio
import logging
import itertools

import discord
from discord.ext import commands

import config
import database
from cogs.utils import is_owner_check, Blacklisted


class ChannelDisabled(commands.CheckFailure):
    """Raised when a command is run in a channel an admin has disabled the bot in."""
    pass


def _load_dotenv(path: str = ".env") -> None:
    """
    Minimal .env loader (no external dependency required).
    Reads KEY=VALUE lines from the given file and sets them into
    os.environ if not already set. Silently does nothing if the
    file doesn't exist. Ignores blank lines and lines starting with '#'.
    Strips optional surrounding quotes from values.
    """
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                # Strip matching surrounding quotes, if present
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError as e:
        log.warning(f"Could not read {path}: {e}")


logging.basicConfig(level=logging.INFO)
log = logging.getLogger("dislife")

_load_dotenv()

_prefix_cache: dict[int, str] = {}


def _case_variants(prefix: str, cap: int = 4) -> set[str]:
    """
    All case variants of a prefix (so 'D help', 'd help', 'Dhelp', 'dhelp' — and
    for custom prefixes like 'eco!', variants like 'Eco!', 'ECO!' — all work).
    Note: a space between the prefix and command name is fine either way — the
    Bot is constructed with strip_after_prefix=True, so 'd help' and 'dhelp'
    both resolve to the same command.
    Capped at `cap` alpha characters to avoid a combinatorial explosion on long
    custom prefixes; beyond that we fall back to just the exact/lower/upper forms.
    """
    alpha_count = sum(1 for c in prefix if c.isalpha())
    if alpha_count > cap:
        return {prefix, prefix.lower(), prefix.upper()}
    choices = [(c.lower(), c.upper()) if c.isalpha() else (c,) for c in prefix]
    return {"".join(combo) for combo in itertools.product(*choices)}


async def get_prefix(bot: commands.Bot, message: discord.Message):
    """
    Per-guild prefix, fully case-insensitive by default, DMs use both cases of 'd'.
    The 'd'/'D' prefix always works as a permanent fallback, even after a server
    admin sets a custom prefix — so `d help` never breaks for anyone.
    """
    if message.guild is None:
        return commands.when_mentioned_or(*_case_variants("d"))(bot, message)

    guild_id = message.guild.id
    if guild_id not in _prefix_cache:
        _prefix_cache[guild_id] = await database.get_prefix(guild_id)
    prefix = _prefix_cache[guild_id]

    # Always include the default 'd'/'D' prefix alongside whatever custom
    # prefix the server has set, so it keeps working no matter what.
    prefixes = _case_variants(prefix) | _case_variants("d")
    return commands.when_mentioned_or(*prefixes)(bot, message)


def invalidate_prefix_cache(guild_id: int):
    _prefix_cache.pop(guild_id, None)


intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(
    command_prefix=get_prefix,
    intents=intents,
    help_command=None,
    case_insensitive=True,  # 'd daily', 'D DAILY', 'd Daily' etc. all resolve to the same command
    strip_after_prefix=True,  # 'd help' works the same as 'dhelp' (skips whitespace after the prefix)
)
bot.invalidate_prefix_cache = invalidate_prefix_cache  # exposed for admin cog


INITIAL_COGS = [
    "cogs.economy",
    "cogs.banking",
    "cogs.gambling",
    "cogs.jobs",
    "cogs.property",
    "cogs.vehicles",
    "cogs.corp",
    "cogs.gangs",
    "cogs.fun",
    "cogs.reactions",
    "cogs.crypto",
    "cogs.tax",
    "cogs.traits",
    "cogs.reputation",
    "cogs.sidehustles",
    "cogs.lawyers",
    "cogs.court",
    "cogs.education",
    "cogs.achievements",
    "cogs.admin",
    "cogs.help",
]


@bot.check
async def globally_block_blacklisted(ctx: commands.Context):
    """Blacklisted users can't run any command anywhere. Owners are always exempt."""
    if ctx.guild is None:
        return True
    if is_owner_check(ctx.author.id):
        return True
    if await database.is_blacklisted(ctx.author.id, ctx.guild.id):
        raise Blacklisted("You are blacklisted from using this bot.")
    return True


@bot.check
async def globally_block_disabled_channels(ctx: commands.Context):
    """
    Commands are blocked in any channel a server admin has disabled the bot
    in via `disable all`. The `disable`/`enable` commands themselves are always
    exempt so admins can never lock themselves out of re-enabling the bot.
    """
    if ctx.guild is None:
        return True
    if is_owner_check(ctx.author.id):
        return True
    if ctx.command is not None and ctx.command.qualified_name.split()[0] in ("disable", "enable"):
        return True
    if await database.is_channel_disabled(ctx.guild.id, ctx.channel.id):
        raise ChannelDisabled("Bot commands are disabled in this channel.")
    return True


@bot.event
async def on_ready():
    log.info(f"Logged in as {bot.user} ({bot.user.id})")
    await bot.change_presence(
        activity=discord.Game(name="d help | Live your DisLife")
    )


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError):
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, ChannelDisabled):
        return  # silent — the whole point of disabling a channel is no bot noise there
    if isinstance(error, Blacklisted):
        await ctx.send("🚫 You've been blacklisted from using this bot.")
        return
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"⚠️ Missing argument: `{error.param.name}`. Check `d help {ctx.command}` for usage.")
        return
    if isinstance(error, commands.BadArgument):
        await ctx.send("⚠️ That input didn't look right — double check and try again.")
        return
    if isinstance(error, commands.CheckFailure):
        await ctx.send("🚫 You don't have permission to use that.")
        return
    if isinstance(error, commands.CommandOnCooldown):
        await ctx.send(f"⏳ Slow down — try again in {error.retry_after:.0f}s.")
        return
    log.exception("Unhandled command error", exc_info=error)
    await ctx.send("❌ Something went wrong running that command.")


async def main():
    await database.init_db()
    await database.init_crypto_prices()
    async with bot:
        for cog in INITIAL_COGS:
            await bot.load_extension(cog)
            log.info(f"Loaded {cog}")
        token = os.environ.get("DISCORD_TOKEN")
        if not token:
            raise RuntimeError(
                "DISCORD_TOKEN environment variable not set. "
                "Set it before running: export DISCORD_TOKEN=your_token_here"
            )
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
