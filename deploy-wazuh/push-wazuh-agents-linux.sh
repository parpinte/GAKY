#!/usr/bin/env bash
# ============================================================================
# Push the Wazuh agent to every LINUX box (apt install + enroll to the manager).
# svc_wksadmin is a WINDOWS local-admin account and cannot reach Linux, so the
# Linux boxes are done over SSH. They are AD-joined, so log in with a domain SOC
# user (sudo via GG_SOC) OR the Ludus local user.
#
# RUN FROM: your Mac or the Ludus host.  Needs sshpass:
#   brew install hudochenkov/sshpass/sshpass      # macOS
#   (or run the per-host block manually - see BOTTOM)
#
#   SSH_USER=<user> ./push-wazuh-agents-linux.sh
# ============================================================================
set -uo pipefail

MGR="10.12.40.11"
SSH_USER="${SSH_USER:-debian}"     # override: SSH_USER=srvadmin ./push...   (or a GG_SOC domain user)

# Every Linux endpoint (NOT the manager .40.11, NOT kali, NOT the ghosts server):
LINUX_HOSTS=(
  10.12.20.11  # mail
  10.12.20.12  # vpn
  10.12.20.13  # web
  10.12.20.14  # dns
  10.12.20.15  # fileserver
  10.12.30.11  # dev-1
  10.12.30.12  # dev-2
  10.12.30.13  # dev-share
  10.12.40.16  # elasticsearch (ELK)
  10.12.40.12  # suricata
  10.12.40.13  # aminer
  10.12.40.14  # grast
  10.12.40.15  # masfat
  10.12.40.17  # ltn-server
  10.12.40.18  # ltn-test
  10.12.60.13  # fin-share
)

read -rsp "SSH + sudo password for ${SSH_USER}: " PW; echo

INSTALL=$(cat <<EOS
set -e
curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/wazuh.gpg
echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" | sudo tee /etc/apt/sources.list.d/wazuh.list >/dev/null
sudo apt-get update -qq
sudo WAZUH_MANAGER='${MGR}' apt-get install -y wazuh-agent
sudo sed -i "s|<address>[^<]*</address>|<address>${MGR}</address>|" /var/ossec/etc/ossec.conf
sudo systemctl daemon-reload
sudo systemctl enable --now wazuh-agent
sudo systemctl restart wazuh-agent
systemctl is-active wazuh-agent
EOS
)

for h in "${LINUX_HOSTS[@]}"; do
  echo "== ${h} =="
  sshpass -p "$PW" ssh -o StrictHostKeyChecking=no -o ConnectTimeout=8 \
    "${SSH_USER}@${h}" "echo '$PW' | sudo -S -p '' bash -c '${INSTALL}'" \
    || echo "  FAILED ${h}"
done

echo "Done. Check the dashboard (https://10.12.40.11) - agents should show Active."

# ---------------------------------------------------------------------------
# MANUAL per-host (if you don't have sshpass): SSH to each box, then run:
#   curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/wazuh.gpg
#   echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" | sudo tee /etc/apt/sources.list.d/wazuh.list
#   sudo apt-get update
#   sudo WAZUH_MANAGER='10.12.40.11' apt-get install -y wazuh-agent
#   sudo sed -i "s|<address>[^<]*</address>|<address>10.12.40.11</address>|" /var/ossec/etc/ossec.conf
#   sudo systemctl enable --now wazuh-agent && sudo systemctl restart wazuh-agent
# ---------------------------------------------------------------------------
