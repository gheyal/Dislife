"""Shared helpers used across cogs."""

import time
import discord
from discord.ext import commands
import config


class Blacklisted(commands.CheckFailure):
    """Raised by the global check when a blacklisted user tries to use a command."""
    pass


def fmt(amount: int) -> str:
    return f"{config.CURRENCY}{amount:,.0f}" if isinstance(amount, float) else f"{config.CURRENCY}{amount:,}"


def make_embed(title: str = None, description: str = None, color: int = None) -> discord.Embed:
    e = discord.Embed(
        title=title,
        description=description,
        color=color if color is not None else config.EMBED_COLOR,
    )
    e.set_footer(text=config.FOOTER_TEXT)
    e.timestamp = discord.utils.utcnow()
    return e


def error_embed(description: str) -> discord.Embed:
    return make_embed(title="❌ Error", description=description, color=config.EMBED_COLOR_ERROR)


def success_embed(description: str, title: str = "✅ Success") -> discord.Embed:
    return make_embed(title=title, description=description, color=config.EMBED_COLOR_SUCCESS)


def cooldown_remaining(last_ts: int, cooldown_seconds: int) -> int:
    """Returns seconds remaining, 0 if ready."""
    elapsed = time.time() - last_ts
    remaining = cooldown_seconds - elapsed
    return max(0, int(remaining))


def human_time(seconds: int) -> str:
    if seconds <= 0:
        return "now"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s and not h:
        parts.append(f"{s}s")
    return " ".join(parts) if parts else "0s"


def is_owner_check(user_id: int) -> bool:
    return user_id in config.OWNER_IDS


def jail_remaining(jail_until: int) -> int:
    """Returns seconds remaining in jail, 0 if not jailed / already served."""
    if not jail_until:
        return 0
    remaining = jail_until - time.time()
    return max(0, int(remaining))
