#!/usr/bin/env bash
# ============================================================================
# Install the FULL Wazuh stack (indexer + manager + dashboard) on GK-soc-1.
# Run this ON the SOC box:  ssh <user>@10.12.40.11  then  sudo bash install-wazuh-server.sh
#
# PREREQ (do this FIRST, on the Proxmox/Ludus host - the all-in-one needs >=8 GB):
#   qm list | grep -i soc-1              # note the <VMID>
#   qm set <VMID> --memory 8192          # 8 GB (12288 = 12 GB if it feels tight)
#   qm reboot <VMID>                     # or `sudo reboot` inside the VM
# and (recommended) grow the disk so the indexer has room:
#   qm resize <VMID> scsi0 +100G ; then inside: sudo growpart /dev/sda 1 && sudo resize2fs /dev/sda1
# ============================================================================
set -euo pipefail

echo "[1/4] Removing the manual apt-installed manager (avoids a conflict with the all-in-one)..."
sudo systemctl stop wazuh-manager 2>/dev/null || true
sudo apt-get remove --purge -y wazuh-manager 2>/dev/null || true
sudo rm -rf /var/ossec
sudo rm -f /etc/apt/sources.list.d/wazuh.list

echo "[2/4] Downloading the Wazuh 4.14 installation assistant..."
cd /root 2>/dev/null || cd /tmp
curl -sO https://packages.wazuh.com/4.14/wazuh-install.sh

echo "[3/4] Running the all-in-one install (indexer + manager + dashboard + certs)..."
echo "      This takes ~5-15 min."
sudo bash ./wazuh-install.sh -a -o        # -a = all-in-one, -o = overwrite any prior install

echo "[4/4] Admin credentials for the dashboard:"
sudo tar -O -xf wazuh-install-files.tar wazuh-install-files/wazuh-passwords.txt \
  | grep -P "'admin'|indexer_username|api_username" -A1 || \
  echo "   (run: sudo tar -O -xf wazuh-install-files.tar wazuh-install-files/wazuh-passwords.txt)"

echo
echo "================================================================"
echo " Wazuh dashboard:  https://10.12.40.11    (login: admin / <password above>)"
echo " Manager listens:  1514 (agent comms)  1515 (enrollment/authd)"
echo " Your existing ELK still receives alerts.json as wazuh.alerts (elastic_agent)."
echo "================================================================"
