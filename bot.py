import os
import random
import sqlite3
import datetime as dt
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

import pandas as pd
import yfinance as yf
import matplotlib.pyplot as plt


# =========================
# Config
# =========================

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")

TIMEZONE = os.getenv("TIMEZONE", "Asia/Taipei")
DB_PATH = os.getenv("DB_PATH", "stock_quiz.db")
CHART_PATH = os.getenv("CHART_PATH", "stock_quiz.png")

# period 可改成 5d, 1mo, 3mo, 6mo, 1y
DEFAULT_PERIOD = os.getenv("DEFAULT_PERIOD", "1mo")
DEFAULT_INTERVAL = os.getenv("DEFAULT_INTERVAL", "1d")

# 每人每題最多猜幾次
MAX_GUESSES_PER_QUIZ = int(os.getenv("MAX_GUESSES_PER_QUIZ", os.getenv("MAX_GUESSES_PER_DAY", "5")))

# 股價快取。避免一直打 Yahoo / TWSE。
CACHE_DIR = Path(os.getenv("CACHE_DIR", "price_cache"))
CACHE_HOURS = int(os.getenv("CACHE_HOURS", "12"))

# 優先用 TWSE 官方資料，避免 Yahoo Finance 常見的 YFRateLimitError。
USE_TWSE_FIRST = os.getenv("USE_TWSE_FIRST", "1") == "1"


# 0050 成分股。台股在 yfinance 裡通常要加 .TW。
# 玩家猜答案時可以輸入「2330」或「2330.TW」。
TAIWAN50 = [
    ("2330.TW", "台積電"),
    ("2308.TW", "台達電"),
    ("2454.TW", "聯發科"),
    ("2317.TW", "鴻海"),
    ("3711.TW", "日月光投控"),
    ("2383.TW", "台光電"),
    ("3037.TW", "欣興"),
    ("2345.TW", "智邦"),
    ("2891.TW", "中信金"),
    ("3017.TW", "奇鋐"),
    ("2303.TW", "聯電"),
    ("2382.TW", "廣達"),
    ("2360.TW", "致茂"),
    ("2881.TW", "富邦金"),
    ("2882.TW", "國泰金"),
    ("2885.TW", "元大金"),
    ("2887.TW", "台新新光金"),
    ("2412.TW", "中華電"),
    ("2327.TW", "國巨"),
    ("2884.TW", "玉山金"),
    ("6669.TW", "緯穎"),
    ("2368.TW", "金像電"),
    ("2886.TW", "兆豐金"),
    ("3653.TW", "健策"),
    ("1303.TW", "南亞"),
    ("3231.TW", "緯創"),
    ("2357.TW", "華碩"),
    ("2890.TW", "永豐金"),
    ("1216.TW", "統一"),
    ("2883.TW", "凱基金"),
    ("2301.TW", "光寶科"),
    ("2449.TW", "京元電子"),
    ("3661.TW", "世芯-KY"),
    ("2892.TW", "第一金"),
    ("2880.TW", "華南金"),
    ("2344.TW", "華邦電"),
    ("7769.TW", "鴻勁"),
    ("2408.TW", "南亞科"),
    ("3008.TW", "大立光"),
    ("5880.TW", "合庫金"),
    ("2059.TW", "川湖"),
    ("2603.TW", "長榮"),
    ("1301.TW", "台塑"),
    ("2002.TW", "中鋼"),
    ("4904.TW", "遠傳"),
    ("2395.TW", "研華"),
    ("3045.TW", "台灣大"),
    ("2207.TW", "和泰車"),
    ("6919.TW", "康霈"),
    ("6505.TW", "台塑化"),
]


# =========================
# Discord setup
# =========================

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


# =========================
# Database
# =========================

