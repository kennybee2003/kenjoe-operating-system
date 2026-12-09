import time
import logging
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

# Slack Configuration
SLACK_WEBHOOK_URL = "https://hooks.slack.com/services/T00/B00/XXXXXXXXXXXXXXXXX"

# SMTP Email Configuration
SMTP_SERVER = "smtp.mailprovider.com"
SMTP_PORT = 587
SMTP_USER = "alerts@kenjoe-multiverse.internal"
SMTP_PASSWORD = "your_email_password_here"
ALERT_RECIPIENT = "joe@kenjoe-multiverse.internal"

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
                "footer": "KenJoe OS Deposit Monitor",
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
    
    # Trigger Slack and Email concurrently
    send_slack_alert(title, message, status_color=color)
    send_email_alert(f"Deposit Alert: {title}", message)

def check_deposit_status():
    headers = {"Authorization": f"Bearer {API_KEY}"}
    params = {"tx_id": TRANSACTION_ID}
    
    try:
        response = requests.get(API_ENDPOINT, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data.get("status"), data.get("details", {})
    except requests.exceptions.RequestException as e:
        logging.error(f"API connection error during status poll: {e}")
        return None, None

def monitor_deposits():
    logging.info(f"Starting deposit monitoring for Transaction ID: {TRANSACTION_ID}")
    last_known_status = None
    
    while True:
        status, details = check_deposit_status()
        
        if status:
            if status != last_known_status:
                logging.info(f"Status update detected: {last_known_status} -> {status}")
                
                if status == "CLEARED":
                    send_notification(
                        "Deposit Cleared", 
                        f"Transaction {TRANSACTION_ID} has successfully cleared.\nAmount: {details.get('amount', 'N/A')}\nTimestamp: {datetime.now()}"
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