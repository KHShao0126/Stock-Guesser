# Stock Guesser

Stock Guesser is a Discord bot that creates an interactive stock-chart guessing game.

The bot randomly selects a stock from the Taiwan 50 ETF constituent list, generates a price chart, and lets users guess which stock it is.

Players can start a quiz anytime with a slash command, submit guesses privately, receive immediate feedback, and compete on a leaderboard.

## Features

- Start a stock guessing quiz on demand with `/quiz`
- Randomly selects from Taiwan 50 constituent stocks
- Generates a stock price chart similar to a finance chart
- Supports different chart periods such as `5d`, `1mo`, `3mo`, `6mo`, and `1y`
- Each player has 5 attempts per quiz
- If a player uses all 5 attempts, the bot privately reveals the answer to that player
- Public channel only shows whether a player guessed correctly or incorrectly
- The guessed ticker and answer are not publicly revealed until `/reveal`
- Leaderboard support
- Uses TWSE data first and falls back to yfinance
- Local price cache to reduce API rate-limit problems

## Commands

### `/quiz`

Start a new stock-chart guessing quiz in the current Discord channel.

```text
/quiz
```

You can also specify the chart period:

```text
/quiz period:3mo
```

Supported periods:

```text
5d
1mo
3mo
6mo
1y
```

### `/guess`

Submit a guess for the current quiz.

```text
/guess answer:2330
```

You can enter either:

```text
2330
```

or:

```text
2330.TW
```

Both formats are accepted.

Each user has 5 attempts per quiz.

The bot will privately tell the user whether the guess is correct or incorrect.

Publicly, the channel will only show something like:

```text
@user 已作答：❌ 沒猜對（剩 4 次）
```

or:

```text
@user 已作答：✅ 猜對了（第 3 次）
```

The bot will not publicly reveal the guessed ticker.

### `/reveal`

Reveal the answer to the current quiz.

```text
/reveal
```

The bot will show the correct ticker and company name, as well as the list of users who guessed correctly.

### `/leaderboard`

Show the leaderboard.

```text
/leaderboard
```

### `/status`

Check the current quiz status in the channel.

```text
/status
```

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/KHShao0126/Stock-Guesser.git
cd Stock-Guesser
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

## Discord Bot Setup

### 1. Create a Discord application

Go to the Discord Developer Portal and create a new application.

Then go to:

```text
Bot → Reset Token / Copy Token
```

Copy the bot token.

### 2. Invite the bot to your server

Go to:

```text
OAuth2 → URL Generator
```

Select these scopes:

```text
bot
applications.commands
```

Select these bot permissions:

```text
View Channels
Send Messages
Embed Links
Attach Files
Use Slash Commands
Read Message History
```

Copy the generated URL and open it in your browser to invite the bot to your Discord server.

## Environment Variables

Create a `.env` file in the project root.

You can copy from `.env.example`:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
copy .env.example .env
```

Then edit `.env`:

```env
DISCORD_TOKEN=your_discord_bot_token

TIMEZONE=Asia/Taipei

DEFAULT_PERIOD=1mo
DEFAULT_INTERVAL=1d

MAX_GUESSES_PER_QUIZ=5

USE_TWSE_FIRST=1
CACHE_HOURS=12
CACHE_DIR=price_cache
```

### Important

Do not upload `.env` to GitHub.

The `.env` file contains your Discord bot token. It should be ignored by `.gitignore`.

## Run the Bot

```bash
python bot.py
```

If the bot starts correctly, you should see something like:

```text
Synced 5 slash command(s).
Logged in as Stock Guesser#xxxx.
```

Then go to your Discord server and type:

```text
/quiz
```

## Project Structure

```text
Stock-Guesser/
│
├── bot.py              # Main Discord bot program
├── requirements.txt    # Python dependencies
├── .env.example        # Example environment variables
├── .gitignore          # Files ignored by Git
├── README.md           # Project documentation
└── LICENSE             # License file
```

Local runtime files may also be generated:

```text
stock_quiz.db           # Local SQLite database
price_cache/            # Cached stock price data
stock_quiz.png          # Generated chart image
```

These files should not be committed to GitHub.

## Data Source

The bot primarily uses TWSE official daily stock price data for Taiwan stocks.

If TWSE data is unavailable, the bot falls back to `yfinance`.

A local cache is used to reduce repeated requests and avoid rate-limit problems.

## Game Rules

- A user starts a quiz with `/quiz`
- The bot randomly selects one stock from the Taiwan 50 constituent stock list
- The bot posts a price chart without showing the company name or ticker
- Everyone in the same Discord channel can guess
- Each player has 5 attempts per quiz
- If a player guesses correctly, the channel only shows that the player guessed correctly
- If a player fails all 5 attempts, the bot privately tells that player the answer
- The answer is publicly revealed only when `/reveal` is used
- Starting a new `/quiz` in the same channel replaces the previous active quiz

## Security Notes

Never commit your `.env` file.

Your Discord bot token should only exist locally in `.env`.

Make sure `.gitignore` includes:

```gitignore
.env
.venv/
__pycache__/
*.db
price_cache/
*.png
```

If you accidentally push your Discord token to GitHub, immediately reset the token in the Discord Developer Portal.