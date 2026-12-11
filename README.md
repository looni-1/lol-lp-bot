# LoL LP Bot

Discord bot that tracks Ranked Solo/Duo LP for one Riot account: a rank card, a 7-day LP graph, recent games and a live in-game card.

## Setup

1. Install Python 3.12+, then in this folder:
   ```
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill it in with **your own** keys:
   - `DISCORD_TOKEN`: your own test bot from the Discord Developer Portal, invited to a test server.
   - `RIOT_KEY`: a development key from developer.riotgames.com (expires every 24 h).
   - `CHANNEL_ID`: a channel in your test server. `PING_ROLE` is optional.
   - `PUUID` can stay blank; the bot looks it up from `RIOT_ID`.
3. Self-test: `.venv\Scripts\python bot.py --demo`
4. Run: `.venv\Scripts\python bot.py`

Never commit `.env` and never share tokens or keys in chat. Use a branch and a pull request for changes.