def db_connect():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = db_connect()
    cur = conn.cursor()

    # 每個 Discord channel 同時只保留一題 active quiz。
    # 使用者想玩就打 /quiz，會直接產生新題並取代該頻道原本的題目。
    cur.execute("""
    CREATE TABLE IF NOT EXISTS active_quiz (
        channel_id TEXT PRIMARY KEY,
        quiz_id INTEGER NOT NULL,
        ticker TEXT NOT NULL,
        name TEXT NOT NULL,
        period TEXT NOT NULL,
        revealed INTEGER DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS guesses (
        quiz_id INTEGER NOT NULL,
        channel_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        user_name TEXT NOT NULL,
        guess TEXT NOT NULL,
        correct INTEGER NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        locked INTEGER NOT NULL DEFAULT 0,
        guessed_at TEXT NOT NULL,
        PRIMARY KEY (quiz_id, user_id)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS scoreboard (
        user_id TEXT PRIMARY KEY,
        user_name TEXT NOT NULL,
        correct_count INTEGER NOT NULL DEFAULT 0,
        total_attempts INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    )
    """)

    conn.commit()
    conn.close()


def now_iso():
    return dt.datetime.now(ZoneInfo(TIMEZONE)).isoformat(timespec="seconds")


def next_quiz_id() -> int:
    # 用 timestamp 毫秒當 quiz id，簡單且夠用。
    return int(time.time() * 1000)


def save_active_quiz(channel_id: str, quiz_id: int, ticker: str, name: str, period: str):
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
    INSERT OR REPLACE INTO active_quiz
    (channel_id, quiz_id, ticker, name, period, revealed, created_at)
    VALUES (?, ?, ?, ?, ?, 0, ?)
    """, (channel_id, quiz_id, ticker, name, period, now_iso()))
    conn.commit()
    conn.close()


def get_active_quiz(channel_id: str):
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
    SELECT quiz_id, ticker, name, period, revealed, created_at
    FROM active_quiz
    WHERE channel_id = ?
    """, (channel_id,))
    row = cur.fetchone()
    conn.close()
    return row


def mark_revealed(channel_id: str):
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("UPDATE active_quiz SET revealed = 1 WHERE channel_id = ?", (channel_id,))
    conn.commit()
    conn.close()


