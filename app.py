
from fastapi import FastAPI, HTTPException, Form, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Union
import sqlite3
import hashlib
import datetime
import uuid
import json
import re
import base64
import requests
from bs4 import BeautifulSoup
from openai import OpenAI
import os

# ==========================================
# KONFIGURASI (Kode Asli Anda)
# ==========================================
DB_NAME = 'lagos_multiuser.db'
API_KEY = os.environ.get("NVIDIA_API_KEY", "MASUKKAN_API_KEY_ANDA")
BASE_URL = "https://integrate.api.nvidia.com/v1"
client = OpenAI(base_url=BASE_URL, api_key=API_KEY)

app = FastAPI(title="Lagos AI 9.1 Backend")

# Izinkan frontend HTML mengakses
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# FUNGSI DATABASE (Kode Asli, Tidak Diubah)
# ==========================================
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, username TEXT, title TEXT, updated_at TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT)''')
    conn.commit()
    conn.close()

def register_user(username, password):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hash_password(password)))
        conn.commit()
        success = True
    except sqlite3.IntegrityError:
        success = False
    conn.close()
    return success

def authenticate_user(username, password):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT password FROM users WHERE username=?", (username,))
    row = c.fetchone()
    conn.close()
    return row is not None and row[0] == hash_password(password)

def get_user_sessions(username):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT session_id, title FROM sessions WHERE username=? ORDER BY updated_at DESC", (username,))
    rows = c.fetchall()
    conn.close()
    return rows

def load_session_messages(session_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT role, content FROM messages WHERE session_id=? ORDER BY id ASC", (session_id,))
    rows = c.fetchall()
    conn.close()
    msgs = [{"role": "system", "content": "Anda adalah Lagos AI 9.1 (Rian Dev), asisten analitik tingkat tinggi."}]
    for r, c in rows:
        try:
            msgs.append({"role": r, "content": json.loads(c)})
        except:
            msgs.append({"role": r, "content": c})
    return msgs

def save_session_db(session_id, username, title, messages):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO sessions (session_id, username, title, updated_at) VALUES (?, ?, ?, ?)",
              (session_id, username, title, datetime.datetime.now()))
    c.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
    for msg in messages:
        if msg["role"] != "system":
            c.execute("INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                      (session_id, msg["role"], json.dumps(msg["content"]) if isinstance(msg["content"], (list, dict)) else msg["content"]))
    conn.commit()
    conn.close()

def delete_session_db(session_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
    c.execute("DELETE FROM messages WHERE session_id=?", (session_id,))
    conn.commit()
    conn.close()

def generate_title_from_messages(messages):
    for msg in messages:
        if msg["role"] == "user":
            content = msg["content"]
            text = ""
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        text = item.get("text", "")
                        break
            elif isinstance(content, str):
                text = content
            text = text.split("[AKHIR KONTEN]\n\n")[-1]
            return text[:25] + "..." if len(text) > 25 else (text if text else "Obrolan Gambar/File")
    return "Obrolan Baru"

# Inisialisasi saat startup
init_db()

# ==========================================
# MODEL MAPPING (Kode Asli Anda)
# ==========================================
MODEL_MAPPING = {
    "openai/gpt-oss-120b": "1. Sangat Cepat (text only)",
    "thinkingmachines/inkling": "2. Cepat(text only)",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": "3. Analisis Mendalam",
    "google/diffusiongemma-26b-a4b-it": "4. Stabil",
    "deepseek-ai/deepseek-v4-flash": "5. Projek Khusus",
    "google/veo-3.1-fast-generate-preview": "6. Generator Gambar (Veo)"
}

# ==========================================
# ENDPOINTS
# ==========================================

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/api/auth/login")
def login(req: LoginRequest):
    if authenticate_user(req.username, req.password):
        return {"status": "ok", "username": req.username}
    raise HTTPException(status_code=401, detail="Username atau password salah")

@app.post("/api/auth/register")
def register(req: LoginRequest):
    if register_user(req.username, req.password):
        return {"status": "ok"}
    raise HTTPException(status_code=400, detail="Username sudah dipakai")

@app.get("/api/sessions")
def sessions(username: str):
    return {"sessions": [{"session_id": s[0], "title": s[1]} for s in get_user_sessions(username)]}

@app.get("/api/messages")
def messages(session_id: str):
    return {"messages": load_session_messages(session_id)}

@app.post("/api/chat")
async def chat(
    username: str = Form(...),
    session_id: Optional[str] = Form(None),
    prompt: str = Form(...),
    model: str = Form("openai/gpt-oss-120b"),
    image_base64: Optional[str] = Form(None),
    doc_text: Optional[str] = Form(None),
    url_text: Optional[str] = Form(None)
):
    # Bangun payload seperti kode asli Anda
    final_prompt = prompt
    if doc_text:
        final_prompt = f"{doc_text}\n\nPertanyaan/Instruksi Pengguna:\n{prompt}"
    if url_text:
        final_prompt = f"{url_text}\n\n{final_prompt}"

    # Simpan pesan user ke DB sementara (akan diupdate setelah AI merespons)
    sid = session_id or str(uuid.uuid4())

    # Bangun konten multimodal
    if image_base64:
        user_content = [
            {"type": "text", "text": final_prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}}
        ]
    else:
        user_content = final_prompt

    # Ambil riwayat dari DB untuk konteks
    history = load_session_messages(sid) if sid else [{"role": "system", "content": "Anda adalah Lagos AI 9.1 (Rian Dev), asisten analitik tingkat tinggi."}]
    # Hapus system message duplikat jika ada
    history = [h for h in history if h["role"] != "system"]  # Sederhana: mulai baru jika belum ada
    # Untuk konteks lengkap, kita bisa load semua pesan dari sid jika sid valid
    if sid and sid in [s[0] for s in get_user_sessions(username)]:
        history = load_session_messages(sid)

    messages_for_api = [{"role": "system", "content": "Anda adalah Lagos AI 9.1 (Rian Dev), asisten analitik tingkat tinggi."}]
    # Tambahkan riwayat sebelumnya (kecuali system yang sudah ada)
    existing = load_session_messages(sid) if sid else []
    for msg in existing:
        if msg["role"] != "system":
            messages_for_api.append(msg)
    messages_for_api.append({"role": "user", "content": user_content})

    try:
        # Cabang khusus Generator Gambar (Veo)
        if model == "google/veo-3.1-fast-generate-preview":
            response = client.images.generate(
                model=model,
                prompt=prompt,
                n=1
            )
            ai_text = f"![Gambar yang Dihasilkan]({response.data[0].url})\n\nGambar berhasil dihasilkan."
        else:
            # Chat completion
            stream = client.chat.completions.create(
                model=model,
                messages=messages_for_api,
                temperature=0.3,
                max_tokens=4096,
                stream=True
            )
            full_text = ""
            for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    full_text += delta
            ai_text = full_text

        # Simpan ke DB
        messages_for_api.append({"role": "assistant", "content": ai_text})
        save_session_db(sid, username, generate_title_from_messages(messages_for_api), messages_for_api)

        return {
            "session_id": sid,
            "response": ai_text,
            "model_used": model
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Kesalahan engine Lagos AI: {str(e)}")

@app.delete("/api/session/{session_id}")
def delete_session(session_id: str, username: str):
    delete_session_db(session_id)
    return {"status": "deleted"}

@app.get("/api/download_db")
def download_db():
    import shutil
    if not os.path.exists(DB_NAME):
        raise HTTPException(status_code=404, detail="DB tidak ditemukan")
    # Untuk produksi, gunakan FileResponse
    return {"message": "Silakan akses file lagos_multiuser.db secara manual dari server."}
