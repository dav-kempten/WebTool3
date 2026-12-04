import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterModule } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { CardModule } from 'primeng/card';
import { TagModule } from 'primeng/tag';
import { ClaimService } from '../../../core/services/claim.service';
import { ClaimDialog } from '../../../shared/dialogs/claim-dialog/claim-dialog';
import {
  CLAIM_KIND_LABELS,
  CLAIM_STAGES,
  ClaimEventKind,
  ClaimKind,
  ClaimPendingEvent,
  ClaimSubmission,
  claimApiKind,
  claimEventRoute,
} from '../../../models/claim';

/** Was der Dialog öffnen soll: eine Tour, einen Kurs oder die Korrektur einer Blanko-Abrechnung. */
interface DialogTarget {
  kind: ClaimKind;
  id: number;
  correct: number | null;
}

/** Die einklappbaren Abschnitte der Karte. */
export type MyClaimsSection = 'pending' | 'submitted' | 'paid';

/** Was auf- bzw. zugeklappt ist, bleibt im Browser gemerkt. */
const SECTIONS_KEY = 'avk-my-claims-open';
const SECTIONS_DEFAULT: Record<MyClaimsSection, boolean> = { pending: true, submitted: true, paid: false };

/**
 * "Meine Abrechnungen" auf dem Dashboard der Trainer: was noch abzurechnen ist
 * (eigene durchgeführte oder verschobene Touren und Kurse ohne eingereichte
 * Abrechnung), was eingereicht, aber noch nicht ausgezahlt ist -- mit Stand,
 * offener Rückfrage und "Korrigieren" -- und was schon ausgezahlt ist
 * (server/submissions.trainer_overview). Jeder Abschnitt klappt ein.
 */
@Component({
  selector: 'avk-my-claims-panel',
  standalone: true,
  imports: [DatePipe, RouterModule, ButtonModule, CardModule, TagModule, ClaimDialog],
  templateUrl: './my-claims-panel.html',
  styleUrl: './my-claims-panel.scss',
})
export class MyClaimsPanel {
  private claims = inject(ClaimService);

  readonly pending = signal<ClaimPendingEvent[]>([]);
  readonly submitted = signal<ClaimSubmission[]>([]);
  readonly paid = signal<ClaimSubmission[]>([]);
  readonly loaded = signal(false);
  /** Nichts offen: weder abzurechnen noch auf die Auszahlung wartend. */
  readonly empty = computed(() => this.loaded() && !this.pending().length && !this.submitted().length);
  readonly open = signal<Record<MyClaimsSection, boolean>>(readSections());

  readonly target = signal<DialogTarget | null>(null);
  readonly showDialog = signal(false);

  constructor() {
    this.load();
  }

  load(): void {
    this.claims.mine().subscribe({
      next: (mine) => {
        this.pending.set(mine.pending);
        this.submitted.set(mine.submitted);
        this.paid.set(mine.paid ?? []);
        this.loaded.set(true);
      },
      error: () => this.loaded.set(true),
    });
  }

  toggle(section: MyClaimsSection): void {
    this.open.update((open) => ({ ...open, [section]: !open[section] }));
    try {
      localStorage.setItem(SECTIONS_KEY, JSON.stringify(this.open()));
    } catch {
      // Ohne Speicher im Browser gilt beim nächsten Mal wieder der Standard.
    }
  }

  claim(row: ClaimPendingEvent): void {
    this.show({ kind: claimApiKind(row.kind), id: row.id, correct: null });
  }

  /** Öffnet den Dialog mit den eingereichten Angaben und Belegen. */
  correct(s: ClaimSubmission): void {
    if (s.blank) {
      this.show({ kind: s.kind === 'climbing' ? 'climbing' : 'blank', id: 0, correct: s.id });
    } else if (s.eventId != null) {
      this.show({ kind: claimApiKind(s.kind), id: s.eventId, correct: null });
    }
  }

  /** Ohne Tour oder Kurs im WebTool (gelöscht) lässt sich nichts mehr korrigieren. */
  canCorrect(s: ClaimSubmission): boolean {
    return s.blank || s.eventId != null;
  }

  private show(target: DialogTarget): void {
    this.target.set(target);
    this.showDialog.set(true);
  }

  /** Nach dem Schließen neu laden: vielleicht wurde eingereicht. */
  dialogVisibleChange(visible: boolean): void {
    this.showDialog.set(visible);
    if (!visible) {
      this.target.set(null);
      this.load();
    }
  }

  /** Durchgeführte Gruppentermine zeigt das WebTool nicht mehr an: kein Link. */
  link(row: { kind: ClaimEventKind; id: number }): unknown[] | null {
    return claimEventRoute(row.kind, row.id);
  }

  kindLabel(kind: ClaimEventKind): string {
    return CLAIM_KIND_LABELS[kind];
  }

  stage(s: ClaimSubmission): { label: string; severity: 'info' | 'warn' | 'success' | 'secondary' | 'contrast' } {
    return CLAIM_STAGES[s.stage] ?? CLAIM_STAGES.submitted;
  }

  euro(value: string): string {
    return `${Number(value).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
  }

  /** Das PDF einer eingereichten Fassung, etwa zum Nachsehen einer ausgezahlten. */
  download(s: ClaimSubmission): void {
    this.claims.downloadSubmission(s);
  }

  /** Summe der aufgeführten ausgezahlten Abrechnungen. */
  readonly paidTotal = computed(() => this.paid().reduce((sum, s) => sum + Number(s.total), 0).toFixed(2));
}

function readSections(): Record<MyClaimsSection, boolean> {
  try {
    const stored = JSON.parse(localStorage.getItem(SECTIONS_KEY) ?? 'null');
    return { ...SECTIONS_DEFAULT, ...(stored && typeof stored === 'object' ? stored : {}) };
  } catch {
    return { ...SECTIONS_DEFAULT };
  }
}
