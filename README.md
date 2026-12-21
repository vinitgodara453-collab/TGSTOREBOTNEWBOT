# TG_X_STOREZBOT — Account Store Edition

Premium Telegram account store bot built with **aiogram 3**, featuring:
- **Exact clean store UI**: Main Menu (`Purchase Accounts`, `My Wallet`, `Deposit`, `My Orders`, `Sales`, `Support`, `Choose Language`)
- **3-Server Architecture**:
  - **Server 1 [Main Server]**: Curated stock managed in `/admin`, instant delivery
  - **Server 2 [Stable Acc]**: Live LZT/LSZ Market API integration with A–Z countries, flat markup, per-country custom pricing, fast-buy, OTP code fetcher, and optional `ALLOWED_BOT_ID` lock
  - **Server 3 [Budget Acc]**: Value stock lineup sorted lowest price first
- **Multi-language**: English, Hinglish, and Hindi (`🌐 Choose Language`)
- **Atomic UPI Wallet**: Auto QR generation, custom QR upload, unique UTR protection, 1-tap Admin approval
- **Admin Panel (`/admin`)**: Deposits, S1/S3 stock, Owner-only S2 API token settings, country pricing, user balance checker, force-join, support link, maintenance mode & broadcast

## Deploy on Railway
1. Connect this GitHub repo to Railway.
2. Add a Volume mounted at `/data` (keeps SQLite data safe across redeploys).
3. Add Variables from `.env.example` (`BOT_TOKEN`, `ADMIN_IDS`, `UPI_ID`, optional `LSZ_API_TOKEN`).
4. Deploy — Railway runs `python bot.py` automatically.
