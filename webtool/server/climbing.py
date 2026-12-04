# -*- coding: utf-8 -*-
"""
Abrechnung der Kletterschule, im Aufbau des Formulars "Abrechnung Kletterschule"
(Version 11/2026): ein Honorar je Kurs aus der Preisliste statt Tagen,
Übernachtungen und Fahrtkosten, dazu Sonstiges nach Beleg.

Derselbe Ablauf wie das Blanko-Formular (server/submissions.py): eingereicht
mit einem Code an die hinterlegte Adresse, Korrektur als neue Fassung, Belege
im PDF. Die Preise pflegt die Geschäftsstelle im Django-Admin (ClimbingPrices,
ein Stand je "gültig ab"); es gilt der Stand vom Tag des Kurses.
"""
import datetime
from dataclasses import dataclass, field
from decimal import Decimal

from django.template.defaultfilters import date as date_format
from rest_framework import serializers

from server import claims

KIND = 'climbing'
TITLE = 'Kletterschule'
UNIT_TEXT = {'flat': '', 'hour': '/Std.', 'day': '/Tag'}
QUANTITY_TEXT = {'flat': '', 'hour': ' Std.', 'day': ' Tage'}


@dataclass(frozen=True)
class Item:
    label: str
    amount: Decimal
    unit: str
    requirement: str = ''


@dataclass(frozen=True)
class Prices:
    name: str
    items: tuple = field(default_factory=tuple)

    def find(self, label):
        return next((item for item in self.items if item.label == label), None)


EMPTY = Prices(name='Abrechnung Kletterschule')


def prices_on(day=None):
    """Der Stand vom Tag des Kurses; vor dem ersten Stand gilt der erste."""
    from server.models import ClimbingPrices

    day = day or datetime.date.today()
    stand = ClimbingPrices.objects.filter(valid_from__lte=day).order_by('-valid_from').first() \
        or ClimbingPrices.objects.order_by('valid_from').first()
    if stand is None:
        return EMPTY
    return Prices(name=stand.name, items=tuple(
        Item(label=i.label, amount=i.amount, unit=i.unit, requirement=i.requirement) for i in stand.items.all()
    ))


def prices_for(data):
    return prices_on(claims.as_date(data.get('eventBegin')) or claims.as_date(data.get('invoiceDate')))


def prices_json(prices):
    return dict(
        name=prices.name,
        items=[dict(label=i.label, amount=str(i.amount), unit=i.unit, requirement=i.requirement)
               for i in prices.items],
    )


class ItemSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=100)
    quantity = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal('0'),
                                        max_value=Decimal('500'))
    note = serializers.CharField(max_length=200, allow_blank=True, default='')


def chosen(data):
    """Die angekreuzten bzw. ausgefüllten Posten."""
    return [i for i in data.get('items') or [] if Decimal(i.get('quantity') or 0) > 0]


def title_of(data):
    """Der Titel der Abrechnung, wie ihn Dashboard und Geschäftsstelle zeigen."""
    labels = [i['label'] for i in chosen(data)]
    return (f'{TITLE}: ' + ', '.join(labels) if labels else TITLE)[:200]


def compute(data, prices=None):
    """Die Positionen: ein Honorar je Posten, Sonstiges wie bei allen Abrechnungen."""
    prices = prices or prices_for(data)
    claim = claims.Claim(kind=KIND, level=1, rates=claims.rates_for(data))
    claim.prices = prices
    unknown = []
    for entry in chosen(data):
        item = prices.find(entry['label'])
        if item is None:
            unknown.append(entry['label'])
            continue
        quantity = Decimal(entry['quantity'])
        label = item.label + (f' ({entry["note"].strip()})' if (entry.get('note') or '').strip() else '')
        claim.compensation.append(claims.Row(
            label, claims.euro_text(item.amount) + UNIT_TEXT[item.unit],
            claims.number_text(quantity) + QUANTITY_TEXT[item.unit],
            claims.money(item.amount * quantity),
        ))
    if unknown:
        raise serializers.ValidationError({'items': [
            'Diese Posten gibt es in der Preisliste vom {} nicht: {}.'.format(
                prices.name, ', '.join(unknown))]})
    for expense in data.get('expenses', []):
        if expense.get('label') or expense.get('amount'):
            claim.expenses.append(claims.Row(expense.get('label') or 'Auslage', 'nach Beleg', '1',
                                             claims.money(expense.get('amount') or 0)))
    return claim


