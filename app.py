import os
import time
import urllib.request
import urllib.parse
import psutil
from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

# --- Database Configuration ---
db_url = os.environ.get('DATABASE_URL', 'sqlite:///cloudvitals.db')
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'cloudvitals_key_2026')

db = SQLAlchemy(app)

# --- Central Telegram Bot Token (Same for all users) ---
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
DEFAULT_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')
ALERT_THRESHOLD = 85.0
last_alert_time = 0

# --- User Database Model ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), nullable=False)
    telegram_chat_id = db.Column(db.String(50), nullable=True)

with app.app_context():
    db.create_all()

# --- Helper: Get Live System Vitals ---
def fetch_system_vitals():
    cpu = round(psutil.cpu_percent(interval=0.2), 1)
    ram = round(psutil.virtual_memory().percent, 1)
    disk = round(psutil.disk_usage('/').percent, 1)
    
    uptime_sec = int(time.time() - psutil.boot_time())
    hours, remainder = divmod(uptime_sec, 3600)
    minutes, _ = divmod(remainder, 60)
    uptime_str = f"{hours}h {minutes}m"
    
    return {"cpu": cpu, "ram": ram, "disk": disk, "uptime": uptime_str}

# --- Helper: Send Telegram Alert to Specific User ---
def send_telegram_message(text, chat_id=None):
    target_id = chat_id or DEFAULT_CHAT_ID
    if not TELEGRAM_BOT_TOKEN or not target_id:
        print("Telegram Token or Chat ID missing.")
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": target_id, "text": text}).encode()
        urllib.request.urlopen(url, data=data, timeout=4)
        return True
    except Exception as e:
        print("Telegram Error:", e)
        return False

# --- Routes ---
@app.route('/')
def home():
    return render_template('homepage.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        pwd = request.form.get('password', '').strip()
        chat_id = request.form.get('telegram_chat_id', '').strip()

        existing_user = User.query.filter_by(username=user).first()
        if existing_user:
            return "<h1>Error!</h1><p>Username already exists. Please choose another.</p>"

        hashed_pw = generate_password_hash(pwd)
        new_entry = User(username=user, email=email, password=hashed_pw, telegram_chat_id=chat_id)
        db.session.add(new_entry)
        db.session.commit()
        return redirect(url_for('login_page'))

    return render_template('Signup.html')

@app.route('/login', methods=['GET', 'POST'])
def login_page():
    if request.method == 'POST':
        user_input = request.form.get('username', '').strip()
        pass_input = request.form.get('password', '').strip()
        ip_input = request.form.get('server_ip', '127.0.0.1').strip()

        user_record = User.query.filter_by(username=user_input).first()

        if user_record and check_password_hash(user_record.password, pass_input):
            # लॉगिन हुए यूज़र की Chat ID को सेशन में सेव करना
            session['user_chat_id'] = user_record.telegram_chat_id
            session['username'] = user_record.username
            live_metrics = fetch_system_vitals()
            return render_template('dashboard.html', username=user_input, ip=ip_input, metrics=live_metrics)
        else:
            return "<h1>Invalid Credentials!</h1><p>Please check your username/password or Create an Account.</p>"

    return render_template('Login.html')

@app.route('/get_metrics')
def get_metrics():
    global last_alert_time
    vitals = fetch_system_vitals()
    user_chat_id = session.get('user_chat_id')
    
    if vitals["cpu"] > ALERT_THRESHOLD or vitals["ram"] > ALERT_THRESHOLD:
        if time.time() - last_alert_time > 300:
            last_alert_time = time.time()
            alert_msg = (
                f"🚨 CloudVitals 2.0 CRITICAL ALERT!\n"
                f"User: {session.get('username', 'Admin')}\n"
                f"CPU Usage: {vitals['cpu']}%\n"
                f"RAM Usage: {vitals['ram']}%\n"
                f"Disk Usage: {vitals['disk']}%"
            )
            send_telegram_message(alert_msg, chat_id=user_chat_id)

    return jsonify(vitals)

@app.route('/test_alert', methods=['POST'])
def test_alert():
    vitals = fetch_system_vitals()
    user_chat_id = session.get('user_chat_id')
    msg = (
        f"✅ CloudVitals 2.0 Live Alert for {session.get('username', 'User')}!\n"
        f"• CPU: {vitals['cpu']}%\n"
        f"• RAM: {vitals['ram']}%\n"
        f"• Disk: {vitals['disk']}%\n"
        f"• Uptime: {vitals['uptime']}"
    )
    success = send_telegram_message(msg, chat_id=user_chat_id)
    return jsonify({"status": "sent" if success else "failed"})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)