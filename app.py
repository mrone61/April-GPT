import os
import re
import sqlite3
import uuid
import time
import traceback
import secrets
import hmac
import smtplib
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from collections import defaultdict, deque
from functools import wraps
from flask import Flask, render_template, request, jsonify, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
from google import genai
from google.genai import types
from config import Config
from database.db_manager import DATABASE_PATH, init_db, delete_all_user_data

app = Flask(__name__)
app.config.from_object(Config)
_SECRET_KEY = os.getenv("SECRET_KEY") or getattr(Config, "SECRET_KEY", None)
if not _SECRET_KEY or _SECRET_KEY == "april-gpt-change-this-secret-key":
    raise RuntimeError("SECRET_KEY belum di-set di .env. Buat SECRET_KEY random yang panjang!")
app.config["SECRET_KEY"] = _SECRET_KEY
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
_IS_HTTPS = os.getenv("FLASK_HTTPS", "").lower() == "true"
app.config["SESSION_COOKIE_SECURE"] = _IS_HTTPS
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
app.config["SESSION_PERMANENT"] = True
app.config["IDLE_TIMEOUT_SECONDS"] = 10 * 60
app.config["ACCOUNT_IDLE_TIMEOUT_SECONDS"] = 10 * 60
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if _IS_HTTPS:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com; font-src 'self' https://cdnjs.cloudflare.com https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'"
    return response

MAX_MESSAGE_LENGTH = 8000
MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CONTENT_LENGTH = 4000
MAX_OUTPUT_TOKENS = 4096
DATABASE_TIMEOUT = 30
MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 30
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_OTP_ATTEMPTS = 5
MAX_LOGIN_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 15 * 60
MAX_OTP_REQUESTS_PER_HOUR = 5
MAX_LOGIN_OTP_REQUESTS_PER_HOUR = 60
_login_attempts = defaultdict(deque)
_otp_requests = defaultdict(deque)

def _is_rate_limited(store, key, max_count, window_seconds):
    now = time.time()
    dq = store[key]
    while dq and now - dq[0] > window_seconds:
        dq.popleft()
    if len(dq) >= max_count:
        return True
    dq.append(now)
    return False

def _check_login_rate_limit():
    ip = request.remote_addr or "unknown"
    return _is_rate_limited(_login_attempts, ip, MAX_LOGIN_ATTEMPTS, LOGIN_WINDOW_SECONDS)

def _check_otp_request_rate_limit(email, is_login=False):
    limit = MAX_LOGIN_OTP_REQUESTS_PER_HOUR if is_login else MAX_OTP_REQUESTS_PER_HOUR
    return _is_rate_limited(_otp_requests, email.lower(), limit, 3600)

def get_client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("X-Real-IP", "")
    if real_ip:
        return real_ip.strip()
    return request.remote_addr or "Tidak diketahui"

def get_location_details(ip):
    if not ip or ip in ("127.0.0.1", "::1", "localhost"):
        return "Perangkat Sendiri (Localhost / Testing)", "-", "-"
    if ip.startswith("10.") or ip.startswith("192.168.") or ip.startswith("172."):
        return "Jaringan Lokal (WiFi / LAN Pribadi)", "-", "-"
    try:
        import urllib.request
        import json
        url = f"http://ip-api.com/json/{ip}?fields=status,country,regionName,city,isp,timezone"
        req = urllib.request.Request(url, headers={"User-Agent": "AprilGPT/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") != "success":
            return "Lokasi tidak diketahui", "-", "-"
        city = data.get("city") or ""
        region = data.get("regionName") or ""
        country = data.get("country") or ""
        isp = data.get("isp") or "-"
        tz = data.get("timezone") or "-"
        parts = []
        if city:
            parts.append(city)
        if region and region != city:
            parts.append(region)
        if country:
            parts.append(country)
        location = ", ".join(parts) if parts else "Lokasi tidak diketahui"
        return location, isp, tz
    except Exception as e:
        print("GET LOCATION ERROR:", e)
        return "Lokasi tidak diketahui", "-", "-"

def generate_otp():
    length = getattr(Config, "OTP_LENGTH", 6)
    return "".join([str(secrets.choice("0123456789")) for _ in range(length)])

def save_otp(email, otp_code, purpose):
    expires = datetime.now() + timedelta(minutes=getattr(Config, "OTP_EXPIRE_MINUTES", 5))
    hashed = generate_password_hash(otp_code)
    connection = get_db_connection()
    try:
        connection.execute("DELETE FROM otp_codes WHERE email = ? AND used = 0", (email,))
        connection.execute(
            "INSERT INTO otp_codes (id, email, otp_code, purpose, expires_at, used, attempts) VALUES (?, ?, ?, ?, ?, 0, 0)",
            (generate_id(), email, hashed, purpose, expires.strftime("%Y-%m-%d %H:%M:%S"))
        )
        connection.commit()
        return True
    finally:
        connection.close()

def verify_otp_code(email, otp_input, purpose):
    connection = get_db_connection()
    try:
        row = connection.execute(
            "SELECT * FROM otp_codes WHERE email = ? AND purpose = ? AND used = 0 ORDER BY created_at DESC LIMIT 1",
            (email, purpose)
        ).fetchone()
        if not row:
            return "not_found", None
        row_dict = dict(row)
        try:
            expires = datetime.strptime(row_dict["expires_at"], "%Y-%m-%d %H:%M:%S")
        except Exception:
            return "expired", row_dict
        if datetime.now() > expires:
            connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row_dict["id"],))
            connection.commit()
            return "expired", row_dict
        attempts = row_dict.get("attempts", 0) or 0
        if attempts >= MAX_OTP_ATTEMPTS:
            connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row_dict["id"],))
            connection.commit()
            return "locked", row_dict
        if not check_password_hash(row_dict["otp_code"], otp_input):
            connection.execute("UPDATE otp_codes SET attempts = attempts + 1 WHERE id = ?", (row_dict["id"],))
            connection.commit()
            if attempts + 1 >= MAX_OTP_ATTEMPTS:
                connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row_dict["id"],))
                connection.commit()
                return "locked", row_dict
            return "wrong", row_dict
        return "ok", row_dict
    finally:
        connection.close()

def mark_otp_used(otp_id):
    connection = get_db_connection()
    try:
        connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (otp_id,))
        connection.commit()
    finally:
        connection.close()

