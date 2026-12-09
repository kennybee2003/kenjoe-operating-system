# Verify a watermarked PNG asset against a known signed auth-blob SHA-256 digest
python kjos_lsb_verify.py \
  dist/splash.watermarked.png \
  9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08 \
  256