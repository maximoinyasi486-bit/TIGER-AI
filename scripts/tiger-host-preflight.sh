#!/data/data/com.termux/files/usr/bin/bash
set -u

echo "========== TIGER HOST PREFLIGHT =========="
echo "Date: $(date)"
echo "Branch: $(git -C "$HOME/projects/TIGER-AI" branch --show-current 2>/dev/null || echo unknown)"

echo
echo "===== DEVICE RESOURCES ====="
free -h
df -h "$HOME"

echo
echo "===== API HEALTH ====="
if curl -fsS --max-time 5 http://127.0.0.1:8000/health; then
  echo
  echo "API: HEALTHY"
else
  echo "API: NOT AVAILABLE"
fi

echo
echo "===== MODEL SERVER ====="
if curl -fsS --max-time 5 http://127.0.0.1:11434/health; then
  echo
  echo "MODEL SERVER: HEALTHY"
else
  echo "MODEL SERVER: NOT AVAILABLE"
fi

echo
echo "===== PROCESS CHECK ====="
pgrep -af 'uvicorn|llama-server|tiger-git-auto-sync' || true

echo
echo "===== NETWORK INTERFACES ====="
ip -brief address 2>/dev/null || ip addr 2>/dev/null | head -50

echo
echo "===== HOST SAFETY ====="
echo "API must remain bound to 127.0.0.1 until secure remote access is configured."
echo "Do not expose ports 8000 or 11434 directly to the public internet."
echo
echo "========== PREFLIGHT COMPLETE =========="