def update_scoreboard(user_id: str, user_name: str, correct_increment: int, attempts_increment: int):
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
    INSERT INTO scoreboard (user_id, user_name, correct_count, total_attempts, updated_at)
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT(user_id) DO UPDATE SET
        user_name = excluded.user_name,
        correct_count = correct_count + excluded.correct_count,
        total_attempts = total_attempts + excluded.total_attempts,
        updated_at = excluded.updated_at
    """, (user_id, user_name, correct_increment, attempts_increment, now_iso()))
    conn.commit()
    conn.close()


# =========================
# Stock + chart
# =========================

def normalize_guess(text: str) -> str:
    text = text.strip().upper()
    if text.endswith(".TW"):
        return text
    if text.isdigit():
        return f"{text}.TW"
    return text


def pick_stock():
    return random.choice(TAIWAN50)


def period_to_days(period: str) -> int:
    mapping = {
        "5d": 7,
        "1mo": 45,
        "3mo": 110,
        "6mo": 220,
        "1y": 420,
    }
    return mapping.get(period, 45)


def period_to_month_count(period: str) -> int:
    mapping = {
        "5d": 1,
        "1mo": 2,
        "3mo": 4,
        "6mo": 7,
        "1y": 13,
    }
    return mapping.get(period, 2)


def ticker_to_stock_no(ticker: str) -> str:
    return ticker.upper().replace(".TW", "").strip()


def cache_path(ticker: str, period: str) -> Path:
    CACHE_DIR.mkdir(exist_ok=True)
    safe = ticker.replace(".", "_")
    return CACHE_DIR / f"{safe}_{period}.csv"


def is_cache_fresh(path: Path) -> bool:
    if not path.exists():
        return False
    age_seconds = time.time() - path.stat().st_mtime
    return age_seconds <= CACHE_HOURS * 3600


def read_cache(ticker: str, period: str, allow_stale: bool = False) -> pd.Series | None:
    path = cache_path(ticker, period)
    if not path.exists():
        return None
    if not allow_stale and not is_cache_fresh(path):
        return None

    try:
        df = pd.read_csv(path, parse_dates=["Date"])
        if df.empty or "Close" not in df.columns:
            return None
        s = pd.Series(df["Close"].astype(float).values, index=pd.to_datetime(df["Date"]), name="Close")
        s = s.dropna().sort_index()
        return s if not s.empty else None
    except Exception:
        return None


def write_cache(ticker: str, period: str, close: pd.Series):
    path = cache_path(ticker, period)
    df = pd.DataFrame({
        "Date": pd.to_datetime(close.index),
        "Close": close.astype(float).values,
    })
    df.to_csv(path, index=False)


def month_starts_back(month_count: int) -> list[dt.date]:
    now = dt.datetime.now(ZoneInfo(TIMEZONE)).date()
    result = []
    year, month = now.year, now.month

    for _ in range(month_count):
        result.append(dt.date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    return result


def parse_twse_date(s: str) -> dt.date:
    parts = s.strip().split("/")
    if len(parts) != 3:
        raise ValueError(f"無法解析 TWSE 日期：{s}")
    year = int(parts[0]) + 1911
    month = int(parts[1])
    day = int(parts[2])
    return dt.date(year, month, day)


def parse_twse_number(x) -> float | None:
    if x is None:
        return None
    text = str(x).replace(",", "").replace("--", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def fetch_twse_month(stock_no: str, month_start: dt.date) -> pd.Series:
    params = urllib.parse.urlencode({
        "date": month_start.strftime("%Y%m%d"),
        "stockNo": stock_no,
        "response": "json",
    })
    url = f"https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?{params}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 stock-chart-quiz-bot",
            "Accept": "application/json,text/plain,*/*",
        },
    )

    with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read().decode("utf-8")

    payload = json.loads(raw)
    data = payload.get("data") or []
    if not data:
        return pd.Series(dtype="float64", name="Close")

    fields = payload.get("fields") or []
    close_idx = None
    date_idx = 0

    for i, f in enumerate(fields):
        if "收盤價" in str(f):
            close_idx = i
            break
    if close_idx is None:
        close_idx = 6

    records = []
    for row in data:
        try:
            d = parse_twse_date(row[date_idx])
            close = parse_twse_number(row[close_idx])
            if close is not None:
                records.append((pd.Timestamp(d), close))
        except Exception:
            continue

    if not records:
        return pd.Series(dtype="float64", name="Close")

    records.sort(key=lambda x: x[0])
    return pd.Series([v for _, v in records], index=[d for d, _ in records], name="Close")


def fetch_twse_price_data(ticker: str, period: str = DEFAULT_PERIOD) -> pd.Series:
    stock_no = ticker_to_stock_no(ticker)
    month_count = period_to_month_count(period)
    parts = []

    for month_start in month_starts_back(month_count):
        try:
            s = fetch_twse_month(stock_no, month_start)
            if s is not None and not s.empty:
                parts.append(s)
            time.sleep(0.15)
        except Exception:
            continue

    if not parts:
        raise ValueError(f"TWSE 抓不到 {ticker} 的資料。")

    close = pd.concat(parts).sort_index()
    close = close[~close.index.duplicated(keep="last")]

    cutoff = pd.Timestamp(dt.datetime.now(ZoneInfo(TIMEZONE)).date() - dt.timedelta(days=period_to_days(period)))
    close = close[close.index >= cutoff]

    if period == "5d":
        close = close.tail(5)

    if close.empty:
        raise ValueError(f"TWSE 抓到 {ticker}，但期間 {period} 內沒有資料。")

    return close


def fetch_yfinance_price_data(ticker: str, period: str = DEFAULT_PERIOD, interval: str = DEFAULT_INTERVAL) -> pd.Series:
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=False,
        progress=False,
        threads=False,
    )

    if df is None or df.empty:
        raise ValueError(f"yfinance 抓不到 {ticker} 的股價資料。")

    if "Close" not in df.columns:
        raise ValueError(f"{ticker} 的資料沒有 Close 欄位。")

    close = df["Close"].dropna()
    if hasattr(close, "columns"):
        close = close.iloc[:, 0]

    close = close.astype(float).sort_index()
    if close.empty:
        raise ValueError(f"{ticker} 的 Close 資料是空的。")

    return close


def fetch_price_data(ticker: str, period: str = DEFAULT_PERIOD, interval: str = DEFAULT_INTERVAL) -> pd.Series:
    cached = read_cache(ticker, period, allow_stale=False)
    if cached is not None and not cached.empty:
        return cached

    errors = []

    if USE_TWSE_FIRST and ticker.upper().endswith(".TW"):
        try:
            close = fetch_twse_price_data(ticker, period=period)
            write_cache(ticker, period, close)
            print(f"[price] {ticker} from TWSE")
            return close
        except Exception as e:
            errors.append(f"TWSE: {e}")

    try:
        close = fetch_yfinance_price_data(ticker, period=period, interval=interval)
        write_cache(ticker, period, close)
        print(f"[price] {ticker} from yfinance")
        return close
    except Exception as e:
        errors.append(f"yfinance: {e}")

    stale = read_cache(ticker, period, allow_stale=True)
    if stale is not None and not stale.empty:
        print(f"[price] {ticker} from stale cache")
        return stale

    raise ValueError(f"抓不到 {ticker} 股價資料。錯誤：{' | '.join(errors)}")


def generate_chart(ticker: str, period: str = DEFAULT_PERIOD, output_path: str = CHART_PATH):
    close = fetch_price_data(ticker, period=period)

    first = float(close.iloc[0])
    last = float(close.iloc[-1])
    high = float(close.max())
    low = float(close.min())
    change = last - first
    change_pct = change / first * 100 if first != 0 else 0

    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=160)

    fig.patch.set_facecolor("#202124")
    ax.set_facecolor("#202124")

    line_color = "#81c995" if change >= 0 else "#f28b82"
    ax.plot(close.index, close.values, linewidth=2.4, color=line_color)
    ax.scatter(close.index[-1], last, color=line_color, s=28, zorder=3)

    ax.fill_between(close.index, close.values, low, alpha=0.18, color=line_color)

    title = "Guess the Stock"
    subtitle = f"{last:,.2f} TWD   {change:+,.2f} ({change_pct:+.2f}%)   過去 {period}"

    ax.set_title(title, color="#e8eaed", fontsize=22, loc="left", pad=28)
    ax.text(
        0.0, 1.03, subtitle,
        transform=ax.transAxes,
        color=line_color,
        fontsize=12,
        ha="left",
        va="bottom",
    )

    ax.grid(axis="y", color="#5f6368", alpha=0.35)
    ax.grid(axis="x", visible=False)

    for spine in ax.spines.values():
        spine.set_visible(False)

    ax.tick_params(colors="#bdc1c6")
    ax.yaxis.set_major_formatter(lambda x, pos: f"{x:,.0f}")

    info = (
        f"開盤區間起點  {first:,.2f}\n"
        f"最高          {high:,.2f}\n"
        f"最低          {low:,.2f}\n"
        f"收盤/最新     {last:,.2f}"
    )

    ax.text(
        0.01, -0.28, info,
        transform=ax.transAxes,
        color="#bdc1c6",
        fontsize=11,
        ha="left",
        va="top",
        family="monospace",
    )

    ax.text(
        0.99, -0.18,
        "0050 成分股隨機題｜輸入 /guess 股票代號",
        transform=ax.transAxes,
        color="#9aa0a6",
        fontsize=10,
        ha="right",
        va="top",
    )

    plt.tight_layout(rect=[0, 0.12, 1, 0.94])
    plt.savefig(output_path, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)

    return output_path


async def create_and_post_quiz(channel: discord.abc.Messageable, period: str = DEFAULT_PERIOD):
    channel_id = str(channel.id)
    quiz_id = next_quiz_id()

    last_error = None
    candidates = TAIWAN50[:]
    random.shuffle(candidates)

    for ticker, name in candidates[:8]:
        try:
            chart_path = f"stock_quiz_{channel_id}.png"
            generate_chart(ticker, period=period, output_path=chart_path)
            save_active_quiz(channel_id, quiz_id, ticker, name, period)
            break
        except Exception as e:
            last_error = e
            print(f"[quiz] failed for {ticker}: {e}")
    else:
        raise RuntimeError(f"無法產生題目，最後錯誤：{last_error}")

    file = discord.File(chart_path, filename="stock_quiz.png")
    embed = discord.Embed(
        title="📈 股票線圖猜股票",
        description=(
            f"範圍：0050 成分股\n"
            f"期間：過去 `{period}`\n\n"
            f"請用 `/guess` 回答，例如：`2330` 或 `2330.TW`\n"
            f"每人每題最多可以猜 `{MAX_GUESSES_PER_QUIZ}` 次。\n\n"
            f"想再開一題就打 `/quiz`。"
        ),
        color=0x81C995,
    )
    embed.set_image(url="attachment://stock_quiz.png")
    await channel.send(embed=embed, file=file)


async def reveal_active_quiz(channel: discord.abc.Messageable):
    channel_id = str(channel.id)
    quiz = get_active_quiz(channel_id)
    if not quiz:
        await channel.send("目前這個頻道沒有進行中的題目。請先輸入 `/quiz` 開一題。")
        return

    quiz_id, ticker, name, period, revealed, created_at = quiz
    mark_revealed(channel_id)

    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
    SELECT user_id, user_name, attempts
    FROM guesses
    WHERE quiz_id = ? AND correct = 1
    ORDER BY guessed_at ASC
    """, (quiz_id,))
    winners = cur.fetchall()
    conn.close()

    if winners:
        winner_text = "\n".join([
            f"{i+1}. <@{uid}>（第 {attempts} 次猜中）"
            for i, (uid, uname, attempts) in enumerate(winners[:10])
        ])
    else:
        winner_text = "這題沒有人答對。"

    await channel.send(
        f"🎉 **答案公布**\n\n"
        f"答案：**{ticker.replace('.TW', '')} {name}**\n\n"
        f"答對名單：\n{winner_text}"
    )


