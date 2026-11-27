import { Component, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { RouterModule } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { CardModule } from 'primeng/card';
import { ClaimService, claimError } from '../../../core/services/claim.service';
import { ClaimSubmission, submissionStatus } from '../../../models/claim';

/**
 * Eingereichte Abrechnungen für die Geschäftsstelle: standardmäßig die offenen
 * (eingereicht, noch nicht ausgezahlt), auf Wunsch alle. Hier wird "geprüft"
 * und "ausgezahlt" vermerkt; das PDF ist die eingereichte, unveränderte Fassung.
 */
@Component({
  selector: 'avk-claims-panel',
  standalone: true,
  imports: [DatePipe, RouterModule, ButtonModule, CardModule],
  templateUrl: './claims-panel.html',
  styleUrl: './claims-panel.scss',
})
export class ClaimsPanel {
  private claims = inject(ClaimService);

  readonly submissions = signal<ClaimSubmission[]>([]);
  readonly loaded = signal(false);
  readonly showAll = signal(false);
  readonly busy = signal<number | null>(null);
  readonly error = signal('');

  constructor() {
    this.load();
  }

  load(): void {
    this.claims.submissions({ open: !this.showAll() }).subscribe({
      next: (list) => {
        this.submissions.set(list);
        this.loaded.set(true);
      },
      error: () => {
        this.submissions.set([]);
        this.loaded.set(true);
      },
    });
  }

  toggleAll(): void {
    this.showAll.update((all) => !all);
    this.load();
  }

  link(submission: ClaimSubmission): unknown[] | null {
    if (submission.eventId == null) {
      return null;
    }
    return [submission.kind === 'tour' ? '/tours' : '/instructions', submission.eventId];
  }

  status(submission: ClaimSubmission): string {
    return submissionStatus(submission);
  }

  euro(value: string): string {
    return `${Number(value).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
  }

  download(submission: ClaimSubmission): void {
    this.claims.downloadSubmission(submission);
  }

  mark(submission: ClaimSubmission, marks: { approved?: boolean; paid?: boolean }): void {
    this.busy.set(submission.id);
    this.error.set('');
    this.claims.mark(submission.id, marks).subscribe({
      next: (changed) => {
        this.busy.set(null);
        // Ausgezahlte fallen aus der Liste der offenen heraus.
        if (!this.showAll() && changed.paid) {
          this.submissions.update((list) => list.filter((s) => s.id !== changed.id));
        } else {
          this.submissions.update((list) => list.map((s) => (s.id === changed.id ? changed : s)));
        }
      },
      error: (error: HttpErrorResponse) => {
        this.busy.set(null);
        this.error.set(claimError(error, 'Der Vermerk konnte nicht gespeichert werden.'));
      },
    });
  }
}
