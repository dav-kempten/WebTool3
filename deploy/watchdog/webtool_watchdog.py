#!/usr/bin/env python3
"""Watchdog for nginx and Varnish on the webtool server.

Started once a minute by webtool-watchdog.timer. Only the standard library is
used, so it runs with the system Python and does not depend on the venv.

Services listed under [service:*] are restarted when they stop answering.
Everything else (site, uwsgi, certificate, disk) only leads to an e-mail.

    webtool_watchdog.py              one round of checks (what the timer does)
    webtool_watchdog.py --dry-run    show the results, restart and mail nothing
    webtool_watchdog.py --test-mail  send a test message
"""
import argparse
import configparser
import json
import os
import shutil
import smtplib
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

CONFIG = '/etc/webtool-watchdog.ini'
STATE = '/var/lib/webtool-watchdog/state.json'

# Not valid HTTP on purpose: nginx and Varnish both reject it themselves, without
# asking the backend. A slow Django can therefore never look like a dead nginx.
PROBE = b'GET / HTTP/9.9\r\n\r\n'
MAX_QUEUED_MAILS = 50


def run(*command, timeout=60):
    """Run a command, return (ok, combined output)."""
    try:
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    return done.returncode == 0, done.stdout.decode('utf-8', 'replace').strip()


# --- checks: each returns None when healthy, otherwise a short reason ---------

def check_active(unit):
    ok, output = run('systemctl', 'is-active', unit)
    return None if ok else 'unit is {}'.format(output or 'unknown')


def check_answers(address, timeout):
    """Does the process behind the address answer at all?"""
    try:
        if address.startswith('unix:'):
            connection = socket.socket(socket.AF_UNIX)
            connection.settimeout(timeout)
            target = address[len('unix:'):]
        else:
            host, port = address.rsplit(':', 1)
            connection, target = None, (host.strip('[]'), int(port))
        if connection is None:
            connection = socket.create_connection(target, timeout=timeout)
        else:
            connection.connect(target)
        with connection:
            connection.sendall(PROBE)
            if connection.recv(64):
                return None
            return '{} closes the connection without an answer'.format(address)
    except OSError as error:
        return '{}: {}'.format(address, error or type(error).__name__)


