import discord
from discord.ext import commands

import config
from .utils import make_embed


CATEGORY_EMOJI = {
    "Economy": "💰",
    "Banking": "🏦",
    "Gambling": "🎰",
    "Jobs": "💼",
    "SideHustles": "🧰",
    "Education": "🎓",
    "Property": "🏠",
    "Vehicles": "🚘",
    "Corp": "🏭",
    "Gangs": "⚔️",
    "Traits": "🎭",
    "Reputation": "⭐",
    "Lawyers": "⚖️",
    "Court": "🏛️",
    "Achievements": "🏆",
    "Fun": "🎉",
    "Reactions": "✨",
    "Admin": "🛠️",
}

CATEGORY_ORDER = [
    "Economy", "Banking", "Gambling", "Jobs", "SideHustles", "Education", "Property",
    "Vehicles", "Corp", "Gangs", "Traits", "Reputation", "Lawyers", "Court",
    "Achievements", "Fun", "Reactions", "Admin",
]

# How many command lines to show per page within a category. Keeps every
# page well under Discord's 4096-char embed description limit and readable
# on mobile without needing to scroll a giant field.
PAGE_SIZE = 10


def _category_lines(cog: commands.Cog, prefix: str) -> list[str]:
    """Build one formatted line per (sub)command for a cog, groups expanded."""
    lines = []
    for c in sorted(cog.get_commands(), key=lambda x: x.name):
        if c.hidden:
            continue
        if isinstance(c, commands.Group):
            subs = sorted((s for s in c.commands if not s.hidden), key=lambda s: s.name)
            if subs:
                for s in subs:
                    desc = f" — {s.help}" if s.help else ""
                    lines.append(f"`{prefix}{c.name} {s.name}`{desc}")
                continue
        desc = f" — {c.help}" if c.help else ""
        lines.append(f"`{prefix}{c.name}`{desc}")
    return lines


def _chunk(lines: list[str], size: int) -> list[list[str]]:
    return [lines[i:i + size] for i in range(0, len(lines), size)] or [[]]