# =========================
# Slash commands
# =========================

@bot.event
async def on_ready():
    init_db()
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s).")
    except Exception as e:
        print(f"Slash command sync failed: {e}")

    print(f"Logged in as {bot.user}.")


@bot.tree.command(name="quiz", description="開一題新的股票線圖猜股票。")
@app_commands.describe(period="股價期間，例如 5d, 1mo, 3mo, 6mo, 1y")
async def quiz(interaction: discord.Interaction, period: str = DEFAULT_PERIOD):
    await interaction.response.defer(thinking=True)
    try:
        await create_and_post_quiz(interaction.channel, period=period)
        await interaction.followup.send("新題目已送出。", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"產生題目失敗：{e}", ephemeral=True)


@bot.tree.command(name="guess", description="猜目前這題的股票代號。")
@app_commands.describe(answer="輸入股票代號，例如 2330 或 2330.TW")
async def guess(interaction: discord.Interaction, answer: str):
    channel_id = str(interaction.channel.id)
    quiz = get_active_quiz(channel_id)

    if not quiz:
        await interaction.response.send_message("目前沒有題目。請先輸入 `/quiz` 開一題。", ephemeral=True)
        return

    quiz_id, ticker, name, period, revealed, created_at = quiz

    if revealed:
        await interaction.response.send_message("這題答案已公布。請輸入 `/quiz` 開新題。", ephemeral=True)
        return

    user_guess = normalize_guess(answer)
    correct = int(user_guess == ticker.upper())

    conn = db_connect()
    cur = conn.cursor()

    cur.execute("""
    SELECT attempts, locked, correct
    FROM guesses
    WHERE quiz_id = ? AND user_id = ?
    """, (quiz_id, str(interaction.user.id)))
    previous = cur.fetchone()

    previous_attempts = previous[0] if previous else 0
    locked = previous[1] if previous else 0
    already_correct = previous[2] if previous else 0

    if already_correct:
        conn.close()
        await interaction.response.send_message(
            "你這題已經猜對了，不用再猜。等公布答案就好。",
            ephemeral=True,
        )
        return

    if locked:
        conn.close()
        await interaction.response.send_message(
            f"你這題 {MAX_GUESSES_PER_QUIZ} 次機會已經用完了。答案是：`{ticker.replace('.TW', '')} {name}`",
            ephemeral=True,
        )
        return

    attempts = previous_attempts + 1
    remaining = MAX_GUESSES_PER_QUIZ - attempts
    should_lock = int((not correct) and attempts >= MAX_GUESSES_PER_QUIZ)

    cur.execute("""
    INSERT OR REPLACE INTO guesses
    (quiz_id, channel_id, user_id, user_name, guess, correct, attempts, locked, guessed_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        quiz_id,
        channel_id,
        str(interaction.user.id),
        str(interaction.user),
        user_guess,
        correct,
        attempts,
        should_lock,
        now_iso(),
    ))
    conn.commit()
    conn.close()

    # scoreboard 只在每次有效作答增加 total_attempts；猜中時 correct_count +1。
    update_scoreboard(
        user_id=str(interaction.user.id),
        user_name=str(interaction.user),
        correct_increment=1 if correct else 0,
        attempts_increment=1,
    )

    if correct:
        private_text = (
            f"已收到你的答案：`{user_guess}`。\n"
            f"✅ 你猜對了！你用了 {attempts}/{MAX_GUESSES_PER_QUIZ} 次機會。"
        )
        public_result = f"✅ 猜對了（第 {attempts} 次）"
    elif should_lock:
        private_text = (
            f"已收到你的答案：`{user_guess}`。\n"
            f"❌ 你猜錯了，而且這題 {MAX_GUESSES_PER_QUIZ} 次機會已經用完。\n"
            f"答案是：`{ticker.replace('.TW', '')} {name}`"
        )
        public_result = f"❌ 沒猜對，已用完 {MAX_GUESSES_PER_QUIZ} 次機會"
    else:
        private_text = (
            f"已收到你的答案：`{user_guess}`。\n"
            f"❌ 你猜錯了。\n"
            f"你還剩 {remaining} 次機會。"
        )
        public_result = f"❌ 沒猜對（剩 {remaining} 次）"

    await interaction.response.send_message(private_text, ephemeral=True)

    # 公開頻道只顯示是否猜中，不公開猜的代號，也不公開答案。
    await interaction.channel.send(
        f"{interaction.user.mention} 已作答：{public_result}"
    )


@bot.tree.command(name="reveal", description="公布目前這題答案。")
async def reveal(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)
    await reveal_active_quiz(interaction.channel)
    await interaction.followup.send("已公布。", ephemeral=True)


@bot.tree.command(name="leaderboard", description="查看猜股票排行榜。")
async def leaderboard(interaction: discord.Interaction):
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
    SELECT user_id, correct_count, total_attempts
    FROM scoreboard
    ORDER BY correct_count DESC, total_attempts ASC
    LIMIT 10
    """)
    rows = cur.fetchall()
    conn.close()

    if not rows:
        await interaction.response.send_message("目前還沒有排行榜資料。")
        return

    lines = []
    for i, (uid, score, tries) in enumerate(rows, start=1):
        lines.append(f"{i}. <@{uid}>：{score} 題答對 / {tries} 次作答")

    await interaction.response.send_message("🏆 **猜股票排行榜**\n\n" + "\n".join(lines))


@bot.tree.command(name="status", description="查看目前這個頻道的題目狀態。")
async def status(interaction: discord.Interaction):
    quiz = get_active_quiz(str(interaction.channel.id))
    if not quiz:
        await interaction.response.send_message("目前這個頻道沒有題目。請先輸入 `/quiz` 開一題。", ephemeral=True)
        return

    quiz_id, ticker, name, period, revealed, created_at = quiz
    quiz_status = "已公布" if revealed else "尚未公布"
    hidden_answer = f"{ticker.replace('.TW', '')} {name}" if revealed else "未公布"

    await interaction.response.send_message(
        f"目前題目狀態：{quiz_status}\n"
        f"期間：{period}\n"
        f"建立時間：{created_at}\n"
        f"答案：{hidden_answer}",
        ephemeral=True,
    )


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("缺少 DISCORD_TOKEN。請在 .env 裡設定。")

    bot.run(DISCORD_TOKEN)
