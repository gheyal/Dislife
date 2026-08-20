"""
DisLife - Reactions cog
Fun anime-style reaction commands (blush, hug, slap, etc), plus a handful of
grab-bag "random API" fun commands (jokes, memes, facts, advice, animal pics).

Gifs are pulled live from Giphy first (using our API key), with nekos.best and
then waifu.pics as automatic fallback sources if Giphy is slow, down, or out
of results. A couple of the requested reaction names don't have an exact match
on nekos.best, so they're mapped to the closest safe-for-work category (e.g.
`lewd` -> blush, `kill` -> shoot, `bully` -> kick).
"""

import random

import aiohttp
import discord
from discord.ext import commands

import config
from .utils import make_embed, error_embed

GIPHY_API_KEY = "EvjdS2zs4YtFcpg1MW0UIIJ0e556Nq86"
GIPHY_BASE = "https://api.giphy.com/v1/gifs/search"
NEKOS_BASE = "https://nekos.best/api/v2"
WAIFU_BASE = "https://api.waifu.pics/sfw"
GIF_FETCH_TIMEOUT = 6  # seconds — fail fast and fall back rather than hang

# A couple of reaction categories read oddly as a literal Giphy search
# ("shoot", "think", "handhold"), so give those a friendlier query.
GIPHY_QUERY_OVERRIDE = {
    "shoot": "anime gun dramatic",
    "think": "anime thinking",
    "handhold": "anime hand holding",
}

# --- Free, no-auth "random API" fun commands ---
JOKE_API = "https://official-joke-api.appspot.com/random_joke"
MEME_API = "https://meme-api.com/gimme"
FACT_API = "https://uselessfacts.jsph.pl/api/v2/facts/random?language=en"
ADVICE_API = "https://api.adviceslip.com/advice"
DOG_API = "https://dog.ceo/api/breeds/image/random"
CAT_API = "https://api.thecatapi.com/v1/images/search"

# nekos.best category -> waifu.pics category, only where a genuine equivalent
# exists on waifu.pics. Categories not listed here have no fallback source.
WAIFU_FALLBACK_CATEGORY = {
    "blush": "blush", "cry": "cry", "dance": "dance", "smile": "smile",
    "smug": "smug", "happy": "happy", "cuddle": "cuddle", "hug": "hug",
    "kiss": "kiss", "nom": "nom", "pat": "pat", "slap": "slap",
    "highfive": "highfive", "bite": "bite", "wave": "wave",
    "handhold": "handhold", "kick": "kick", "lick": "lick",
}

# command name -> (nekos.best category, phrase template using {a} = author mention)
SELF_REACTIONS = {
    "blush":     ("blush",   "{a} blushes 😳"),
    "cry":       ("cry",     "{a} bursts into tears 😭"),
    "dance":     ("dance",   "{a} breaks into a dance 💃"),
    "lewd":      ("blush",   "{a} gets a little flustered 😳"),
    "pout":      ("pout",    "{a} pouts 😤"),
    "shrug":     ("shrug",   r"{a} shrugs ¯\_(ツ)_/¯"),
    "sleepy":    ("sleep",   "{a} is getting sleepy 😴"),
    "smile":     ("smile",   "{a} smiles 😊"),
    "smug":      ("smug",    "{a} looks smug 😏"),
    "thumbsup":  ("thumbsup", "{a} gives a thumbs up 👍"),
    "wag":       ("happy",   "{a} is practically wagging their tail 🐶"),
    "thinking":  ("think",   "{a} is thinking 🤔"),
    "triggered": ("angry",   "{a} is TRIGGERED 💢"),
    "teehee":    ("laugh",   "{a} giggles — teehee~"),
    "deredere":  ("happy",   "{a} is being all lovestruck 🥰"),
    "thonking":  ("think",   "{a} is thonking real hard 🤔"),
    "scoff":     ("smug",    "{a} scoffs"),
    "happy":     ("happy",   "{a} is really happy 😄"),
    "thumbs":    ("thumbsup", "{a} gives a thumbs up 👍"),
    "grin":      ("smile",   "{a} grins 😁"),
}