class HelpView(discord.ui.View):
    """Dropdown category picker + pagination for long command lists."""

    def __init__(self, cog: "Help", ctx: commands.Context, prefix: str, categories: list[str]):
        super().__init__(timeout=120)
        self.cog = cog
        self.ctx = ctx
        self.prefix = prefix
        self.categories = categories
        self.current_category: str | None = None
        self.current_page = 0
        self.pages: list[discord.Embed] = []
        self.message: discord.Message | None = None

        self.select = discord.ui.Select(
            placeholder="📂 Browse a category…",
            options=self._build_options(selected="__home__"),
            row=0,
        )
        self.select.callback = self.on_select
        self.add_item(self.select)
        self._sync_nav_buttons()

    def _build_options(self, selected: str) -> list[discord.SelectOption]:
        options = [
            discord.SelectOption(
                label="Home", emoji="🏠", value="__home__",
                description="Overview & category list",
                default=(selected == "__home__"),
            )
        ]
        for name in self.categories:
            cmd_cog = self.cog.bot.get_cog(name)
            count = len(_category_lines(cmd_cog, self.prefix)) if cmd_cog else 0
            options.append(discord.SelectOption(
                label=name,
                emoji=CATEGORY_EMOJI.get(name, "▫️"),
                description=f"{count} commands",
                value=name,
                default=(selected == name),
            ))
        return options

    def _sync_nav_buttons(self):
        multi_page = len(self.pages) > 1
        self.prev_button.disabled = not multi_page or self.current_page == 0
        self.next_button.disabled = not multi_page or self.current_page >= len(self.pages) - 1
        self.prev_button.style = discord.ButtonStyle.secondary
        self.next_button.style = discord.ButtonStyle.secondary

    def build_home_embed(self) -> discord.Embed:
        e = make_embed(
            title="🧬 DisLife — Command Menu",
            description=(
                "Welcome to **DisLife**, a full Discord life simulator: work jobs, found and run "
                "player corporations, buy property and vehicles, gamble responsibly (including "
                f"cash-out games like `{self.prefix}mines` and `{self.prefix}hilo`), and build your empire.\n\n"
                f"**Prefix:** `{self.prefix}` • Use `{self.prefix}help <command>` for details "
                f"(try `{self.prefix}help mines`).\n\n"
                "**Pick a category from the dropdown below** to see its commands."
            ),
        )
        total = 0
        lines = []
        for name in self.categories:
            cmd_cog = self.cog.bot.get_cog(name)
            if cmd_cog is None:
                continue
            n = len(_category_lines(cmd_cog, self.prefix))
            if n == 0:
                continue
            total += n
            emoji = CATEGORY_EMOJI.get(name, "▫️")
            lines.append(f"{emoji} **{name}** — {n} commands")
        # Two-column-ish grid for compactness
        half = (len(lines) + 1) // 2
        col1, col2 = lines[:half], lines[half:]
        e.add_field(name="Categories", value="\n".join(col1) or "—", inline=True)
        if col2:
            e.add_field(name="\u200b", value="\n".join(col2), inline=True)
        if self.cog.bot.user:
            e.set_thumbnail(url=self.cog.bot.user.display_avatar.url)
        e.set_footer(text=f"{total} commands available • select a category above")
        return e

    def build_category_pages(self, category: str) -> list[discord.Embed]:
        cmd_cog = self.cog.bot.get_cog(category)
        lines = _category_lines(cmd_cog, self.prefix) if cmd_cog else []
        chunks = _chunk(lines, PAGE_SIZE)
        emoji = CATEGORY_EMOJI.get(category, "▫️")
        pages = []
        for i, chunk in enumerate(chunks):
            e = make_embed(
                title=f"{emoji} {category}",
                description="\n".join(chunk) if chunk else "No commands available.",
            )
            if self.cog.bot.user:
                e.set_thumbnail(url=self.cog.bot.user.display_avatar.url)
            e.set_footer(text=f"{len(lines)} commands • page {i + 1}/{len(chunks)}")
            pages.append(e)
        return pages

    async def on_select(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("This help menu isn't for you — run the command yourself!", ephemeral=True)
            return

        value = self.select.values[0]
        self.select.options = self._build_options(selected=value)

        if value == "__home__":
            self.current_category = None
            self.pages = []
            self.current_page = 0
            embed = self.build_home_embed()
        else:
            self.current_category = value
            self.pages = self.build_category_pages(value)
            self.current_page = 0
            embed = self.pages[0]

        self._sync_nav_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary, row=1, disabled=True)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("This help menu isn't for you — run the command yourself!", ephemeral=True)
            return
        self.current_page = max(0, self.current_page - 1)
        self._sync_nav_buttons()
        await interaction.response.edit_message(embed=self.pages[self.current_page], view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary, row=1, disabled=True)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("This help menu isn't for you — run the command yourself!", ephemeral=True)
            return
        self.current_page = min(len(self.pages) - 1, self.current_page + 1)
        self._sync_nav_buttons()
        await interaction.response.edit_message(embed=self.pages[self.current_page], view=self)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Help(commands.Cog):
    """A clean, categorized, dropdown-driven help menu."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="help", aliases=["commands", "h"])
    async def help_command(self, ctx: commands.Context, *, command_name: str = None):
        prefix = ctx.prefix if ctx.prefix else "d"

        if command_name:
            cmd = self.bot.get_command(command_name)
            if cmd is None or cmd.hidden:
                await ctx.send(embed=make_embed(
                    title="❌ Not Found",
                    description=f"No command called `{command_name}`.",
                    color=config.EMBED_COLOR_ERROR,
                ))
                return
            e = make_embed(title=f"📖 {prefix}{cmd.qualified_name}")
            e.add_field(name="Description", value=cmd.help or "No description.", inline=False)
            usage = f"{prefix}{cmd.qualified_name} {cmd.signature}".strip()
            e.add_field(name="Usage", value=f"`{usage}`", inline=False)
            if cmd.aliases:
                e.add_field(name="Aliases", value=", ".join(f"`{a}`" for a in cmd.aliases), inline=False)
            if isinstance(cmd, commands.Group):
                subs = sorted((c for c in cmd.commands if not c.hidden), key=lambda c: c.name)
                if subs:
                    e.add_field(
                        name="Subcommands",
                        value="\n".join(f"`{prefix}{s.qualified_name}` — {s.help or 'No description.'}" for s in subs),
                        inline=False,
                    )
            await ctx.send(embed=e)
            return

        # Only offer categories that are actually loaded and have visible commands.
        active_categories = [
            name for name in CATEGORY_ORDER
            if (c := self.bot.get_cog(name)) and any(not cmd.hidden for cmd in c.get_commands())
        ]

        view = HelpView(self, ctx, prefix, active_categories)
        embed = view.build_home_embed()
        view.message = await ctx.send(embed=embed, view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(Help(bot))
