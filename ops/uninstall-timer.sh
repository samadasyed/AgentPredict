#!/usr/bin/env bash
# Stop the timers and remove their units. Data and backups are left alone.
set -u
systemctl --user disable --now agentpredict-refresh.timer agentpredict-prices.timer agentpredict-publish.timer
systemctl --user disable agentpredict-refresh.service agentpredict-prices.service agentpredict-publish.service 2>/dev/null
systemctl --user daemon-reload
echo "timers removed"
