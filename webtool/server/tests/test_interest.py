# -*- coding: utf-8 -*-
"""Fragebogen für Interessierte: öffentlich, nur über den Link, mit Bot-Schutz (server/interest.py)."""
import datetime
import io
import time

import pytest
from dateutil.relativedelta import relativedelta
from django.core import mail
from django.core.management import call_command
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from server import interest
from server.models import InterestForm, InterestReply


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def form(db):
    return InterestForm.objects.create(
        kind='climbing-group', name='Klettergruppe für Erwachsene', recipient='leitung@example.org',
        first_meeting=timezone.make_aware(datetime.datetime(2027, 2, 4, 19)), schedule='Immer donnerstags, 19–21 Uhr',
    )


@pytest.fixture
def client():
    # Ohne Anmeldung, wie Interessierte von außen.
    return APIClient(HTTP_HOST='localhost')


def url(form, reply=False):
    return '/api/frontend/interest/{}/{}'.format(form.key, 'reply/' if reply else '')


def answer(form, **changes):
    body = {
        'ticket': interest.ticket(form.key, issued=time.time() - 60),
        'website': '',
        'firstName': 'Anna', 'lastName': 'Alpin', 'email': 'anna@example.org', 'phone': '0831 123',
        'member': 'kempten', 'previous': 'waitlist', 'since': '3-5', 'frequency': '2', 'grade': '7', 'rock': 'keen',
        'device': ['tube', 'cam'], 'deviceOther': '', 'belay': 'solid',
        'motivation': ['rock', 'group'], 'expectations': 'Nette Leute und regelmäßig raus an den Fels.',
        'consent': True, 'human': 'Achterknoten',
    }
    body.update(changes)
    return body


