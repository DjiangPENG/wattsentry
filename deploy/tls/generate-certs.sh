#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

SAN="IP:192.168.20.141,DNS:DJP,IP:127.0.0.1,DNS:localhost"

if [[ "${FORCE:-0}" != "1" && -f ca.crt && -f server.crt && -f server.key ]]; then
  echo "证书已存在。需要重新生成请执行 FORCE=1 $0"
  exit 0
fi

openssl genrsa -out ca.key 4096
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3970 \
  -subj "/CN=WattSentry Local CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -addext "subjectKeyIdentifier=hash" \
  -out ca.crt

openssl genrsa -out server.key 2048
openssl req -new -key server.key -subj "/CN=wattsentry.local" \
  -addext "subjectAltName=$SAN" -out server.csr

cat > server.ext <<EOF
subjectAltName=$SAN
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
EOF

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 397 -sha256 -extfile server.ext

chmod 600 ca.key server.key
rm -f server.csr server.ext

openssl verify -CAfile ca.crt server.crt
openssl x509 -in server.crt -noout -subject -ext subjectAltName

echo "生成完成：$DIR/ca.crt、server.crt、server.key（私钥不要外传）"