def send_otp_email(to_email, otp_code, purpose="register"):
    if not Config.SMTP_USER or not Config.SMTP_PASS:
        print("SMTP NOT CONFIGURED: SMTP_USER / SMTP_PASS kosong di .env")
        return False, "SMTP belum dikonfigurasi di .env"
    try:
        msg = MIMEMultipart()
        msg["From"] = Config.SMTP_FROM
        msg["To"] = to_email
        if purpose == "login":
            msg["Subject"] = "Kode OTP Login April GPT"
            title = "Kode OTP Login"
            note = "Seseorang mencoba login ke akun April GPT kamu."
        elif purpose == "delete_account":
            msg["Subject"] = "Kode OTP Hapus Akun April GPT"
            title = "Kode OTP Hapus Akun"
            note = "Seseorang meminta penghapusan akun April GPT kamu. Jika ini bukan kamu, abaikan email ini dan JANGAN bagikan kode ini ke siapapun."
        elif purpose == "forgot_password":
            msg["Subject"] = "Kode OTP Reset Password April GPT"
            title = "Kode OTP Reset Password"
            note = "Seseorang meminta reset password akun April GPT kamu. Jika ini bukan kamu, abaikan email ini dan JANGAN bagikan kode ini ke siapapun."
        else:
            msg["Subject"] = "Kode OTP April GPT - Verifikasi Akun"
            title = "Kode OTP Verifikasi Akun"
            note = "Terima kasih sudah mendaftar di April GPT."
        body = f"""
Halo,

{note}

{title} kamu adalah:

{otp_code}

Kode ini berlaku {getattr(Config, 'OTP_EXPIRE_MINUTES', 5)} menit.
Jangan bagikan kode ini ke siapapun.
Jika kamu salah memasukkan kode sebanyak 5 kali, kode akan hangus dan kamu harus minta kode baru.

Jika kamu tidak merasa melakukan ini, abaikan email ini.

MR ONE
Developer
"""
        msg.attach(MIMEText(body, "plain"))
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20)
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASS)
        server.send_message(msg)
        server.quit()
        print(f"OTP [{purpose}] SENT TO {to_email}")
        return True, None
    except Exception as e:
        print("SEND OTP ERROR:", e)
        traceback.print_exc()
        return False, str(e)

def send_security_alert_email(to_email, username, action_title, action_desc):
    if not Config.SMTP_USER or not Config.SMTP_PASS:
        print("SMTP NOT CONFIGURED: skip security alert")
        return False
    try:
        now_wib = datetime.now(ZoneInfo("Asia/Jakarta"))
        event_time = now_wib.strftime("%d %B %Y, %H:%M WIB")
        try:
            ip = get_client_ip()
        except Exception:
            ip = "Tidak diketahui"
        location, isp, tz = get_location_details(ip)
        msg = MIMEMultipart("alternative")
        msg["From"] = Config.SMTP_FROM
        msg["To"] = to_email
        msg["Subject"] = f"{action_title} - April GPT - {location}"
        plain_body = f"""
Halo {username},

{action_desc}

Email       : {to_email}
Username    : {username}
Waktu       : {event_time}
IP Address  : {ip}
Lokasi      : {location}
ISP         : {isp}
Timezone    : {tz}

Jika ini memang kamu, abaikan email ini.
Jika ini BUKAN kamu, segera login dan ganti password kamu lewat Lupa Password di halaman Login.

Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.

MR ONE
Developer
"""
        html_body = f"""
<html><body style="font-family: Arial, sans-serif; color: #111111;">
<p>Halo <b>{username}</b>,</p>
<p>{action_desc}</p>
<table cellpadding="0" cellspacing="0" style="border-collapse: collapse; font-size: 14px;">
<tr><td style="padding: 3px 0; width: 120px;">Email</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{to_email}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Username</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{username}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Waktu</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{event_time}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">IP Address</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{ip}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Lokasi</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{location}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">ISP</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{isp}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Timezone</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{tz}</td></tr>
</table>
<p>Jika ini memang kamu, abaikan email ini.<br>Jika ini BUKAN kamu, segera login dan ganti password kamu lewat Lupa Password di halaman Login.</p>
<p>Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.</p>
<p style="margin:0; line-height:1.4;">MR ONE<br>Developer</p>
</body></html>
"""
        msg.attach(MIMEText(plain_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20)
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASS)
        server.send_message(msg)
        server.quit()
        print(f"SECURITY ALERT [{action_title}] SENT TO {to_email} - {location} - {event_time}")
        return True
    except Exception as e:
        print("SEND SECURITY ALERT ERROR:", e)
        traceback.print_exc()
        return False

def send_register_success_email(to_email, username):
    if not Config.SMTP_USER or not Config.SMTP_PASS:
        print("SMTP NOT CONFIGURED: skip email register berhasil")
        return False
    try:
        now_wib = datetime.now(ZoneInfo("Asia/Jakarta"))
        register_time = now_wib.strftime("%d %B %Y, %H:%M WIB")
        try:
            login_ip = get_client_ip()
        except Exception:
            login_ip = "Tidak diketahui"
        location, isp, tz = get_location_details(login_ip)
        msg = MIMEMultipart("alternative")
        msg["From"] = Config.SMTP_FROM
        msg["To"] = to_email
        msg["Subject"] = "Akun April GPT Berhasil Dibuat - Selamat Datang " + username
        plain_body = f"""
Halo {username},

Selamat! Akun April GPT kamu berhasil dibuat.

Email       : {to_email}
Username    : {username}
Waktu Daftar: {register_time}
IP Address  : {login_ip}
Lokasi      : {location}
ISP         : {isp}
Timezone    : {tz}

Silakan login untuk mulai memakai April GPT. Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.

MR ONE
Developer
"""
        html_body = f"""
<html><body style="font-family: Arial, sans-serif; color: #111111;">
<p>Halo <b>{username}</b>,</p>
<p>Selamat! Akun April GPT kamu berhasil dibuat.</p>
<table cellpadding="0" cellspacing="0" style="border-collapse: collapse; font-size: 14px;">
<tr><td style="padding: 3px 0; width: 120px;">Email</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{to_email}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Username</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{username}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Waktu Daftar</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{register_time}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">IP Address</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{login_ip}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Lokasi</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{location}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">ISP</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{isp}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Timezone</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{tz}</td></tr>
</table>
<p>Silakan login untuk mulai memakai April GPT.<br>Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.</p>
<p style="margin:0; line-height:1.4;">MR ONE<br>Developer</p>
</body></html>
"""
        msg.attach(MIMEText(plain_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20)
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASS)
        server.send_message(msg)
        server.quit()
        print(f"REGISTER SUCCESS EMAIL SENT TO {to_email} - {location} - {register_time}")
        return True
    except Exception as e:
        print("SEND REGISTER SUCCESS EMAIL ERROR:", e)
        traceback.print_exc()
        return False

