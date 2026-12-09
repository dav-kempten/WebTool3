import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { MessageService } from 'primeng/api';
import {
  ClaimAction,
  ClaimBulkResult,
  ClaimCodeSent,
  ClaimHistory,
  ClaimProcess,
  ClaimDefaults,
  ClaimReceipt,
  ClaimInput,
  ClaimKind,
  ClaimResult,
  ClaimSubmission,
  ClaimSubmissionFilter,
  MyClaims,
} from '../../models/claim';
import { saveDownload } from './printout.service';

/**
 * Abrechnung einer Tour oder eines Kurses: Vorbelegung holen, mit den
 * korrigierten Angaben durchrechnen lassen, als PDF laden oder einreichen
 * (`/api/frontend/<kind>/<id>/claim/`). Eingereichte Abrechnungen liegen
 * unter `/api/frontend/claims/` (server/submissions.py).
 */
@Injectable({ providedIn: 'root' })
export class ClaimService {
  private http = inject(HttpClient);
  private messages = inject(MessageService);

  defaults(kind: ClaimKind, id: number): Observable<ClaimDefaults> {
    return this.http.get<ClaimDefaults>(claimUrl(kind, id));
  }

  preview(kind: ClaimKind, id: number, input: ClaimInput): Observable<ClaimResult> {
    return this.http.post<ClaimResult>(claimUrl(kind, id), input);
  }

  /** `done` läuft, sobald der Download begonnen hat oder fehlgeschlagen ist. */
  download(kind: ClaimKind, id: number, input: ClaimInput, done?: () => void): void {
    this.http
      .post(claimUrl(kind, id), input, {
        observe: 'response',
        responseType: 'blob',
        headers: { Accept: 'application/pdf' },
      })
      .subscribe({
        next: (response) => {
          saveDownload(response, `Abrechnung-${id}.pdf`);
          done?.();
        },
        error: () => {
          this.messages.add({
            severity: 'error',
            summary: 'Abrechnung fehlgeschlagen',
            detail: 'Das PDF konnte nicht erzeugt werden. Bitte die Angaben prüfen und später noch einmal versuchen.',
            life: 10000,
          });
          done?.();
        },
      });
  }

  /** Einen Beleg hochladen: Foto (JPG, PNG) oder PDF. */
  uploadReceipt(file: Blob, filename: string, label: string): Observable<ClaimReceipt> {
    const form = new FormData();
    form.append('file', file, filename);
    form.append('label', label);
    return this.http.post<ClaimReceipt>('/api/frontend/claims/receipts/', form);
  }

  renameReceipt(id: number, label: string): Observable<ClaimReceipt> {
    return this.http.patch<ClaimReceipt>(`/api/frontend/claims/receipts/${id}/`, { label });
  }

  /** Eingereichte Belege bleiben; das Backend löscht nur, was noch keine Abrechnung verwendet. */
  deleteReceipt(id: number): Observable<void> {
    return this.http.delete<void>(`/api/frontend/claims/receipts/${id}/`);
  }

  /** Schritt 1 des Einreichens: der Code geht an die hinterlegte Adresse. */
  requestCode(kind: ClaimKind, id: number, input: ClaimInput): Observable<ClaimCodeSent> {
    return this.http.post<ClaimCodeSent>(`${claimUrl(kind, id)}submit/`, input);
  }

  /** Schritt 2: mit dem Code verbindlich einreichen. */
  confirm(submissionId: number, code: string): Observable<ClaimSubmission> {
    return this.http.post<ClaimSubmission>(`/api/frontend/claims/${submissionId}/confirm/`, { code });
  }

  submissions(filter: ClaimSubmissionFilter = {}): Observable<ClaimSubmission[]> {
    let params = new HttpParams();
    if (filter.tour != null) {
      params = params.set('tour', filter.tour);
    }
    if (filter.instruction != null) {
      params = params.set('instruction', filter.instruction);
    }
    if (filter.session != null) {
      params = params.set('session', filter.session);
    }
    if (filter.blank) {
      params = params.set('blank', 1);
    }
    if (filter.climbing) {
      params = params.set('climbing', 1);
    }
    if (filter.open) {
      params = params.set('open', 1);
    }
    if (filter.mine) {
      params = params.set('mine', 1);
    }
    return this.http.get<ClaimSubmission[]>('/api/frontend/claims/', { params });
  }

  /** Für die Karte "Meine Abrechnungen": noch abzurechnen und eingereicht, noch nicht ausgezahlt. */
  mine(): Observable<MyClaims> {
    return this.http.get<MyClaims>('/api/frontend/claims/mine/');
  }

