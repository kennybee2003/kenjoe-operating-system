# 1. Start the collector writing to an append-only JSONL log
python kjos_canary_collector.py serve \
  --host 127.0.0.1 \
  --port 8443 \
  --log-file audit/canary_audit_log.jsonl \
  --pub-key keys/kjos.pub

# 2. Verify the hash chain integrity at any time
python kjos_canary_collector.py verify-log --log-file audit/canary_audit_log.jsonl