def test_the_form_loads_without_login(client, form):
    response = client.get(url(form))
    assert response.status_code == 200
    body = response.json()
    assert body['name'] == 'Klettergruppe für Erwachsene' and body['active'] is True
    assert {'value': '7-', 'label': '7-'} in body['options']['grade']
    assert body['human'].startswith('Mit welchem Knoten')
    assert body['ticket']
    # Den Termin gibt es erst nach dem Abschicken.
    assert 'firstMeeting' not in body and 'schedule' not in body
    assert response['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('key', ['abcdefghijklmnop', 'x' * 22])
def test_an_unknown_key_finds_nothing(client, form, key):
    assert client.get('/api/frontend/interest/{}/'.format(key)).status_code == 404


def test_a_closed_form_says_so_and_takes_nothing(client, form):
    form.active = False
    form.save()
    body = client.get(url(form)).json()
    assert body == {'name': form.name, 'kind': 'climbing-group', 'active': False}
    assert client.post(url(form, True), answer(form), format='json').status_code == 400
    assert not InterestReply.objects.exists()


def test_a_reply_is_stored_mailed_and_shows_the_first_meeting(client, form):
    response = client.post(url(form, True), answer(form), format='json')
    assert response.status_code == 201, response.json()
    assert response.json()['schedule'] == 'Immer donnerstags, 19–21 Uhr'
    assert response.json()['firstMeeting'].startswith('2027-02-04T19:00:00')

    reply = InterestReply.objects.get()
    assert (reply.first_name, reply.email, reply.mailed) == ('Anna', 'anna@example.org', True)
    assert reply.answers['grade'] == '7' and reply.answers['device'] == ['tube', 'cam']
    assert 'human' not in reply.answers and 'consent' not in reply.answers

    message = mail.outbox[0]
    assert message.to == ['leitung@example.org'] and message.reply_to == ['anna@example.org']
    assert message.from_email == 'django@dav-kempten.de'
    assert message.subject == 'Klettergruppe für Erwachsene: Anna Alpin'
    assert 'E-Mail: anna@example.org' in message.body and 'Telefon: 0831 123' in message.body
    assert 'Wohlfühlgrad im Vorstieg: 7' in message.body
    assert 'Bisherige Erwachsenen-Klettergruppe: Ich stand auf der Warteliste' in message.body
    assert 'Sicherungsgerät: Tube (ATC, Reverso …), Halbautomat mit Klemmnocke (GriGri, Neox, Pinch …)' in message.body
    assert 'Fels: Noch nicht, hätte aber Lust' in message.body
    deleted = (timezone.localtime(reply.created) + relativedelta(months=6)).strftime('%d.%m.%Y')
    assert 'Im WebTool wird diese Antwort am {} gelöscht.'.format(deleted) in message.body


def test_a_logged_in_visitor_needs_no_csrf_token(form):
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.create_user('trainer', 'trainer@example.org', 'x')
    client = APIClient(HTTP_HOST='localhost', enforce_csrf_checks=True)
    client.login(username='trainer', password='x')
    assert client.post(url(form, True), answer(form), format='json').status_code == 201


def test_a_failing_mail_keeps_the_reply(client, form, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError('kein Mailserver')
    monkeypatch.setattr('django.core.mail.EmailMessage.send', broken)
    assert client.post(url(form, True), answer(form), format='json').status_code == 201
    assert InterestReply.objects.get().mailed is False


@pytest.mark.parametrize('changes, field', [
    ({'human': 'Mastwurf'}, 'human'),
    ({'consent': False}, 'consent'),
    ({'grade': '12'}, 'grade'),
    ({'previous': 'vielleicht'}, 'previous'),
    ({'device': []}, 'device'),
    ({'device': ['other'], 'deviceOther': ' '}, 'deviceOther'),
    ({'expectations': 'kurz'}, 'expectations'),
    ({'email': 'keine-adresse'}, 'email'),
])
def test_incomplete_answers_name_the_field(client, form, changes, field):
    response = client.post(url(form, True), answer(form, **changes), format='json')
    assert response.status_code == 400 and field in response.json()
    assert not InterestReply.objects.exists()


@pytest.mark.parametrize('human', [
    'Achter', 'gesteckter Achterknoten', 'ACHTERKNOTEN', 'Gestecker Achter', '8er', '8er-Knoten', '8',
    'doppelter Achter', 'Achtr', 'Bulin', 'Bulinknoten', 'gesteckter Bulin', 'Bullin', 'Palstek', 'Bowline',
])
def test_the_knot_question_takes_the_usual_answers(human):
    assert interest.knows(human, interest.HUMAN['climbing-group'][1])


@pytest.mark.parametrize('human', ['', 'Mastwurf', 'Halbmastwurf', 'Prusik', 'keine Ahnung', 'Bulldog', 'Achse', '88'])
def test_the_knot_question_turns_down_the_rest(human):
    assert not interest.knows(human, interest.HUMAN['climbing-group'][1])


def test_the_knot_question_is_asked_on_sending(client, form):
    assert client.post(url(form, True), answer(form, human='Gestecker Achter'), format='json').status_code == 201
    response = client.post(url(form, True), answer(form, human='Mastwurf'), format='json')
    assert response.status_code == 400 and 'Gurt' in response.json()['human'][0]


def test_a_typo_does_not_use_up_the_ticket(client, form):
    body = answer(form, human='Mastwurf')
    assert client.post(url(form, True), body, format='json').status_code == 400
    body['human'] = 'Achter'
    assert client.post(url(form, True), body, format='json').status_code == 201


def test_a_ticket_goes_through_only_once(client, form):
    body = answer(form)
    assert client.post(url(form, True), body, format='json').status_code == 201
    response = client.post(url(form, True), body, format='json')
    assert response.status_code == 400 and 'schon abgeschickt' in response.json()['detail']
    assert InterestReply.objects.count() == 1


@pytest.mark.parametrize('ticket', [
    '',
    'gefälscht',
    'FORM',  # Ticket eines anderen Fragebogens
    'FAST',  # zu schnell ausgefüllt
])
def test_without_a_valid_ticket_nothing_is_taken(client, form, ticket):
    other = InterestForm.objects.create(kind='climbing-group', name='Andere')
    ticket = {
        'FORM': interest.ticket(other.key, issued=time.time() - 60),
        'FAST': interest.ticket(form.key),
    }.get(ticket, ticket)
    response = client.post(url(form, True), answer(form, ticket=ticket), format='json')
    assert response.status_code == 400
    assert not InterestReply.objects.exists() and not mail.outbox


def test_an_expired_ticket_asks_for_a_reload(client, form, monkeypatch):
    body = answer(form)
    later = time.time() + interest.MAX_AGE + 5
    monkeypatch.setattr('time.time', lambda: later)
    response = client.post(url(form, True), body, format='json')
    assert response.status_code == 400 and 'zu lange offen' in response.json()['detail']


def test_the_honeypot_pretends_success(client, form):
    response = client.post(url(form, True), answer(form, website='http://spam.example'), format='json')
    assert response.status_code == 201
    assert not InterestReply.objects.exists() and not mail.outbox


def test_one_sender_gets_ten_replies_an_hour(client, form):
    for _ in range(interest.PER_SENDER):
        assert client.post(url(form, True), answer(form), format='json').status_code == 201
    assert client.post(url(form, True), answer(form), format='json').status_code == 429
    # Jemand anderes kommt noch durch.
    other = APIClient(HTTP_HOST='localhost', HTTP_X_FORWARDED_FOR='203.0.113.9')
    assert other.post(url(form, True), answer(form), format='json').status_code == 201


def test_the_form_takes_at_most_twenty_replies_an_hour(client, form):
    for number in range(interest.PER_FORM):
        sender = APIClient(HTTP_HOST='localhost', HTTP_X_FORWARDED_FOR='203.0.113.{}'.format(number))
        assert sender.post(url(form, True), answer(form), format='json').status_code == 201
    late = APIClient(HTTP_HOST='localhost', HTTP_X_FORWARDED_FOR='198.51.100.1')
    assert late.post(url(form, True), answer(form), format='json').status_code == 429


def test_the_link_is_shown_in_the_admin(form):
    assert form.link == 'https://webtool.dav-kempten.de/mitmachen/' + form.key
    assert len(form.key) >= 20


def stored_reply(form, created):
    reply = InterestReply.objects.create(
        form=form, first_name='Alt', last_name='Eintrag', email='alt@example.org', answers={})
    InterestReply.objects.filter(pk=reply.pk).update(created=created)
    return reply


def purge(*args):
    out = io.StringIO()
    call_command('purge_interest_replies', *args, stdout=out)
    return out.getvalue().strip()


def test_replies_go_after_six_months(form):
    now = timezone.now()
    old = stored_reply(form, now - relativedelta(months=6, days=1))
    fresh = stored_reply(form, now - relativedelta(months=6) + datetime.timedelta(hours=1))

    assert purge('--dry-run') == 'would delete 1 replies'
    assert InterestReply.objects.count() == 2

    assert purge() == 'deleted 1 replies'
    assert list(InterestReply.objects.all()) == [fresh]
    assert not InterestReply.objects.filter(pk=old.pk).exists()
    # The form itself stays.
    assert InterestForm.objects.filter(pk=form.pk).exists()


def test_purging_twice_changes_nothing(form):
    stored_reply(form, timezone.now() - relativedelta(years=1))
    assert purge() == 'deleted 1 replies'
    assert purge() == 'deleted 0 replies'


def test_purge_can_pretend_another_day(form):
    stored_reply(form, timezone.now())
    assert purge('--dry-run', '--today', (timezone.localdate() + relativedelta(months=7)).isoformat()) == 'would delete 1 replies'


def support_url(form):
    return '/api/frontend/interest/{}/support/'.format(form.key)


def problem(form, **changes):
    body = {
        'ticket': interest.ticket(form.key, issued=time.time() - 60), 'website': '',
        'email': 'anna@example.org', 'message': 'Beim Abschicken kommt immer ein Fehler.',
    }
    body.update(changes)
    return body


def test_a_problem_goes_to_support_not_to_the_group(client, form, settings):
    settings.SUPPORT_RECIPIENTS = ['support@example.org']
    response = client.post(support_url(form), problem(form), format='json', HTTP_USER_AGENT='Testbrowser/1.0')
    assert response.status_code == 201, response.json()
    message = mail.outbox[0]
    assert message.to == ['support@example.org'] and message.reply_to == ['anna@example.org']
    assert message.subject == '[Webtool-Support] Fragebogen „Klettergruppe für Erwachsene“'
    assert 'Beim Abschicken kommt immer ein Fehler.' in message.body
    assert form.link in message.body and 'Testbrowser/1.0' in message.body
    assert not InterestReply.objects.exists()


def test_support_works_after_sending_and_with_a_day_old_page(client, form):
    sent = answer(form)
    assert client.post(url(form, True), sent, format='json').status_code == 201
    assert client.post(support_url(form), problem(form, ticket=sent['ticket']), format='json').status_code == 201
    old = interest.ticket(form.key, issued=time.time() - 20 * 60 * 60)
    assert client.post(support_url(form), problem(form, ticket=old), format='json').status_code == 201


@pytest.mark.parametrize('ticket', ['', 'kaputt', 'too-old', 'too-fast', 'other-form'])
def test_support_needs_a_loaded_page(client, form, ticket):
    tickets = {
        'too-old': interest.ticket(form.key, issued=time.time() - 25 * 60 * 60),
        'too-fast': interest.ticket(form.key),
        'other-form': interest.ticket('anderer-schluessel', issued=time.time() - 60),
    }
    response = client.post(support_url(form), problem(form, ticket=tickets.get(ticket, ticket)), format='json')
    assert response.status_code == 400
    assert not mail.outbox


@pytest.mark.parametrize('changes, field', [
    ({'email': 'keine-adresse'}, 'email'),
    ({'message': 'Hilfe'}, 'message'),
])
def test_support_names_the_field(client, form, changes, field):
    response = client.post(support_url(form), problem(form, **changes), format='json')
    assert response.status_code == 400 and field in response.json()


def test_support_honeypot_pretends_and_sends_nothing(client, form):
    response = client.post(support_url(form), problem(form, website='http://spam.example'), format='json')
    assert response.status_code == 201 and not mail.outbox


def test_support_takes_three_messages_an_hour(client, form):
    for _ in range(interest.SUPPORT_PER_SENDER):
        assert client.post(support_url(form), problem(form), format='json').status_code == 201
    assert client.post(support_url(form), problem(form), format='json').status_code == 429
    assert len(mail.outbox) == interest.SUPPORT_PER_SENDER


def test_a_failing_support_mail_says_so(client, form, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError('kein Mailserver')
    monkeypatch.setattr('django.core.mail.EmailMessage.send', broken)
    assert client.post(support_url(form), problem(form), format='json').status_code == 502
