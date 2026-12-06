#!/bin/sh
# Run a Pretalx sync now (same as the daily timer) and print what changed.
# Usage: pretalx-sync [status|log|report [STAMP]|reports]
REPORT="/usr/bin/python3 /home/exedev/pretalx-sync/web/report.py"
export WEB_TRACK="${WEB_TRACK:-AI Plumbers}"
case "$1" in
  status) systemctl list-timers pretalx-sync.timer --no-pager; journalctl -u pretalx-sync -n 20 --no-pager -o cat; exit;;
  log) exec journalctl -u pretalx-sync -n 200 --no-pager;;
  report) shift; exec $REPORT "${@:---latest}";;
  reports) exec $REPORT --list;;
esac
sudo systemctl start pretalx-sync.service; rc=$?
journalctl -u pretalx-sync -n 25 --no-pager -o cat
if [ $rc -eq 0 ]; then echo; $REPORT --latest; fi
exit $rc
