#!/usr/bin/env bash
# Test certificates for spec 20, T1–T9 (openssl, own CA). Usage: tests/gen-certs.sh <out-dir>
# Generated on every run (never commit them): fixed files would expire and break T1 within weeks.
set -euo pipefail

OUT=${1:?usage: gen-certs.sh <out-dir>}
DOMAIN=${DOMAIN:-cert-check.test}
mkdir -p "$OUT/newcerts"
cd "$OUT"
rm -f index.txt index.txt.* serial serial.* ./*.crt ./*.key ./*.csr newcerts/*
: > index.txt
echo 1000 > serial

# GNU date (Linux/WSL) or BSD date (macOS) -> openssl generalized time
ts() {
  if date -u -d "now" >/dev/null 2>&1; then date -u -d "$1 days" +%Y%m%d%H%M%SZ
  else date -u -v"${1}d" +%Y%m%d%H%M%SZ; fi
}

cat > ca.cnf <<EOF
[ ca ]
default_ca = CA_default
[ CA_default ]
dir = .
database = ./index.txt
new_certs_dir = ./newcerts
serial = ./serial
certificate = ./ca.crt
private_key = ./ca.key
default_md = sha256
policy = policy_any
unique_subject = no
copy_extensions = none
[ policy_any ]
commonName = supplied
EOF

openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 \
  -subj "/CN=cluster-radar-test-ca" -keyout ca.key -out ca.crt \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null

# sign <name> <san> <start-offset-days> <end-offset-days>
sign() {
  local name=$1 san=$2 start=$3 end=$4
  printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:%s\n' "$san" > "$name.ext"
  openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$san" -keyout "$name.key" -out "$name.csr" 2>/dev/null
  openssl ca -batch -config ca.cnf -notext -in "$name.csr" -out "$name.crt" -extfile "$name.ext" \
    -startdate "$(ts "$start")" -enddate "$(ts "$end")" 2>/dev/null
  rm -f "$name.csr" "$name.ext"
}

# days_left is rounded down, so 90 -> 89, 20 -> 19, 5 -> 4 days: still inside the expected band.
sign t1 "t1.$DOMAIN"     -1  90   # T1 valid 90 days        -> all pass
sign t2 "t2.$DOMAIN"     -1  20   # T2 20 days              -> CC2 warn
sign t3 "t3.$DOMAIN"     -1   5   # T3 5 days               -> CC2 fail
sign t4 "t4.$DOMAIN"   -100 -10   # T4 expired              -> CC2 fail
sign t5 "other.$DOMAIN"  -1  90   # T5 host not in SAN      -> CC2 fail
# T6: no Secret at all
sign t7 "t7.$DOMAIN"     -1  90   # T7 Secret OK, but the server serves "decoy" -> CC4 fail
sign decoy "t7.$DOMAIN"  -1  90   #    a different cert for the same host
sign t8 "t8.invalid"     -1  90   # T8 host does not resolve -> CC3 fail
sign t9 "t9.$DOMAIN"     -1  90   # T9 backend without endpoints (503) -> CC5 fail

rm -rf newcerts index.txt* serial* ca.cnf
echo "certificates in $OUT:" >&2
for f in t1 t2 t3 t4 t5 t7 decoy t8 t9; do
  printf '  %-6s %s  %s\n' "$f" "$(openssl x509 -in "$f.crt" -noout -enddate)" "$(openssl x509 -in "$f.crt" -noout -ext subjectAltName | tail -1 | tr -d ' ')" >&2
done
