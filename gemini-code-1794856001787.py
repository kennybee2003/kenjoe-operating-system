import time
import logging
import sqlite3
import smtplib
import requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

# Configure logging to write to both file and console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("deposit_monitor.log"),
        logging.StreamHandler()
    ]
)

# Configuration Parameters
API_ENDPOINT = "https://api.kenjoe-multiverse.internal/v1/ledger/status"
API_KEY = "your_secure_api_key_here"
TRANSACTION_ID = "KJ-TXN-2026-001"
POLL_INTERVAL_SECONDS = 300  # Check every 5 minutes
DB_FILE = "deposit_monitor.db"

# Slack & SMTP Configuration
SLACK_WEBHOOK_URL = "https://hooks.slack.com/services/T00/B00/XXXXXXXXXXXXXXXXX"
SMTP_SERVER = "smtp.mailprovider.com"
SMTP_PORT = 587
SMTP_USER = "alerts@kenjoe-multiverse.internal"
SMTP_PASSWORD = "your_email_password_here"
ALERT_RECIPIENT = "joe@kenjoe-multiverse.internal"

def init_db():
    """Initializes the SQLite database and creates tables if they don't exist."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deposit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id TEXT NOT NULL,
            status TEXT NOT NULL,
            amount REAL,
            currency TEXT,
            details TEXT,
            timestamp TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            level TEXT NOT NULL,
            message TEXT NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()
    logging.info("SQLite database initialized successfully.")

def log_event_to_db(transaction_id, status, amount, currency, details):
    """Persists a transaction status event into SQLite."""
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO deposit_events (transaction_id, status, amount, currency, details, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (transaction_id, status, amount, currency, str(details), datetime.now().isoformat()))
        conn.commit()
        conn.close()
    except Exception as e:
        logging.error(f"Failed to write event to SQLite: {e}")

def send_slack_alert(title, message, status_color="good"):
    """Sends a formatted alert payload to a Slack channel via Webhook."""
    if not SLACK_WEBHOOK_URL or "XXXXXXXXXXXXXXXXX" in SLACK_WEBHOOK_URL:
        logging.warning("Slack webhook URL not configured. Skipping Slack alert.")
        return

    payload = {
        "attachments": [
            {
                "fallback": f"{title}: {message}",
                "color": status_color,
                "title": title,
                "text": message,
                "footer": "KenJoe OS Deposit Monitor (SQLite Backed)",
                "ts": int(time.time())
            }
        ]
    }
    
    try:
        response = requests.post(SLACK_WEBHOOK_URL, json=payload, timeout=5)
        response.raise_for_status()
        logging.info("Slack alert successfully dispatched.")
    except requests.exceptions.RequestException as e:
        logging.error(f"Failed to send Slack alert: {e}")

def send_email_alert(subject, body):
    """Sends an email alert via SMTP."""
    if not SMTP_USER or "your_email_password" in SMTP_PASSWORD:
        logging.warning("SMTP credentials not configured. Skipping email alert.")
        return

    msg = MIMEMultipart()
    msg["From"] = SMTP_USER
    msg["To"] = ALERT_RECIPIENT
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))
    
    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_USER, ALERT_RECIPIENT, msg.as_string())
        logging.info("Email alert successfully dispatched.")
    except Exception as e:
        logging.error(f"Failed to send email alert: {e}")

def send_notification(title, message, is_error=False):
    """Dispatches notifications across all configured channels."""
    logging.info(f"NOTIFICATION [{title}]: {message}")
    color = "danger" if is_error else "good"
    send_slack_alert(title, message, status_color=color)
    send_email_alert(f"Deposit Alert: {title}", message)

def check_deposit_status():
    headers = {"Authorization": f"Bearer {API_KEY}"}
    params = {"tx_id": TRANSACTION_ID}
    
    try:
        response = requests.get(API_ENDPOINT, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data.get("status"), data.get("amount", 0.0), data.get("currency", "USD"), data.get("details", {})
    except requests.exceptions.RequestException as e:
        logging.error(f"API connection error during status poll: {e}")
        return None, None, None, None

def monitor_deposits():
    init_db()
    logging.info(f"Starting deposit monitoring for Transaction ID: {TRANSACTION_ID}")
    last_known_status = None
    
    while True:
        status, amount, currency, details = check_deposit_status()
        
        if status:
            # Store every poll observation in SQLite for historical audit
            log_event_to_db(TRANSACTION_ID, status, amount, currency, details)
            
            if status != last_known_status:
                logging.info(f"Status update detected: {last_known_status} -> {status}")
                
                if status == "CLEARED":
                    send_notification(
                        "Deposit Cleared", 
                        f"Transaction {TRANSACTION_ID} has successfully cleared.\nAmount: {amount} {currency}\nTimestamp: {datetime.now()}"
                    )
                    break
                elif status == "FAILED":
                    send_notification(
                        "Deposit Failed", 
                        f"Transaction {TRANSACTION_ID} failed.\nReason: {details.get('reason', 'Unknown')}",
                        is_error=True
                    )
                    break
                
                last_known_status = status
            else:
                logging.debug(f"Status unchanged: {status}")
        
        time.sleep(POLL_INTERVAL_SECONDS)

if __name__ == "__main__":
    monitor_deposits()