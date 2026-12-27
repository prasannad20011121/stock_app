# Stock Analyser

Scores every stock on NSE's main board (about 2,660) every evening and gives each one an indication, from **Strong** to **Avoid**, with the reasons for and against. It runs on your own computer and uses free data.

> The indications come from fixed rules and free data. They can be wrong, and they are not investment advice.

## Start

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer. Tick **Add python.exe to PATH** in the installer.
2. Double-click `start.bat`. A browser page opens.
3. The first time, the app loads 10 years of prices and the company results. The Nifty 500 come first and take about 20 minutes. The smaller companies follow in the background and take about 2 hours more. You can close the app, and it carries on next time. The database grows to roughly half a gigabyte. For only the Nifty 500, add `STOCKS=nifty500` to your `.env` file.

**Downloaded from GitHub?** The built screens are not in the repository. Install [Node.js](https://nodejs.org/) and run this once before step 2:

```
cd frontend
npm install
npm run build
```

Keep the black window open while you use the app. Close it to stop. Prices update by themselves after 6:30 pm on trading days, or when you next start the app.

**Start it by itself:** double-click `autostart.bat` and answer Y. From then on, the app starts in a minimised window when you sign in to Windows, without opening the browser. To see it, double-click `start.bat` or open http://127.0.0.1:8000. Run `autostart.bat` again to turn this off, or after you move the folder.

## Your portfolio

On the **Portfolio** page, add the shares you own to see your gain or loss, the indication of each share, and where your money is.

- **Add by hand:** search for the share, then enter how many you have and your average buy price.
- **Import:** download your holdings statement from Groww, Zerodha or another broker as Excel (.xlsx) or CSV, then press **Import from broker**. You see what was found before anything is saved. Funds, ETFs, bonds and SME shares are left out.
- **When you buy more:** press **Change** on that share and choose **I bought more**, or import a new file.
- **When you sell:** press **Sell** next to the share and enter how many, the price and the day. The app keeps your profit or loss, measured from your average buy price. Do this before you import a new file, because the file does not say what you sold. This only keeps a record; it does not sell anything at your broker.
- **Dividends:** the app counts them by itself when their day comes and the share is already in your list. Companies normally pay within about 30 days after that.
- **Sold and dividends:** this tab adds up everything: shares you own, sold shares and dividends, also by financial year. You can add older sales and dividends there, and undo a sale. For your tax return, use your broker's report: tax counts the shares you bought first as sold first, not the average price.
- **Splits and bonus shares:** these are applied for you when they happen after the day you added the share.
- **Alerts:** you are told when the indication of a share you own changes.

Your portfolio stays in the `data` folder on this computer. It is never uploaded and is not on the online page. Two things do go out: price requests to NSE or Upstox name the shares (not how many you have), and a Telegram alert, if you set that up, says that you own the share. All amounts are before tax and brokerage.

## Backup

Your shares, sales, dividends, watchlist, notes, alerts, saved screens and score settings are only on your computer, so the app backs them up. See **Data status**, then **Backup**.

- **By itself:** while it is open, the app saves a small copy on each day that something changed, and keeps the last 30. They are in the folder `Stock Analyser backups` in your Windows user folder (`C:\Users\your name`), outside the app's folder. To use another folder, add a line like `BACKUP_DIR=D:\My backups` to your `.env` file.
- **On a USB drive:** press **Save a copy**. Do this now and then, because the automatic copies are lost if the computer breaks. The file has no password, so keep it safe.
- **Bring it back:** choose a copy from the list, or press **Use a file**. What you have now is saved first, so you can go back.
- **New or damaged database:** if the app starts without its database, or it is too damaged to open, your own data comes back from the newest copy by itself. Prices are downloaded again.
- **Not included:** prices and company results, your keys in `.env`, and past backtests.

## Calendar

The **Calendar** page shows result dates, dividends, splits, bonus shares, rights issues and buybacks. The shares you own or watch come first, with the dividend you would get. The same dates are on each stock's page and on your Portfolio page.

- **Source:** NSE's daily report. The first time, the app reads the last 60 days, which takes about 2 minutes. After that it reads one report each evening.
- **Reminders:** you get an alert the evening before an event of a share you own or watch. If the app was closed that evening, you get it on the day. Turn this off at the top of the Calendar page.
- **When dates appear:** companies announce most result dates about a week before. NSE lists dividends, splits and bonus shares only a few days before, usually 3 or 4.
- **Changes:** a changed or cancelled date is corrected when NSE's next report arrives. Check the company's notice before you act on a date.

## Prices during the day

While the market is open, the app shows near-live prices for the stock you are viewing, your portfolio, your watchlist and your price alerts. They come from [NSE's own free server](https://www.nseindia.in/nse-mcp), are about 1 to 3 minutes behind, and need no key. The time beside the price is the time NSE gives. Scores always use closing prices.

NSE offers this for information and learning, not for trading, advice or commercial products. The app asks for each stock at most once a minute and does not save the answers. To turn it off, add `NSE_LIVE=off` to your `.env` file.

**Line or trading chart:** the switch beside "Price chart" shows one line through the closing prices, or candles with the open, high, low and close. The line is green if the price rose over the time shown and red if it fell. Your choice is remembered.

**Compare two days:** on the line chart, press one day and slide to another, or fill in the two boxes under the chart. You see the gain or loss between the two closing prices in rupees and percent, without dividends. A weekend or holiday counts as the last trading day before it. On 1D and 1W you compare two times.

**A company's accounts:** the **Financials** tab of a stock shows ten key facts, growth over the years, profit and loss (yearly or quarterly), balance sheet, cash flow and ratios, in ₹ crore. Banks, lenders and insurers get their own rows. The first time you open it for a company, the app reads the accounts from Yahoo Finance, which takes a second or two, and then keeps them. Yahoo has about 4 years and 5 quarters. The app keeps old periods when Yahoo drops them, so the history grows with time. Who owns the company (promoters, FII, DII) and annual reports are not in the free data; the **Open on Screener.in** button opens the company there.

**Charts within the day:** on a stock's page, **1D** shows bars of 5 minutes with a dashed line at the close of the day before, and **1W** shows bars of 15 minutes for the last five trading days. They come from Yahoo Finance when you open them, refresh every minute while the market is open, and are not saved. The text under the chart says up to what time they go.

## Optional: real live prices and phone alerts

Copy `.env.example` to a new file named `.env`, fill in what you want, and restart the app. **Never share your `.env` file.**

**Live prices every 5 seconds (Upstox, free).** Only needed if 1 to 3 minutes behind is not enough.
1. Open an Upstox account and go to its [Developer Apps page](https://upstox.com/developer/api-documentation/analytics-token/).
2. On the **Analytics** tab, press **Generate Token**. The key is read-only, cannot place orders, and lasts one year.
3. Put it in `.env` as `UPSTOX_TOKEN=`.

Upstox does not allow its prices to be shown to other people, even for free. Everyone needs their own key.

**Phone alerts (Telegram, free).**
1. In Telegram, message **@BotFather**, send `/newbot`, and follow the steps. Put the token in `.env` as `TELEGRAM_BOT_TOKEN=`.
2. Send any message to your new bot. Then open `https://api.telegram.org/bot<your token>/getUpdates` in a browser and copy the number after `"chat":{"id":`. Put it in `.env` as `TELEGRAM_CHAT_ID=`.
3. Restart the app and press **Send a test message** on the Watchlist page.

Alerts are sent only while the app is running.

## Optional: online page (Streamlit, free)

A view-only page for your phone: market summary, all stocks, a screener with your own rules, the reasons, results, news and 1-year chart of each stock, and your last backtest. Your computer does the work and uploads the results after each update. The watchlist, your notes and your keys are never uploaded. The page has **no prices from during the day and no alerts**.

The results (two files, about 3 MB) are encrypted before they are uploaded, because this repository is public. Viewers type a password to open them.

1. Double-click `publish.bat`. It makes a password, saves it in your `.env` file as `STREAMLIT_PASSWORD`, and uploads the first results. Restart the app once afterwards.
2. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
3. Click **Create app**, then **Yup, I have an app**, and fill in:
   - Repository: `prasannad20011121/stock_app`
   - Branch: `main`
   - Main file path: `streamlit_app/app.py`
4. Click **Deploy**. The first start takes a few minutes.
5. To allow only people you invite, open the app's settings, choose **Sharing**, then **Only specific people can view this app**, and add their email addresses. A free account can have one private app.

Good to know:

- The page sleeps after 12 hours without visitors. Anyone who opens it can wake it.
- Results change only when your computer runs the app. The page says so when they are more than 5 days old.
- Keep the page and its password private. [NSE's terms](https://www.nseindia.in/static/nse-terms-of-use) do not allow showing its data to other people without written permission, and this page shows closing prices from NSE. The safest use is for yourself only, unless NSE agrees. Showing indications to the public may also need SEBI registration.
- To change the password, edit `STREAMLIT_PASSWORD` in `.env` (12 characters or more, and hard to guess) and run `publish.bat` again. The old uploaded file is replaced.
- If you make the repository private, add a read-only GitHub token as `GITHUB_TOKEN` in the Streamlit app's secrets, or the page cannot read the results.

## How the indication is made

| Score | Share | What it looks at |
|---|---|---|
| Momentum | 40% | 50 and 200-day averages, 3, 6 and 12-month return against the Nifty 500, RSI, MACD, distance from the year high, volume on rising days |
| Quality | 35% | ROE, ROCE, debt, interest cover, cash behind the profit, 3-year growth. Banks and lenders: ROE, return on assets, growth and own capital |
| Valuation | 25% | P/E and P/B ranked inside the same industry. A company making a loss is never "cheap" |

- **Strong** 70 or more, **Positive** 55, **Neutral** 40, **Weak** 25, **Avoid** below that.
- A company with Quality below 35 is never better than Neutral. A stock below its 200-day average is never Strong.
- A stock that trades less than ₹50 lakh a day on average is never better than Neutral, because it can be hard to sell and is easier to manipulate. The same goes for stocks in NSE's BZ group, new listings with no price trend yet, companies without results, and companies whose profit is so large for their price (P/E below 3) that it is probably a one-time gain.
- The stock page lists similar companies: the same line of business (from Yahoo), closest in size.
- For the scores, every company is compared with the Nifty 500 companies of its industry, so smaller companies never change the scores of larger ones.
- The score must pass a line by 2 points before the indication changes.
- You can change the shares on the Data status page.

## Do the indications work?

The **Track record** page answers this honestly, in two separate ways:

- **Test on the past:** the same rules for every week since June 2024, for every NSE share that trades enough. Only company results that were public in that week are used (yearly results 60 days after the year ends, quarterly results after 45 days). The change starts at the close of the next trading day and is compared with the average share. The app also compares each result with 4,000 made-up records without any skill, and says how often luck alone does as well. It runs by itself after all stocks are loaded and then about once a month, and takes about 5 minutes.
- **The app's own record:** every indication as you saw it, saved once and never changed. This is the best proof, but the first averages need 8 finished weeks.

At the end of 2026, the test said: Weak and Avoid shares probably did worse than the average share, Strong and Positive shares were not proven to do better, and among the Nifty 500 there was no clear difference. So use an indication as a reason to look closer, not as proof.

## Good to know

- **Backtest:** it tests only the Momentum score, on today's Nifty 500 list. Many of these stocks are in the list *because* they rose, so results look much better than real life. Compare with the "Same stocks, all held" line, not only with the Nifty.
- **Smaller companies** have weaker data and bigger price swings, and are easier to manipulate. Check them more carefully. NSE's separate SME market is not included.
- **Share counts** come from NSE's own daily report, because Yahoo's can be wrong after a split or bonus.
- **Company results** come from Yahoo Finance. Some are late, and some ratios differ a little from other sites, which leave out one-off gains. The stock page says when results are old.
- **Gaps in the accounts** are shown as "–" and never guessed. Yahoo misses some quarters, and often leaves depreciation out of quarterly results. Totals can differ a little from Screener.in, because the two sort some items differently.
- **First 30 days of history** use today's company results, because older ones have no publish dates.
- **Free sources can change.** If NSE or Yahoo blocks or changes something, the app keeps the saved data and shows the problem on the Data status page.
- **Sharing:** keep it for personal use. Charging people, taking referral money or making it public may need SEBI registration and a data licence.

## Give it to a friend

Double-click `package.bat`, and send them `release/stock-analyser.zip`. It has no keys and none of your data. They unzip it and follow **Start** above.

## For developers

```
backend/app/providers   NSE (daily file and near-live), Yahoo, Google News, Upstox, Telegram
backend/app/analysis    indicators, scores, indication, backtest, price repair (no database or internet)
backend/app/services    loading, scoring, screener, alerts, live prices, background jobs
backend/app/api         what the screens call
frontend/src            React screens
streamlit_app           the small online page, and the encryption it shares with the app
```

- Tests: `cd backend`, then `..\.venv\Scripts\python -m pytest` (install `pytest` first).
- Online page tests: `pip install -r streamlit_app/requirements.txt pytest`, then `python -m pytest streamlit_app/tests`.
- Screens with live reload: start the app, then `npm run dev` in `frontend` and open port 5173.
- `STOCKS=nifty500` limits the app to the Nifty 500.
- If you change a score formula, raise `FORMULA` in `services/scoring.py`.

Charts use [Lightweight Charts](https://www.tradingview.com/lightweight-charts/) by TradingView (Apache 2.0).
