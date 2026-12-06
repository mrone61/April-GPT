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
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    redirect,
    url_for,
    session
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from google import genai
from google.genai import types

from config import Config
from database.db_manager import DATABASE_PATH, init_db

# =========================================================
# APRIL GPT
# FLASK APPLICATION
# Authentication + Email OTP Register & Login
# Case-Sensitive Login
# CSRF Protection
# Gemini AI Integration
# SQLite Conversation History
# User Conversation Ownership
# =========================================================

# =========================================================
# 1. FLASK APPLICATION CONFIGURATION
# =========================================================

app = Flask(__name__)

app.config.from_object(Config)

app.config["SECRET_KEY"] = (
    app.config.get("SECRET_KEY")
    or os.getenv("SECRET_KEY")
    or "april-gpt-change-this-secret-key"
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("FLASK_HTTPS", "").lower() == "true"
)

app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 7
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

# =========================================================
# 2. APPLICATION CONSTANTS
# =========================================================

MAX_MESSAGE_LENGTH = 8000
MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CONTENT_LENGTH = 4000
MAX_OUTPUT_TOKENS = 4096
DATABASE_TIMEOUT = 30
MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 30
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

# =========================================================
# 3. OTP / EMAIL HELPERS - SESUAI .env
# SMTP_USER=komunitassiberpapua@gmail.com
# =========================================================

def generate_otp():
    length = getattr(Config, "OTP_LENGTH", 6)
    return "".join([str(random.randint(0, 9)) for _ in range(length)])

def send_otp_email(to_email, otp_code, purpose="register"):
    """Kirim OTP via Gmail SMTP dari Config / .env"""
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

Jika kamu tidak merasa melakukan ini, abaikan email ini.