def source(data, claim, info, submitted=None, receipts=()):
    """Das PDF in TeX, im Aufbau des Formulars "Abrechnung Kletterschule"."""
    tex = claims.tex

    def value(text):
        if submitted is None:
            return claims.value_or_blank(text)
        return tex(text) if text not in (None, '') else '--'

    begin = claims.as_date(data.get('eventBegin'))
    address = ', '.join(line.strip() for line in (data.get('address') or '').splitlines() if line.strip())
    head = '\n'.join([
        f'\\claimPair{{Name}}{{{value(data.get("name"))}}}{{Buchungscode}}{{{value(info.get("reference"))}}}',
        f'\\claimPair{{Anschrift}}{{{value(address)}}}{{Datum Kurs}}'
        f'{{{value(date_format(begin, "j.n.Y") if begin else "")}}}',
        f'\\claimPair{{Telefon}}{{{value(data.get("phone"))}}}{{Teilnehmer}}{{{value(data.get("participants"))}}}',
        f'\\claimPair{{Mitgliedsnummer}}{{{value(data.get("memberId"))}}}{{Leiter}}{{{value(info.get("leaders"))}}}',
    ])

    # Voraussetzungen wie im Formular als Fußnoten: *, **, ...
    marks = {}
    for item in claim.prices.items:
        if item.requirement and item.requirement not in marks:
            marks[item.requirement] = '*' * (len(marks) + 1)
    rows = []
    for row in claim.compensation:
        item = next((i for i in claim.prices.items if row.label.startswith(i.label)), None)
        mark = marks.get(item.requirement, '') if item else ''
        rows.append(claims.Row(row.label + mark, row.rate, row.quantity, row.amount))

    parts = [
        f'\\claimHeader[{tex(TITLE)}]',
        '\\begin{claimHead}\n' + head + '\n\\end{claimHead}',
        claims.block('Aufwandsentschädigung / Honorar', rows, 'Summe Aufwandsentschädigung / Honorar'),
    ]
    if marks:
        parts.append('\\claimSmall{' + ' \\qquad '.join(tex(f'{m}) {text}') for text, m in marks.items()) + '}')
    parts.append(claims.block('Sonstiges (nur mit Originalbelegen)', claim.expenses, 'Summe Sonstiges'))
    if (data.get('note') or '').strip():
        parts.append(f'\\claimSmall{{Bemerkung: {tex(data["note"].strip())}}}')
    if receipts:
        listed = '; '.join(f'{n}: {r.label or r.filename or "ohne Beschreibung"}' for n, r in enumerate(receipts, 1))
        parts.append(f'\\claimSmall{{Belege im Anhang -- {tex(listed)}}}')

    account = f'IBAN: {value(data.get("iban"))}\\\\ Bank: {value(data.get("bank"))}'
    totals = (
        f'Summe Aufwandsentschädigung & {claims.amount_tex(claims.Claim.sum(claim.compensation))}\\\\'
        f'Summe Sonstiges & {claims.amount_tex(claims.Claim.sum(claim.expenses))}\\\\'
        f'\\hline\\textbf{{Ergebnis}} & \\textbf{{{claims.amount_tex(claim.total)}}}\\\\'
    )
    parts.append(f'\\claimAccount{{{account}}}{{{totals}}}')
    parts.append(f'\\claimDeclaration{{{tex(claims.DECLARATION)}}}')
    invoice = data.get('invoiceDate') or datetime.date.today()
    if submitted is None:
        parts.append(f'\\claimSignature{{{tex(date_format(invoice, "j.n.Y"))}}}')
    else:
        parts.append(f'\\claimSubmitted{{{tex(submitted)}}}')
    return '\n\n'.join(parts)


MISSING_ITEMS = {'items': ['Bitte mindestens einen Kurs ankreuzen bzw. Stunden oder Tage eintragen.']}
MISSING_DATE = {'eventBegin': ['Bitte das Datum des Kurses angeben.']}
