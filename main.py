# main.py
import os
import json
from threading import Thread
from datetime import datetime, timedelta
from flask import Flask
import discord
from discord.ext import commands, tasks
from discord import app_commands

# secrets helper (single place)
from secrets import DISCORD_TOKEN, PORT

# local utils
from utils import ensure_data_file, load_data, save_data, simple_reply, award_xp, get_trivia_question

# files
DATA_FILE = "data.json"
UI_CONFIG_FILE = "config.json"
GD_KNOW_FILE = "gd_knowledge.json"

# ensure data file exists and load data
ensure_data_file(DATA_FILE)
data = load_data(DATA_FILE)

# load UI config
if os.path.exists(UI_CONFIG_FILE):
    with open(UI_CONFIG_FILE, "r", encoding="utf-8") as f:
        ui_config = json.load(f)
else:
    ui_config = {
        "repo_link": "",
        "inactivity_minutes": 60,
        "social_prompts": [
            "فنجان قهوة؟ اذكروا نقطة واحدة أنجزتوها اليوم ☕",
            "مين عنده تحدي تقني؟",
            "اقتراح سريع: جربوا إعادة تشغيل المشهد إذا صار خطأ."
        ],
        "social_channels_whitelist": []
    }

# ---------- web server ----------
app = Flask(__name__)

@app.route("/")
def home():
    return "Devz-bot🔥 is running!"

def run_web():
    app.run(host="0.0.0.0", port=PORT)

# ---------- Discord bot setup ----------
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree
BOT_NAME = "Devz-bot🔥"

@bot.event
async def on_ready():
    print(f"{BOT_NAME} logged in as {bot.user} (ID: {bot.user.id})")
    try:
        await tree.sync()
        print("Slash commands synced.")
    except Exception as e:
        print("Sync failed:", e)
    # start background monitor
    if not social_monitor.is_running():
        social_monitor.start()

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    # update last activity for channel
    cid = str(message.channel.id)
    data.setdefault("last_activity", {})[cid] = datetime.utcnow().isoformat()
    # ensure user record
    uid = str(message.author.id)
    data.setdefault("users", {}).setdefault(uid, {"xp":0, "contribs":0, "name": message.author.display_name})
    award_xp(data, uid, 1)
    save_data(DATA_FILE, data)
    await bot.process_commands(message)

# background social monitor (fires every 5 minutes)
@tasks.loop(minutes=5)
async def social_monitor():
    try:
        inactivity = ui_config.get("inactivity_minutes", 60)
        threshold = timedelta(minutes=inactivity)
        now = datetime.utcnow()
        for guild in bot.guilds:
            for channel in guild.text_channels:
                whitelist = ui_config.get("social_channels_whitelist", [])
                if whitelist and str(channel.id) not in whitelist:
                    continue
                last_iso = data.get("last_activity", {}).get(str(channel.id))
                last_dt = datetime.fromisoformat(last_iso) if last_iso else None
                if not last_dt or (now - last_dt) > threshold:
                    prompts = ui_config.get("social_prompts", [])
                    if not prompts:
                        continue
                    prompt = prompts[hash(channel.id) % len(prompts)]
                    try:
                        await channel.send(f"🤖 {BOT_NAME}: {prompt}")
                        data.setdefault("last_activity", {})[str(channel.id)] = now.isoformat()
                        save_data(DATA_FILE, data)
                    except Exception:
                        pass
    except Exception as e:
        print("social_monitor error:", e)

# ---------------- Slash Commands ----------------
@tree.command(name="ping", description="تأكد إن البوت يعمل")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"Pong! 🛰️ Latency: {round(bot.latency*1000)}ms")

@tree.command(name="repo", description="أعطني رابط المستودع (إذا موجود)")
async def repo(interaction: discord.Interaction):
    repo = ui_config.get("repo_link", "")
    if not repo:
        await interaction.response.send_message("لم يتم إعداد رابط المستودع بعد.", ephemeral=True)
        return
    await interaction.response.send_message(f"🔗 رابط المستودع: {repo}")

