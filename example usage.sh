# 1. Generate Ed25519 keys
python kjos_watermark.py keygen --priv keys/kjos.priv --pub keys/kjos.pub

# 2. Sign metadata, inject .kj_auth into binary, and watermark PNG
python kjos_watermark.py build-sign \
  --priv keys/kjos.priv \
  --meta build_meta.json \
  --bin-in build/kjos_init \
  --bin-out dist/kjos_init.signed \
  --png-in assets/splash.png \
  --png-out dist/splash.watermarked.png