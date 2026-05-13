
# Stock Chart Quiz Discord Bot

這是一個 Discord 猜股票 Bot。

功能：
- 每天從 0050 成分股中隨機挑一檔
- 抓最近股價
- 產生匿名線圖
- 發到指定 Discord 頻道
- 玩家用 `/guess` 猜股票代號
- 每天固定時間公布答案
- `/leaderboard` 查看排行榜

## 1. 安裝

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
source .venv/bin/activate
```

安裝套件：

```bash
pip install -r requirements.txt
```

## 2. 設定 `.env`

把 `.env.example` 複製成 `.env`。

Windows PowerShell:

```powershell
copy .env.example .env
```

macOS / Linux:

```bash
cp .env.example .env
```

然後填入：

```env
DISCORD_TOKEN=你的Bot Token
CHANNEL_ID=你的測試頻道ID
```

## 3. 啟動

```bash
python bot.py
```

## 4. 測試指令

到 Discord 頻道輸入：

```text
/daily_test
```

然後用：

```text
/guess 2330
```

公布答案：

```text
/reveal
```

排行榜：

```text
/leaderboard
```

## 5. 修改股票池

打開 `bot.py`，修改 `TAIWAN50` 清單即可。

台股在 yfinance 裡通常要寫成：

```text
2330.TW
2454.TW
2317.TW
```
