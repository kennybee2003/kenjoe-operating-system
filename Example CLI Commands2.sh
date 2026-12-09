# 1. Register passkeys for Joe Solares Castaneda Jr., joey, and D
python kjos_boot_handshake.py register \
  --registry config/esteemer_registry.json \
  --master-priv keys/master.priv \
  --esteemer-id joe-solares-castaneda-jr \
  --display-name "Joe Solares Castaneda Jr." \
  --credential-id est-joe-pk-01 \
  --role CREATOR_ADMIN \
  --pub-file keys/joe_passkey.pub

python kjos_boot_handshake.py register \
  --registry config/esteemer_registry.json \
  --master-priv keys/master.priv \
  --master-pub keys/master.pub \
  --esteemer-id joey \
  --display-name "joey" \
  --credential-id est-joey-pk-01 \
  --role ESTEEMER \
  --pub-file keys/joey_passkey.pub

python kjos_boot_handshake.py register \
  --registry config/esteemer_registry.json \
  --master-priv keys/master.priv \
  --master-pub keys/master.pub \
  --esteemer-id D \
  --display-name "D" \
  --credential-id est-d-pk-01 \
  --role ESTEEMER \
  --pub-file keys/d_passkey.pub

# 2. Revoke a credential and automatically bump version + re-sign
python kjos_boot_handshake.py revoke \
  --registry config/esteemer_registry.json \
  --master-priv keys/master.priv \
  --master-pub keys/master.pub \
  --credential-id est-d-pk-01 \
  --reason "key_rotation"

# 3. Re-sign or verify the registry bundle
python kjos_boot_handshake.py re-sign \
  --registry config/esteemer_registry.json \
  --master-priv keys/master.priv \
  --master-pub keys/master.pub

python kjos_boot_handshake.py verify-registry \
  --registry config/esteemer_registry.json \
  --master-pub keys/master.pub