def check_url(url, timeout):
    request = urllib.request.Request(url, headers={'User-Agent': 'webtool-watchdog'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1)
    except urllib.error.HTTPError as error:
        return 'HTTP {}'.format(error.code)
    except (OSError, ValueError) as error:
        return str(getattr(error, 'reason', error)) or type(error).__name__
    return None


def check_certificate(host, days, timeout):
    context = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                expires = ssl.cert_time_to_seconds(tls.getpeercert()['notAfter'])
    except ssl.SSLCertVerificationError as error:
        return 'certificate is not valid: {}'.format(error.verify_message)
    except OSError:
        return None     # nginx or the network, reported by the other checks
    left = int((expires - time.time()) // 86400)
    return 'certificate expires in {} days'.format(left) if left < days else None


def check_disk(path, percent):
    try:
        usage = shutil.disk_usage(path)
    except OSError as error:
        return str(error)
    used = 100 * usage.used / (usage.used + usage.free)
    return '{} is {:.0f} % full'.format(path, used) if used >= percent else None


# --- watchdog -----------------------------------------------------------------

class Watchdog:

    def __init__(self, config, state, now=None):
        self.config = config
        self.main = config['watchdog']
        self.now = time.time() if now is None else now
        self.timeout = self.main.getfloat('timeout')
        self.failures = self.main.getint('failures')
        self.checks = state.setdefault('checks', {})
        self.outbox = state.setdefault('outbox', [])

    def results(self):
        """Yield (name, problem, service section or None)."""
        for section in self.config.sections():
            if section.startswith('service:'):
                service = self.config[section]
                problem = (check_active(service['unit'])
                           or check_answers(service['address'], self.timeout))
                yield service['unit'], problem, service
        alert = self.config['alert']
        for unit in alert.get('units', '').split():
            yield unit, check_active(unit), None
        for url in alert.get('urls', '').split():
            yield url, check_url(url, self.timeout), None
        for host in alert.get('certificates', '').split():
            yield ('certificate ' + host,
                   check_certificate(host, alert.getint('certificate_days'), self.timeout), None)
        for path in alert.get('disks', '').split():
            yield 'disk ' + path, check_disk(path, alert.getfloat('disk_percent')), None

    def run(self):
        seen = set()
        for name, problem, service in self.results():
            seen.add(name)
            check = self.checks.setdefault(name, {'failed': 0, 'alerted': 0, 'restarts': []})
            if problem is None:
                self.healthy(name, check)
            else:
                self.failing(name, check, problem, service)
        for name in set(self.checks) - seen:    # removed from the configuration
            del self.checks[name]

    def healthy(self, name, check):
        if check['alerted']:
            print('{}: ok again'.format(name))
            self.mail('OK: ' + name, '{} is working again.'.format(name))
        check['failed'], check['alerted'] = 0, 0

    def failing(self, name, check, problem, service):
        check['failed'] += 1
        print('{}: {} ({}. failure in a row)'.format(name, problem, check['failed']))
        if check['failed'] < self.failures:
            return
        if service is not None:
            window = self.now - self.main.getfloat('restart_window_minutes') * 60
            check['restarts'] = [at for at in check['restarts'] if at > window]
            if len(check['restarts']) < self.main.getint('max_restarts'):
                if self.restart(name, check, problem, service):
                    return
        remind = self.main.getfloat('reminder_hours') * 3600
        if self.now - check['alerted'] < remind:
            return
        check['alerted'] = self.now
        text = 'Problem: {}\n'.format(problem)
        if service is not None:
            text += ('\nAutomatic restarts did not help or were not possible. '
                     'Please have a look.\n' + self.log_lines(name))
        else:
            text += '\nThe watchdog does not restart anything for this check.\n'
        self.mail('PROBLEM: ' + name, text)

    def restart(self, name, check, problem, service):
        """Restart the unit. False when its configuration is broken."""
        test = service.get('config_test', '').split()
        if test:
            ok, output = run(*test)
            if not ok:
                print('{}: not restarted, configuration test failed'.format(name))
                if self.now - check['alerted'] >= self.main.getfloat('reminder_hours') * 3600:
                    check['alerted'] = self.now
                    self.mail('PROBLEM: ' + name,
                              'Problem: {}\n\nNot restarted, because "{}" fails:\n\n{}\n'.format(
                                  problem, ' '.join(test), output))
                return True     # already reported
        logs = self.log_lines(name)     # before the restart, to show the cause
        check['restarts'].append(self.now)
        # Otherwise systemd refuses once its own start limit has been reached.
        run('systemctl', 'reset-failed', name)
        ok, output = run('systemctl', 'restart', name, timeout=200)
        after = None
        if ok:
            time.sleep(self.main.getfloat('settle_seconds'))
            after = check_active(name) or check_answers(service['address'], self.timeout)
        else:
            after = output or 'systemctl restart failed'
        count = '{} of {}'.format(len(check['restarts']), self.main.getint('max_restarts'))
        print('{}: restarted ({}), {}'.format(name, count, after or 'works again'))
        if after is None:
            check['failed'], check['alerted'] = 0, 0
        self.mail(
            '{}: {} restarted'.format('OK' if after is None else 'PROBLEM', name),
            'Problem: {}\nRestart {} within {} minutes.\nResult: {}\n{}'.format(
                problem, count, self.main.get('restart_window_minutes'),
                after or 'works again', logs))
        return True

    @staticmethod
    def log_lines(unit):
        _, output = run('journalctl', '-u', unit, '-n', '20', '--no-pager')
        return '\nLast log lines of {}:\n\n{}\n'.format(unit, output)

    # --- mail -----------------------------------------------------------------

    def mail(self, subject, text):
        stamp = time.strftime('%d.%m.%Y %H:%M:%S', time.localtime(self.now))
        self.outbox.append({'subject': '[webtool] ' + subject,
                            'text': '{}\nHost: {}\n\n{}'.format(stamp, socket.gethostname(), text)})
        del self.outbox[:-MAX_QUEUED_MAILS]

    def deliver(self):
        """Send what is queued. What fails stays queued for the next round."""
        if not self.outbox:
            return True
        try:
            with smtplib.SMTP(self.main['smtp_host'], self.main.getint('smtp_port'),
                              timeout=20) as smtp:
                while self.outbox:
                    smtp.send_message(self.message(self.outbox[0]))
                    self.outbox.pop(0)
        except (OSError, smtplib.SMTPException) as error:
            print('{} mail(s) not sent, will retry: {}'.format(len(self.outbox), error),
                  file=sys.stderr)
            return False
        return True

    def message(self, entry):
        message = EmailMessage()
        message['Subject'] = entry['subject']
        message['From'] = self.main['sender']
        message['To'] = self.main['recipient']
        message['Date'] = formatdate(localtime=True)
        message['Message-ID'] = make_msgid(domain=self.main['sender'].rsplit('@', 1)[-1])
        message.set_content(entry['text'])
        return message


def load_state(path):
    try:
        with open(path, encoding='utf-8') as handle:
            state = json.load(handle)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(state, handle, indent=1)
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description='Watchdog for nginx and Varnish')
    parser.add_argument('--config', default=CONFIG)
    parser.add_argument('--state', default=STATE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='only show the results')
    mode.add_argument('--test-mail', action='store_true', help='send a test message')
    options = parser.parse_args()

    config = configparser.ConfigParser(interpolation=None)
    with open(options.config, encoding='utf-8') as handle:
        config.read_file(handle)
    if '@' not in config['watchdog'].get('recipient', ''):
        sys.exit('No recipient in ' + options.config)

    if options.dry_run:
        bad = 0
        for name, problem, _ in Watchdog(config, {}).results():
            bad += problem is not None
            print('{:4} {}{}'.format('FAIL' if problem else 'ok', name,
                                     ': ' + problem if problem else ''))
        sys.exit(1 if bad else 0)

    if options.test_mail:
        watchdog = Watchdog(config, {})
        watchdog.mail('Test', 'The watchdog can send mail.\n')
        sys.exit(0 if watchdog.deliver() else 1)

    state = load_state(options.state)
    watchdog = Watchdog(config, state)
    try:
        watchdog.run()
    finally:
        save_state(options.state, state)    # before mailing, which may take a while
        watchdog.deliver()
        save_state(options.state, state)


if __name__ == '__main__':
    main()
