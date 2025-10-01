# utils.py
import os
import json
import random
import requests
import asyncio
from datetime import datetime

# read HF token & model from secrets (env)
from secrets import HF_TOKEN, HF_MODEL

def ensure_data_file(path):
    if not os.path.exists(path):
        base = {
            "sessions": {},
            "bugs": [],
            "meetings": [],
            "users": {},
            "last_activity": {},
            "current_trivia": {}
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(base, f, ensure_ascii=False, indent=2)

def load_data(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_data(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def award_xp(data, user_id, amount):
    data.setdefault("users", {})
    rec = data["users"].setdefault(str(user_id), {"xp":0, "contribs":0, "name": str(user_id)})
    rec["xp"] = rec.get("xp", 0) + amount

_TRIVIA = [
    {"q": "أي محرك ألعاب يستخدم لغة GDScript؟", "a": "Godot"},
    {"q": "في Godot، ما اسم ملف المشروع الأساسي؟", "a": "project.godot"},
    {"q": "ماذا تعني API؟", "a": "Application Programming Interface"}
]

def get_trivia_question():
    return random.choice(_TRIVIA)

# ---------------- Hugging Face inference ----------------
def hf_generate_sync(prompt, max_length=256):
    if not HF_TOKEN or not HF_MODEL:
        return None
    API_URL = f"https://api-inference.huggingface.co/models/{HF_MODEL}"
    headers = {"Authorization": f"Bearer {HF_TOKEN}"}
    payload = {
        "inputs": prompt,
        "parameters": {"max_new_tokens": max_length, "temperature":0.6},
        "options": {"wait_for_model": True}
    }
    try:
        r = requests.post(API_URL, headers=headers, json=payload, timeout=60)
        if r.status_code != 200:
            print("HF API error:", r.status_code, r.text)
            return None
        res = r.json()
        if isinstance(res, dict):
            if "generated_text" in res:
                return res["generated_text"]
            if "error" in res:
                return None
        if isinstance(res, list):
            first = res[0]
            if isinstance(first, dict) and "generated_text" in first:
                return first["generated_text"]
            if isinstance(first, str):
                return first
        return str(res)
    except Exception as e:
        print("hf_generate_sync exception:", e)
        return None

async def hf_generate(prompt):
    return await asyncio.to_thread(hf_generate_sync, prompt)

# ---------------- reply logic ----------------
LOCAL_FALLBACK_PHRASES = [
    "أقدر أساعدك بأفضل ما أستطيع. أعطني مثال عملي للمشكلة.",
    "ممتاز! ممكن توضح لي خطوات إعادة إنتاج الخطأ؟",
    "كاقتراح: قسّم المشكلة إلى خطوات صغيرة وجرب كل جزء.",
    "هذا موضوع جيد — هل تفضل اقتراحًا عمليًا أم فكرة إبداعية؟"
]

async def simple_reply(user_id, question, data):
    # try HF if configured
    if HF_TOKEN and HF_MODEL:
        try:
            sess = data.get("sessions", {}).get(str(user_id), {}).get("context", [])
            history = ""
            for item in sess[-6:]:
                role = item.get("role")
                text = item.get("text", "")
                if role == "user":
                    history += f"User: {text}\n"
                else:
                    history += f"Assistant: {text}\n"
            prompt = f"You are Devz-bot, an assistant for a game dev team familiar with Godot and GDScript. Use short helpful Arabic replies. Context:\n{history}\nUser asks: {question}\nAssistant:"
            out = await hf_generate(prompt)
            if out:
                return out.strip()
        except Exception as e:
            print("HF error in simple_reply:", e)
    # fallback local logic
    sess = data.get("sessions", {}).get(str(user_id), {}).get("context", [])
    q_lower = question.lower()
    for item in reversed(sess[-12:]):
        if item.get("role") == "user":
            txt = item.get("text", "").lower()
            for w in q_lower.split():
                if w in txt and len(w) > 3:
                    return f"ذكّرني إنك سألت شيء مشابه: \"{item['text']}\". كاقتراح: جرّب تقسيم المشكلة إلى أجزاء ثم اختبر كل جزء."
    return random.choice(LOCAL_FALLBACK_PHRASES)
