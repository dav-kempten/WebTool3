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

/**
 * "Meine Abrechnungen" auf dem Dashboard der Trainer: was noch abzurechnen ist
 * (eigene durchgeführte oder verschobene Touren und Kurse ohne eingereichte
 * Abrechnung) und was eingereicht, aber noch nicht ausgezahlt ist -- mit Stand,
 * offener Rückfrage und "Korrigieren" (server/submissions.trainer_overview).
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
  readonly loaded = signal(false);
  readonly empty = computed(() => this.loaded() && !this.pending().length && !this.submitted().length);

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
        this.loaded.set(true);
      },
      error: () => this.loaded.set(true),
    });
  }

  claim(row: ClaimPendingEvent): void {
    this.open({ kind: claimApiKind(row.kind), id: row.id, correct: null });
  }

  /** Öffnet den Dialog mit den eingereichten Angaben und Belegen. */
  correct(s: ClaimSubmission): void {
    if (s.blank) {
      this.open({ kind: 'blank', id: 0, correct: s.id });
    } else if (s.eventId != null) {
      this.open({ kind: claimApiKind(s.kind), id: s.eventId, correct: null });
    }
  }

  /** Ohne Tour oder Kurs im WebTool (gelöscht) lässt sich nichts mehr korrigieren. */
  canCorrect(s: ClaimSubmission): boolean {
    return s.blank || s.eventId != null;
  }

  private open(target: DialogTarget): void {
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
}