def send_login_success_email(to_email, username):
    if not Config.SMTP_USER or not Config.SMTP_PASS:
        print("SMTP NOT CONFIGURED: skip email login berhasil")
        return False
    try:
        now_wib = datetime.now(ZoneInfo("Asia/Jakarta"))
        login_time = now_wib.strftime("%d %B %Y, %H:%M WIB")
        try:
            login_ip = get_client_ip()
        except Exception:
            login_ip = "Tidak diketahui"
        location, isp, tz = get_location_details(login_ip)
        msg = MIMEMultipart("alternative")
        msg["From"] = Config.SMTP_FROM
        msg["To"] = to_email
        msg["Subject"] = "Login Berhasil - April GPT - " + location
        plain_body = f"""
Halo {username},

Kamu baru saja berhasil login ke April GPT.

Email       : {to_email}
Username    : {username}
Waktu Login : {login_time}
IP Address  : {login_ip}
Lokasi      : {location}
ISP         : {isp}
Timezone    : {tz}

Jika lokasi di atas memang kamu (misal Manado, North Sulawesi), abaikan email ini.
Jika lokasi di atas BUKAN kamu, segera login dan ganti password kamu lewat Lupa Password di halaman Login.

Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.

MR ONE
Developer
"""
        html_body = f"""
<html><body style="font-family: Arial, sans-serif; color: #111111;">
<p>Halo <b>{username}</b>,</p>
<p>Kamu baru saja berhasil login ke April GPT.</p>
<table cellpadding="0" cellspacing="0" style="border-collapse: collapse; font-size: 14px;">
<tr><td style="padding: 3px 0; width: 120px;">Email</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{to_email}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Username</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{username}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Waktu Login</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{login_time}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">IP Address</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{login_ip}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Lokasi</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{location}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">ISP</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{isp}</td></tr>
<tr><td style="padding: 3px 0; width: 120px;">Timezone</td><td style="padding: 3px 6px;">:</td><td style="padding: 3px 0;">{tz}</td></tr>
</table>
<p>Jika lokasi di atas memang kamu (misal Manado, North Sulawesi), abaikan email ini.<br>Jika lokasi di atas BUKAN kamu, segera login dan ganti password kamu lewat Lupa Password di halaman Login.</p>
<p>Demi keamanan, sesi kamu akan berakhir otomatis setelah 1 menit meninggalkan browser.</p>
<p style="margin:0; line-height:1.4;">MR ONE<br>Developer</p>
</body></html>
"""
        msg.attach(MIMEText(plain_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))
        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20)
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASS)
        server.send_message(msg)
        server.quit()
        print(f"LOGIN SUCCESS EMAIL SENT TO {to_email} - {location} - {isp} - {login_time}")
        return True
    except Exception as e:
        print("SEND LOGIN SUCCESS EMAIL ERROR:", e)
        traceback.print_exc()
        return False

def validate_email(email):
    if not isinstance(email, str):
        return None, "Email tidak valid."
    email = email.strip().lower()
    if not email or len(email) > 100:
        return None, "Email terlalu panjang."
    if " " in email or "@" not in email:
        return None, "Format email tidak valid."
    if email.count("@") != 1:
        return None, "Format email tidak valid."
    local_part, domain_part = email.split("@")
    if not local_part or not domain_part:
        return None, "Format email tidak valid."
    if "." not in domain_part:
        return None, "Format email tidak valid."
    if domain_part.startswith(".") or domain_part.endswith("."):
        return None, "Format email tidak valid."
    if ".." in domain_part:
        return None, "Format email tidak valid."
    allowed_chars = "abcdefghijklmnopqrstuvwxyz0123456789._-+@"
    for ch in email:
        if ch not in allowed_chars:
            return None, "Format email tidak valid."
    return email, None

