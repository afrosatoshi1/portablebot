#!/usr/bin/env python3
"""
RENDER WEB SERVICE BOT
Runs as a web server + Telegram bot on Render's FREE tier
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
import requests
import time
from datetime import datetime
import threading
import os

# ============================================
# CONFIGURATION
# ============================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8132238543:AAEKXJPcalKKpqzo1RzLVrjur650Ge0myzw")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8088514268")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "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")
PORT = int(os.getenv("PORT", 10000))  # Render sets PORT automatically
# ============================================


# ── Web server (keeps Render happy) ─────────────────────────────────────────
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        uptime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.wfile.write(f"🤖 Bot is ONLINE | {uptime}".encode())
    
    def log_message(self, format, *args):
        pass  # Silence request logs


def run_web_server():
    server = HTTPServer(("0.0.0.0", PORT), HealthHandler)
    print(f"🌐 Web server running on port {PORT}")
    server.serve_forever()


# ── Bot logic ────────────────────────────────────────────────────────────────
class TelegramGroqBot:
    def __init__(self):
        self.telegram_api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
        self.groq_api     = "https://api.groq.com/openai/v1/chat/completions"
        self.polymarket   = "https://gamma-api.polymarket.com"
        self.last_update  = 0
        self.auto_signals = True
        self.history      = []

    # ── Telegram helpers ────────────────────────────────────────────────────
    def send(self, text):
        try:
            url  = f"{self.telegram_api}/sendMessage"
            data = {"chat_id": TELEGRAM_CHAT_ID,
                    "text": text[:4000],
                    "parse_mode": "Markdown"}
            requests.post(url, data=data, timeout=10)
        except Exception as e:
            print(f"❌ send error: {e}")

    def get_updates(self):
        try:
            url    = f"{self.telegram_api}/getUpdates"
            params = {"offset": self.last_update + 1, "timeout": 30}
            r      = requests.get(url, params=params, timeout=35)
            return r.json().get("result", [])
        except:
            return []

    # ── AI ──────────────────────────────────────────────────────────────────
    def ask_ai(self, prompt):
        try:
            # keep last 6 messages for context
            messages = self.history[-6:] + [{"role": "user", "content": prompt}]

            headers = {
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type":  "application/json"
            }
            body = {
                "model": "llama-3.3-70b-versatile",
                "messages": [
                    {"role": "system",
                     "content": (
                         f"You are a professional trading assistant. "
                         f"Today is {datetime.now().strftime('%B %d, %Y')}. "
                         "Help with Polymarket, strategies, risk management. "
                         "Be concise and actionable."
                     )}
                ] + messages,
                "temperature": 0.7,
                "max_tokens":  1500
            }
            r = requests.post(self.groq_api, headers=headers,
                              json=body, timeout=30)
            if r.status_code != 200:
                return f"AI error {r.status_code}"

            reply = r.json()["choices"][0]["message"]["content"]
            self.history.append({"role": "user",      "content": prompt})
            self.history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            return f"AI error: {e}"

    # ── Live market data ─────────────────────────────────────────────────────
    def live_markets(self):
        try:
            params = {"closed": "false", "limit": 5,
                      "order": "volume24hr", "ascending": "false"}
            r      = requests.get(f"{self.polymarket}/markets",
                                  params=params, timeout=10)
            data   = r.json()
            msg    = "📊 *Top 5 Polymarket Markets:*\n\n"
            for i, m in enumerate(data[:5], 1):
                tokens = m.get("tokens", [])
                if len(tokens) >= 2:
                    yes = float(tokens[0].get("price", 0))
                    no  = float(tokens[1].get("price", 0))
                    msg += f"{i}. {m.get('question','')[:70]}\n"
                    msg += f"   YES ${yes:.2f} | NO ${no:.2f}\n\n"
            return msg
        except Exception as e:
            return f"Error: {e}"

    # ── Commands ─────────────────────────────────────────────────────────────
    def handle(self, text):
        text = text.strip()
        cmd  = text.split()[0].lower()
        args = text[len(cmd):].strip()

        if cmd == "/start":
            return ("🤖 *Super Bot Online!*\n\n"
                    "I'm your AI trading assistant.\n"
                    "Just chat with me or use /help")

        if cmd == "/help":
            return ("*Commands:*\n"
                    "/markets - Live top markets\n"
                    "/signals - Toggle auto signals\n"
                    "/analyze [topic] - Deep analysis\n"
                    "/news - Latest news\n"
                    "/clear - Clear chat history\n\n"
                    "💬 Or just talk to me naturally!")

        if cmd == "/markets":
            return self.live_markets()

        if cmd == "/signals":
            self.auto_signals = not self.auto_signals
            return f"Auto signals: {'ON ✅' if self.auto_signals else 'OFF ❌'}"

        if cmd == "/analyze":
            if not args:
                return "Usage: /analyze [market or topic]"
            live = self.live_markets()
            return self.ask_ai(
                f"Analyze: {args}\n\nCurrent market context:\n{live}"
            )

        if cmd == "/news":
            live = self.live_markets()
            return self.ask_ai(
                f"What are the most important market-moving events RIGHT NOW?\n"
                f"Current Polymarket data:\n{live}"
            )

        if cmd == "/clear":
            self.history = []
            return "History cleared ✅"

        if cmd.startswith("/"):
            return "Unknown command. Use /help"

        # Natural conversation
        return self.ask_ai(text)

    # ── Message loop ─────────────────────────────────────────────────────────
    def run_messages(self):
        print("📱 Message handler started")
        while True:
            try:
                for update in self.get_updates():
                    self.last_update = update["update_id"]
                    msg  = update.get("message", {})
                    text = msg.get("text", "")
                    if text:
                        print(f"📩 {text[:60]}")
                        requests.post(
                            f"{self.telegram_api}/sendChatAction",
                            data={"chat_id": TELEGRAM_CHAT_ID,
                                  "action": "typing"}
                        )
                        self.send(self.handle(text))
                time.sleep(1)
            except Exception as e:
                print(f"❌ msg loop: {e}")
                time.sleep(5)

    # ── Signal scanner ───────────────────────────────────────────────────────
    def run_scanner(self):
        print("🔍 Market scanner started")
        while True:
            try:
                if self.auto_signals:
                    params = {"closed": "false", "limit": 20,
                              "order": "volume24hr", "ascending": "false"}
                    r      = requests.get(f"{self.polymarket}/markets",
                                          params=params, timeout=10)
                    for m in r.json()[:10]:
                        tokens = m.get("tokens", [])
                        if len(tokens) >= 2:
                            yes    = float(tokens[0].get("price", 0))
                            no     = float(tokens[1].get("price", 0))
                            spread = abs(1.0 - (yes + no))
                            vol    = m.get("volume24hr", 0)
                            if spread > 0.04 and vol > 500:
                                side  = "YES" if yes < no else "NO"
                                price = yes   if yes < no else no
                                self.send(
                                    f"🎯 *SIGNAL*\n\n"
                                    f"{m.get('question','')[:100]}\n\n"
                                    f"Bet: {side} @ ${price:.3f}\n"
                                    f"Edge: {spread*100:.1f}%\n"
                                    f"Vol: ${vol:,.0f}\n\n"
                                    f"⏰ {datetime.now().strftime('%I:%M %p')}"
                                )
                                break
            except Exception as e:
                print(f"❌ scanner: {e}")
            time.sleep(120)

    def start(self):
        self.send(
            "🚀 *Bot is ONLINE on Render!*\n\n"
            "Running 24/7 on the cloud ☁️\n"
            "Free forever!\n\n"
            "/help to see commands"
        )
        threading.Thread(target=self.run_messages, daemon=True).start()
        threading.Thread(target=self.run_scanner,  daemon=True).start()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("="*50)
    print("🤖 RENDER FREE BOT STARTING")
    print("="*50)

    if "YOUR_" in TELEGRAM_BOT_TOKEN or "YOUR_" in GROQ_API_KEY:
        print("❌ Set environment variables in Render dashboard!")
        print("   TELEGRAM_BOT_TOKEN")
        print("   TELEGRAM_CHAT_ID")
        print("   GROQ_API_KEY")

    # Start bot in background threads
    bot = TelegramGroqBot()
    bot.start()

    # Start web server in main thread (keeps Render alive)
    run_web_server()
