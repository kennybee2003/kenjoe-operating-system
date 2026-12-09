import time
import logging
import requests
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

# Configuration parameters
API_ENDPOINT = "https://api.kenjoe-multiverse.internal/v1/ledger/status"
API_KEY = "your_secure_api_key_here"
TRANSACTION_ID = "KJ-TXN-2026-001"
POLL_INTERVAL_SECONDS = 300  # Check every 5 minutes

def send_notification(title, message):
    """
    Sends an alert notification. Replace or extend this with webhook integration 
    (e.g., Slack, Discord, Twilio SMS) or SMTP email alerts.
    """
    logging.info(f"NOTIFICATION ALERT [{title}]: {message}")
    # Example webhook integration snippet:
    # requests.post("https://hooks.slack.com/services/YOUR/WEBHOOK/URL", json={"text": f"*{title}*\n{message}"})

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
                        f"Transaction {TRANSACTION_ID} has successfully cleared. Amount: {details.get('amount', 'N/A')}"
                    )
                    # Optional: Break loop once cleared if monitoring a single transaction
                    break
                elif status == "FAILED":
                    send_notification(
                        "Deposit Failed", 
                        f"Transaction {TRANSACTION_ID} failed. Reason: {details.get('reason', 'Unknown')}"
                    )
                    break
                
                last_known_status = status
            else:
                logging.debug(f"Status unchanged: {status}")
        
        time.sleep(POLL_INTERVAL_SECONDS)

if __name__ == "__main__":
    monitor_deposits()