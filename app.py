"""
Saha Palace and Suites — Hotel Management System
Advanced Version with Extra Features for CSE471
New Features Added:
  1. Admin Panel (view all users, bookings, analytics)
  2. Promo Code System (discount codes)
  3. Room Review per Booking (verified reviews)
  4. Booking Extension (extend check-out)
  5. Smart Notification System (in-app alerts)
  6. Password Reset (security question based)
  7. Room Comparison Feature
  8. PDF Invoice Download (HTML invoice page)
pip install flask flask_sqlalchemy sqlalchemy

SECURITY HARDENING (added):
  - FLASK_SECRET_KEY no longer has a hardcoded production fallback.
  - Default admin seed password is no longer hardcoded ("admin123").
  - ADMIN_RESET_PASSWORD env var lets the owner force-reset the admin
    password on startup (remove the env var after one successful reset).
"""

from flask import Flask, render_template, request, redirect, flash, session, jsonify, url_for, Response
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, date
import os
import json
import random
import string
import secrets
from dotenv import load_dotenv
load_dotenv()

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_INST = os.path.join(_BASE_DIR, "instance")
if os.path.exists(_INST) and not os.path.isdir(_INST):
    os.remove(_INST)
_DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if _DATABASE_URL:
    # Render/Supabase sometimes give "postgres://" — SQLAlchemy needs "postgresql://"
    if _DATABASE_URL.startswith("postgres://"):
        _DATABASE_URL = _DATABASE_URL.replace("postgres://", "postgresql://", 1)
    # Force the psycopg2 driver explicitly — without this, SQLAlchemy can try to
    # auto-pick the newer "psycopg" (v3) driver, which isn't installed, and crash.
    if _DATABASE_URL.startswith("postgresql://"):
        _DATABASE_URL = _DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
    _DB_URI = _DATABASE_URL
else:
    _DB_URI = f"sqlite:///{os.path.join(_BASE_DIR, 'hotel_management.db')}"

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = _DB_URI
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
if not _DB_URI.startswith("sqlite"):
    # Supabase's pooler can drop idle connections; pool_pre_ping checks a connection
    # is alive before reusing it (avoids "SSL error: decryption failed or bad record mac"),
    # and pool_recycle proactively discards connections older than 5 minutes.
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

