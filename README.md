# Orville Market

Starter bot for legitimate digital products paid with Telegram Stars.

## Render environment variables
- BOT_TOKEN: BotFather token (secret)
- ADMIN_IDS: your numeric Telegram user ID
- CHANNEL_ID: channel username, e.g. @YourChannel

Add the bot as channel admin with permission to post and edit messages.

## Admin commands
- `/add Product name | Description | Stars`
- `/list`
- `/delete PRODUCT_ID`

Product names and descriptions are shown publicly without prices. Telegram's Stars invoice necessarily displays the actual price at checkout.

This starter does not scrape other bots or automate resale of Telegram accounts. Use it only for products you have the right to sell. For production, add durable database storage and race-safe stock locking.
