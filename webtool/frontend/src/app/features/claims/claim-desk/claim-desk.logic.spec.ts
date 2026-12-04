import { ClaimProcess } from '../../../models/claim';
import { DEFAULT_FILTER, allowedActions, matchesFilter, seasonsOf } from './claim-desk.logic';

function row(change: Partial<ClaimProcess>): ClaimProcess {
  return {
    id: 1,
    kind: 'tour',
    blank: false,
    eventId: 10,
    reference: 'AKT-701',
    title: 'Testtour',
    eventDate: '2027-06-12',
    season: 2027,
    trainerId: 7,
    trainerName: 'Test Trainer',
    memberId: '008-00-111111',
    version: 1,
    total: '40.00',
    confirmed: '2026-12-01T10:00:00Z',
    stage: 'submitted',
    handlerId: null,
    handlerName: '',
    query: '',
    approved: null,
    approvedBy: '',
    paid: null,
    paidBy: '',
    ...change,
  };
}

describe('matchesFilter', () => {
  it('shows everything but paid by default', () => {
    expect(matchesFilter(row({ stage: 'query' }), DEFAULT_FILTER)).toBe(true);
    expect(matchesFilter(row({ stage: 'approved' }), DEFAULT_FILTER)).toBe(true);
    expect(matchesFilter(row({ stage: 'paid' }), DEFAULT_FILTER)).toBe(false);
    expect(matchesFilter(row({ stage: 'paid' }), { ...DEFAULT_FILTER, stage: 'all' })).toBe(true);
    expect(matchesFilter(row({ stage: 'working' }), { ...DEFAULT_FILTER, stage: 'query' })).toBe(false);
  });

  it('tells tours, courses and blanks apart', () => {
    const blank = row({ blank: true, kind: 'tour' });
    expect(matchesFilter(blank, { ...DEFAULT_FILTER, kind: 'tour' })).toBe(false);
    expect(matchesFilter(blank, { ...DEFAULT_FILTER, kind: 'blank' })).toBe(true);
    expect(matchesFilter(row({ kind: 'course' }), { ...DEFAULT_FILTER, kind: 'course' })).toBe(true);
    expect(matchesFilter(row({ kind: 'session' }), { ...DEFAULT_FILTER, kind: 'session' })).toBe(true);
    expect(matchesFilter(row({ kind: 'session' }), { ...DEFAULT_FILTER, kind: 'tour' })).toBe(false);
    // Die Kletterschule ist ein Blanko-Formular mit eigenem Filter.
    const climbing = row({ blank: true, kind: 'climbing' });
    expect(matchesFilter(climbing, { ...DEFAULT_FILTER, kind: 'climbing' })).toBe(true);
    expect(matchesFilter(climbing, { ...DEFAULT_FILTER, kind: 'blank' })).toBe(false);
    expect(matchesFilter(climbing, { ...DEFAULT_FILTER, kind: 'all' })).toBe(true);
  });

  it('filters by season and by text, case-insensitively', () => {
    expect(matchesFilter(row({}), { ...DEFAULT_FILTER, season: 2026 })).toBe(false);
    expect(matchesFilter(row({}), { ...DEFAULT_FILTER, text: 'akt-7' })).toBe(true);
    expect(matchesFilter(row({}), { ...DEFAULT_FILTER, text: 'trainer' })).toBe(true);
    expect(matchesFilter(row({}), { ...DEFAULT_FILTER, text: 'kletter' })).toBe(false);
  });
});

describe('seasonsOf', () => {
  it('lists each season once, newest first', () => {
    expect(seasonsOf([row({ season: 2026 }), row({ season: 2027 }), row({ season: null }), row({})])).toEqual([
      2027, 2026,
    ]);
  });
});

describe('allowedActions', () => {
  it('follows the stages', () => {
    expect(allowedActions({ stage: 'submitted', handlerId: null }, 7)).toEqual(['take', 'query', 'approve']);
    expect(allowedActions({ stage: 'working', handlerId: 7 }, 7)).toEqual(['release', 'query', 'approve']);
    expect(allowedActions({ stage: 'working', handlerId: 3 }, 7)).toEqual(['take', 'release', 'query', 'approve']);
    expect(allowedActions({ stage: 'query', handlerId: 7 }, 7)).toEqual(['unquery', 'approve']);
    expect(allowedActions({ stage: 'approved', handlerId: 7 }, 7)).toEqual(['pay', 'unapprove']);
    expect(allowedActions({ stage: 'paid', handlerId: 7 }, 7)).toEqual(['unpay']);
  });
});