# --- SECURITY: Flask secret key ---
# No hardcoded production fallback. In debug/dev mode only, we generate a
# clearly-labeled insecure key so local development still works. In
# production (FLASK_DEBUG not set to a truthy value) the app refuses to
# start without FLASK_SECRET_KEY set in the environment.
_SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "").strip()
_DEBUG_MODE_FLAG = os.environ.get("FLASK_DEBUG", "0").strip() in ("1", "true", "True")
if not _SECRET_KEY:
    if _DEBUG_MODE_FLAG:
        _SECRET_KEY = "dev-only-insecure-key-do-not-deploy"
        print("⚠️  WARNING: FLASK_SECRET_KEY not set — using an insecure dev-only key. "
              "Set FLASK_SECRET_KEY in your environment before deploying to production!")
    else:
        raise RuntimeError(
            "FLASK_SECRET_KEY is not set. Set it in your environment "
            "(e.g. Render dashboard -> Environment) before starting the app. "
            "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
app.secret_key = _SECRET_KEY

# --- Email OTP Configuration ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_USERNAME', '')
mail = Mail(app)


def _send_email_via_brevo(to_email, subject, body_text):
    """Send an email via the Brevo (Sendinblue) HTTP API.

    Render's free tier blocks outbound SMTP ports (587/465/25), so sending mail
    via smtplib (Gmail SMTP) hangs forever and crashes the gunicorn worker.
    Brevo's API runs over plain HTTPS (port 443), which is never blocked.
    Requires env var BREVO_API_KEY, and the "From" address must be a verified
    sender in your Brevo account (Settings -> Senders & IP).
    """
    import requests as _requests

    api_key = os.environ.get("BREVO_API_KEY", "").strip()
    sender_email = os.environ.get("MAIL_USERNAME", "").strip()

    if not api_key:
        raise RuntimeError("BREVO_API_KEY is not set in environment variables.")

    resp = _requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json",
        },
        json={
            "sender": {"name": "Saha Palace and Suites", "email": sender_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": body_text,
        },
        timeout=20,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Brevo API error {resp.status_code}: {resp.text}")

db = SQLAlchemy(app)


# ─────────────────────────── MODELS ───────────────────────────

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    phone = db.Column(db.String(15), nullable=False)
    password = db.Column(db.String(255), nullable=False)
    points = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    avatar_color = db.Column(db.String(20), default="#5e47a1")
    is_admin = db.Column(db.Boolean, default=False)
    security_question = db.Column(db.String(200), nullable=True)
    security_answer = db.Column(db.String(255), nullable=True)
    is_banned = db.Column(db.Boolean, default=False)

class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    room_type = db.Column(db.String(100), nullable=False)
    price_paid = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    booking_ref = db.Column(db.String(20), nullable=False)
    check_in = db.Column(db.Date, nullable=True)
    check_out = db.Column(db.Date, nullable=True)
    nights = db.Column(db.Integer, default=1)
    status = db.Column(db.String(20), default="confirmed")
    promo_code = db.Column(db.String(20), nullable=True)
    promo_discount = db.Column(db.Float, default=0)
    review_submitted = db.Column(db.Boolean, default=False)

class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('booking.id'), nullable=True)
    room_type = db.Column(db.String(100), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_verified = db.Column(db.Boolean, default=False)  # verified = booked this room

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    session_id = db.Column(db.String(50), nullable=False)
    role = db.Column(db.String(10), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Wishlist(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    room_key = db.Column(db.String(150), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class PromoCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    discount_percent = db.Column(db.Float, nullable=False)
    max_uses = db.Column(db.Integer, default=100)
    used_count = db.Column(db.Integer, default=0)
    expires_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    description = db.Column(db.String(200), nullable=True)

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(db.String(20), default="info")  # info, success, warning, danger
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    link = db.Column(db.String(200), nullable=True)

_IS_SQLITE = _DB_URI.startswith("sqlite")

with app.app_context():
    db.create_all()

    # --- SQLite-only migration: add columns that might be missing on an old .db file ---
    # (Skipped entirely on Postgres — db.create_all() already creates the full schema there.)
    if _IS_SQLITE:
        try:
            with db.engine.connect() as conn:
                tables_cols = {
                    'user': [
                        ('points', 'INTEGER DEFAULT 0'),
                        ('created_at', 'TEXT'),
                        ('avatar_color', 'TEXT DEFAULT "#5e47a1"'),
                        ('is_admin', 'BOOLEAN DEFAULT 0'),
                        ('security_question', 'TEXT'),
                        ('security_answer', 'TEXT'),
                        ('is_banned', 'BOOLEAN DEFAULT 0'),
                    ],
                    'booking': [
                        ('booking_ref', 'TEXT DEFAULT "TRV000000"'),
                        ('check_in', 'TEXT'),
                        ('check_out', 'TEXT'),
                        ('nights', 'INTEGER DEFAULT 1'),
                        ('status', 'TEXT DEFAULT "confirmed"'),
                        ('promo_code', 'TEXT'),
                        ('promo_discount', 'REAL DEFAULT 0'),
                        ('review_submitted', 'BOOLEAN DEFAULT 0'),
                    ],
                    'feedback': [
                        ('booking_id', 'INTEGER'),
                        ('is_verified', 'BOOLEAN DEFAULT 0'),
                    ],
                }
                for table, cols in tables_cols.items():
                    result = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                    existing = [row[1] for row in result]
                    for col, coldef in cols:
                        if col not in existing:
                            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {coldef}"))
                conn.commit()
        except Exception as e:
            print("Migration note:", e)

    # --- Postgres-only migration: widen hash columns that may have been created
    # too narrow (e.g. VARCHAR(100)) in an older deploy, before password/
    # security_answer hashing produced long scrypt/pbkdf2 strings (130-150+ chars).
    # This runs on every startup but is a no-op once the columns are already wide
    # enough, so it's safe to leave in permanently.
    if not _IS_SQLITE:
        try:
            with db.engine.connect() as conn:
                conn.execute(text('ALTER TABLE "user" ALTER COLUMN password TYPE VARCHAR(255)'))
                conn.execute(text('ALTER TABLE "user" ALTER COLUMN security_answer TYPE VARCHAR(255)'))
                conn.commit()
        except Exception as e:
            print("Postgres column-width migration note:", e)

    # --- Seeding: runs on both SQLite and Postgres ---
    try:
        with db.engine.connect() as conn:
            # Seed default admin if not exists
            _TRUE = "1" if _IS_SQLITE else "true"
            admin = conn.execute(text("SELECT id FROM \"user\" WHERE email='admin@sahapalace.com'")).fetchone()
            if not admin:
                # --- SECURITY: no hardcoded default admin password ---
                # Set DEFAULT_ADMIN_PASSWORD in your environment to control the
                # initial admin password. If it's not set, a random one-time
                # password is generated and printed to the server logs ONCE —
                # log in with it immediately and change it from /update.
                _default_admin_pw = os.environ.get("DEFAULT_ADMIN_PASSWORD", "").strip()
                if not _default_admin_pw:
                    _default_admin_pw = secrets.token_urlsafe(12)
                    print(f"⚠️  No DEFAULT_ADMIN_PASSWORD set — generated one-time admin "
                          f"password: {_default_admin_pw}")
                    print("    Log in with this once, then change it immediately from /update, "
                          "or set DEFAULT_ADMIN_PASSWORD in your environment.")
                _admin_pw_hash = generate_password_hash(_default_admin_pw)
                conn.execute(text("""INSERT INTO "user" (name,email,phone,password,points,avatar_color,is_admin)
                    VALUES (:name,:email,:phone,:password,:points,:avatar_color,:is_admin)"""),
                    {"name": "Admin", "email": "admin@sahapalace.com", "phone": "01700000000",
                     "password": _admin_pw_hash, "points": 0, "avatar_color": "#e84393",
                     "is_admin": True if not _IS_SQLITE else 1})
                conn.commit()
            # Seed promo codes
            promos_exist = conn.execute(text("SELECT COUNT(*) FROM promo_code")).fetchone()[0]
            if promos_exist == 0:
                for code, disc, desc in [
                    ('WELCOME10', 10, 'Welcome discount for new guests'),
                    ('SUMMER25', 25, 'Summer special offer'),
                    ('SUITE15', 15, 'Suite lovers discount'),
                    ('STUDENT5', 5, 'Student discount'),
                ]:

                    conn.execute(text("""INSERT INTO promo_code (code,discount_percent,max_uses,used_count,is_active,description)
                        VALUES (:code,:disc,200,0,:is_active,:desc)"""),
                        {"code": code, "disc": disc, "is_active": True if not _IS_SQLITE else 1, "desc": desc})
                conn.commit()
    except Exception as e:
        print("Seeding note:", e)

    # --- One-time safety net: migrate any leftover plaintext passwords to hashed ones.
    # Werkzeug hashes always start with "scrypt:" or "pbkdf2:" — anything else is
    # plaintext left over from before hashing was added, so we hash it in place.
    # This runs on every startup but only touches rows that still need it, so it's
    # safe to leave in permanently (no public route, no way for anyone to trigger it).
    try:
        users_to_fix = User.query.all()
        fixed_any = False
        for u in users_to_fix:
            if u.password and not (u.password.startswith("scrypt:") or u.password.startswith("pbkdf2:")):
                u.password = generate_password_hash(u.password)
                fixed_any = True
            if u.security_answer and not (u.security_answer.startswith("scrypt:") or u.security_answer.startswith("pbkdf2:")):
                u.security_answer = generate_password_hash(u.security_answer)
                fixed_any = True
        if fixed_any:
            db.session.commit()
            print("Migrated plaintext passwords/security answers to hashed form.")
    except Exception as e:
        print("Password migration note:", e)

    # --- SECURITY: Admin password reset via environment variable ---
    # Set ADMIN_RESET_PASSWORD in your environment (e.g. Render dashboard) to
    # force-update the admin@sahapalace.com password on next startup.
    # IMPORTANT: after it takes effect once, REMOVE the env variable — otherwise
    # it will keep resetting the password back to this value on every restart,
    # and leaving a plaintext password sitting in env vars is not great hygiene.
    try:
        _admin_reset_pw = os.environ.get("ADMIN_RESET_PASSWORD", "").strip()
        if _admin_reset_pw:
            if len(_admin_reset_pw) < 8:
                print("⚠️  ADMIN_RESET_PASSWORD is too short (min 8 chars) — skipping reset.")
            else:
                admin_user = User.query.filter_by(email="admin@sahapalace.com").first()
                if admin_user:
                    admin_user.password = generate_password_hash(_admin_reset_pw)
                    db.session.commit()
                    print("✅ Admin password has been reset from ADMIN_RESET_PASSWORD env variable. "
                          "Remove that env variable now so it doesn't reset again on next restart.")
                else:
                    print("⚠️  ADMIN_RESET_PASSWORD was set, but no admin@sahapalace.com user was found.")
    except Exception as e:
        print("Admin password reset note:", e)


# ─────────────────────────── DATA ───────────────────────────

DIVISIONS_DISTRICTS = {
    "Dhaka": ["Dhaka", "Gazipur", "Narayanganj", "Narsingdi", "Manikganj",
              "Munshiganj", "Rajbari", "Madaripur", "Shariatpur", "Faridpur",
              "Gopalganj", "Kishoreganj", "Tangail"],
    "Chittagong": ["Chittagong", "Cox's Bazar", "Comilla", "Feni", "Noakhali",
                   "Lakshmipur", "Chandpur", "Brahmanbaria", "Khagrachhari",
                   "Rangamati", "Bandarban"],
    "Sylhet": ["Sylhet", "Moulvibazar", "Habiganj", "Sunamganj"],
    "Rajshahi": ["Rajshahi", "Bogura", "Pabna", "Sirajganj", "Natore",
                 "Naogaon", "Chapainawabganj", "Joypurhat"],
    "Khulna": ["Khulna", "Jessore", "Satkhira", "Bagerhat", "Narail",
               "Magura", "Jhenaidah", "Kushtia", "Chuadanga", "Meherpur"],
    "Barishal": ["Barishal", "Bhola", "Patuakhali", "Pirojpur", "Jhalokati", "Barguna"],
    "Rangpur": ["Rangpur", "Dinajpur", "Kurigram", "Gaibandha", "Nilphamari",
                "Lalmonirhat", "Thakurgaon", "Panchagarh"],
    "Mymensingh": ["Mymensingh", "Jamalpur", "Sherpur", "Netrokona"],
}

ROOM_TYPES = {
    "Standard Room": {
        "price": 100, "total_per_district": 20,
        "description": "Cozy and comfortable with all essentials. Perfect for solo travelers or couples.",
        "amenities": ["King Bed", "Free WiFi", "Smart TV", "Mini Bar", "City View"],
        "image": "https://images.unsplash.com/photo-1631049307264-da0ec9d70304?w=800&q=80",
        "points_reward": 3, "badge": "", "max_guests": 2, "size_sqft": 320,
    },
    "Deluxe Room": {
        "price": 150, "total_per_district": 15,
        "description": "Elevated luxury with premium furnishings and stunning panoramic views.",
        "amenities": ["King Bed", "Free WiFi", "55\" Smart TV", "Mini Bar", "Jacuzzi", "Scenic View"],
        "image": "https://images.unsplash.com/photo-1611892440504-42a792e24d32?w=800&q=80",
        "points_reward": 6, "badge": "Popular", "max_guests": 3, "size_sqft": 480,
    },
    "Suite": {
        "price": 250, "total_per_district": 8,
        "description": "Ultimate luxury suite with separate living area, butler service, and rooftop access.",
        "amenities": ["King Bed", "Living Room", "Free WiFi", "65\" Smart TV", "Mini Kitchen", "Rooftop Access", "Butler Service"],
        "image": "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?w=800&q=80",
        "points_reward": 9, "badge": "Premium", "max_guests": 4, "size_sqft": 750,
    },
}

def make_room_key(district, room_type): return f"{district} — {room_type}"
def parse_room_key(key):
    parts = key.split(" — ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else (None, None)

def get_district_division(district):
    for div, dists in DIVISIONS_DISTRICTS.items():
        if district in dists: return div
    return None

def get_available(room_key):
    district, room_type = parse_room_key(room_key)
    if not district or room_type not in ROOM_TYPES: return 0
    total = ROOM_TYPES[room_type]["total_per_district"]
    booked = Booking.query.filter_by(room_type=room_key, status="confirmed").count()
    return max(0, total - booked)

def build_room_data():
    rd = {}
    for div, districts in DIVISIONS_DISTRICTS.items():
        for district in districts:
            for rtype, rdata in ROOM_TYPES.items():
                key = make_room_key(district, rtype)
                rd[key] = dict(rdata)
                rd[key]["district"] = district
                rd[key]["division"] = div
    return rd

ROOM_DATA = build_room_data()

def get_discount(points):
    if points >= 500: return 20
    if points >= 250: return 10
    if points >= 100: return 5
    return 0

def gen_booking_ref():
    return "TRV" + "".join(random.choices(string.digits, k=6))

def add_notification(user_id, title, message, ntype="info", link=None):
    n = Notification(user_id=user_id, title=title, message=message, type=ntype, link=link)
    db.session.add(n)
    db.session.commit()

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect("/")
        user = db.session.get(User, session["user_id"])
        if user and user.is_banned:
            session.clear()
            flash("Your account has been suspended. Contact support.", "danger")
            return redirect("/")
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Access denied.", "danger")
            return redirect("/")
        user = db.session.get(User, session["user_id"])
        if not user or not user.is_admin:
            flash("Admin access required.", "danger")
            return redirect("/dashboard")
        return f(*args, **kwargs)
    return decorated


# ─────────────────────────── CONTEXT PROCESSOR ───────────────────────────

@app.context_processor
def inject_notifications():
    if "user_id" in session:
        unread = Notification.query.filter_by(user_id=session["user_id"], is_read=False).count()
        return {"unread_notifications": unread}
    return {"unread_notifications": 0}


# ─────────────────────────── ORIGINAL ROUTES (kept intact) ───────────────────────────

@app.route("/")
def home():
    total_bookings = Booking.query.count()
    total_users = User.query.count()
    avg_rating = round(db.session.query(db.func.avg(Feedback.rating)).scalar() or 4.9, 1)
    return render_template("home.html", total_bookings=total_bookings,
                           total_users=total_users, avg_rating=avg_rating)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        sec_q = request.form.get("security_question", "").strip()
        sec_a = request.form.get("security_answer", "").strip().lower()

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return redirect("/register")
        if User.query.filter_by(email=email).first():
            flash("Email already registered.", "danger")
            return redirect("/register")
        if User.query.filter_by(phone=phone).first():
            flash("Phone number already registered.", "danger")
            return redirect("/register")

        # Store user data in session temporarily
        # NOTE: the plaintext password only lives in the session briefly (until OTP
        # verification completes) — it is hashed before ever reaching the database.
        session['temp_user'] = {
            "name": name, "email": email, "password": password,
            "phone": phone, "sec_q": sec_q, "sec_a": sec_a
        }

        # Generate OTP with 10 min expiry
        otp = str(random.randint(100000, 999999))
        session['reg_otp'] = otp
        session['otp_expires_at'] = (datetime.utcnow() + timedelta(minutes=10)).isoformat()

        try:
            _send_email_via_brevo(
                to_email=email,
                subject='Verify your Saha Palace and Suites Account',
                body_text=(f"Hello {name},\n\nYour OTP verification code is: {otp}\n\n"
                           f"This code expires in 10 minutes.\n\n— Saha Palace and Suites Team"),
            )
            flash("An OTP has been sent to your email. Please verify.", "info")
            return redirect(url_for('verify_otp'))
        except Exception as e:
            session.pop('reg_otp', None)
            session.pop('otp_expires_at', None)
            session.pop('temp_user', None)
            flash(f"Failed to send OTP: {str(e)}", "danger")
            return redirect("/register")

    return render_template("register.html")


@app.route("/verify_otp", methods=["GET", "POST"])
def verify_otp():
    if 'reg_otp' not in session or 'temp_user' not in session:
        flash("Session expired. Please register again.", "warning")
        return redirect("/register")

    if request.method == "POST":
        user_otp = request.form.get("otp", "").strip()
        stored_otp = session.get("reg_otp")
        expires_at = session.get("otp_expires_at")

        if expires_at and datetime.utcnow() > datetime.fromisoformat(expires_at):
            session.pop('reg_otp', None)
            session.pop('otp_expires_at', None)
            session.pop('temp_user', None)
            flash("OTP has expired. Please register again.", "danger")
            return redirect("/register")

        if user_otp == stored_otp:
            temp = session.get("temp_user")
            colors = ["#5e47a1", "#e84393", "#00b4d8", "#2ec4b6", "#f77f00"]
            user = User(name=temp['name'], email=temp['email'],
                        password=generate_password_hash(temp['password']),
                        phone=temp['phone'], avatar_color=random.choice(colors),
                        security_question=temp['sec_q'],
                        security_answer=generate_password_hash(temp['sec_a']) if temp['sec_a'] else None)
            db.session.add(user)
            db.session.commit()
            add_notification(user.id, "Welcome to Saha Palace and Suites! 🎉",
                f"Hello {temp['name']}! Your account is ready. Explore rooms across all 64 districts of Bangladesh.",
                "success", "/rooms")
            session.pop('reg_otp', None)
            session.pop('otp_expires_at', None)
            session.pop('temp_user', None)
            flash("Account verified & created! Welcome to Saha Palace and Suites 🎉", "success")
            return redirect("/")
        else:
            flash("Invalid OTP! Please try again.", "danger")

    return render_template("verify_otp.html")

@app.route("/login", methods=["POST"])
def login():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    user = User.query.filter_by(email=email).first()
    if user and check_password_hash(user.password, password):
        if user.is_banned:
            flash("Your account has been suspended. Contact support.", "danger")
            return redirect("/")
        session["user_id"] = user.id
        session["user_name"] = user.name
        session["user_points"] = user.points
        session["is_admin"] = user.is_admin
        return redirect("/admin" if user.is_admin else "/dashboard")
    flash("Invalid email or password.", "danger")
    return redirect("/")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/dashboard")
@login_required
def dashboard():
    user = db.session.get(User, session["user_id"])
    session["user_points"] = user.points
    bookings = Booking.query.filter_by(user_id=user.id).order_by(Booking.created_at.desc()).limit(5).all()
    total_bookings = Booking.query.filter_by(user_id=user.id).count()
    total_spent = db.session.query(db.func.sum(Booking.price_paid)).filter_by(user_id=user.id).scalar() or 0
    discount = get_discount(user.points)
    wishlist_count = Wishlist.query.filter_by(user_id=user.id).count()
    unreviewed = Booking.query.filter_by(user_id=user.id, status="confirmed", review_submitted=False).count()

    monthly_data = []
    for i in range(5, -1, -1):
        d = datetime.utcnow() - timedelta(days=30*i)
        month_start = d.replace(day=1, hour=0, minute=0, second=0)
        if i == 0:
            month_end = datetime.utcnow()
        else:
            next_month = (month_start + timedelta(days=32)).replace(day=1)
            month_end = next_month - timedelta(seconds=1)
        spent = db.session.query(db.func.sum(Booking.price_paid)).filter(
            Booking.user_id == user.id,
            Booking.created_at >= month_start,
            Booking.created_at <= month_end
        ).scalar() or 0
        monthly_data.append({"month": d.strftime("%b"), "spent": float(spent)})

    return render_template("dashboard.html", user=user, bookings=bookings,
                           total_bookings=total_bookings, total_spent=total_spent,
                           discount=discount, wishlist_count=wishlist_count,
                           monthly_data=json.dumps(monthly_data), unreviewed=unreviewed)

@app.route("/update", methods=["GET", "POST"])
@login_required
def update():
    user = db.session.get(User, session["user_id"])
    if request.method == "POST":
        new_email = request.form.get("email", "").strip().lower()
        new_phone = request.form.get("phone", "").strip()
        existing_email = User.query.filter_by(email=new_email).first()
        if existing_email and existing_email.id != user.id:
            flash("Email already in use.", "danger")
            return redirect("/update")
        existing_phone = User.query.filter_by(phone=new_phone).first()
        if existing_phone and existing_phone.id != user.id:
            flash("Phone already in use.", "danger")
            return redirect("/update")
        user.name = request.form.get("name", "").strip()
        user.email = new_email
        user.phone = new_phone
        new_pass = request.form.get("password", "")
        if new_pass and len(new_pass) >= 6:
            user.password = generate_password_hash(new_pass)
        new_color = request.form.get("avatar_color", "")
        if new_color:
            user.avatar_color = new_color
        sec_q = request.form.get("security_question", "").strip()
        sec_a = request.form.get("security_answer", "").strip().lower()
        if sec_q: user.security_question = sec_q
        if sec_a: user.security_answer = generate_password_hash(sec_a)
        db.session.commit()
        session["user_name"] = user.name
        flash("Profile updated successfully! ✅", "success")
        return redirect("/dashboard")
    return render_template("update.html", user=user)

@app.route("/delete", methods=["GET", "POST"])
@login_required
def delete():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = db.session.get(User, session["user_id"])
        if user and user.email == email and check_password_hash(user.password, password):  # CHANGED
            Booking.query.filter_by(user_id=user.id).delete()
            Feedback.query.filter_by(user_id=user.id).delete()
            ChatMessage.query.filter_by(user_id=user.id).delete()
            Wishlist.query.filter_by(user_id=user.id).delete()
            Notification.query.filter_by(user_id=user.id).delete()
            db.session.delete(user)
            db.session.commit()
            session.clear()
            flash("Account deleted. Goodbye! 👋", "info")
            return redirect("/")
        flash("Invalid credentials.", "danger")
    return render_template("delete.html")

@app.route("/rooms")
@login_required
def rooms():
    user = db.session.get(User, session["user_id"])
    session["user_points"] = user.points
    discount = get_discount(user.points)
    sel_division = request.args.get("division", "")
    sel_district = request.args.get("district", "")
    sel_type = request.args.get("room_type", "")
    price_max = request.args.get("price_max", "")
    sort_by = request.args.get("sort", "default")
    # NEW: compare list from query string
    compare_keys = request.args.getlist("compare")

    user_wishlist = {w.room_key for w in Wishlist.query.filter_by(user_id=user.id).all()}
    rooms_list = []
    for div, districts in DIVISIONS_DISTRICTS.items():
        if sel_division and div != sel_division: continue
        for district in districts:
            if sel_district and district != sel_district: continue
            for rtype, rdata in ROOM_TYPES.items():
                if sel_type and rtype != sel_type: continue
                if price_max:
                    try:
                        if rdata["price"] > int(price_max): continue
                    except: pass
                key = make_room_key(district, rtype)
                avail = get_available(key)
                dp = int(rdata["price"] * (100 - discount) / 100) if discount > 0 else None
                avg_r = db.session.query(db.func.avg(Feedback.rating)).filter(
                    Feedback.room_type.like(f"%{rtype}%")).scalar()
                review_count = Feedback.query.filter(Feedback.room_type.like(f"%{rtype}%")).count()
                rooms_list.append({
                    "type": key, "room_type_name": rtype, "district": district, "division": div,
                    "price": rdata["price"], "discounted_price": dp, "available": avail,
                    "description": rdata["description"], "amenities": rdata["amenities"],
                    "image": rdata["image"], "badge": rdata["badge"],
                    "points_reward": rdata["points_reward"], "max_guests": rdata["max_guests"],
                    "size_sqft": rdata["size_sqft"], "wishlisted": key in user_wishlist,
                    "avg_rating": round(avg_r, 1) if avg_r else None,
                    "review_count": review_count,
                    "in_compare": key in compare_keys,
                })
    if sort_by == "price_asc": rooms_list.sort(key=lambda x: x["price"])
    elif sort_by == "price_desc": rooms_list.sort(key=lambda x: x["price"], reverse=True)
    elif sort_by == "availability": rooms_list.sort(key=lambda x: x["available"], reverse=True)
    elif sort_by == "rating": rooms_list.sort(key=lambda x: x["avg_rating"] or 0, reverse=True)

    compare_data = []
    for ck in compare_keys[:3]:
        if ck in ROOM_DATA:
            rd = ROOM_DATA[ck]
            district, rtype = parse_room_key(ck)
            compare_data.append({
                "key": ck, "district": district, "room_type_name": rtype,
                "price": rd["price"], "amenities": rd["amenities"],
                "max_guests": rd["max_guests"], "size_sqft": rd["size_sqft"],
                "image": rd["image"], "available": get_available(ck),
            })

    return render_template("rooms.html", rooms=rooms_list, discount=discount, user_points=user.points,
                           divisions=DIVISIONS_DISTRICTS, sel_division=sel_division,
                           sel_district=sel_district, sel_type=sel_type, sort_by=sort_by,
                           price_max=price_max, room_type_names=list(ROOM_TYPES.keys()),
                           compare_data=compare_data, compare_keys=compare_keys)

@app.route("/book", methods=["POST"])
@login_required
def book():
    room_type = request.form.get("room_type")
    if not room_type or room_type not in ROOM_DATA:
        flash("Invalid room selection.", "danger")
        return redirect("/rooms")
    if get_available(room_type) <= 0:
        flash("Sorry, no rooms available for this type.", "danger")
        return redirect("/rooms")
    session["room_type"] = room_type
    return redirect(url_for("payment", room_type=room_type))

@app.route("/payment")
@login_required
def payment():
    room_type = request.args.get("room_type") or session.get("room_type")
    if not room_type or room_type not in ROOM_DATA:
        return redirect("/rooms")
    session["room_type"] = room_type
    user = db.session.get(User, session["user_id"])
    discount = get_discount(user.points)
    price = ROOM_DATA[room_type]["price"]
    nights = session.get("booking_nights", 1)
    promo_discount = session.get("promo_discount", 0)
    promo_code = session.get("promo_code", "")
    base = price * nights
    after_loyalty = int(base * (100 - discount) / 100) if discount > 0 else base
    final_price = int(after_loyalty * (100 - promo_discount) / 100) if promo_discount > 0 else after_loyalty
    return render_template("payment.html", room_type=room_type, room_label=room_type,
                           price=price, final_price=final_price, discount=discount,
                           nights=nights, room_data=ROOM_DATA[room_type],
                           promo_discount=promo_discount, promo_code=promo_code)

@app.route("/set_dates", methods=["POST"])
@login_required
def set_dates():
    check_in_str = request.form.get("check_in", "")
    check_out_str = request.form.get("check_out", "")
    room_type = request.form.get("room_type", "")
    try:
        check_in = datetime.strptime(check_in_str, "%Y-%m-%d").date()
        check_out = datetime.strptime(check_out_str, "%Y-%m-%d").date()
        nights = (check_out - check_in).days
        if nights < 1:
            flash("Check-out must be after check-in.", "danger")
            return redirect(url_for("payment", room_type=room_type))
        session["booking_check_in"] = check_in_str
        session["booking_check_out"] = check_out_str
        session["booking_nights"] = nights
        session["room_type"] = room_type
    except:
        flash("Invalid dates.", "danger")
    return redirect(url_for("payment", room_type=room_type))

# ─────── NEW: PROMO CODE ───────
@app.route("/api/apply_promo", methods=["POST"])
@login_required
def apply_promo():
    data = request.get_json()
    code = (data.get("code", "") or "").strip().upper()
    promo = PromoCode.query.filter_by(code=code, is_active=True).first()
    if not promo:
        return jsonify({"success": False, "message": "Invalid or expired promo code."})
    if promo.expires_at and promo.expires_at < datetime.utcnow():
        return jsonify({"success": False, "message": "This promo code has expired."})
    if promo.used_count >= promo.max_uses:
        return jsonify({"success": False, "message": "This promo code has reached its usage limit."})
    session["promo_code"] = promo.code
    session["promo_discount"] = promo.discount_percent
    return jsonify({"success": True, "discount": promo.discount_percent,
                    "message": f"Promo applied! Extra {promo.discount_percent:.0f}% off 🎉"})

@app.route("/api/remove_promo", methods=["POST"])
@login_required
def remove_promo():
    session.pop("promo_code", None)
    session.pop("promo_discount", None)
    return jsonify({"success": True})

@app.route("/payment_success", methods=["POST"])
@login_required
def payment_success():
    room_type = request.form.get("room_type") or session.get("room_type")
    payment_method = request.form.get("payment_method")
    if not room_type or room_type not in ROOM_DATA:
        flash("Room type missing.", "danger")
        return redirect("/rooms")
    if get_available(room_type) <= 0:
        flash("Room no longer available.", "danger")
        return redirect("/rooms")
    if not payment_method:
        flash("Please select a payment method.", "danger")
        return redirect(url_for("payment", room_type=room_type))
    if payment_method == "card":
        if not (request.form.get("card_number") or "").strip():
            flash("Card number and expiry are required.", "danger")
            return redirect(url_for("payment", room_type=room_type))
    elif payment_method in ["bkash", "nagad"]:
        if not (request.form.get(f"{payment_method}_number") or request.form.get("mobile_number") or "").strip():
            flash(f"Please enter your {payment_method} number.", "danger")
            return redirect(url_for("payment", room_type=room_type))

    user = db.session.get(User, session["user_id"])
    discount = get_discount(user.points)
    price = ROOM_DATA[room_type]["price"]
    nights = session.get("booking_nights", 1)
    promo_code = session.get("promo_code", "")
    promo_discount = session.get("promo_discount", 0)

    base = price * nights
    after_loyalty = int(base * (100 - discount) / 100) if discount > 0 else base
    final_price = int(after_loyalty * (100 - promo_discount) / 100) if promo_discount > 0 else after_loyalty

    pts = ROOM_DATA[room_type]["points_reward"] * nights
    user.points += pts
    session["user_points"] = user.points

    # Update promo usage
    if promo_code:
        promo = PromoCode.query.filter_by(code=promo_code).first()
        if promo:
            promo.used_count += 1

    ref = gen_booking_ref()
    check_in_str = session.get("booking_check_in")
    check_out_str = session.get("booking_check_out")
    check_in = datetime.strptime(check_in_str, "%Y-%m-%d").date() if check_in_str else None
    check_out = datetime.strptime(check_out_str, "%Y-%m-%d").date() if check_out_str else None

    booking = Booking(user_id=user.id, room_type=room_type, price_paid=final_price,
                      payment_method=payment_method, booking_ref=ref,
                      check_in=check_in, check_out=check_out, nights=nights,
                      status="confirmed", promo_code=promo_code, promo_discount=promo_discount)
    db.session.add(booking)
    db.session.commit()

    # Notification
    district, rtype = parse_room_key(room_type)
    add_notification(user.id, f"Booking Confirmed! 🎉 #{ref}",
        f"Your {rtype} in {district} has been booked for {nights} night(s). Check-in: {check_in or 'TBD'}. You earned {pts} reward points!",
        "success", "/bookings")

    # Check points milestone notifications
    if user.points >= 100 and (user.points - pts) < 100:
        add_notification(user.id, "🥉 Bronze Member Unlocked!", "You now have 5% discount on all future bookings!", "info")
    elif user.points >= 250 and (user.points - pts) < 250:
        add_notification(user.id, "🥈 Silver Member Unlocked!", "You now have 10% discount on all future bookings!", "info")
    elif user.points >= 500 and (user.points - pts) < 500:
        add_notification(user.id, "🥇 Gold Member Unlocked!", "You now have 20% discount on all future bookings!", "info")

    session["last_booking_ref"] = ref
    session["last_room_type"] = room_type
    session["last_price"] = final_price
    session["last_pts"] = pts
    session["last_nights"] = nights
    session["last_booking_id"] = booking.id
    for k in ["room_type", "booking_nights", "booking_check_in", "booking_check_out", "promo_code", "promo_discount"]:
        session.pop(k, None)
    return redirect("/thank_you")

@app.route("/thank_you")
@login_required
def thank_you():
    ref = session.get("last_booking_ref", "TRV000000")
    room_type = session.get("last_room_type", "")
    price = session.get("last_price", 0)
    pts = session.get("last_pts", 0)
    nights = session.get("last_nights", 1)
    booking_id = session.get("last_booking_id")
    return render_template("thank_you.html", ref=ref, room_type=room_type,
                           price=price, pts=pts, nights=nights, booking_id=booking_id)

@app.route("/feedback", methods=["GET", "POST"])
@login_required
def feedback():
    if request.method == "POST":
        room_type = request.form.get("room_type")
        rating = request.form.get("rating")
        comment = request.form.get("comment", "").strip()
        booking_id = request.form.get("booking_id")
        if not room_type or not rating:
            flash("Room type and rating are required.", "danger")
            return redirect("/feedback")
        is_verified = False
        if booking_id:
            bk = Booking.query.filter_by(id=booking_id, user_id=session["user_id"]).first()
            if bk:
                is_verified = True
                bk.review_submitted = True
        fb = Feedback(user_id=session["user_id"], room_type=room_type, rating=int(rating),
                      comment=comment, booking_id=booking_id, is_verified=is_verified)
        db.session.add(fb)
        db.session.commit()
        flash("Thank you for your feedback! 🌟", "success")
        return redirect("/dashboard")
    room_type = request.args.get("room_type", "")
    booking_id = request.args.get("booking_id", "")
    room_types = list(ROOM_TYPES.keys())
    user_bookings = Booking.query.filter_by(user_id=session["user_id"]).all()
    booked_rooms = list({b.room_type for b in user_bookings})
    return render_template("feedback.html", room_type=room_type, room_types=room_types,
                           booked_rooms=booked_rooms, booking_id=booking_id)

@app.route("/feedbacks")
@login_required
def feedbacks():
    filter_rating = request.args.get("rating", "")
    query = Feedback.query
    if filter_rating:
        query = query.filter_by(rating=int(filter_rating))
    all_fb = query.order_by(Feedback.created_at.desc()).all()
    user_map = {u.id: u for u in User.query.all()}
    room_types = list(ROOM_TYPES.keys())
    avg_rating = round(db.session.query(db.func.avg(Feedback.rating)).scalar() or 0, 1)
    total_reviews = Feedback.query.count()
    rating_dist = {i: Feedback.query.filter_by(rating=i).count() for i in range(1, 6)}
    return render_template("feedbacks.html", feedbacks=all_fb, room_types=room_types,
                           avg_rating=avg_rating, total_reviews=total_reviews,
                           rating_dist=rating_dist, filter_rating=filter_rating, user_map=user_map)

@app.route("/bookings")
@login_required
def my_bookings():
    user = db.session.get(User, session["user_id"])
    status_filter = request.args.get("status", "")
    query = Booking.query.filter_by(user_id=user.id)
    if status_filter: query = query.filter_by(status=status_filter)
    bookings = query.order_by(Booking.created_at.desc()).all()
    all_bookings = Booking.query.filter_by(user_id=user.id).all()
    total_spent = sum(b.price_paid for b in all_bookings)
    pts_map = {"Standard Room": 3, "Deluxe Room": 6, "Suite": 9}
    total_pts, unique_districts_set, total_nights = 0, set(), 0
    for b in all_bookings:
        parts = b.room_type.split(" — ", 1)
        rtype = parts[1] if len(parts) == 2 else b.room_type
        district = parts[0] if len(parts) == 2 else ""
        total_pts += pts_map.get(rtype, 3) * (b.nights or 1)
        if district: unique_districts_set.add(district)
        total_nights += (b.nights or 1)
    return render_template("bookings.html", bookings=bookings, total_spent=total_spent,
                           total_pts=total_pts, unique_districts=len(unique_districts_set),
                           total_nights=total_nights, status_filter=status_filter, today=date.today())

@app.route("/cancel_booking/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=session["user_id"]).first()
    if not booking:
        flash("Booking not found.", "danger")
        return redirect("/bookings")
    if booking.status == "cancelled":
        flash("This booking is already cancelled.", "warning")
        return redirect("/bookings")
    booking.status = "cancelled"
    pts_map = {"Standard Room": 3, "Deluxe Room": 6, "Suite": 9}
    parts = booking.room_type.split(" — ", 1)
    rtype = parts[1] if len(parts) == 2 else booking.room_type
    pts = pts_map.get(rtype, 3) * (booking.nights or 1)
    user = db.session.get(User, session["user_id"])
    user.points = max(0, user.points - pts)
    session["user_points"] = user.points
    db.session.commit()
    add_notification(user.id, f"Booking Cancelled #{booking.booking_ref}",
        f"Your booking has been cancelled and {pts} points have been refunded.", "warning", "/bookings")
    flash(f"Booking {booking.booking_ref} cancelled successfully.", "info")
    return redirect("/bookings")

# ─────── NEW: EXTEND BOOKING ───────
@app.route("/extend_booking/<int:booking_id>", methods=["GET", "POST"])
@login_required
def extend_booking(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=session["user_id"]).first()
    if not booking or booking.status != "confirmed":
        flash("Booking not found or cannot be extended.", "danger")
        return redirect("/bookings")
    if request.method == "POST":
        extra_nights = int(request.form.get("extra_nights", 0))
        if extra_nights < 1 or extra_nights > 14:
            flash("Extension must be between 1 and 14 nights.", "danger")
            return redirect(f"/extend_booking/{booking_id}")
        user = db.session.get(User, session["user_id"])
        discount = get_discount(user.points)
        district, rtype = parse_room_key(booking.room_type)
        base_price = ROOM_TYPES.get(rtype, {}).get("price", 0)
        extra_cost = int(base_price * extra_nights * (100 - discount) / 100) if discount else base_price * extra_nights
        pts_map = {"Standard Room": 3, "Deluxe Room": 6, "Suite": 9}
        extra_pts = pts_map.get(rtype, 3) * extra_nights

        if booking.check_out:
            booking.check_out = booking.check_out + timedelta(days=extra_nights)
        booking.nights = (booking.nights or 0) + extra_nights
        booking.price_paid += extra_cost
        user.points += extra_pts
        session["user_points"] = user.points
        db.session.commit()
        add_notification(user.id, f"Booking Extended! #{booking.booking_ref}",
            f"Your stay has been extended by {extra_nights} night(s). Extra charge: ${extra_cost}. You earned {extra_pts} bonus points!",
            "success", "/bookings")
        flash(f"Booking extended by {extra_nights} night(s)! Extra charge: ${extra_cost}", "success")
        return redirect("/bookings")
    district, rtype = parse_room_key(booking.room_type)
    base_price = ROOM_TYPES.get(rtype, {}).get("price", 0)
    return render_template("extend_booking.html", booking=booking, base_price=base_price,
                           district=district, rtype=rtype)

# ─────── WISHLIST ───────
@app.route("/wishlist/toggle", methods=["POST"])
@login_required
def toggle_wishlist():
    if request.is_json:
        data = request.get_json()
        room_key = data.get("room_key", "")
    else:
        room_key = request.form.get("room_key", "")
    existing = Wishlist.query.filter_by(user_id=session["user_id"], room_key=room_key).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return jsonify({"wishlisted": False, "message": "Removed from wishlist"})
    else:
        w = Wishlist(user_id=session["user_id"], room_key=room_key)
        db.session.add(w)
        db.session.commit()
        return jsonify({"wishlisted": True, "message": "Added to wishlist ❤️"})

@app.route("/wishlist")
@login_required
def wishlist():
    items = Wishlist.query.filter_by(user_id=session["user_id"]).order_by(Wishlist.created_at.desc()).all()
    user = db.session.get(User, session["user_id"])
    discount = get_discount(user.points)
    wishlist_rooms = []
    for item in items:
        if item.room_key in ROOM_DATA:
            rd = ROOM_DATA[item.room_key]
            avail = get_available(item.room_key)
            dp = int(rd["price"] * (100 - discount) / 100) if discount > 0 else None
            district, rtype = parse_room_key(item.room_key)
            wishlist_rooms.append({
                "key": item.room_key, "district": district, "room_type_name": rtype,
                "division": rd.get("division", ""), "price": rd["price"], "discounted_price": dp,
                "available": avail, "image": rd["image"], "amenities": rd["amenities"],
                "badge": rd["badge"], "points_reward": rd["points_reward"], "added_at": item.created_at,
            })
    return render_template("wishlist.html", rooms=wishlist_rooms, discount=discount)

# ─────── NEW: NOTIFICATIONS ───────
@app.route("/notifications")
@login_required
def notifications():
    all_notifs = Notification.query.filter_by(user_id=session["user_id"]).order_by(Notification.created_at.desc()).all()
    Notification.query.filter_by(user_id=session["user_id"], is_read=False).update({"is_read": True})
    db.session.commit()
    return render_template("notifications.html", notifications=all_notifs)

@app.route("/api/notifications/count")
@login_required
def notif_count():
    count = Notification.query.filter_by(user_id=session["user_id"], is_read=False).count()
    return jsonify({"count": count})

# ─────── NEW: PASSWORD RESET ───────
@app.route("/reset_password", methods=["GET", "POST"])
def reset_password():
    step = request.args.get("step", "1")
    if request.method == "POST":
        if step == "1":
            email = request.form.get("email", "").strip().lower()
            user = User.query.filter_by(email=email).first()
            if not user or not user.security_question:
                flash("Email not found or no security question set.", "danger")
                return redirect("/reset_password")
            session["reset_email"] = email
            return render_template("reset_password.html", step="2", question=user.security_question)
        elif step == "2":
            email = session.get("reset_email", "")
            answer = request.form.get("security_answer", "").strip().lower()
            user = User.query.filter_by(email=email).first()
            if not user or not user.security_answer or not check_password_hash(user.security_answer, answer):
                flash("Incorrect answer.", "danger")
                return redirect("/reset_password")
            session["reset_verified"] = True
            return render_template("reset_password.html", step="3")
        elif step == "3":
            if not session.get("reset_verified"):
                return redirect("/reset_password")
            email = session.get("reset_email", "")
            new_pass = request.form.get("new_password", "")
            if len(new_pass) < 6:
                flash("Password must be at least 6 characters.", "danger")
                return render_template("reset_password.html", step="3")
            user = User.query.filter_by(email=email).first()
            if user:
                user.password = generate_password_hash(new_pass)
                db.session.commit()
            session.pop("reset_email", None)
            session.pop("reset_verified", None)
            flash("Password reset successfully! Please log in.", "success")
            return redirect("/")
    return render_template("reset_password.html", step="1")

# ─────── NEW: INVOICE PAGE ───────
@app.route("/invoice/<int:booking_id>")
@login_required
def invoice(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=session["user_id"]).first()
    if not booking:
        flash("Invoice not found.", "danger")
        return redirect("/bookings")
    user = db.session.get(User, session["user_id"])
    district, rtype = parse_room_key(booking.room_type)
    room_info = ROOM_TYPES.get(rtype, {})
    return render_template("invoice.html", booking=booking, user=user,
                           district=district, rtype=rtype, room_info=room_info)

# ─────── NEW: ACTUAL PDF DOWNLOAD (xhtml2pdf — pure Python, no system deps) ───────
@app.route("/invoice/<int:booking_id>/download")
@login_required
def invoice_download(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=session["user_id"]).first()
    if not booking:
        flash("Invoice not found.", "danger")
        return redirect("/bookings")
    user = db.session.get(User, session["user_id"])
    district, rtype = parse_room_key(booking.room_type)
    room_info = ROOM_TYPES.get(rtype, {})

    # Render a dedicated, table-based PDF template. xhtml2pdf does not support
    # flex/grid/gradients/box-shadow, which invoice.html relies on heavily, so
    # reusing invoice.html directly produces a broken, multi-page layout.
    html = render_template("invoice_pdf.html", booking=booking, user=user,
                           district=district, rtype=rtype, room_info=room_info)

    try:
        from xhtml2pdf import pisa
        import io
    except ImportError:
        flash("PDF generation isn't available right now. Please contact the developer.", "danger")
        return redirect(f"/invoice/{booking_id}")

    pdf_buffer = io.BytesIO()
    result = pisa.CreatePDF(src=html, dest=pdf_buffer, encoding="utf-8")
    if result.err:
        flash("Could not generate the PDF invoice. Please try again or view it on screen.", "danger")
        return redirect(f"/invoice/{booking_id}")

    pdf_buffer.seek(0)
    filename = f"Invoice_{booking.booking_ref}.pdf"
    return Response(
        pdf_buffer.read(),
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─────────────────────────── ADMIN PANEL ───────────────────────────

@app.route("/admin")
@admin_required
def admin():
    total_users = User.query.filter_by(is_admin=False).count()
    total_bookings = Booking.query.count()
    total_revenue = db.session.query(db.func.sum(Booking.price_paid)).filter_by(status="confirmed").scalar() or 0
    avg_rating = round(db.session.query(db.func.avg(Feedback.rating)).scalar() or 0, 1)
    recent_bookings = Booking.query.order_by(Booking.created_at.desc()).limit(10).all()
    user_map = {u.id: u for u in User.query.all()}
    # Revenue per room type
    revenue_by_type = {}
    for rtype in ROOM_TYPES:
        rev = db.session.query(db.func.sum(Booking.price_paid)).filter(
            Booking.room_type.like(f"%{rtype}%"), Booking.status == "confirmed"
        ).scalar() or 0
        revenue_by_type[rtype] = float(rev)
    # Bookings by status
    status_counts = {
        "confirmed": Booking.query.filter_by(status="confirmed").count(),
        "cancelled": Booking.query.filter_by(status="cancelled").count(),
        "completed": Booking.query.filter_by(status="completed").count(),
    }
    # Monthly revenue (last 6 months)
    monthly_rev = []
    for i in range(5, -1, -1):
        d = datetime.utcnow() - timedelta(days=30*i)
        month_start = d.replace(day=1, hour=0, minute=0, second=0)
        month_end = datetime.utcnow() if i == 0 else (month_start + timedelta(days=32)).replace(day=1) - timedelta(seconds=1)
        rev = db.session.query(db.func.sum(Booking.price_paid)).filter(
            Booking.created_at >= month_start, Booking.created_at <= month_end,
            Booking.status == "confirmed"
        ).scalar() or 0
        monthly_rev.append({"month": d.strftime("%b"), "revenue": float(rev)})
    return render_template("admin.html", total_users=total_users, total_bookings=total_bookings,
                           total_revenue=total_revenue, avg_rating=avg_rating,
                           recent_bookings=recent_bookings, user_map=user_map,
                           revenue_by_type=json.dumps(revenue_by_type),
                           status_counts=json.dumps(status_counts),
                           monthly_rev=json.dumps(monthly_rev))

@app.route("/admin/users")
@admin_required
def admin_users():
    search = request.args.get("search", "")
    query = User.query.filter_by(is_admin=False)
    if search:
        query = query.filter(
            (User.name.ilike(f"%{search}%")) | (User.email.ilike(f"%{search}%"))
        )
    users = query.order_by(User.created_at.desc()).all()
    user_stats = {}
    for u in users:
        total = Booking.query.filter_by(user_id=u.id).count()
        spent = db.session.query(db.func.sum(Booking.price_paid)).filter_by(user_id=u.id).scalar() or 0
        user_stats[u.id] = {"total_bookings": total, "total_spent": float(spent)}
    return render_template("admin_users.html", users=users, user_stats=user_stats, search=search)

@app.route("/admin/ban_user/<int:user_id>", methods=["POST"])
@admin_required
def ban_user(user_id):
    user = db.session.get(User, user_id)
    if user and not user.is_admin:
        user.is_banned = not user.is_banned
        db.session.commit()
        action = "banned" if user.is_banned else "unbanned"
        flash(f"User {user.name} has been {action}.", "info")
    return redirect("/admin/users")

# NEW: permanently delete a user and all their related data
@app.route("/admin/delete_user/<int:user_id>", methods=["POST"])
@admin_required
def delete_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect("/admin/users")
    if user.is_admin:
        flash("Admin accounts cannot be deleted from here.", "danger")
        return redirect("/admin/users")
    # Clean up everything that references this user first (foreign keys)
    Booking.query.filter_by(user_id=user.id).delete()
    Feedback.query.filter_by(user_id=user.id).delete()
    ChatMessage.query.filter_by(user_id=user.id).delete()
    Wishlist.query.filter_by(user_id=user.id).delete()
    Notification.query.filter_by(user_id=user.id).delete()
    name = user.name
    db.session.delete(user)
    db.session.commit()
    flash(f"User {name} has been permanently deleted.", "info")
    return redirect("/admin/users")

@app.route("/admin/promos")
@admin_required
def admin_promos():
    promos = PromoCode.query.order_by(PromoCode.created_at.desc()).all()
    return render_template("admin_promos.html", promos=promos)

@app.route("/admin/promos/add", methods=["POST"])
@admin_required
def admin_add_promo():
    code = request.form.get("code", "").strip().upper()
    discount = float(request.form.get("discount", 0))
    max_uses = int(request.form.get("max_uses", 100))
    desc = request.form.get("description", "").strip()
    expires_str = request.form.get("expires_at", "")
    expires_at = datetime.strptime(expires_str, "%Y-%m-%d") if expires_str else None
    if not code or discount <= 0 or discount > 100:
        flash("Invalid promo code data.", "danger")
        return redirect("/admin/promos")
    if PromoCode.query.filter_by(code=code).first():
        flash("Promo code already exists.", "danger")
        return redirect("/admin/promos")
    promo = PromoCode(code=code, discount_percent=discount, max_uses=max_uses,
                      description=desc, expires_at=expires_at)
    db.session.add(promo)
    db.session.commit()
    flash(f"Promo code {code} created!", "success")
    return redirect("/admin/promos")

@app.route("/admin/promos/toggle/<int:promo_id>", methods=["POST"])
@admin_required
def toggle_promo(promo_id):
    promo = db.session.get(PromoCode, promo_id)
    if promo:
        promo.is_active = not promo.is_active
        db.session.commit()
        flash(f"Promo {promo.code} {'activated' if promo.is_active else 'deactivated'}.", "info")
    return redirect("/admin/promos")


# ─────────────────────────── AI CHATBOT (Cohere - Free) ───────────────────────────

@app.route("/api/chat", methods=["POST"])
def chat_api():
    import urllib.request
    import urllib.error

    API_KEY = os.environ.get("COHERE_API_KEY", "").strip()
    if not API_KEY:
        return jsonify({"reply": "⚠️ Chatbot not configured. Please set COHERE_API_KEY in .env", "success": False})

    data = request.get_json()
    messages = data.get("messages", [])
    sess_id = data.get("session_id", "anonymous")

    system_prompt = f"""You are Luna 🌙, the friendly AI concierge for Saha Palace and Suites — Bangladesh's premier hotel chain across all 8 divisions and 64 districts.

🏨 ROOMS: Standard $100/night | Deluxe $150/night | Suite $250/night
🎁 REWARDS: 100pts=5% | 250pts=10% | 500pts=20%
🏷️ PROMOS: WELCOME10=10% | SUMMER25=25% | SUITE15=15% | STUDENT5=5%
💳 PAYMENT: Card, bKash, Nagad
ℹ️ Check-in 2PM | Check-out 12PM | Free cancellation | Extension up to 14 nights
🌏 All 8 divisions & 64 districts of Bangladesh covered.
Current date: {datetime.utcnow().strftime('%B %d, %Y')}
Be warm, helpful, use emojis 😊. Answer any question!"""

    # Build chat history for Cohere
    chat_history = []
    for msg in messages[:-1]:
        role = "USER" if msg["role"] == "user" else "CHATBOT"
        chat_history.append({"role": role, "message": msg["content"]})

    last_message = messages[-1]["content"] if messages else "Hello"

    payload = json.dumps({
        "model": "command-a-03-2025",
        "message": last_message,
        "preamble": system_prompt,
        "chat_history": chat_history,
        "max_tokens": 800,
        "temperature": 0.7
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.cohere.com/v1/chat",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
            "X-Client-Name": "SahaPalace"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            reply = result["text"]
            if "user_id" in session:
                for msg in messages[-2:]:
                    db.session.add(ChatMessage(user_id=session["user_id"], session_id=sess_id,
                                               role=msg["role"], content=msg["content"]))
                db.session.commit()
            return jsonify({"reply": reply, "success": True})
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8")
        print(f"Cohere error {e.code}: {err}")
        if e.code == 429:
            return jsonify({"reply": "⏳ Busy! Try again in a moment 🙏", "success": True})
        return jsonify({"reply": "😔 Something went wrong. Please try again!", "success": True})
    except Exception as e:
        print(f"Chat error: {e}")
        return jsonify({"reply": "😔 Connection issue. Please try again! 🙏", "success": True})


# ─────────────────────────── API ENDPOINTS ───────────────────────────

@app.route("/api/districts/<division>")
def get_districts(division):
    return jsonify(DIVISIONS_DISTRICTS.get(division, []))

@app.route("/api/user_stats")
@login_required
def user_stats():
    user = db.session.get(User, session["user_id"])
    total = Booking.query.filter_by(user_id=user.id).count()
    spent = db.session.query(db.func.sum(Booking.price_paid)).filter_by(user_id=user.id).scalar() or 0
    return jsonify({"points": user.points, "total_bookings": total, "total_spent": float(spent),
                    "discount": get_discount(user.points), "name": user.name})

@app.route("/api/availability/<path:room_key>")
@login_required
def check_availability(room_key):
    avail = get_available(room_key)
    total = ROOM_DATA.get(room_key, {}).get("total_per_district", 0)
    return jsonify({"available": avail, "total": total, "room_key": room_key})

# Mark booking as completed (admin or auto)
@app.route("/admin/complete_booking/<int:booking_id>", methods=["POST"])
@admin_required
def complete_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if booking and booking.status == "confirmed":
        booking.status = "completed"
        db.session.commit()
        flash("Booking marked as completed.", "success")
    return redirect("/admin")

app.jinja_env.globals['now'] = datetime.utcnow

if __name__ == "__main__":
    _debug_mode = os.environ.get("FLASK_DEBUG", "0").strip() in ("1", "true", "True")
    app.run(debug=_debug_mode, port=5000)