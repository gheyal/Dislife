# DisLife 🧬

A full Python Discord life-simulator bot: jobs, businesses, property, vehicles,
banking, gambling, gangs, and more. Built with `discord.py` (cogs) + SQLite (`aiosqlite`).

## Setup

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```
   (On Anthropic's sandbox / some Linux setups you may need `pip install -r requirements.txt --break-system-packages`)

2. **Set your bot token**

   Copy `.env.example` to `.env` — but note this project reads the token from an
   environment variable, not a `.env` file automatically. Easiest options:

   - Export it directly:
     ```bash
     export DISCORD_TOKEN=your_bot_token_here
     ```
   - Or install `python-dotenv` and add these two lines to the top of `main.py`:
     ```python
     from dotenv import load_dotenv
     load_dotenv()
     ```

3. **Enable required intents** in the [Discord Developer Portal](https://discord.com/developers/applications)
   for your bot: **Message Content Intent** and **Server Members Intent**.

4. **Run it**
   ```bash
   python main.py
   ```

The SQLite database file (`dislife.db`) is created automatically on first run in the project folder.

## Prefix

Default prefix is `d` or `D` (case-insensitive, works either way) — plus `@BotName`.
Server admins (Manage Server permission) can change it per-server:
```
d setprefix !
```

## Command Categories

Run `d help` in Discord for the full categorized, aesthetic menu. Quick overview:

| Category   | Examples |
|------------|----------|
| Economy    | `balance`, `daily`, `weekly`, `give`, `networth`, `leaderboard` |
| Banking    | `deposit`, `withdraw`, `bankupgrade` |
| Gambling   | `coinflip`, `dice`, `slots`, `roulette`, `blackjack` (all capped at **$250,000**/round) |
| Jobs       | `joblist`, `apply`, `work`, `quit` |
| Property   | `properties`, `buyproperty`, `myproperties`, `sellproperty`, `collect` |
| Vehicles   | `dealership`, `buyvehicle`, `garage`, `sellvehicle` (cars, bikes, boats, planes) |
| Companies  | `businesses`, `startcompany`, `mycompanies`, `collectbiz`, `sellcompany` |
| Gangs      | `gangcreate`, `gangjoin`, `gangleave`, `gangdisband`, `gangdeposit`, `ganginfo` |
| Fun        | `crime`, `rob`, `8ball`, `lifestatus` |

## Hidden Owner Commands

Restricted to the Discord user ID(s) in `config.OWNER_IDS` (currently `1488073595400884345`).
These do **not** appear in `d help`:

```
d add money @user <amount>
d remove money @user <amount>
```

To add more trusted owner IDs, edit `OWNER_IDS` in `config.py`.

## Tuning the economy

Everything numeric — job pay, property prices/income, vehicle prices, business
income, gambling cap, cooldowns, gang cost — lives in `config.py`. No need to
touch cog logic to rebalance the game.

## Extending it

Each feature is its own cog in `cogs/`. To add a new system (e.g. relationships,
pets, crimes with jail time), create a new file in `cogs/`, add it to
`INITIAL_COGS` in `main.py`, and follow the pattern in the existing cogs
(`database.py` helpers + `cogs/utils.py` embed helpers).