@tree.command(name="startsession", description="ابدأ جلسة خاصة مع Devz-bot")
async def startsession(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid in data.get("sessions", {}):
        await interaction.response.send_message("عندك جلسة قائمة بالفعل.", ephemeral=True)
        return
    data.setdefault("sessions", {})[uid] = {"context": []}
    save_data(DATA_FILE, data)
    await interaction.response.send_message("✅ تم إنشاء جلسة خاصة لك. استخدم /ask للسؤال.", ephemeral=True)

@tree.command(name="endsession", description="إنهاء الجلسة الخاصة وحذف السياق")
async def endsession(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid in data.get("sessions", {}):
        del data["sessions"][uid]
        save_data(DATA_FILE, data)
        await interaction.response.send_message("تم إنهاء الجلسة وحذف السياق.", ephemeral=True)
    else:
        await interaction.response.send_message("ما فيه جلسة سارية عندك.", ephemeral=True)

@tree.command(name="ask", description="اسأل Devz-bot سؤالًا—سيجيب استنادًا للجلسة")
@app_commands.describe(question="سؤالك أو وصف المشكلة")
async def ask(interaction: discord.Interaction, question: str):
    uid = str(interaction.user.id)
    data.setdefault("sessions", {})
    data["sessions"].setdefault(uid, {"context": []})
    data["sessions"][uid]["context"].append({"role":"user","text": question, "time": datetime.utcnow().isoformat()})
    save_data(DATA_FILE, data)
    reply = await simple_reply(uid, question, data)
    data["sessions"][uid]["context"].append({"role":"bot","text": reply, "time": datetime.utcnow().isoformat()})
    award_xp(data, uid, 10)
    save_data(DATA_FILE, data)
    await interaction.response.send_message(reply)

@tree.command(name="bug", description="سجل تقرير خطأ (bug)")
@app_commands.describe(description="وصف الخطأ", category="نوع الخطأ")
async def bug(interaction: discord.Interaction, description: str, category: str = "Other"):
    bug_id = len(data.get("bugs", [])) + 1
    entry = {
        "id": f"BUG-{bug_id:03}",
        "reporter": str(interaction.user.id),
        "reporter_name": interaction.user.display_name,
        "category": category,
        "description": description,
        "time": datetime.utcnow().isoformat(),
        "status": "new"
    }
    data.setdefault("bugs", []).append(entry)
    award_xp(data, str(interaction.user.id), 5)
    save_data(DATA_FILE, data)
    await interaction.response.send_message(f"تم تسجيل الخطأ: **{entry['id']}** • شكراً للتقرير!")

@tree.command(name="meeting", description="جدولة اجتماع بسيط")
@app_commands.describe(date="التاريخ (مثال: 2025-10-05)", time="الوقت (مثال: 20:00)", description="وصف")
async def meeting(interaction: discord.Interaction, date: str, time: str, description: str):
    meet_id = len(data.get("meetings", [])) + 1
    entry = {
        "id": f"MEET-{meet_id:03}",
        "creator": str(interaction.user.id),
        "creator_name": interaction.user.display_name,
        "date": date,
        "time": time,
        "description": description,
        "created_at": datetime.utcnow().isoformat()
    }
    data.setdefault("meetings", []).append(entry)
    save_data(DATA_FILE, data)
    await interaction.response.send_message(f"تم جدولة الاجتماع **{entry['id']}** في {date} الساعة {time}.")

@tree.command(name="trivia", description="سؤال تريفيا ممتع")
async def trivia(interaction: discord.Interaction):
    q = get_trivia_question()
    data.setdefault("current_trivia", {}).update({"question": q["q"], "answer": q["a"], "asked_at": datetime.utcnow().isoformat()})
    save_data(DATA_FILE, data)
    await interaction.response.send_message(f"🎲 Trivia: {q['q']}")

@tree.command(name="leaderboard", description="عرض ترتيب XP للأعضاء")
async def leaderboard(interaction: discord.Interaction):
    users = data.get("users", {})
    if not users:
        await interaction.response.send_message("ما فيه بيانات XP حتى الآن.", ephemeral=True)
        return
    sorted_users = sorted(users.items(), key=lambda x: x[1].get("xp", 0), reverse=True)[:10]
    lines = []
    for uid, rec in sorted_users:
        name = rec.get("name", uid)
        lines.append(f"{name} — {rec.get('xp',0)} XP")
    await interaction.response.send_message("🏆 Leaderboard:\n" + "\n".join(lines))

@bot.command(name="ping")
async def ping_cmd(ctx):
    await ctx.send(f"Pong! Latency: {round(bot.latency*1000)}ms")

# ---------------- start web and bot ----------------
if __name__ == "__main__":
    # start webserver thread
    t = Thread(target=run_web, daemon=True)
    t.start()

    # check DISCORD_TOKEN
    if not DISCORD_TOKEN:
        print("ERROR: DISCORD_TOKEN not set. اضف المتغير في إعدادات Railway/Environment.")
        raise SystemExit(1)

    bot.run(DISCORD_TOKEN)