# command name -> (nekos.best category, phrase template using {a} = author, {t} = target)
TARGET_REACTIONS = {
    "cuddle":      ("cuddle",   "{a} cuddles up with {t} 🥰"),
    "hug":         ("hug",      "{a} hugs {t} 🤗"),
    "kiss":        ("kiss",     "{a} kisses {t} 😘"),
    "lick":        ("nom",      "{a} licks {t} 👅"),
    "nom":         ("nom",      "{a} noms on {t} 😋"),
    "pat":         ("pat",      "{a} pats {t} on the head 🥺"),
    "poke":        ("poke",     "{a} pokes {t} 👉"),
    "slap":        ("slap",     "{a} slaps {t} 👋"),
    "stare":       ("stare",    "{a} stares at {t} 👀"),
    "highfive":    ("highfive", "{a} high-fives {t} ✋"),
    "bite":        ("bite",     "{a} bites {t} 😬"),
    "greet":       ("wave",     "{a} greets {t} 👋"),
    "punch":       ("punch",    "{a} punches {t} 👊"),
    "handholding": ("handhold", "{a} holds hands with {t} 🥰"),
    "tickle":      ("tickle",   "{a} tickles {t} 🤣"),
    "kill":        ("shoot",    "{a} dramatically \"kills\" {t} 🔫 (all in good fun)"),
    "hold":        ("cuddle",   "{a} holds {t} close 🥹"),
    "pats":        ("pat",      "{a} pats {t} on the head 🥺"),
    "wave":        ("wave",     "{a} waves at {t} 👋"),
    "boop":        ("poke",     "{a} boops {t} on the nose 👉👃"),
    "snuggle":     ("cuddle",   "{a} snuggles up to {t} 🥰"),
    "bully":       ("kick",     "{a} playfully bullies {t} 😈"),
    "kick":        ("kick",     "{a} kicks {t} clean across the room 🦵💥"),
    "yeet":        ("kick",     "{a} yeets {t} into the stratosphere 🚀"),
}


