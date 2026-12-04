import { ClaimSubmission } from '../../models/claim';
import { States } from '../../models/value';

/**
 * Abgerechnet wird, was durchgeführt oder verschoben ist -- dieselbe Regel
 * prüft das Backend (claims.claimable).
 */
export function claimableState(stateId: number | null | undefined): boolean {
  return stateId === States.FINISHED || stateId === States.POSTPONED;
}

/**
 * Die Touren bzw. Kurse, zu denen der Nutzer selbst eine gültige (nicht
 * ersetzte) Abrechnung eingereicht hat -- für "Abgerechnet" in den Listen.
 */
export function claimedEventIds(list: ClaimSubmission[], kind: 'tour' | 'course'): Set<number> {
  return new Set(
    list
      .filter((s) => !s.blank && s.kind === kind && s.status === 'submitted' && s.eventId != null)
      .map((s) => s.eventId as number),
  );
}
