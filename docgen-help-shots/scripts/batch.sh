#!/bin/bash
# run shot scripts one by one; pause when the CPU is warm
cd /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/scripts
for s in "$@"; do
  while t=$(tail -1 ../srvB/heat.log | grep -o '[0-9]*C' | tr -d C); [ "${t:-0}" -ge 75 ]; do echo "warm ${t}C, waiting"; sleep 30; done
  echo "== $s ($(tail -1 ../srvB/heat.log | cut -c1-20))"; timeout 200 nice node $s 2>&1 | grep -E "^shot|MISSING|Error|rror:" | head -5
done