def initialize_database():
    init_db()
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=DATABASE_TIMEOUT)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT UNIQUE,
                password TEXT NOT NULL,
                email_verified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cols = [c[1] for c in connection.execute("PRAGMA table_info(users)").fetchall()]
        if "email" not in cols:
            connection.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "email_verified" not in cols:
            connection.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS otp_codes (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                otp_code TEXT NOT NULL,
                purpose TEXT NOT NULL DEFAULT 'register',
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        otp_cols = [c[1] for c in connection.execute("PRAGMA table_info(otp_codes)").fetchall()]
        if "attempts" not in otp_cols:
            connection.execute("ALTER TABLE otp_codes ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
        columns = connection.execute("PRAGMA table_info(conversations)").fetchall()
        column_names = [column[1] for column in columns]
        if "user_id" not in column_names:
            connection.execute("ALTER TABLE conversations ADD COLUMN user_id TEXT REFERENCES users(id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user_id ON conversations(user_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_otp_email ON otp_codes(email)")
        connection.commit()
        print("=" * 60)
        print("APRIL GPT DATABASE - SECURED")
        print("=" * 60)
        print("STATUS    : CONNECTED")
        print("DATABASE  :", DATABASE_PATH)
        print("AUTH      : ENABLED + EMAIL OTP (HASHED) REGISTER & LOGIN")
        print("SMTP      : CONFIGURED" if Config.SMTP_USER else "SMTP      : NOT CONFIGURED")
        print("OWNERSHIP : ENABLED")
        print("CSRF      : ENABLED - FIXED")
        print("HEADERS   : ENABLED")
        print("OTP LIMIT : 5x SALAH = HANGUS")
        print("USERNAME  : CASE-SENSITIVE LOGIN")
        print("SESSION   : 7 HARI + IDLE 10 MENIT + AUTO LOGOUT 1 MENIT NINGGALIN BROWSER (FRONTEND)")
        print("Powered by. Jekson kambu")
        print("=" * 60)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

try:
    initialize_database()
except Exception as error:
    print("DATABASE INITIALIZATION ERROR:", error)
    traceback.print_exc()
    raise

def get_db_connection():
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=DATABASE_TIMEOUT)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection

def generate_id():
    return str(uuid.uuid4())

class _CsrfToken(str):
    def __call__(self):
        return str(self)

def generate_csrf_token():
    if not session.get("_csrf_token"):
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return _CsrfToken(session["_csrf_token"])

@app.context_processor
def inject_template_helpers():
    return {"csrf_token": generate_csrf_token()}

@app.before_request
def csrf_protection_and_idle():
    session.permanent = True
    idle_exempt = ["/login", "/verify-login-otp", "/resend-login-otp", "/register", "/verify-otp", "/resend-otp", "/api/status", "/logout", "/api/auth/forgot-password-request", "/api/auth/forgot-password-verify", "/api/auth/forgot-password-reset", "/api/account/request-delete-otp"]
    if session.get("user_id") and request.path not in idle_exempt and not request.path.startswith("/static"):
        now = time.time()
        last = session.get("last_activity", now)
        if request.path.startswith("/api/account/"):
            idle_timeout = app.config.get("ACCOUNT_IDLE_TIMEOUT_SECONDS", 600)
        else:
            idle_timeout = app.config.get("IDLE_TIMEOUT_SECONDS", 600)
        if now - last > idle_timeout:
            session.clear()
            print(f"AUTO LOGOUT IDLE {idle_timeout} DETIK - {request.path}")
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Sesi berakhir karena tidak aktif. Silakan login kembali.", "login_required": True}), 401
            return redirect(url_for("login"))
        session["last_activity"] = now
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        if not session.get("_csrf_token"):
            generate_csrf_token()
        return None
    expected_token = session.get("_csrf_token")
    provided_token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not expected_token or not provided_token or not hmac.compare_digest(str(expected_token), str(provided_token)):
        print("=" * 55)
        print("APRIL GPT CSRF PROTECTION")
        print("=" * 55)
        print("REQUEST:", request.method, request.path)
        print("STATUS : INVALID TOKEN")
        print("EXPECTED ADA:", bool(expected_token), "PROVIDED ADA:", bool(provided_token))
        print("=" * 55)
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Token keamanan tidak valid atau kedaluwarsa. Muat ulang halaman, lalu coba kembali."}), 403
        return ("Permintaan ditolak karena token keamanan tidak valid. Silakan muat ulang halaman.", 403)
    return None

def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Silakan login terlebih dahulu.", "login_required": True}), 401
            return redirect(url_for("login"))
        return function(*args, **kwargs)
    return wrapper

def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    connection = get_db_connection()
    try:
        user = connection.execute("SELECT id, username, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(user) if user else None
    finally:
        connection.close()

def check_database_connection():
    connection = None
    try:
        connection = get_db_connection()
        connection.execute("SELECT 1").fetchone()
        return True
    except Exception as error:
        print("DATABASE CHECK ERROR:", error)
        return False
    finally:
        if connection:
            connection.close()

def validate_username(username):
    if not isinstance(username, str):
        return None, "Username tidak valid."
    username = username.strip()
    if len(username) < MIN_USERNAME_LENGTH:
        return None, f"Username minimal {MIN_USERNAME_LENGTH} karakter."
    if len(username) > MAX_USERNAME_LENGTH:
        return None, f"Username maksimal {MAX_USERNAME_LENGTH} karakter."
    if not re.fullmatch(r"[A-Za-z0-9_]+", username):
        return None, "Username hanya boleh menggunakan huruf, angka, dan garis bawah."
    return username, None

def validate_password(password):
    if not isinstance(password, str):
        return None, "Password tidak valid."
    if len(password) < MIN_PASSWORD_LENGTH:
        return None, f"Password minimal {MIN_PASSWORD_LENGTH} karakter."
    if len(password) > MAX_PASSWORD_LENGTH:
        return None, "Password terlalu panjang."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        return None, "Password harus mengandung huruf dan angka."
    return password, None

def _verify_otp_or_error(email, otp_input, purpose):
    if not otp_input or len(otp_input) != 6 or not otp_input.isdigit():
        return "Kode OTP tidak valid.", None
    status, row = verify_otp_code(email, otp_input, purpose)
    if status == "not_found":
        return "Kode OTP salah atau sudah dipakai. Klik Kirim OTP lagi.", None
    if status == "expired":
        return "Kode OTP sudah kedaluwarsa. Klik Kirim OTP lagi.", None
    if status == "locked":
        return "Terlalu banyak percobaan salah. Kode OTP hangus, klik Kirim OTP lagi.", None
    if status == "wrong":
        return "Kode OTP salah. Periksa kembali kode di email kamu.", None
    if status != "ok":
        return "Verifikasi OTP gagal.", None
    return None, row

@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        username, username_error = validate_username(username)
        if username_error:
            error = username_error
        if not error:
            email, email_error = validate_email(email)
            if email_error:
                error = email_error
        if not error:
            password, password_error = validate_password(password)
            if password_error:
                error = password_error
        if not error and password != confirm_password:
            error = "Konfirmasi password tidak cocok."
        if not error and _check_otp_request_rate_limit(email):
            error = "Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi."
        if not error:
            connection = get_db_connection()
            try:
                existing_user = connection.execute("SELECT id FROM users WHERE username COLLATE BINARY = ?", (username,)).fetchone()
                existing_email = connection.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                if existing_user or existing_email:
                    error = "Username / Email sudah digunakan."
                else:
                    otp = generate_otp()
                    save_otp(email, otp, "register")
                    ok, err = send_otp_email(email, otp, purpose="register")
                    if not ok:
                        error = f"Gagal kirim OTP: {err}. Cek .env SMTP_PASS."
                    else:
                        session["pending_username"] = username
                        session["pending_email"] = email
                        session["pending_password_hash"] = generate_password_hash(password)
                        return redirect(url_for("verify_otp"))
            except sqlite3.IntegrityError:
                connection.rollback()
                error = "Username / Email sudah digunakan."
            except Exception as database_error:
                connection.rollback()
                print("REGISTER DATABASE ERROR:", database_error)
                traceback.print_exc()
                error = "Terjadi kesalahan saat membuat akun. Silakan coba kembali."
            finally:
                connection.close()
    return render_template("register.html", error=error)

@app.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():
    if session.get("user_id"):
        return redirect(url_for("index"))
    if not session.get("pending_email"):
        return redirect(url_for("register"))
    error = None
    email = session.get("pending_email")
    if request.method == "POST":
        otp_input = request.form.get("otp", "").strip()
        if not otp_input or len(otp_input) != getattr(Config, "OTP_LENGTH", 6) or not otp_input.isdigit():
            error = "Kode OTP tidak valid."
        else:
            status, row = verify_otp_code(email, otp_input, "register")
            if status == "not_found":
                error = "Kode OTP salah atau sudah dipakai."
            elif status == "expired":
                error = "Kode OTP sudah kedaluwarsa. Minta kode baru."
            elif status == "locked":
                error = "Terlalu banyak percobaan salah. Kode OTP hangus, silakan minta kode baru."
            elif status == "wrong":
                error = "Kode OTP salah. Periksa kembali kode di email kamu."
            elif status == "ok":
                connection = get_db_connection()
                try:
                    user_id = generate_id()
                    username = session.get("pending_username")
                    pw_hash = session.get("pending_password_hash")
                    mark_otp_used(row["id"])
                    connection.execute("INSERT INTO users (id, username, email, password, email_verified, created_at) VALUES (?, ?, ?, ?, 1, CURRENT_TIMESTAMP)", (user_id, username, email, pw_hash))
                    connection.commit()
                    session.pop("pending_username", None)
                    session.pop("pending_email", None)
                    session.pop("pending_password_hash", None)
                    print(f"USER REGISTERED VIA OTP: {username} / {email}")
                    try:
                        send_register_success_email(email, username)
                    except Exception:
                        pass
                    return redirect(url_for("login"))
                except Exception as e:
                    connection.rollback()
                    print("VERIFY OTP ERROR:", e)
                    traceback.print_exc()
                    error = "Terjadi kesalahan saat verifikasi OTP."
                finally:
                    connection.close()
    return render_template("verify_otp.html", error=error, email=email)

@app.route("/resend-otp", methods=["POST"])
def resend_otp():
    email = session.get("pending_email")
    if not email:
        return redirect(url_for("register"))
    if _check_otp_request_rate_limit(email):
        return render_template("verify_otp.html", error="Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi.", email=email)
    otp = generate_otp()
    save_otp(email, otp, "register")
    ok, err = send_otp_email(email, otp, purpose="register")
    if not ok:
        return render_template("verify_otp.html", error=f"Gagal kirim ulang OTP: {err}", email=email)
    return render_template("verify_otp.html", error=None, email=email, success="Kode OTP baru sudah dikirim ke email kamu.")

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        if _check_login_rate_limit():
            return render_template("login.html", error="Terlalu banyak percobaan login. Coba lagi 15 menit lagi.")
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        username, username_error = validate_username(username)
        if username_error:
            error = username_error
        if not error:
            if not isinstance(password, str) or not password:
                error = "Username dan password wajib diisi."
            elif len(password) > MAX_PASSWORD_LENGTH:
                error = "Password terlalu panjang."
        if not error:
            connection = get_db_connection()
            try:
                user_row = connection.execute("SELECT id, username, email, password FROM users WHERE username COLLATE BINARY = ?", (username,)).fetchone()
                user = dict(user_row) if user_row else None
                if not user or not check_password_hash(user["password"], password):
                    print(f"LOGIN GAGAL: username={username} IP={request.remote_addr}")
                    error = "Username atau password salah."
                elif not user["email"]:
                    error = "Akun lama belum ada email. Silakan daftar ulang dengan email."
                else:
                    if _check_otp_request_rate_limit(user["email"], is_login=True):
                        error = "Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi."
                    else:
                        otp = generate_otp()
                        save_otp(user["email"], otp, "login")
                        ok, err = send_otp_email(user["email"], otp, purpose="login")
                        if not ok:
                            error = f"Gagal kirim OTP login: {err}. Cek .env SMTP_PASS."
                        else:
                            session["pending_login_user_id"] = user["id"]
                            session["pending_login_username"] = user["username"]
                            session["pending_login_email"] = user["email"]
                            return redirect(url_for("verify_login_otp"))
            except Exception as database_error:
                print("LOGIN DATABASE ERROR:", database_error)
                traceback.print_exc()
                error = "Terjadi kesalahan saat login. Silakan coba kembali."
            finally:
                connection.close()
    return render_template("login.html", error=error)

@app.route("/verify-login-otp", methods=["GET", "POST"])
def verify_login_otp():
    if session.get("user_id"):
        return redirect(url_for("index"))
    if not session.get("pending_login_email"):
        return redirect(url_for("login"))
    error = None
    email = session.get("pending_login_email")
    if request.method == "POST":
        otp_input = request.form.get("otp", "").strip()
        if not otp_input or len(otp_input) != getattr(Config, "OTP_LENGTH", 6) or not otp_input.isdigit():
            error = "Kode OTP tidak valid."
        else:
            status, row = verify_otp_code(email, otp_input, "login")
            if status == "not_found":
                error = "Kode OTP salah atau sudah dipakai."
            elif status == "expired":
                error = "Kode OTP sudah kedaluwarsa. Minta kode baru."
            elif status == "locked":
                error = "Terlalu banyak percobaan salah. Kode OTP hangus, silakan minta kode baru."
            elif status == "wrong":
                error = "Kode OTP salah. Periksa kembali kode di email kamu."
            elif status == "ok":
                try:
                    user_id = session.get("pending_login_user_id")
                    username = session.get("pending_login_username")
                    _csrf = session.get("_csrf_token")
                    mark_otp_used(row["id"])
                    session.clear()
                    session["user_id"] = user_id
                    session["username"] = username
                    session["_csrf_token"] = _csrf
                    session["last_activity"] = time.time()
                    session.permanent = True
                    print(f"LOGIN OTP SUCCESS: {username} / {email} IP={request.remote_addr}")
                    try:
                        send_login_success_email(email, username)
                    except Exception:
                        pass
                    return redirect(url_for("index"))
                except Exception as e:
                    print("VERIFY LOGIN OTP ERROR:", e)
                    traceback.print_exc()
                    error = "Terjadi kesalahan saat verifikasi OTP login."
    return render_template("verify_login_otp.html", error=error, email=email)

@app.route("/resend-login-otp", methods=["POST"])
def resend_login_otp():
    email = session.get("pending_login_email")
    if not email:
        return redirect(url_for("login"))
    if _check_otp_request_rate_limit(email, is_login=True):
        return render_template("verify_login_otp.html", error="Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi.", email=email)
    otp = generate_otp()
    save_otp(email, otp, "login")
    ok, err = send_otp_email(email, otp, purpose="login")
    if not ok:
        return render_template("verify_login_otp.html", error=f"Gagal kirim ulang OTP: {err}", email=email)
    return render_template("verify_login_otp.html", error=None, email=email, success="Kode OTP login baru sudah dikirim ke email kamu.")

@app.route("/api/auth/forgot-password-request", methods=["POST"])
def forgot_password_request():
    try:
        data = request.get_json(silent=True) or {}
        email_raw = str(data.get("email", "")).strip().lower()
        email, err = validate_email(email_raw)
        if err:
            return jsonify({"success": False, "error": err}), 400
        conn = get_db_connection()
        try:
            user = conn.execute("SELECT id, email FROM users WHERE email = ?", (email,)).fetchone()
        finally:
            conn.close()
        if not user:
            return jsonify({"success": False, "error": "Email tidak terdaftar / tidak ditemukan. Periksa lagi email kamu atau daftar akun baru."}), 404
        if _check_otp_request_rate_limit(email):
            return jsonify({"success": False, "error": "Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi."}), 429
        otp = generate_otp()
        save_otp(email, otp, "forgot_password")
        ok, err2 = send_otp_email(email, otp, purpose="forgot_password")
        if not ok:
            return jsonify({"success": False, "error": f"Gagal kirim OTP: {err2}"}), 500
        return jsonify({"success": True, "message": "Kode OTP reset password sudah dikirim ke email kamu."}), 200
    except Exception as e:
        print("FORGOT REQUEST ERROR:", e)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal mengirim OTP."}), 500

@app.route("/api/auth/forgot-password-verify", methods=["POST"])
def forgot_password_verify():
    try:
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        otp_input = str(data.get("otp", "")).strip()
        if not otp_input or len(otp_input) != 6 or not otp_input.isdigit():
            return jsonify({"success": False, "error": "Kode OTP tidak valid."}), 400
        status, row = verify_otp_code(email, otp_input, "forgot_password")
        if status == "not_found":
            return jsonify({"success": False, "error": "Kode OTP salah atau sudah dipakai."}), 400
        if status == "expired":
            return jsonify({"success": False, "error": "Kode OTP sudah kedaluwarsa."}), 400
        if status == "locked":
            return jsonify({"success": False, "error": "Terlalu banyak percobaan salah. Minta kode baru."}), 400
        if status == "wrong":
            return jsonify({"success": False, "error": "Kode OTP salah."}), 400
        return jsonify({"success": True, "message": "OTP benar."}), 200
    except Exception as e:
        print("FORGOT VERIFY ERROR:", e)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal verifikasi OTP."}), 500

@app.route("/api/auth/forgot-password-reset", methods=["POST"])
def forgot_password_reset():
    try:
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        otp_input = str(data.get("otp", "")).strip()
        new_password = str(data.get("new_password", ""))
        confirm_password = str(data.get("confirm_password", ""))
        if new_password != confirm_password:
            return jsonify({"success": False, "error": "Konfirmasi password tidak cocok."}), 400
        new_password, pw_err = validate_password(new_password)
        if pw_err:
            return jsonify({"success": False, "error": pw_err}), 400
        status, row = verify_otp_code(email, otp_input, "forgot_password")
        if status != "ok":
            return jsonify({"success": False, "error": "Kode OTP salah / kedaluwarsa. Verifikasi ulang."}), 400
        mark_otp_used(row["id"])
        conn = get_db_connection()
        try:
            user = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if not user:
                return jsonify({"success": False, "error": "Akun tidak ditemukan."}), 404
            conn.execute("UPDATE users SET password = ? WHERE email = ?", (generate_password_hash(new_password), email))
            conn.commit()
        finally:
            conn.close()
        return jsonify({"success": True, "message": "Password berhasil direset. Silakan login."}), 200
    except Exception as e:
        print("FORGOT RESET ERROR:", e)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal reset password."}), 500

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    user = get_current_user()
    username = session.get("username", "Unknown")
    email = user.get("email") if user else None
    if email and username:
        try:
            send_security_alert_email(email, username, "Logout Berhasil", "Kamu baru saja logout dari akun April GPT kamu. Sesi kamu sudah berakhir.")
        except Exception:
            pass
    print(f"LOGOUT: {username}")
    session.clear()
    return redirect(url_for("login"))

@app.route("/", methods=["GET"])
@login_required
def index():
    user = get_current_user()
    if not user:
        session.clear()
        return redirect(url_for("login"))
    return render_template("index.html", current_user=dict(user))

@app.route("/api/me", methods=["GET"])
@login_required
def current_user_api():
    user = get_current_user()
    if not user:
        session.clear()
        return jsonify({"success": False, "error": "Sesi pengguna tidak valid."}), 401
    return jsonify({"success": True, "user": {"id": user["id"], "username": user["username"], "email": user["email"]}}), 200

client = None
if Config.GEMINI_API_KEY:
    try:
        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        print("=" * 55)
        print("APRIL GPT GEMINI")
        print("=" * 55)
        print("STATUS :", "INITIALIZED")
        print("MODEL  :", Config.AI_MODEL)
        print("Powered by. Jekson kambu")
        print("=" * 55)
    except Exception as error:
        print("GEMINI INITIALIZATION ERROR:", error)
        traceback.print_exc()
else:
    print("GEMINI API KEY NOT FOUND.")
    print("Periksa GEMINI_API_KEY pada file .env.")

@app.route("/api/status", methods=["GET"])
def status():
    database_connected = check_database_connection()
    ai_connected = client is not None
    return jsonify({"success": True, "application": "April GPT", "ai_connected": ai_connected, "database_connected": database_connected, "model": Config.AI_MODEL, "status": "online" if ai_connected and database_connected else "offline"}), 200

def validate_message(message):
    if not isinstance(message, str):
        return None, "Format pesan tidak valid."
    message = message.strip()
    if not message:
        return None, "Pesan tidak boleh kosong."
    if len(message) > MAX_MESSAGE_LENGTH:
        return None, f"Pesan terlalu panjang. Maksimal {MAX_MESSAGE_LENGTH} karakter."
    return message, None

def prepare_history(history):
    contents = []
    if not isinstance(history, list):
        return contents
    history = history[-MAX_HISTORY_MESSAGES:]
    for item in history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "model"):
            continue
        if not isinstance(content, str):
            continue
        content = content.strip()
        if not content:
            continue
        content = content[:MAX_HISTORY_CONTENT_LENGTH]
        contents.append(types.Content(role=role, parts=[types.Part(text=content)]))
    return contents

def get_conversation_record(conversation_id, user_id):
    connection = get_db_connection()
    try:
        row = connection.execute("SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()

def get_database_history(conversation_id, user_id):
    connection = get_db_connection()
    try:
        rows = connection.execute("SELECT m.role, m.content FROM messages AS m INNER JOIN conversations AS c ON c.id = m.conversation_id WHERE c.id = ? AND c.user_id = ? ORDER BY m.id DESC LIMIT ?", (conversation_id, user_id, MAX_HISTORY_MESSAGES)).fetchall()
        return [dict(row) for row in reversed(rows)]
    finally:
        connection.close()

def save_conversation(conversation_id, user_id, user_message, ai_response, is_new=False):
    connection = get_db_connection()
    try:
        if is_new:
            title = user_message[:60]
            connection.execute("INSERT INTO conversations (id, title, created_at, updated_at, user_id) VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, ?)", (conversation_id, title, user_id))
        else:
            existing = connection.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
            if not existing:
                raise ValueError("Percakapan tidak ditemukan atau bukan milik akun ini.")
        connection.execute("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'user', ?, CURRENT_TIMESTAMP)", (conversation_id, user_message))
        connection.execute("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'model', ?, CURRENT_TIMESTAMP)", (conversation_id, ai_response))
        connection.execute("UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?", (conversation_id, user_id))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

@app.route("/api/chat", methods=["POST"])
@login_required
def chat():
    if client is None:
        return jsonify({"success": False, "error": "Gemini API belum terhubung. Periksa API Key pada file .env."}), 503
    start_time = time.perf_counter()
    user_id = session.get("user_id")
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"success": False, "error": "Data request tidak valid."}), 400
        message = data.get("message", "")
        conversation_id = data.get("conversation_id")
        message, validation_error = validate_message(message)
        if validation_error:
            return jsonify({"success": False, "error": validation_error}), 400
        is_new_conversation = False
        if conversation_id is None:
            conversation_id = generate_id()
            is_new_conversation = True
        else:
            if not isinstance(conversation_id, str):
                return jsonify({"success": False, "error": "Conversation ID tidak valid."}), 400
            conversation_id = conversation_id.strip()
            if not conversation_id or len(conversation_id) > 100:
                return jsonify({"success": False, "error": "Conversation ID tidak valid."}), 400
            conversation = get_conversation_record(conversation_id, user_id)
            if not conversation:
                return jsonify({"success": False, "error": "Percakapan tidak ditemukan."}), 404
        if is_new_conversation:
            history = []
        else:
            history = get_database_history(conversation_id, user_id)
        contents = prepare_history(history)
        contents.append(types.Content(role="user", parts=[types.Part(text=message)]))
        print("=" * 55)
        print("APRIL GPT PROCESSING")
        print("=" * 55)
        print("USER:", session.get("username"))
        print("MODEL:", Config.AI_MODEL)
        print("CONVERSATION:", conversation_id)
        print("HISTORY:", len(history))
        response = client.models.generate_content(model=Config.AI_MODEL, contents=contents, config=types.GenerateContentConfig(system_instruction=Config.SYSTEM_PROMPT, temperature=0.4, max_output_tokens=MAX_OUTPUT_TOKENS))
        answer = response.text
        if not answer:
            return jsonify({"success": False, "error": "Gemini tidak menghasilkan jawaban. Silakan coba kembali."}), 502
        answer = answer.strip()
        if not answer:
            return jsonify({"success": False, "error": "Gemini menghasilkan jawaban kosong. Silakan coba kembali."}), 502
        save_conversation(conversation_id=conversation_id, user_id=user_id, user_message=message, ai_response=answer, is_new=is_new_conversation)
        elapsed = time.perf_counter() - start_time
        print("RESPONSE COMPLETED:", f"{elapsed:.2f}s")
        return jsonify({"success": True, "reply": answer, "conversation_id": conversation_id, "model": Config.AI_MODEL, "response_time": round(elapsed, 2)}), 200
    except Exception as error:
        elapsed = time.perf_counter() - start_time
        print("APRIL GPT ERROR:", type(error).__name__, str(error))
        traceback.print_exc()
        return jsonify({"success": False, "error": "April GPT gagal memproses permintaan. Silakan periksa terminal Flask.", "error_type": type(error).__name__}), 500

