#!/bin/sh
# Run a Pretalx sync now (same as the daily timer) and print what changed.
# Usage: pretalx-sync [status|log|report [STAMP]|reports|backup]
CODE=/home/exedev/fosdem
REPORT="/usr/bin/python3 $CODE/web/report.py"
case "$1" in
  status) systemctl list-timers pretalx-sync.timer pretalx-projects.timer --no-pager
          journalctl -u pretalx-sync -n 20 --no-pager -o cat
          DATA=$(cd "$CODE" && /usr/bin/python3 -c 'import settings; print(settings.DATA)')
          echo "last backup of $DATA: $(git -C "$DATA" log -1 --format='%cr: %s' 2>/dev/null || echo none)"
          exit;;
  log) exec journalctl -u pretalx-sync -n 200 --no-pager;;
  report) shift; exec $REPORT "${@:---latest}";;
  reports) exec $REPORT --list;;
  backup) exec /usr/bin/python3 "$CODE/backup.py";;
esac
sudo systemctl start pretalx-sync.service; rc=$?
journalctl -u pretalx-sync -n 25 --no-pager -o cat
if [ $rc -eq 0 ]; then echo; $REPORT --latest; fi
exit $rc
