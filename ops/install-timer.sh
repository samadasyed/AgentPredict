#!/usr/bin/env bash
# Install and start the refresh timer for the current user (no root needed).
# Undo with ops/uninstall-timer.sh.
set -eu
units="$(cd "$(dirname "${BASH_SOURCE[0]}")/systemd" && pwd)"
systemctl --user link "$units/agentpredict-refresh.service"
systemctl --user enable --now "$units/agentpredict-refresh.timer"
systemctl --user list-timers agentpredict-refresh.timer --no-pager