  /** Nur die Geschäftsstelle: "geprüft" und "ausgezahlt" setzen oder zurücknehmen. */
  mark(submissionId: number, marks: { approved?: boolean; paid?: boolean }): Observable<ClaimSubmission> {
    return this.http.patch<ClaimSubmission>(`/api/frontend/claims/${submissionId}/`, marks);
  }

  // --- Reiter "Abrechnungen" der Geschäftsstelle (server/claim_office.py) ---

  processes(): Observable<ClaimProcess[]> {
    return this.http.get<ClaimProcess[]>('/api/frontend/claims/processes/');
  }

  /** Noch nicht angefasste Abrechnungen, für den Zähler am Reiter. */
  pendingCount(): Observable<{ submitted: number }> {
    return this.http.get<{ submitted: number }>('/api/frontend/claims/count/');
  }

  history(id: number): Observable<ClaimHistory> {
    return this.http.get<ClaimHistory>(`/api/frontend/claims/${id}/history/`);
  }

  act(id: number, action: ClaimAction, text = ''): Observable<ClaimProcess> {
    return this.http.post<ClaimProcess>(`/api/frontend/claims/${id}/act/`, { action, text });
  }

  bulkPaid(ids: number[]): Observable<ClaimBulkResult> {
    return this.http.post<ClaimBulkResult>('/api/frontend/claims/bulk-paid/', { ids });
  }

  /** CSV für die Buchhaltung, genau die übergebenen Vorgänge. */
  exportCsv(ids: number[]): void {
    this.http
      .post('/api/frontend/claims/export/', { ids }, { observe: 'response', responseType: 'blob' })
      .subscribe({
        next: (response) => saveDownload(response, 'Abrechnungen.csv'),
        error: () =>
          this.messages.add({
            severity: 'error',
            summary: 'Export fehlgeschlagen',
            detail: 'Die Liste konnte nicht exportiert werden.',
            life: 8000,
          }),
      });
  }

  /** Saisons, für die es eine Emissionsbilanz gibt, und die laufende; neueste zuerst. */
  emissionSeasons(): Observable<{ seasons: number[] }> {
    return this.http.get<{ seasons: number[] }>('/api/frontend/claims/emissions/');
  }

  /** Die Emissionsbilanz einer Saison als Excel-Datei (server/emissions.py). */
  downloadEmissions(season: number): void {
    this.http
      .get('/api/frontend/claims/emissions/', {
        params: { season },
        observe: 'response',
        responseType: 'blob',
      })
      .subscribe({
        next: (response) => saveDownload(response, `Emissionsbilanz_${season}.xlsx`),
        error: () =>
          this.messages.add({
            severity: 'error',
            summary: 'Download fehlgeschlagen',
            detail: 'Die Emissionsbilanz konnte nicht erstellt werden.',
            life: 8000,
          }),
      });
  }

  downloadSubmission(submission: Pick<ClaimSubmission, 'id' | 'reference' | 'version'>): void {
    this.http
      .get(`/api/frontend/claims/${submission.id}/pdf/`, { observe: 'response', responseType: 'blob' })
      .subscribe({
        next: (response) =>
          saveDownload(response, `Abrechnung_${submission.reference}_Fassung${submission.version}.pdf`),
        error: () =>
          this.messages.add({
            severity: 'error',
            summary: 'Download fehlgeschlagen',
            detail: 'Das PDF konnte nicht geladen werden.',
            life: 8000,
          }),
      });
  }
}

/** Tour oder Kurs: `/api/frontend/<kind>/<id>/claim/`; Blanko und Kletterschule haben keine Veranstaltung. */
function claimUrl(kind: ClaimKind, id: number): string {
  return kind === 'blank' || kind === 'climbing' ? `/api/frontend/claims/${kind}/` : `/api/frontend/${kind}/${id}/claim/`;
}

/** Die Meldung des Backends, sonst ein allgemeiner Satz. */
export function claimError(error: HttpErrorResponse, fallback: string): string {
  const body = error?.error;
  if (body && typeof body === 'object') {
    if (typeof body.detail === 'string') {
      return body.detail;
    }
    const messages = Object.values(body as Record<string, unknown>)
      .flatMap((value) => (Array.isArray(value) ? value : [value]))
      .filter((value): value is string => typeof value === 'string');
    if (messages.length) {
      return messages.join(' ');
    }
  }
  return fallback;
}