@app.route("/api/conversations", methods=["GET"])
@login_required
def get_conversations():
    connection = None
    try:
        user_id = session.get("user_id")
        connection = get_db_connection()
        rows = connection.execute("SELECT c.id, c.title, c.created_at, c.updated_at, (SELECT COUNT(*) FROM messages AS m WHERE m.conversation_id = c.id) AS message_count FROM conversations AS c WHERE c.user_id = ? ORDER BY c.updated_at DESC, c.rowid DESC", (user_id,)).fetchall()
        conversations = [dict(row) for row in rows]
        return jsonify({"success": True, "conversations": conversations}), 200
    except Exception as error:
        print("GET CONVERSATIONS ERROR:", error)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal mengambil daftar percakapan."}), 500
    finally:
        if connection:
            connection.close()

@app.route("/api/conversations/<conversation_id>", methods=["GET"])
@login_required
def get_conversation(conversation_id):
    connection = None
    try:
        user_id = session.get("user_id")
        connection = get_db_connection()
        conversation = connection.execute("SELECT id, title, created_at, updated_at FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
        if not conversation:
            return jsonify({"success": False, "error": "Percakapan tidak ditemukan."}), 404
        message_rows = connection.execute("SELECT id, role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY id ASC", (conversation_id,)).fetchall()
        return jsonify({"success": True, "conversation": dict(conversation), "messages": [dict(row) for row in message_rows]}), 200
    except Exception as error:
        print("GET CONVERSATION ERROR:", error)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal mengambil percakapan."}), 500
    finally:
        if connection:
            connection.close()

@app.route("/api/conversations/<conversation_id>", methods=["DELETE"])
@login_required
def delete_conversation(conversation_id):
    connection = None
    try:
        user_id = session.get("user_id")
        connection = get_db_connection()
        conversation = connection.execute("SELECT id FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
        if not conversation:
            return jsonify({"success": False, "error": "Percakapan tidak ditemukan."}), 404
        connection.execute("DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))
        connection.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        connection.commit()
        return jsonify({"success": True, "message": "Percakapan berhasil dihapus."}), 200
    except Exception as error:
        if connection:
            connection.rollback()
        print("DELETE CONVERSATION ERROR:", error)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal menghapus percakapan."}), 500
    finally:
        if connection:
            connection.close()

@app.route("/api/account/request-delete-otp", methods=["POST"])
@login_required
def request_delete_account_otp():
    try:
        user = get_current_user()
        if not user or not user["email"]:
            return jsonify({"success": False, "error": "Email akun tidak ditemukan. Silakan daftar ulang dengan email."}), 400
        email = user["email"]
        if _check_otp_request_rate_limit(email):
            return jsonify({"success": False, "error": "Terlalu banyak permintaan OTP. Coba lagi 1 jam lagi."}), 429
        otp = generate_otp()
        save_otp(email, otp, "delete_account")
        ok, err = send_otp_email(email, otp, purpose="delete_account")
        if not ok:
            return jsonify({"success": False, "error": f"Gagal kirim OTP: {err}"}), 500
        return jsonify({"success": True, "message": "Kode OTP hapus akun sudah dikirim ke email Anda."}), 200
    except Exception as error:
        print("REQUEST DELETE OTP ERROR:", error)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal mengirim OTP hapus akun."}), 500

@app.route("/api/account/delete", methods=["POST"])
@login_required
def delete_account():
    user_id = session.get("user_id")
    username = session.get("username", "Unknown")
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"success": False, "error": "Data request tidak valid."}), 400
        confirm_text = str(data.get("confirm_text", "")).strip()
        password = str(data.get("password", ""))
        otp_input = str(data.get("otp", "")).strip()
        if confirm_text != "HAPUS":
            return jsonify({"success": False, "error": "Ketik HAPUS dengan huruf besar untuk konfirmasi."}), 400
        if not password:
            return jsonify({"success": False, "error": "Password wajib diisi."}), 400
        if not otp_input or len(otp_input) != getattr(Config, "OTP_LENGTH", 6) or not otp_input.isdigit():
            return jsonify({"success": False, "error": "Kode OTP tidak valid."}), 400
        connection = get_db_connection()
        try:
            user_row = connection.execute("SELECT id, username, email, password FROM users WHERE id = ?", (user_id,)).fetchone()
            user = dict(user_row) if user_row else None
            if not user:
                return jsonify({"success": False, "error": "Akun tidak ditemukan."}), 404
            if not check_password_hash(user["password"], password):
                return jsonify({"success": False, "error": "Password salah."}), 403
            if not user["email"]:
                return jsonify({"success": False, "error": "Email akun tidak ditemukan."}), 400
            email = user["email"]
            username = user["username"]
        finally:
            connection.close()
        err_msg, row = _verify_otp_or_error(email, otp_input, "delete_account")
        if err_msg:
            return jsonify({"success": False, "error": err_msg}), 400
        mark_otp_used(row["id"])
        try:
            send_security_alert_email(email, username, "Akun Dihapus Permanen", "Akun April GPT kamu baru saja dihapus permanen beserta semua percakapan. Jika ini bukan kamu, akun sudah tidak bisa dikembalikan.")
        except Exception:
            pass
        delete_all_user_data(user_id)
        print(f"ACCOUNT DELETED PERMANENT: {username} / {email} - Powered by. Jekson kambu")
        session.clear()
        return jsonify({"success": True, "message": "Akun berhasil dihapus permanen. Terima kasih sudah memakai April GPT."}), 200
    except Exception as error:
        print("DELETE ACCOUNT ERROR:", error)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal menghapus akun. Silakan coba kembali."}), 500

@app.errorhandler(400)
def bad_request(error):
    message = getattr(error, "description", None) or "Request tidak valid."
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": message}), 400
    return message, 400

@app.errorhandler(404)
def page_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Endpoint tidak ditemukan."}), 404
    return "Halaman tidak ditemukan.", 404

@app.errorhandler(405)
def method_not_allowed(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Metode request tidak diizinkan."}), 405
    return "Metode request tidak diizinkan.", 405

@app.errorhandler(413)
def request_entity_too_large(error):
    message = "Ukuran request terlalu besar."
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": message}), 413
    return message, 413

@app.errorhandler(500)
def internal_server_error(error):
    print("APRIL GPT INTERNAL SERVER ERROR:", error)
    traceback.print_exc()
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Terjadi kesalahan internal pada server."}), 500
    return ("Terjadi kesalahan internal pada server.", 500)

@app.route("/api/translate", methods=["POST"])
@login_required
def translate_text():
    try:
        data = request.get_json(silent=True) or {}
        text = str(data.get("text", "")).strip()
        target = str(data.get("target_language", "en")).strip().lower()
        if not text:
            return jsonify({"success": False, "error": "Teks kosong."}), 400
        if client is None:
            return jsonify({"success": False, "error": "Gemini belum terhubung."}), 503
        prompt = f"Translate the following text to English. Return ONLY the translated text, no explanation:\n\n{text[:8000]}"
        resp = client.models.generate_content(model=Config.AI_MODEL, contents=[types.Content(role="user", parts=[types.Part(text=prompt)])])
        translated = (resp.text or "").strip()
        if not translated:
            translated = text
        return jsonify({"success": True, "translated": translated}), 200
    except Exception as e:
        print("TRANSLATE ERROR:", e)
        traceback.print_exc()
        return jsonify({"success": False, "error": "Gagal menerjemahkan."}), 500

if __name__ == "__main__":
    _debug = os.getenv("FLASK_DEBUG", "").lower() == "true"
    print("=" * 60)
    print("APRIL GPT SERVER - SECURED")
    print("=" * 60)
    print("LOCAL URL:", "http://127.0.0.1:5000")
    print("GEMINI:", "INITIALIZED" if client else "DISCONNECTED")
    print("DATABASE:", "CONNECTED" if check_database_connection() else "DISCONNECTED")
    print("SMTP:", "CONFIGURED" if Config.SMTP_USER else "NOT CONFIGURED")
    print("AUTHENTICATION : ENABLED + OTP (HASHED) REGISTER & LOGIN")
    print("USER ISOLATION : ENABLED")
    print("CSRF PROTECTION: ENABLED - FIXED")
    print("SECURITY HEADERS: ENABLED")
    print("USERNAME       : CASE-SENSITIVE")
    print("SESSION        : 7 HARI + IDLE 10 MENIT + AUTO LOGOUT 1 MENIT NINGGALIN BROWSER (FRONTEND)")
    print("DELETE ACCOUNT : ENABLED - HAPUS + Password + OTP + Email Alert")
    print("LOGOUT         : ENABLED - Tanpa OTP + Email Alert")
    print("LOGIN EMAIL    : ENABLED - Jam WIB Saja + HTML Table Rata + Lokasi Real-Time")
    print("REGISTER EMAIL : ENABLED - Akun Berhasil Dibuat")
    print("FORGOT PASSWORD: ENABLED - OTP via Email di Login - Cek Email Terdaftar Dulu")
    print("CHANGE PASSWORD DI AKUN: REMOVED - Pakai Lupa Password di Login")
    print("Powered by. MR ONE")
    print("DEBUG MODE     :", "ENABLED - JANGAN DI PRODUCTION" if _debug else "DISABLED - AMAN")
    print("=" * 60)
    app.run(host="0.0.0.0", port=5000, debug=_debug, threaded=True)