- April GPT
"""
        msg.attach(MIMEText(body, "plain"))

        server = smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT, timeout=20)
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASS)
        server.send_message(msg)
        server.quit()

        print(f"OTP [{purpose}] SENT TO {to_email} VIA {Config.SMTP_USER}")
        return True, None

    except Exception as e:
        print("SEND OTP ERROR:", e)
        traceback.print_exc()
        return False, str(e)

def validate_email(email):
    if not isinstance(email, str):
        return None, "Email tidak valid."
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return None, "Format email tidak valid."
    if len(email) > 100:
        return None, "Email terlalu panjang."
    return email, None

# =========================================================
# 4. DATABASE INITIALIZATION
# =========================================================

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
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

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
        print("\n" + "=" * 60)
        print("APRIL GPT DATABASE")
        print("=" * 60)
        print("STATUS    : CONNECTED")
        print("DATABASE  :", DATABASE_PATH)
        print("AUTH      : ENABLED + EMAIL OTP REGISTER & LOGIN")
        print("SMTP      :", Config.SMTP_USER)
        print("OWNERSHIP : ENABLED")
        print("CSRF      : ENABLED")
        print("USERNAME  : CASE-SENSITIVE LOGIN")
        print("=" * 60 + "\n")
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

# =========================================================
# 5. DATABASE CONNECTION
# =========================================================

def get_db_connection():
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=DATABASE_TIMEOUT)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection

# =========================================================
# 6. ID GENERATOR
# =========================================================

def generate_id():
    return str(uuid.uuid4())

# =========================================================
# 7. CSRF TOKEN MANAGEMENT
# =========================================================

def generate_csrf_token():
    if not session.get("_csrf_token"):
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]

@app.context_processor
def inject_template_helpers():
    return {"csrf_token": generate_csrf_token}

@app.before_request
def csrf_protection():
    generate_csrf_token()
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    expected_token = session.get("_csrf_token")
    provided_token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not expected_token or not provided_token or not hmac.compare_digest(str(expected_token), str(provided_token)):
        print("\n" + "=" * 55)
        print("APRIL GPT CSRF PROTECTION")
        print("=" * 55)
        print("REQUEST:", request.method, request.path)
        print("STATUS : INVALID TOKEN")
        print("=" * 55 + "\n")
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "error": "Token keamanan tidak valid atau kedaluwarsa. Muat ulang halaman, lalu coba kembali."}), 403
        return ("Permintaan ditolak karena token keamanan tidak valid. Silakan muat ulang halaman.", 403)
    return None

# =========================================================
# 8. AUTHENTICATION DECORATOR
# =========================================================

def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "Silakan login terlebih dahulu.", "login_required": True}), 401
            return redirect(url_for("login"))
        return function(*args, **kwargs)
    return wrapper

# =========================================================
# 9. CURRENT USER
# =========================================================

def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    connection = get_db_connection()
    try:
        user = connection.execute("SELECT id, username, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
        return user
    finally:
        connection.close()

# =========================================================
# 10. DATABASE CONNECTION CHECK
# =========================================================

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

# =========================================================
# 11. USERNAME VALIDATION
# =========================================================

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

# =========================================================
# 12. PASSWORD VALIDATION
# =========================================================

def validate_password(password):
    if not isinstance(password, str):
        return None, "Password tidak valid."
    if len(password) < MIN_PASSWORD_LENGTH:
        return None, f"Password minimal {MIN_PASSWORD_LENGTH} karakter."
    if len(password) > MAX_PASSWORD_LENGTH:
        return None, "Password terlalu panjang."
    return password, None

# =========================================================
# 13. REGISTER USER + KIRIM OTP
# =========================================================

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

        if not error:
            connection = get_db_connection()
            try:
                existing_user = connection.execute("SELECT id FROM users WHERE username COLLATE BINARY = ?", (username,)).fetchone()
                if existing_user:
                    error = "Username sudah digunakan."
                else:
                    existing_email = connection.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
                    if existing_email:
                        error = "Email sudah digunakan."
                    else:
                        otp = generate_otp()
                        expires = datetime.now() + timedelta(minutes=getattr(Config, "OTP_EXPIRE_MINUTES", 5))
                        connection.execute("DELETE FROM otp_codes WHERE email = ? AND used = 0", (email,))
                        connection.execute("INSERT INTO otp_codes (id, email, otp_code, purpose, expires_at, used) VALUES (?, ?, ?, 'register', ?, 0)", (generate_id(), email, otp, expires.strftime("%Y-%m-%d %H:%M:%S")))
                        connection.commit()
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

# =========================================================
# 13b. VERIFY OTP REGISTER
# =========================================================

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
        if not otp_input or len(otp_input) != getattr(Config, "OTP_LENGTH", 6):
            error = "Kode OTP tidak valid."
        else:
            connection = get_db_connection()
            try:
                row = connection.execute("SELECT * FROM otp_codes WHERE email = ? AND otp_code = ? AND purpose = 'register' AND used = 0 ORDER BY created_at DESC LIMIT 1", (email, otp_input)).fetchone()
                if not row:
                    error = "Kode OTP salah atau sudah dipakai."
                else:
                    expires = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
                    if datetime.now() > expires:
                        error = "Kode OTP sudah kedaluwarsa. Minta kode baru."
                    else:
                        user_id = generate_id()
                        username = session.get("pending_username")
                        pw_hash = session.get("pending_password_hash")
                        connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
                        connection.execute("INSERT INTO users (id, username, email, password, email_verified, created_at) VALUES (?, ?, ?, ?, 1, CURRENT_TIMESTAMP)", (user_id, username, email, pw_hash))
                        connection.commit()
                        session.pop("pending_username", None)
                        session.pop("pending_email", None)
                        session.pop("pending_password_hash", None)
                        print(f"USER REGISTERED VIA OTP: {username} / {email}")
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
    otp = generate_otp()
    expires = datetime.now() + timedelta(minutes=getattr(Config, "OTP_EXPIRE_MINUTES", 5))
    connection = get_db_connection()
    try:
        connection.execute("DELETE FROM otp_codes WHERE email = ? AND used = 0", (email,))
        connection.execute("INSERT INTO otp_codes (id, email, otp_code, purpose, expires_at, used) VALUES (?, ?, ?, 'register', ?, 0)", (generate_id(), email, otp, expires.strftime("%Y-%m-%d %H:%M:%S")))
        connection.commit()
    finally:
        connection.close()
    ok, err = send_otp_email(email, otp, purpose="register")
    if not ok:
        return render_template("verify_otp.html", error=f"Gagal kirim ulang OTP: {err}", email=email)
    return render_template("verify_otp.html", error=None, email=email, success="Kode OTP baru sudah dikirim ke email kamu.")

# =========================================================
# 14. LOGIN USER — CASE SENSITIVE + OTP
# =========================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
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
                user = connection.execute("SELECT id, username, email, password FROM users WHERE username COLLATE BINARY = ?", (username,)).fetchone()
                if not user:
                    error = "Username atau password salah."
                elif not check_password_hash(user["password"], password):
                    error = "Username atau password salah."
                elif not user["email"]:
                    error = "Akun lama belum ada email. Silakan daftar ulang dengan email."
                else:
                    otp = generate_otp()
                    expires = datetime.now() + timedelta(minutes=getattr(Config, "OTP_EXPIRE_MINUTES", 5))
                    connection.execute("DELETE FROM otp_codes WHERE email = ? AND used = 0", (user["email"],))
                    connection.execute("INSERT INTO otp_codes (id, email, otp_code, purpose, expires_at, used) VALUES (?, ?, ?, 'login', ?, 0)", (generate_id(), user["email"], otp, expires.strftime("%Y-%m-%d %H:%M:%S")))
                    connection.commit()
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

# =========================================================
# 14b. VERIFY LOGIN OTP
# =========================================================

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
        if not otp_input or len(otp_input) != getattr(Config, "OTP_LENGTH", 6):
            error = "Kode OTP tidak valid."
        else:
            connection = get_db_connection()
            try:
                row = connection.execute("SELECT * FROM otp_codes WHERE email = ? AND otp_code = ? AND purpose = 'login' AND used = 0 ORDER BY created_at DESC LIMIT 1", (email, otp_input)).fetchone()
                if not row:
                    error = "Kode OTP salah atau sudah dipakai."
                else:
                    expires = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
                    if datetime.now() > expires:
                        error = "Kode OTP sudah kedaluwarsa. Minta kode baru."
                    else:
                        user_id = session.get("pending_login_user_id")
                        username = session.get("pending_login_username")
                        connection.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))
                        connection.commit()
                        session.pop("pending_login_user_id", None)
                        session.pop("pending_login_username", None)
                        session.pop("pending_login_email", None)
                        session.clear()
                        session["user_id"] = user_id
                        session["username"] = username
                        session.permanent = True
                        generate_csrf_token()
                        print(f"LOGIN OTP SUCCESS: {username} / {email}")
                        return redirect(url_for("index"))
            except Exception as e:
                connection.rollback()
                print("VERIFY LOGIN OTP ERROR:", e)
                traceback.print_exc()
                error = "Terjadi kesalahan saat verifikasi OTP login."
            finally:
                connection.close()
    return render_template("verify_login_otp.html", error=error, email=email)

@app.route("/resend-login-otp", methods=["POST"])
def resend_login_otp():
    email = session.get("pending_login_email")
    if not email:
        return redirect(url_for("login"))
    otp = generate_otp()
    expires = datetime.now() + timedelta(minutes=getattr(Config, "OTP_EXPIRE_MINUTES", 5))
    connection = get_db_connection()
    try:
        connection.execute("DELETE FROM otp_codes WHERE email = ? AND used = 0", (email,))
        connection.execute("INSERT INTO otp_codes (id, email, otp_code, purpose, expires_at, used) VALUES (?, ?, ?, 'login', ?, 0)", (generate_id(), email, otp, expires.strftime("%Y-%m-%d %H:%M:%S")))
        connection.commit()
    finally:
        connection.close()
    ok, err = send_otp_email(email, otp, purpose="login")
    if not ok:
        return render_template("verify_login_otp.html", error=f"Gagal kirim ulang OTP: {err}", email=email)
    return render_template("verify_login_otp.html", error=None, email=email, success="Kode OTP login baru sudah dikirim ke email kamu.")

# =========================================================
# 15. LOGOUT USER
# =========================================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    username = session.get("username", "Unknown")
    session.clear()
    print(f"LOGOUT: {username}")
    return redirect(url_for("login"))

# =========================================================
# 16. HOME PAGE
# =========================================================

@app.route("/", methods=["GET"])
@login_required
def index():
    user = get_current_user()
    if not user:
        session.clear()
        return redirect(url_for("login"))
    return render_template("index.html", current_user=dict(user))

# =========================================================
# 17. API CURRENT USER
# =========================================================

@app.route("/api/me", methods=["GET"])
@login_required
def current_user_api():
    user = get_current_user()
    if not user:
        session.clear()
        return jsonify({"success": False, "error": "Sesi pengguna tidak valid."}), 401
    return jsonify({"success": True, "user": {"id": user["id"], "username": user["username"]}}), 200

# =========================================================
# 18. INITIALIZE GEMINI
# =========================================================

client = None
if Config.GEMINI_API_KEY:
    try:
        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        print("\n" + "=" * 55)
        print("APRIL GPT GEMINI")
        print("=" * 55)
        print("STATUS :", "INITIALIZED")
        print("MODEL  :", Config.AI_MODEL)
        print("=" * 55 + "\n")
    except Exception as error:
        print("GEMINI INITIALIZATION ERROR:", error)
        traceback.print_exc()
else:
    print("\nGEMINI API KEY NOT FOUND.")
    print("Periksa GEMINI_API_KEY pada file .env.\n")

# =========================================================
# 19. API STATUS
# =========================================================

@app.route("/api/status", methods=["GET"])
def status():
    database_connected = check_database_connection()
    ai_connected = client is not None
    return jsonify({"success": True, "application": "April GPT", "ai_connected": ai_connected, "database_connected": database_connected, "model": Config.AI_MODEL, "smtp_user": Config.SMTP_USER, "status": "online" if ai_connected and database_connected else "offline"}), 200

# =========================================================
# 20. VALIDATE USER MESSAGE
# =========================================================

def validate_message(message):
    if not isinstance(message, str):
        return None, "Format pesan tidak valid."
    message = message.strip()
    if not message:
        return None, "Pesan tidak boleh kosong."
    if len(message) > MAX_MESSAGE_LENGTH:
        return None, f"Pesan terlalu panjang. Maksimal {MAX_MESSAGE_LENGTH} karakter."
    return message, None

# =========================================================
# 21. PREPARE CHAT HISTORY
# =========================================================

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

# =========================================================
# 22. GET CONVERSATION RECORD
# =========================================================

def get_conversation_record(conversation_id, user_id):
    connection = get_db_connection()
    try:
        return connection.execute("SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id)).fetchone()
    finally:
        connection.close()

# =========================================================
# 23. GET DATABASE HISTORY
# =========================================================

def get_database_history(conversation_id, user_id):
    connection = get_db_connection()
    try:
        rows = connection.execute("SELECT m.role, m.content FROM messages AS m INNER JOIN conversations AS c ON c.id = m.conversation_id WHERE c.id = ? AND c.user_id = ? ORDER BY m.id DESC LIMIT ?", (conversation_id, user_id, MAX_HISTORY_MESSAGES)).fetchall()
        return [dict(row) for row in reversed(rows)]
    finally:
        connection.close()

# =========================================================
# 24. SAVE CONVERSATION
# =========================================================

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

# =========================================================
# 25. API CHAT
# =========================================================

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
        print("\n" + "=" * 55)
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

# =========================================================
# 26. API GET ALL USER CONVERSATIONS
# =========================================================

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

# =========================================================
# 27. API GET ONE USER CONVERSATION
# =========================================================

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

# =========================================================
# 28. API DELETE USER CONVERSATION
# =========================================================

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

# =========================================================
# 29. ERROR HANDLERS
# =========================================================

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
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Terjadi kesalahan internal pada server."}), 500
    return ("Terjadi kesalahan internal pada server.", 500)

# =========================================================
# 30. SERVER STARTUP
# =========================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("APRIL GPT SERVER")
    print("=" * 60)
    print("LOCAL URL:", "http://127.0.0.1:5000")
    print("GEMINI:", "INITIALIZED" if client else "DISCONNECTED")
    print("DATABASE:", "CONNECTED" if check_database_connection() else "DISCONNECTED")
    print("SMTP:", Config.SMTP_USER)
    print("AUTHENTICATION : ENABLED + OTP REGISTER & LOGIN")
    print("USER ISOLATION : ENABLED")
    print("CSRF PROTECTION: ENABLED")
    print("USERNAME       : CASE-SENSITIVE")
    print("DEBUG MODE     : ENABLED")
    print("=" * 60 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=True, threaded=True)
