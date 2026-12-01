#!/bin/bash
# gaky.ludus_vpn - INSECURE plaintext credential check.
# OpenVPN (via-file) passes one arg: a temp file with username on line 1, password on line 2.
CREDS="/etc/openvpn/credentials"
username=$(head -n 1 "$1")
password=$(tail -n 1 "$1")
if grep -qxF -- "${username}:${password}" "$CREDS"; then
  exit 0
fi
exit 1
