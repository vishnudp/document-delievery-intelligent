#!/bin/bash
# Stops my server B (the model writing) when the CPU package stays at or above LIMIT °C for 3 reads in a row (45 s).
LIMIT=${LIMIT:-88}; Z=$(grep -l x86_pkg_temp /sys/class/thermal/thermal_zone*/type | head -1 | xargs dirname); hot=0; max=0
while true; do t=$(( $(cat $Z/temp) / 1000 )); [ $t -gt $max ] && max=$t
  echo "$(date +%T) ${t}C load $(cut -d' ' -f1 /proc/loadavg)" >> /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB/heat.log
  if [ $t -ge $LIMIT ]; then hot=$((hot+1)); else hot=0; fi
  if [ $hot -ge 3 ]; then kill $(cat /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB/pid) $(cat /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srv/pid) 2>/dev/null; echo "HEAT STOP at $(date +%T): ${t}C"; exit 0; fi
  [ -f /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB/heat.stop ] && { echo "guard ended, max ${max}C"; exit 0; }
  sleep 15; done
