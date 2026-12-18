# 🏨 Saha Palace and Suites

### Hotel Management System

A full-featured hotel booking and management web application built with Flask and Python, covering the complete guest journey — from browsing rooms and booking, to loyalty rewards, reviews, and an admin dashboard.

---

## ✨ Features

- **User Authentication** — Registration with email OTP verification, secure login, and password recovery
- **Room Booking** — Standard, Deluxe, and Suite room types across all 8 divisions & 64 districts of Bangladesh
- **Promo Code System** — Discount codes with expiry dates and usage limits
- **Loyalty Points Program** — Earn points per booking, redeem for discounts
- **Booking Management** — View, cancel, and extend bookings
- **Verified Room Reviews** — Reviews restricted to users who actually booked that room
- **Wishlist** — Save favorite rooms for later
- **In-App Notifications** — Real-time alerts for bookings, promos, and account activity
- **PDF Invoice Generation** — Server-side PDF generation for downloadable booking invoices
- **AI Concierge Chatbot (Luna 🌙)** — Conversational assistant powered by the Cohere API, answering guest questions about rooms, pricing, and policies
- **Admin Dashboard** — User management, booking oversight, promo code administration, and analytics

---

## 🛠️ Tech Stack

| Layer      | Technology                                 |
| ---------- | ------------------------------------------- |
| Backend    | Python, Flask                              |
| Database   | SQLite (development) / PostgreSQL (production) |
| ORM        | SQLAlchemy                                 |
| Frontend   | HTML, CSS, Jinja2                          |
| Email      | Transactional email API for OTP delivery   |
| AI Chatbot | Cohere API                                 |
| Auth       | Session-based authentication with OTP verification |

---

## 🏗️ Architecture Highlights

- **Environment-based configuration** — secrets and credentials are managed entirely through environment variables, with no sensitive defaults committed to source control
- **Dual database support** — runs on SQLite for local development and seamlessly switches to PostgreSQL in production via a connection string
- **Resilient email delivery** — uses an HTTP-based transactional email provider to ensure reliable delivery across different hosting environments
- **Self-healing data migrations** — automatically applies lightweight schema migrations on startup, so the app stays compatible across versions without manual database intervention
- **Password hashing** — all credentials are hashed using industry-standard algorithms (Werkzeug/PBKDF2 & scrypt), never stored in plaintext

---

## ⚙️ Getting Started

### 1. Clone the repository

```
git clone https://github.com/hrithikcse/Saha-Palace-and-Suites
cd Saha-Palace-and-Suites
```

### 2. Install dependencies

```
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file in the project root with your own configuration values (secret key, database connection, email provider credentials, and Cohere API key).

### 4. Run the app

```
python app.py
```

Visit: `http://localhost:5000`

---

## 🏷️ Sample Promo Codes

| Code      | Discount |
| --------- | -------- |
| WELCOME10 | 10%      |
| SUMMER25  | 25%      |
| SUITE15   | 15%      |
| STUDENT5  | 5%       |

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
