#!/bin/sh
# Install or update the watchdog. Does not start it, see README.md.
#   sudo sh install.sh recipient@example.org
set -eu
cd "$(dirname "$0")"

[ "$(id -u)" = 0 ] || { echo "Please run with sudo." >&2; exit 1; }

config=/etc/webtool-watchdog.ini
if [ -e "$config" ]; then
    echo "Keeping the existing $config"
else
    case "${1:-}" in
        *[!A-Za-z0-9@._+-]*|'') echo "Usage: sudo sh install.sh recipient@example.org" >&2; exit 1 ;;
        ?*@?*.?*) ;;
        *) echo "Not an e-mail address: $1" >&2; exit 1 ;;
    esac
    umask 077
    sed "s/@RECIPIENT@/$1/" webtool-watchdog.ini.example > "$config"
fi

install -m 755 webtool_watchdog.py /usr/local/sbin/webtool-watchdog
install -m 644 webtool-watchdog.service webtool-watchdog.timer /etc/systemd/system/
for unit in nginx varnish; do
    install -d -m 755 "/etc/systemd/system/$unit.service.d"
    install -m 644 dropins/restart.conf "/etc/systemd/system/$unit.service.d/restart.conf"
done
systemctl daemon-reload

echo "Installed. Next:"
echo "  sudo webtool-watchdog --dry-run"
echo "  sudo webtool-watchdog --test-mail"
echo "  sudo systemctl enable --now webtool-watchdog.timer"
