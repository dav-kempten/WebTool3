import { ClaimEventKind, ClaimStage, ClaimSubmission } from '../../models/claim';
import { States } from '../../models/value';

/**
 * Abgerechnet wird, was durchgeführt oder verschoben ist -- dieselbe Regel
 * prüft das Backend (claims.claimable).
 */
export function claimableState(stateId: number | null | undefined): boolean {
  return stateId === States.FINISHED || stateId === States.POSTPONED;
}

/**
 * Zu welchen Touren, Kursen bzw. Gruppenterminen der Nutzer selbst eine gültige (nicht
 * ersetzte) Abrechnung eingereicht hat, und wie weit sie ist -- für
 * "Abgerechnet" und "Rückfrage" in den Listen.
 */
export function claimStages(list: ClaimSubmission[], kind: ClaimEventKind): ReadonlyMap<number, ClaimStage> {
  return new Map(
    list
      .filter((s) => !s.blank && s.kind === kind && s.status === 'submitted' && s.eventId != null)
      .map((s) => [s.eventId as number, s.stage ?? 'submitted'] as const),
  );
}

/** Wie der Button in der Liste aussieht: noch abzurechnen, eingereicht oder mit offener Rückfrage. */
export type ClaimButton = 'open' | 'claimed' | 'query';

export function claimButton(stage: ClaimStage | undefined): ClaimButton {
  return stage === undefined ? 'open' : stage === 'query' ? 'query' : 'claimed';
}
