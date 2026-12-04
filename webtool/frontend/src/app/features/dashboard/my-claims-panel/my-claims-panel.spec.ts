import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { ClaimService } from '../../../core/services/claim.service';
import { ClaimSubmission, MyClaims } from '../../../models/claim';
import { MyClaimsPanel } from './my-claims-panel';

const SUBMISSION: ClaimSubmission = {
  id: 3,
  kind: 'tour',
  blank: false,
  eventId: 5,
  reference: 'AKT-701',
  title: 'Testtour',
  trainerId: 7,
  trainerName: 'Anna Alpin',
  version: 1,
  status: 'submitted',
  total: '70.00',
  confirmed: '2027-04-01T10:00:00+02:00',
  sha256: 'ab',
  approved: null,
  approvedBy: '',
  paid: null,
  paidBy: '',
  stage: 'query',
  query: 'Bitte den Beleg nachreichen.',
  handlerName: 'Büro',
};

function setup(mine: MyClaims) {
  let loads = 0;
  TestBed.configureTestingModule({
    providers: [{ provide: ClaimService, useValue: { mine: () => (loads++, of(mine)) } }],
  });
  TestBed.overrideComponent(MyClaimsPanel, { set: { template: '', imports: [] } });
  const panel = TestBed.createComponent(MyClaimsPanel).componentInstance;
  return { panel, loads: () => loads };
}

describe('MyClaimsPanel', () => {
  it('lists what is still to claim and what is submitted', () => {
    const { panel } = setup({
      pending: [{ id: 9, kind: 'course', reference: 'AAK-701', title: 'Kurs', startDate: '2027-03-01', stateName: 'Durchgeführt' }],
      submitted: [SUBMISSION],
    });
    expect(panel.pending().map((p) => p.reference)).toEqual(['AAK-701']);
    expect(panel.submitted()[0].stage).toBe('query');
    expect(panel.stage(SUBMISSION).severity).toBe('warn');
    expect(panel.empty()).toBe(false);
  });

  it('opens the dialog to claim, to correct an event and to correct a blank claim', () => {
    const { panel, loads } = setup({ pending: [], submitted: [] });
    expect(panel.empty()).toBe(true);

    panel.claim({ id: 9, kind: 'course', reference: 'AAK-701', title: 'Kurs', startDate: '2027-03-01', stateName: 'Verschoben' });
    expect(panel.target()).toEqual({ kind: 'instructions', id: 9, correct: null });
    expect(panel.showDialog()).toBe(true);

    panel.correct(SUBMISSION);
    expect(panel.target()).toEqual({ kind: 'tours', id: 5, correct: null });

    panel.correct({ ...SUBMISSION, blank: true, eventId: null, id: 12 });
    expect(panel.target()).toEqual({ kind: 'blank', id: 0, correct: 12 });

    // Gruppentermine: eigene API, aber kein Link (durchgeführte zeigt das WebTool nicht mehr).
    const session = { id: 11, kind: 'session' as const, reference: 'GRE-701', title: 'Klettertreff',
      startDate: '2027-03-02', stateName: 'Durchgeführt' };
    panel.claim(session);
    expect(panel.target()).toEqual({ kind: 'sessions', id: 11, correct: null });
    expect(panel.link(session)).toBeNull();
    expect(panel.link({ id: 9, kind: 'course' })).toEqual(['/instructions', 9]);
    expect(panel.kindLabel('session')).toBe('Gruppentermin');
    panel.correct({ ...SUBMISSION, kind: 'session', eventId: 11 });
    expect(panel.target()).toEqual({ kind: 'sessions', id: 11, correct: null });

    // Kletterschule: das eigene Formular, als Korrektur.
    panel.correct({ ...SUBMISSION, kind: 'climbing', blank: true, eventId: null, id: 14 });
    expect(panel.target()).toEqual({ kind: 'climbing', id: 0, correct: 14 });

    // Tour gelöscht: nichts mehr zu korrigieren.
    expect(panel.canCorrect({ ...SUBMISSION, eventId: null })).toBe(false);

    // Nach dem Schließen frisch laden: vielleicht wurde eingereicht.
    panel.dialogVisibleChange(false);
    expect(panel.target()).toBeNull();
    expect(loads()).toBe(2);
  });

  it('lists the paid ones collapsed and remembers what is open', () => {
    localStorage.removeItem('avk-my-claims-open');
    const paid = { ...SUBMISSION, id: 8, stage: 'paid' as const, paid: '2027-05-01T10:00:00+02:00', total: '40.00' };
    const { panel } = setup({ pending: [], submitted: [], paid: [paid, { ...paid, id: 9, total: '12.50' }] });
    expect(panel.paid().map((s) => s.id)).toEqual([8, 9]);
    expect(panel.paidTotal()).toBe('52.50');
    // Nichts offen, auch wenn schon etwas ausgezahlt ist.
    expect(panel.empty()).toBe(true);
    expect(panel.open()).toEqual({ pending: true, submitted: true, paid: false });

    panel.toggle('paid');
    panel.toggle('pending');
    expect(panel.open()).toEqual({ pending: false, submitted: true, paid: true });
    expect(JSON.parse(localStorage.getItem('avk-my-claims-open')!)).toEqual({ pending: false, submitted: true, paid: true });
    localStorage.removeItem('avk-my-claims-open');
  });
});
