# Watchdog for nginx and Varnish

| Failure | Reaction |
|---|---|
| nginx or Varnish crashes | systemd restarts it after 5 s (`dropins/restart.conf`), no mail |
| nginx or Varnish does not answer for 3 minutes | restart and mail, at most 3 times per hour |
| `nginx -t` fails | no restart, mail |
| uwsgi, dramatiq, website, API, certificate, disk | mail only |

A persisting problem is mailed again every 24 hours, and once more when it is over.
Mail that cannot be sent is kept and retried every minute.

**Not covered:** if the server, its network or its mail service is down, no mail
arrives. That needs a monitor running somewhere else.

## Install

```bash
scp -r deploy/watchdog webtool:          # from the project root
ssh webtool
sudo ss -ltnp | grep -E 'nginx|varnish'  # compare with the addresses below
sudo sh watchdog/install.sh recipient@example.org
sudo nano /etc/webtool-watchdog.ini      # adjust the addresses if they differ
sudo webtool-watchdog --dry-run          # everything has to be "ok"
sudo webtool-watchdog --test-mail        # has to arrive, check the spam folder
sudo systemctl enable --now webtool-watchdog.timer
```

Defaults: nginx on `127.0.0.1:443`, Varnish on `127.0.0.1:6081`.
Installing again updates the script and units and keeps the configuration.

## Test the restart

Freezes Varnish, so the site is down for about 3 to 4 minutes:

```bash
sudo systemctl kill -s STOP varnish
journalctl -fu webtool-watchdog
```

If nothing happens: `sudo systemctl kill -s CONT varnish`.

## Everyday use

```bash
journalctl -u webtool-watchdog --since today     # what it did
sudo systemctl stop webtool-watchdog.timer       # BEFORE maintenance
sudo systemctl start webtool-watchdog.timer      # afterwards
```

Without the stop, the watchdog restarts an nginx you stopped on purpose.

## Remove

```bash
sudo systemctl disable --now webtool-watchdog.timer
sudo rm /etc/systemd/system/webtool-watchdog.* /usr/local/sbin/webtool-watchdog \
  /etc/webtool-watchdog.ini /etc/systemd/system/{nginx,varnish}.service.d/restart.conf
sudo systemctl daemon-reload
```