class Reactions(commands.Cog):
    """Anime-style reaction gifs, plus grab-bag random-API fun (jokes, memes, facts, advice, animal pics)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None

    async def cog_load(self):
        timeout = aiohttp.ClientTimeout(total=GIF_FETCH_TIMEOUT)
        # A non-compliant User-Agent is the #1 cause of nekos.best silently
        # blocking requests (see config.BOT_USER_AGENT for details).
        self.session = aiohttp.ClientSession(headers={"User-Agent": config.BOT_USER_AGENT}, timeout=timeout)

    async def cog_unload(self):
        if self.session:
            await self.session.close()

    async def _fetch_from_giphy(self, category: str) -> str | None:
        query = GIPHY_QUERY_OVERRIDE.get(category, f"anime {category}")
        try:
            params = {
                "api_key": GIPHY_API_KEY,
                "q": query,
                "limit": 25,
                "rating": "pg-13",
                "lang": "en",
            }
            async with self.session.get(GIPHY_BASE, params=params) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                results = data.get("data") or []
                if not results:
                    return None
                choice = random.choice(results)
                images = choice.get("images", {})
                gif = images.get("original") or images.get("downsized") or {}
                return gif.get("url")
        except Exception:
            return None

    async def _fetch_from_nekos(self, category: str) -> str | None:
        try:
            async with self.session.get(
                f"{NEKOS_BASE}/{category}", params={"amount": 1}
            ) as resp:
                if resp.status != 200:
                    return None
                # content_type=None: don't hard-fail if the response's
                # Content-Type header doesn't say "application/json" exactly.
                data = await resp.json(content_type=None)
                results = data.get("results") or []
                return results[0]["url"] if results else None
        except Exception:
            return None

    async def _fetch_from_waifu(self, category: str) -> str | None:
        try:
            async with self.session.get(f"{WAIFU_BASE}/{category}") as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                return data.get("url")
        except Exception:
            return None

    async def _fetch_gif(self, category: str) -> str | None:
        if self.session is None:
            return None
        # Giphy first (our own API key, largest catalog), then nekos.best,
        # then waifu.pics as a last resort.
        url = await self._fetch_from_giphy(category)
        if url:
            return url
        url = await self._fetch_from_nekos(category)
        if url:
            return url
        fallback_category = WAIFU_FALLBACK_CATEGORY.get(category)
        if fallback_category:
            url = await self._fetch_from_waifu(fallback_category)
        return url

    async def _fetch_json(self, url: str) -> dict | list | None:
        if self.session is None:
            return None
        try:
            async with self.session.get(url) as resp:
                if resp.status != 200:
                    return None
                return await resp.json(content_type=None)
        except Exception:
            return None

    async def _react_self(self, ctx: commands.Context, category: str, phrase: str):
        url = await self._fetch_gif(category)
        e = make_embed(description=phrase.format(a=ctx.author.mention))
        if url:
            e.set_image(url=url)
        else:
            e.set_footer(text="⚠️ Gif source unavailable right now — try again in a bit.")
        await ctx.send(embed=e)

    async def _react_target(self, ctx: commands.Context, name: str, category: str, phrase: str, member: discord.Member | None):
        if member is None:
            await ctx.send(embed=error_embed(f"Who do you want to {name}? Try `{ctx.prefix}{name} @user`."))
            return
        url = await self._fetch_gif(category)
        e = make_embed(description=phrase.format(a=ctx.author.mention, t=member.mention))
        if url:
            e.set_image(url=url)
        else:
            e.set_footer(text="⚠️ Gif source unavailable right now — try again in a bit.")
        await ctx.send(embed=e)

    # ------------------------------------------------------------
    # SELF REACTIONS
    # ------------------------------------------------------------
    @commands.command(name="blush")
    async def blush(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["blush"])

    @commands.command(name="cry")
    async def cry(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["cry"])

    @commands.command(name="dance")
    async def dance(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["dance"])

    @commands.command(name="lewd")
    async def lewd(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["lewd"])

    @commands.command(name="pout")
    async def pout(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["pout"])

    @commands.command(name="shrug")
    async def shrug(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["shrug"])

    @commands.command(name="sleepy")
    async def sleepy(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["sleepy"])

    @commands.command(name="smile")
    async def smile(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["smile"])

    @commands.command(name="smug")
    async def smug(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["smug"])

    @commands.command(name="thumbsup")
    async def thumbsup(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["thumbsup"])

    @commands.command(name="wag")
    async def wag(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["wag"])

    @commands.command(name="thinking")
    async def thinking(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["thinking"])

    @commands.command(name="triggered")
    async def triggered(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["triggered"])

    @commands.command(name="teehee")
    async def teehee(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["teehee"])

    @commands.command(name="deredere")
    async def deredere(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["deredere"])

    @commands.command(name="thonking")
    async def thonking(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["thonking"])

    @commands.command(name="scoff")
    async def scoff(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["scoff"])

    @commands.command(name="happy")
    async def happy(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["happy"])

    @commands.command(name="thumbs")
    async def thumbs(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["thumbs"])

    @commands.command(name="grin")
    async def grin(self, ctx): await self._react_self(ctx, *SELF_REACTIONS["grin"])

    # ------------------------------------------------------------
    # TARGET REACTIONS
    # ------------------------------------------------------------
    @commands.command(name="cuddle")
    async def cuddle(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "cuddle", *TARGET_REACTIONS["cuddle"], member)

    @commands.command(name="hug")
    async def hug(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "hug", *TARGET_REACTIONS["hug"], member)

    @commands.command(name="kiss")
    async def kiss(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "kiss", *TARGET_REACTIONS["kiss"], member)

    @commands.command(name="lick")
    async def lick(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "lick", *TARGET_REACTIONS["lick"], member)

    @commands.command(name="nom")
    async def nom(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "nom", *TARGET_REACTIONS["nom"], member)

    @commands.command(name="pat")
    async def pat(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "pat", *TARGET_REACTIONS["pat"], member)

    @commands.command(name="poke")
    async def poke(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "poke", *TARGET_REACTIONS["poke"], member)

    @commands.command(name="slap")
    async def slap(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "slap", *TARGET_REACTIONS["slap"], member)

    @commands.command(name="stare")
    async def stare(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "stare", *TARGET_REACTIONS["stare"], member)

    @commands.command(name="highfive")
    async def highfive(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "highfive", *TARGET_REACTIONS["highfive"], member)

    @commands.command(name="bite")
    async def bite(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "bite", *TARGET_REACTIONS["bite"], member)

    @commands.command(name="greet")
    async def greet(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "greet", *TARGET_REACTIONS["greet"], member)

    @commands.command(name="punch")
    async def punch(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "punch", *TARGET_REACTIONS["punch"], member)

    @commands.command(name="handholding")
    async def handholding(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "handholding", *TARGET_REACTIONS["handholding"], member)

    @commands.command(name="tickle")
    async def tickle(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "tickle", *TARGET_REACTIONS["tickle"], member)

    @commands.command(name="kill")
    async def kill(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "kill", *TARGET_REACTIONS["kill"], member)

    @commands.command(name="hold")
    async def hold(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "hold", *TARGET_REACTIONS["hold"], member)

    @commands.command(name="pats")
    async def pats(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "pats", *TARGET_REACTIONS["pats"], member)

    @commands.command(name="wave")
    async def wave(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "wave", *TARGET_REACTIONS["wave"], member)

    @commands.command(name="boop")
    async def boop(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "boop", *TARGET_REACTIONS["boop"], member)

    @commands.command(name="snuggle")
    async def snuggle(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "snuggle", *TARGET_REACTIONS["snuggle"], member)

    @commands.command(name="bully")
    async def bully(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "bully", *TARGET_REACTIONS["bully"], member)

    @commands.command(name="kick")
    async def kick(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "kick", *TARGET_REACTIONS["kick"], member)

    @commands.command(name="yeet")
    async def yeet(self, ctx, member: discord.Member = None):
        await self._react_target(ctx, "yeet", *TARGET_REACTIONS["yeet"], member)

    # ------------------------------------------------------------
    # RANDOM API FUN COMMANDS
    # ------------------------------------------------------------
    @commands.command(name="joke")
    async def joke(self, ctx: commands.Context):
        data = await self._fetch_json(JOKE_API)
        if not data:
            await ctx.send(embed=error_embed("Couldn't reach the joke API — try again in a bit."))
            return
        setup_line, punchline = data.get("setup"), data.get("punchline")
        await ctx.send(embed=make_embed(title="😂 Random Joke", description=f"{setup_line}\n\n||{punchline}||"))

    @commands.command(name="meme")
    async def meme(self, ctx: commands.Context):
        data = await self._fetch_json(MEME_API)
        if not data or not data.get("url"):
            await ctx.send(embed=error_embed("Couldn't reach the meme API — try again in a bit."))
            return
        e = make_embed(title=data.get("title", "Random Meme"))
        e.set_image(url=data["url"])
        e.set_footer(text=f"r/{data.get('subreddit', 'memes')}")
        await ctx.send(embed=e)

    @commands.command(name="fact")
    async def fact(self, ctx: commands.Context):
        data = await self._fetch_json(FACT_API)
        if not data or not data.get("text"):
            await ctx.send(embed=error_embed("Couldn't reach the facts API — try again in a bit."))
            return
        await ctx.send(embed=make_embed(title="🧠 Useless Fact", description=data["text"]))

    @commands.command(name="advice")
    async def advice(self, ctx: commands.Context):
        data = await self._fetch_json(ADVICE_API)
        slip = (data or {}).get("slip") or {}
        if not slip.get("advice"):
            await ctx.send(embed=error_embed("Couldn't reach the advice API — try again in a bit."))
            return
        await ctx.send(embed=make_embed(title="💡 Advice", description=slip["advice"]))

    @commands.command(name="dogpic", aliases=["dog"])
    async def dogpic(self, ctx: commands.Context):
        data = await self._fetch_json(DOG_API)
        if not data or not data.get("message"):
            await ctx.send(embed=error_embed("Couldn't reach the dog API — try again in a bit."))
            return
        e = make_embed(title="🐶 Random Dog")
        e.set_image(url=data["message"])
        await ctx.send(embed=e)

    @commands.command(name="catpic", aliases=["cat"])
    async def catpic(self, ctx: commands.Context):
        data = await self._fetch_json(CAT_API)
        if not data or not isinstance(data, list) or not data[0].get("url"):
            await ctx.send(embed=error_embed("Couldn't reach the cat API — try again in a bit."))
            return
        e = make_embed(title="🐱 Random Cat")
        e.set_image(url=data[0]["url"])
        await ctx.send(embed=e)


async def setup(bot: commands.Bot):
    await bot.add_cog(Reactions(bot))
