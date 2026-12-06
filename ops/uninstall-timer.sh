#!/usr/bin/env bash
# Stop the refresh timer and remove its units. Data and backups are left alone.
set -u
systemctl --user disable --now agentpredict-refresh.timer
systemctl --user disable agentpredict-refresh.service 2>/dev/null
systemctl --user daemon-reload
echo "refresh timer removed"
