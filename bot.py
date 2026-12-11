import csv, io, json, os, sys
from datetime import datetime, timedelta, time as dtime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.offsetbox import AnnotationBbox, OffsetImage

TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER"]
COLORS = {"IRON": "#8a7b72", "BRONZE": "#b0703f", "SILVER": "#a8b2bc", "GOLD": "#e8b730", "PLATINUM": "#3fbfa8",
          "EMERALD": "#4fd17a", "DIAMOND": "#8f8cf0", "MASTER": "#c06ae6", "GRANDMASTER": "#ec4b4b", "CHALLENGER": "#f5d77a"}
DIVS = ["IV", "III", "II", "I"]
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "lp.csv")
MSGS = os.path.join(HERE, "messages.json")
FIELDS = ["time", "tier", "rank", "lp", "wins", "losses", "match", "champ", "kda", "est"]
BG = "#1c1c24"
if sys.stdout is None:
    sys.stdout = sys.stderr = open(os.path.join(HERE, "bot.log"), "a", encoding="utf-8", buffering=1)
ET = ZoneInfo("America/New_York")


def day(r):
    return datetime.fromisoformat(r["time"]).astimezone(ET).date()


def emblem_path(tier):
    return os.path.join(HERE, "emblems", tier.lower() + ".png")


def score(r):
    i = TIERS.index(r["tier"])
    if i >= 7:
        return 2800 + int(r["lp"])
    return i * 400 + DIVS.index(r["rank"]) * 100 + int(r["lp"])


def fmt(r):
    if TIERS.index(r["tier"]) >= 7:
        return f"{r['tier']} - {r['lp']} LP"
    return f"{r['tier']} {r['rank']} - {r['lp']} LP"


def change(rows, days):
    cut = datetime.now() - timedelta(days=days)
    old = [r for r in rows if datetime.fromisoformat(r["time"]) <= cut]
    return score(rows[-1]) - score(old[-1] if old else rows[0])


def arrow(d):
    return f"🔼 +{d} LP" if d > 0 else f"🔽 {d} LP" if d < 0 else "➖ 0 LP"


def today(rows):
    before = [r for r in rows if day(r) < datetime.now(ET).date()]
    a, b = before[-1] if before else rows[0], rows[-1]
    w, l = int(b["wins"]) - int(a["wins"]), int(b["losses"]) - int(a["losses"])
    return f"**Today:** {w}W {l}L · {arrow(score(b) - score(a))}" if w + l else "**Today:** no games yet"


def tag(rows, j):
    a, b = rows[j - 1], rows[j]
    if b.get("est"):
        if j + 1 < len(rows) and rows[j + 1].get("est"):
            return ""
        while j > 1 and rows[j - 1].get("est"):
            j -= 1
        a = rows[j - 1]
    if (a["tier"], a["rank"]) == (b["tier"], b["rank"]):
        return ""
    return " 🔼 **Promoted**" if score(b) > score(a) else " 🔽 **Demoted**"


def history(rows, n=10):
    out = []
    for j in range(len(rows) - 1, max(len(rows) - 1 - n, 0), -1):
        a, b = rows[j - 1], rows[j]
        dw, dl = int(b["wins"]) - int(a["wins"]), int(b["losses"]) - int(a["losses"])
        icon = "🟩" if dw and not dl else "🟥" if dl and not dw else "⬜"
        d = score(b) - score(a)
        ts = int(datetime.fromisoformat(b["time"]).timestamp())
        game = f"**{b['champ']}** {b['kda']} · " if b.get("champ") else ""
        out.append(f"{icon} `{'~' if b.get('est') else ' '}{d:+4} LP` {game}{fmt(b)}{tag(rows, j)} · <t:{ts}:R>")
    return "\n".join(out)


