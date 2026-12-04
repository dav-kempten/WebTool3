import { ClaimSubmission } from '../../models/claim';
import { States } from '../../models/value';
import { claimableState, claimedEventIds } from './claim-list';

function submission(change: Partial<ClaimSubmission>): ClaimSubmission {
  return {
    id: 1,
    kind: 'tour',
    blank: false,
    eventId: 10,
    reference: 'AKT-701',
    title: 'Tour',
    trainerId: 1,
    trainerName: 'Leiter Muster',
    version: 1,
    status: 'submitted',
    total: '0.00',
    confirmed: '2026-12-01T10:00:00Z',
    sha256: '',
    approved: null,
    approvedBy: '',
    paid: null,
    paidBy: '',
    ...change,
  };
}

describe('claimableState', () => {
  it('is true for "Durchgeführt" and "Verschoben" only', () => {
    expect(claimableState(States.FINISHED)).toBe(true);
    expect(claimableState(States.POSTPONED)).toBe(true);
    expect(claimableState(States.PUBLISHED)).toBe(false);
    expect(claimableState(States.CANCELED)).toBe(false);
    expect(claimableState(null)).toBe(false);
  });
});

describe('claimedEventIds', () => {
  it('keeps submitted claims of the asked kind, without blanks and superseded ones', () => {
    const ids = claimedEventIds(
      [
        submission({ eventId: 10 }),
        submission({ eventId: 11, status: 'superseded' }),
        submission({ eventId: 12, kind: 'course' }),
        submission({ eventId: null, blank: true }),
      ],
      'tour',
    );
    expect([...ids]).toEqual([10]);
  });
});
