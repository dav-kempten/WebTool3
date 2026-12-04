import { ClaimAction, ClaimProcess, ClaimStage, OPEN_STAGES } from '../../../models/claim';

export type StageFilter = 'open' | 'all' | ClaimStage;
export type KindFilter = 'all' | 'tour' | 'course' | 'session' | 'climbing' | 'blank';

export interface DeskFilter {
  stage: StageFilter;
  kind: KindFilter;
  /** Saison der Veranstaltung; null = alle. */
  season: number | null;
  text: string;
}

export const DEFAULT_FILTER: DeskFilter = { stage: 'open', kind: 'all', season: null, text: '' };

export function matchesFilter(row: ClaimProcess, filter: DeskFilter): boolean {
  if (filter.stage === 'open' ? !OPEN_STAGES.includes(row.stage) : filter.stage !== 'all' && row.stage !== filter.stage) {
    return false;
  }
  // Die Kletterschule ist technisch ein Blanko-Formular, hat aber ihren eigenen Filter.
  const kindMatches =
    filter.kind === 'all' ||
    (filter.kind === 'blank' ? row.blank && row.kind !== 'climbing' : row.kind === filter.kind && (!row.blank || row.kind === 'climbing'));
  if (!kindMatches) {
    return false;
  }
  if (filter.season != null && row.season !== filter.season) {
    return false;
  }
  const text = filter.text.trim().toLowerCase();
  if (text) {
    const haystack = `${row.reference} ${row.title} ${row.trainerName} ${row.memberId}`.toLowerCase();
    return haystack.includes(text);
  }
  return true;
}

/** Die Saisons, zu denen es Abrechnungen gibt, neueste zuerst. */
export function seasonsOf(rows: ClaimProcess[]): number[] {
  return [...new Set(rows.map((r) => r.season).filter((s): s is number => s != null))].sort((a, b) => b - a);
}

/**
 * Welche Schritte im Seitenpanel angeboten werden -- dieselben Regeln wie im
 * Backend (claim_office.ACTIONS). "Übernehmen" auch, wenn jemand anderes die
 * Abrechnung gerade bearbeitet.
 */
export function allowedActions(row: Pick<ClaimProcess, 'stage' | 'handlerId'>, me: number | undefined): ClaimAction[] {
  switch (row.stage) {
    case 'submitted':
      return ['take', 'query', 'approve'];
    case 'working':
      return [...(row.handlerId === me ? [] : (['take'] as ClaimAction[])), 'release', 'query', 'approve'];
    case 'query':
      return ['unquery', 'approve'];
    case 'approved':
      return ['pay', 'unapprove'];
    case 'paid':
      return ['unpay'];
  }
}

/** Beschriftung, Symbol und Gewicht der Schritte. */
export const ACTION_BUTTONS: Record<
  Exclude<ClaimAction, 'query' | 'note'>,
  { label: string; icon: string; primary: boolean }
> = {
  take: { label: 'Übernehmen', icon: 'pi pi-user', primary: true },
  release: { label: 'Freigeben', icon: 'pi pi-user-minus', primary: false },
  unquery: { label: 'Rückfrage zurücknehmen', icon: 'pi pi-undo', primary: false },
  approve: { label: 'Geprüft', icon: 'pi pi-check', primary: true },
  unapprove: { label: 'Geprüft zurücknehmen', icon: 'pi pi-undo', primary: false },
  pay: { label: 'Ausgezahlt', icon: 'pi pi-euro', primary: true },
  unpay: { label: 'Ausgezahlt zurücknehmen', icon: 'pi pi-undo', primary: false },
};