def game_state(g, rows, now):
    if not g.get("end"):
        return "live"
    if len(rows) > 1 and datetime.fromisoformat(rows[-1]["time"]).timestamp() > g["start"] \
            and int(rows[-1]["wins"]) + int(rows[-1]["losses"]) > int(rows[-2]["wins"]) + int(rows[-2]["losses"]):
        return "result" if g["queue"] == "Ranked Solo/Duo" else "over"
    return "wait" if g["queue"] == "Ranked Solo/Duo" and now - g["end"] < 600 else "over"


def unscore(s, ref):
    if s >= 2800:
        return {"tier": ref["tier"] if TIERS.index(ref["tier"]) >= 7 else "MASTER", "rank": "I", "lp": s - 2800}
    s = max(s, 0)
    return {"tier": TIERS[s // 400], "rank": DIVS[s % 400 // 100], "lp": s % 100}


def split(rows, wins, total):
    one = [(score(b) - score(a), int(b["wins"]) > int(a["wins"])) for a, b in zip(rows, rows[1:])
           if int(b["wins"]) + int(b["losses"]) - int(a["wins"]) - int(a["losses"]) == 1 and not b.get("est")]
    avg = lambda xs, d: sum(xs) / len(xs) if xs else d
    gw, gl = avg([d for d, w in one if w], 20), avg([d for d, w in one if not w], -20)
    base = [gw if w else gl for w in wins]
    shift = (total - sum(base)) / len(wins)
    out = [round(b + shift) for b in base]
    out[-1] += total - sum(out)
    return out


def expand(rows, row, games):
    prev = rows[-1]
    dw = int(row["wins"]) - int(prev["wins"])
    k = dw + int(row["losses"]) - int(prev["losses"])
    info = lambda g: {"match": g[0], "champ": g[1], "kda": g[2]}
    if not games:
        return [row]
    if k < 2 or len(games) != k or sum(g[3] for g in games) != dw:
        return [{**row, **info(games[-1])}]
    s, w, l, out = score(prev), int(prev["wins"]), int(prev["losses"]), []
    for g, d in zip(games[:-1], split(rows, [g[3] for g in games], score(row) - score(prev))):
        s, w, l = s + d, w + g[3], l + (not g[3])
        out.append({"time": datetime.fromtimestamp(g[4]).isoformat(timespec="seconds"), **unscore(s, row),
                    "wins": w, "losses": l, **info(g), "est": 1})
    return out + [{**row, **info(games[-1]), "est": 1}]


def week(rows, today=None):
    first = (today or datetime.now(ET).date()) - timedelta(days=6)
    before = [r for r in rows if day(r) < first]
    xs, pts = [0], [before[-1] if before else rows[0]]
    for j in range(7):
        g = [r for r in rows if day(r) == first + timedelta(days=j)] or [pts[-1]]
        xs += [j + (k + 1) / (len(g) + 1) for k in range(len(g))]
        pts += g
    return xs, pts


def render(rows):
    xs, rows = week(rows)
    ys = [score(r) for r in rows]
    lo, hi = min(ys) // 400 * 400, (max(ys) // 400 + 1) * 400
    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=120, facecolor=BG)
    ax.set_facecolor(BG)
    ax.set_axis_off()

    left = ax.get_yaxis_transform()
    quarters = hi - lo <= 400
    for t in range(lo, min(hi, 2800) + 1, 25):
        if t % 100:
            if not quarters:
                continue
            ax.axhline(t, color="#26262f", lw=0.6, ls=(0, (1, 3)), zorder=1)
            ax.text(-0.012, t, str(t % 100), transform=left, color="#5a5a6a", fontsize=7, ha="right", va="center")
        elif t % 400:
            ax.axhline(t, color="#2e2e38", lw=0.8, ls=(0, (4, 4)), zorder=1)
            ax.text(-0.012, t, DIVS[t % 400 // 100], transform=left, color="#8b8b9a", fontsize=8.5,
                    fontweight="bold", ha="right", va="center")
        else:
            ax.axhline(t, color="#4a4a58", lw=1.1, ls=(0, (4, 4)), zorder=1)
            ax.add_artist(AnnotationBbox(OffsetImage(plt.imread(emblem_path(TIERS[min(t // 400, 7)])), zoom=0.28),
                                         (-0.065, t), xycoords=left, frameon=False, annotation_clip=False))

    first = datetime.now(ET).date() - timedelta(days=6)
    for j in range(7):
        d = first + timedelta(days=j)
        if j:
            ax.axvline(j, color="#2e2e38", lw=0.8, ls=(0, (2, 4)), zorder=1)
        ax.text(j + 0.5, -0.02, f"{d.month}/{d.day}", transform=ax.get_xaxis_transform(), color="#8b8b9a",
                fontsize=8.5, ha="center", va="top")

    bottom = lo - 40
    poly = ax.fill_between(xs, ys, bottom, color="none")
    grad = np.zeros((256, 1, 4))
    grad[..., :3] = to_rgb(COLORS[rows[-1]["tier"]])
    grad[..., 3] = np.linspace(0.32, 0, 256)[:, None]
    im = ax.imshow(grad, extent=[0, xs[-1], bottom, max(ys)], aspect="auto", origin="upper", zorder=2)
    im.set_clip_path(poly.get_paths()[0], transform=ax.transData)

    start = 0
    for i in range(1, len(ys)):
        if i == len(ys) - 1 or rows[i + 1]["tier"] != rows[i]["tier"]:
            ax.plot(xs[start:i + 1], ys[start:i + 1], color=COLORS[rows[i]["tier"]], lw=2, zorder=3,
                    solid_joinstyle="round", solid_capstyle="round")
            start = i

    c = COLORS[rows[-1]["tier"]]
    ax.scatter([xs[-1]], [ys[-1]], color=c, s=22, zorder=4)
    r = rows[-1]
    rank = r["tier"] if TIERS.index(r["tier"]) >= 7 else f"{r['tier']} {r['rank']}"
    ax.annotate(f"{rank} ({r['lp']} LP)", (xs[-1], ys[-1]), xytext=(4, 6), textcoords="offset points", color=c,
                fontsize=11, fontweight="bold", ha="left", va="bottom", annotation_clip=False)

    ax.set_xlim(0, 7)
    ax.set_ylim(bottom, hi + 40)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", pad_inches=0.15, facecolor=BG)
    plt.close(fig)
    return buf.getvalue()


def load():
    if not os.path.exists(DATA):
        return []
    with open(DATA, newline="") as f:
        return list(csv.DictReader(f))


def save(*new):
    rows = load() + list(new)
    with open(DATA + ".tmp", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.replace(DATA + ".tmp", DATA)


def demo():
    import random
    r = lambda t, d, lp: {"tier": t, "rank": d, "lp": lp}
    assert score(r("IRON", "IV", 0)) == 0
    assert score(r("GOLD", "II", 50)) == 3 * 400 + 200 + 50
    assert score(r("MASTER", "I", 120)) == 2920
    random.seed(7)
    rows, (t, d, lp, w, l) = [], (5, 2, 30, 230, 240)
    for k in range(120):
        win = random.random() < 0.52
        w, l = w + win, l + (not win)
        lp += random.randint(18, 24) if win else -random.randint(16, 22)
        if lp >= 100 and (t, d) != (6, 3):
            lp -= 100; t, d = (t + 1, 0) if d == 3 else (t, d + 1)
        elif lp < 0 and (t, d) != (0, 0):
            lp += 75; t, d = (t - 1, 3) if d == 0 else (t, d - 1)
        rows.append({"time": (datetime.now() - timedelta(hours=8 * (120 - k))).isoformat(timespec="seconds"),
                     "tier": TIERS[t], "rank": DIVS[d], "lp": max(lp, 0), "wins": w, "losses": l})
    assert change(rows, 1000) == score(rows[-1]) - score(rows[0])
    assert str(day({"time": "2026-11-05T04:30:00+00:00"})) == "2026-11-04"
    d0 = datetime.now(ET).date()
    xs, pts = week(rows)
    assert len(xs) == len(pts) and max(xs) < 7 and day(pts[1]) == d0 - timedelta(days=6)
    assert day(pts[0]) < d0 - timedelta(days=6)
    xs, pts = week(rows, d0 + timedelta(days=1))
    assert day(pts[1]) == d0 - timedelta(days=5)
    assert len(week(rows[-1:])[0]) == 8
    now = datetime.now(ET)
    g = lambda t, w, l, lp: {"time": t.isoformat(), "tier": "GOLD", "rank": "II", "lp": lp, "wins": w, "losses": l}
    two = [g(now - timedelta(days=1), 10, 5, 50), g(now, 12, 6, 80)]
    assert today(two) == "**Today:** 2W 1L · 🔼 +30 LP", today(two)
    assert today(two[:1]) == "**Today:** no games yet"
    for x in (r("GOLD", "II", 50), r("IRON", "IV", 0), r("DIAMOND", "I", 99)):
        assert unscore(score(x), x) == {**x, "lp": int(x["lp"])}
    h = [g(now, 0, 0, 0), g(now, 1, 0, 22), g(now, 1, 1, 4), g(now, 2, 1, 26)]
    assert split(h, [True, False, True], 30) == [23, -17, 24]
    assert split(h, [False, False], -40) == [-20, -20]
    prev, new = g(now, 10, 5, 50), {**g(now, 12, 6, 20), "tier": "GOLD", "rank": "I"}
    games = [("a", "Ahri", "1/1/1", True, 1.8e9), ("b", "Zed", "2/2/2", False, 1.8e9 + 1), ("c", "Lux", "3/3/3", True, 1.8e9 + 2)]
    out = expand([prev], new, games)
    assert [o["champ"] for o in out] == ["Ahri", "Zed", "Lux"] and all(o["est"] == 1 for o in out)
    assert [(o["wins"], o["losses"]) for o in out[:2]] == [(11, 5), (11, 6)] and out[-1] is not new
    assert score(out[-1]) - score(prev) == 70 and history([prev] + out).startswith("🟩 `~ +")
    assert history([prev] + out).count("Promoted") == 1 and "Promoted" in history([prev] + out).split("\n")[0]
    p95 = g(now, 10, 5, 95)
    assert "moted" not in history([p95] + expand([p95], g(now, 11, 6, 95), games[:2]))
    assert expand([prev], new, games[1:]) == [{**new, "match": "c", "champ": "Lux", "kda": "3/3/3"}]
    assert history(rows).count("\n") == 9
    t0 = int(now.timestamp()) - 3600
    gm = {"queue": "Ranked Solo/Duo", "start": t0, "end": t0 + 1800}
    old, after = g(now - timedelta(hours=2), 10, 5, 50), g(now, 11, 5, 72)
    assert game_state({**gm, "end": None}, [old], t0 + 60) == "live"
    assert game_state(gm, [old], t0 + 1900) == "wait"
    assert game_state(gm, [old, after], t0 + 1900) == "result"
    assert game_state(gm, [old], t0 + 2500) == "over"
    assert game_state({**gm, "queue": "ARAM"}, [old], t0 + 1900) == "over"
    rows[-1].update(champ="Ahri", kda="7/2/9")
    assert "**Ahri** 7/2/9 · " in history(rows)
    with open(os.path.join(HERE, "demo.png"), "wb") as f:
        f.write(render(rows))
    print(fmt(rows[-1]), "| 30d", arrow(change(rows, 30)), "| 7d", arrow(change(rows, 7)))
    print(history(rows))


if __name__ == "__main__" and "--demo" in sys.argv:
    demo()
    sys.exit()

import aiohttp
import discord
from discord.ext import tasks

if os.path.exists(os.path.join(HERE, ".env")):
    for line in open(os.path.join(HERE, ".env")):
        k, _, v = line.strip().partition("=")
        if k and v and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip('"'))

TOKEN = os.environ["DISCORD_TOKEN"]
RIOT_KEY = os.environ["RIOT_KEY"]
RIOT_ID = os.environ.get("RIOT_ID", "")
PLATFORM = os.environ.get("PLATFORM", "na1")
REGION = os.environ.get("REGION", "americas")
CHANNEL_ID = int(os.environ.get("CHANNEL_ID", 0))
PING_ROLE = int(os.environ.get("PING_ROLE", 0))
GAME = os.path.join(HERE, "game.json")
puuid = os.environ.get("PUUID")
riot_name = None
live = None
champs = {}
faces = {}
QUEUES = {420: "Ranked Solo/Duo", 440: "Ranked Flex", 400: "Normal Draft", 430: "Normal Blind",
          490: "Quickplay", 450: "ARAM"}


async def fetch_account():
    global puuid, riot_name
    base = f"https://{REGION}.api.riotgames.com/riot/account/v1/accounts"
    async with aiohttp.ClientSession(headers={"X-Riot-Token": RIOT_KEY}) as s:
        r = await s.get(f"{base}/by-puuid/{puuid}") if puuid else None
        if not r or r.status != 200:
            name, tag = RIOT_ID.split("#")
            r = await s.get(f"{base}/by-riot-id/{quote(name)}/{quote(tag)}")
        r.raise_for_status()
        a = await r.json()
    puuid, riot_name = a["puuid"], f"{a['gameName']}#{a['tagLine']}"


async def fetch_solo():
    if not riot_name:
        await fetch_account()
    async with aiohttp.ClientSession(headers={"X-Riot-Token": RIOT_KEY}) as s:
        async with s.get(f"https://{PLATFORM}.api.riotgames.com/lol/league/v4/entries/by-puuid/{puuid}") as r:
            r.raise_for_status()
            return next((e for e in await r.json() if e["queueType"] == "RANKED_SOLO_5x5"), None)


async def fetch_games(since, n):
    out = []
    async with aiohttp.ClientSession(headers={"X-Riot-Token": RIOT_KEY}) as s:
        base = f"https://{REGION}.api.riotgames.com/lol/match/v5/matches"
        async with s.get(f"{base}/by-puuid/{puuid}/ids?queue=420&startTime={int(since)}&count={n + 3}") as r:
            r.raise_for_status()
            ids = await r.json()
        for i in ids:
            async with s.get(f"{base}/{i}") as r:
                r.raise_for_status()
                info = (await r.json())["info"]
            if info["gameDuration"] < 300:
                continue
            p = next(p for p in info["participants"] if p["puuid"] == puuid)
            out.append((i, p["championName"], f"{p['kills']}/{p['deaths']}/{p['assists']}", p["win"],
                        info["gameEndTimestamp"] // 1000))
            if len(out) == n:
                break
    return out[::-1]


async def fetch_live():
    if not riot_name:
        await fetch_account()
    async with aiohttp.ClientSession(headers={"X-Riot-Token": RIOT_KEY}) as s:
        async with s.get(f"https://{PLATFORM}.api.riotgames.com/lol/spectator/v5/active-games/by-summoner/{puuid}") as r:
            if r.status == 404:
                return None
            r.raise_for_status()
            g = await r.json()
    if not champs:
        async with aiohttp.ClientSession() as s:
            async with s.get("https://ddragon.leagueoflegends.com/api/versions.json") as r:
                v = (await r.json())[0]
            async with s.get(f"https://ddragon.leagueoflegends.com/cdn/{v}/data/en_US/champion.json") as r:
                for c in (await r.json())["data"].values():
                    champs[int(c["key"])] = c["name"]
                    faces[c["name"]] = f"https://ddragon.leagueoflegends.com/cdn/{v}/img/champion/{c['image']['full']}"
    me = next(p for p in g["participants"] if p["puuid"] == puuid)
    start = g["gameStartTime"] // 1000 or int(datetime.now().timestamp())
    return champs.get(me["championId"], "?"), QUEUES.get(g["gameQueueConfigId"], "Game"), start


def build(rows):
    r = rows[-1]
    w, l = int(r["wins"]), int(r["losses"])
    color = int(COLORS[r["tier"]][1:], 16)
    card = discord.Embed(title="Ranked Solo/Duo", color=color,
                         description=f"## {fmt(r)}\n{w}W - {l}L ({round(100 * w / max(w + l, 1))}%)\n{today(rows)}")
    if live:
        card.description += f"\n🎮 **In game** as **{live[0]}** · {live[1]} · started <t:{live[2]}:R>"
    name, _, tag = (riot_name or RIOT_ID).partition("#")
    card.set_author(name=f"{name}#{tag}", url=f"https://dpm.lol/{quote(name)}-{quote(tag)}")
    card.set_thumbnail(url="attachment://emblem.png")
    for d in (1, 7, 30):
        card.add_field(name=f"Last {d}d", value=arrow(change(rows, d)))
    card.add_field(name="Recent games", value=history(rows) or "No games tracked yet", inline=False)
    card.set_footer(text="Last game")
    card.timestamp = datetime.fromisoformat(r["time"]).astimezone()
    graph = discord.Embed(title="LP Graph", color=color)
    graph.set_image(url="attachment://lp.png")
    return [(card, [discord.File(emblem_path(r["tier"]), "emblem.png")]),
            (graph, [discord.File(io.BytesIO(render(rows)), "lp.png")])]


async def publish(rows):
    ch = client.get_channel(CHANNEL_ID) or await client.fetch_channel(CHANNEL_ID)
    ids = json.load(open(MSGS)) if os.path.exists(MSGS) else []
    if len(ids) == 2:
        try:
            for i, (e, f) in zip(ids, build(rows)):
                await ch.get_partial_message(i).edit(embed=e, attachments=f)
            return
        except discord.NotFound:
            pass
    msgs = [await ch.send(embed=e, files=f) for e, f in build(rows)]
    with open(MSGS, "w") as f:
        json.dump([m.id for m in msgs], f)


client = discord.Client(intents=discord.Intents.default())
tree = discord.app_commands.CommandTree(client)


waiting = None


@tasks.loop(seconds=20)
async def poll():
    global waiting
    try:
        e = await fetch_solo()
    except Exception as ex:
        print("riot error:", ex)
        return
    if not e:
        return
    row = {"time": datetime.now().isoformat(timespec="seconds"), "tier": e["tier"], "rank": e["rank"],
           "lp": e["leaguePoints"], "wins": e["wins"], "losses": e["losses"]}
    rows = load()
    if rows and all(str(rows[-1][k]) == str(row[k]) for k in FIELDS[1:6]):
        return
    new = [row]
    if rows:
        k = int(row["wins"]) + int(row["losses"]) - int(rows[-1]["wins"]) - int(rows[-1]["losses"])
        try:
            games = await fetch_games(datetime.fromisoformat(rows[-1]["time"]).timestamp(), k) if k > 0 else []
        except Exception as ex:
            print("match error:", ex)
            games = []
        now = datetime.now().timestamp()
        if len(games) < k and now - (waiting or now) < 300:
            waiting = waiting or now
            return
        waiting = None
        new = expand(rows, row, games)
    save(*new)
    try:
        await fetch_account()
    except Exception as ex:
        print("account error:", ex)
    await refresh()


async def refresh():
    rows = load()
    if CHANNEL_ID and rows:
        try:
            await publish(rows)
        except Exception as ex:
            print("discord error:", ex)


@tasks.loop(time=dtime(0, 0, 5, tzinfo=ET))
async def midnight():
    await refresh()


@tasks.loop(seconds=30)
async def watch_live():
    global live
    try:
        new = await fetch_live()
    except Exception as ex:
        print("spectator error:", ex)
        return
    if (new or ())[:2] != (live or ())[:2]:
        live = new
        await refresh()
    if CHANNEL_ID:
        try:
            await game_card()
        except Exception as ex:
            print("game card error:", ex)


icons = {}


async def icon(tier):
    if not icons:
        icons.update({e.name: str(e) for e in await client.fetch_application_emojis()})
    name = "rank_" + tier.lower()
    if name not in icons:
        icons[name] = str(await client.create_application_emoji(name=name, image=open(emblem_path(tier), "rb").read()))
    return icons[name]


async def game_embed(g, rows, state):
    name, _, rid = (riot_name or RIOT_ID).partition("#")
    when = f"started <t:{g['start']}:R>" if state == "live" else f"ended <t:{g['end']}:R>"
    text = f"## [{name}](https://dpm.lol/{quote(name)}-{quote(rid)}) · {g['champ']}\n-# {g['queue']} · {when}"
    head = {"live": "CURRENT GAME", "wait": "LAST GAME · ⏳ waiting for result…", "over": "LAST GAME"}.get(state)
    color = int(COLORS[rows[-1]["tier"]][1:], 16) if rows else None
    if state == "result":
        a, r = rows[-2], rows[-1]
        won = int(r["wins"]) > int(a["wins"])
        head, color = ("LAST GAME · ✅ VICTORY", 0x3BA55D) if won else ("LAST GAME · ❌ DEFEAT", 0xED4245)
        text += f"\n\n{'**' + r['kda'] + '** · ' if r.get('kda') else ''}**{arrow(score(r) - score(a))}**"
    if rows:
        r = rows[-1]
        rank = r["tier"].title() + ("" if TIERS.index(r["tier"]) >= 7 else " " + r["rank"])
        text += (f"\n\n{await icon(r['tier'])} **{rank} · {r['lp']} LP**"
                 f"{tag(rows, len(rows) - 1) if state == 'result' else ''}\n-# {today(rows)}")
    e = discord.Embed(color=color, description=text)
    e.set_author(name=head)
    if g["champ"] in faces:
        e.set_thumbnail(url=faces[g["champ"]])
    return e


async def game_card():
    g = json.load(open(GAME)) if os.path.exists(GAME) else {}
    ch = client.get_channel(CHANNEL_ID) or await client.fetch_channel(CHANNEL_ID)
    rows = load()
    now = int(datetime.now().timestamp())
    if live and (g.get("end") or (g.get("champ"), g.get("queue")) != live[:2]):
        for k in ("ping", "card"):
            if g.get(k):
                try:
                    await ch.get_partial_message(g[k]).delete()
                except discord.NotFound:
                    pass
        g = {"champ": live[0], "queue": live[1], "start": live[2], "state": "live"}
        json.dump(g, open(GAME, "w"))
        if PING_ROLE:
            g["ping"] = (await ch.send(f"<@&{PING_ROLE}>", allowed_mentions=discord.AllowedMentions(roles=True))).id
        g["card"] = (await ch.send(embed=await game_embed(g, rows, "live"))).id
    elif not live and g.get("card"):
        if not g.get("end"):
            g["end"] = now
            if g.get("ping"):
                try:
                    await ch.get_partial_message(g.pop("ping")).delete()
                except discord.NotFound:
                    pass
        state = game_state(g, rows, now)
        if state == g["state"]:
            return
        g["state"] = state
        await ch.get_partial_message(g["card"]).edit(embed=await game_embed(g, rows, state))
    else:
        return
    json.dump(g, open(GAME, "w"))


@tree.command(description="Show rank card + LP graph")
async def lp(interaction: discord.Interaction):
    rows = load()
    if not rows:
        return await interaction.response.send_message("No data yet. Play a ranked game!")
    (card, f1), (graph, f2) = build(rows)
    await interaction.response.send_message(embeds=[card, graph], files=f1 + f2)


@client.event
async def on_ready():
    await tree.sync()
    for loop in (poll, midnight, watch_live):
        if not loop.is_running():
            loop.start()
    print("logged in as", client.user)


client.run(TOKEN)
