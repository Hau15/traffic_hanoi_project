#!/usr/bin/env bash
# In link chia sẻ dashboard (Cloudflare Quick Tunnel). Bật tunnel trước: docker compose --profile share up -d tunnel
set -euo pipefail
for _ in $(seq 30); do
  url=$(docker logs traffic_tunnel 2>&1 | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1 || true)
  if [ -n "$url" ]; then echo "$url"; exit 0; fi
  sleep 1
done
echo "Chưa thấy link: tunnel có đang chạy không? (docker compose --profile share up -d tunnel)" >&2
exit 1
