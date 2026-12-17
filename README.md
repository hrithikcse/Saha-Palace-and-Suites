# 🏨 Saha Palace and Suites
### Hotel Management System

A full-featured hotel booking and management web application built with Flask and Python.

---

## ✨ Features

- **User Authentication** — Register, Login, OTP Email Verification, Password Reset (Security Question)
- **Room Booking** — Standard, Deluxe, and Suite rooms across all 8 divisions & 64 districts of Bangladesh
- **Promo Code System** — Discount codes with expiry and usage limits
- **Loyalty Points** — Earn points per booking, redeem for discounts
- **Booking Management** — View, cancel, and extend bookings
- **Room Reviews** — Verified reviews (only for users who booked the room)
- **Wishlist** — Save favorite rooms
- **Smart Notifications** — In-app alert system
- **PDF Invoice** — Download invoice for each booking
- **AI Chatbot (Luna 🌙)** — Powered by Cohere API
- **Admin Panel** — Manage users, bookings, promo codes, analytics

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python, Flask |
| Database | SQLite + SQLAlchemy |
| Frontend | HTML, CSS, Jinja2 |
| Email | Flask-Mail (Gmail SMTP) |
| AI Chatbot | Cohere API |
| Auth | Session-based + OTP |

---

## ⚙️ Installation & Setup

### 1. Clone the repository
```bash
git clone https://github.com/hrithikcse/Saha-Palace-and-Suites
cd Saha-Palace-and-Suites
```

### 2. Install dependencies
```bash
pip install flask flask_sqlalchemy flask_mail python-dotenv
```

### 3. Create `.env` file
Create a `.env` file in the root directory:
```
FLASK_SECRET_KEY=your_secret_key_here
MAIL_USERNAME=your_email@gmail.com
MAIL_PASSWORD=your_gmail_app_password
COHERE_API_KEY=your_cohere_api_key
FLASK_DEBUG=0
```

### 4. Run the app
```bash
python app.py
```

Visit: `http://localhost:5000`

---

## 🔑 Default Admin Login

| Field | Value |
|-------|-------|
| Email | admin@sahapalace.com |
| Password | Contact developer |

---

## 🏷️ Default Promo Codes

| Code | Discount |
|------|---------|
| WELCOME10 | 10% |
| SUMMER25 | 25% |
| SUITE15 | 15% |
| STUDENT5 | 5% |

---

## 📁 Project Structure

```
Saha-Palace-and-Suites/
├── app.py                  # Main Flask application
├── .gitignore
├── static/
│   └── styles.css
└── templates/
    ├── base.html
    ├── home.html
    ├── booking.html
    ├── dashboard.html
    ├── admin.html
    └── ...
```

---

## 👨‍💻 Developer

**Hrithik** — Saha Palace and Suites
