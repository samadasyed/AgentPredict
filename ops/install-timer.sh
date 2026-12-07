#!/usr/bin/env bash
# Install and start the refresh, price and publish timers for the current user
# (no root needed).
# Undo with ops/uninstall-timer.sh.
set -eu
units="$(cd "$(dirname "${BASH_SOURCE[0]}")/systemd" && pwd)"
systemctl --user link "$units/agentpredict-refresh.service"
systemctl --user enable --now "$units/agentpredict-refresh.timer"
systemctl --user link "$units/agentpredict-prices.service"
systemctl --user enable --now "$units/agentpredict-prices.timer"
systemctl --user link "$units/agentpredict-publish.service"
systemctl --user enable --now "$units/agentpredict-publish.timer"
systemctl --user list-timers 'agentpredict-*' --no-pager
