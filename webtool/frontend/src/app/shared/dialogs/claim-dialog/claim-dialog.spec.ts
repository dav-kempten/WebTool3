import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MessageService } from 'primeng/api';
import { of, throwError } from 'rxjs';
import { HttpErrorResponse } from '@angular/common/http';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../../core/services/auth.service';
import { ClaimService } from '../../../core/services/claim.service';
import {
  ClaimDefaults,
  ClaimEmission,
  ClaimInput,
  ClaimReceipt,
  ClaimResult,
  ClaimSubmission,
  emissionForServer,
  emptyEmission,
} from '../../../models/claim';
import { ClaimDialog } from './claim-dialog';

const DEFAULTS: ClaimDefaults = {
  kind: 'course',
  reference: 'GKS-701',
  title: 'Grundkurs Skitour',
  date: '14. März 2027',
  place: 'Oberstdorf',
  begin: '14.3.2027, 19.00 Uhr',
  end: '22.3.2027',
  leaders: 2,
  trainers: [
    { id: 7, name: 'Anna Alpin', level: 4, phone: '0170 1', memberId: '008-1', qualification: 'TB Skitour' },
    { id: 8, name: 'Hans Helfer', level: 2, phone: '0170 2', memberId: '008-2', qualification: 'JL' },
  ],
  trainerId: 7,
  name: 'Anna Alpin',
  phone: '0170 1',
  memberId: '008-1',
  qualification: 'TB Skitour',
  level: 4,
  days: [
    { date: '2027-03-14', hours: '2.50', kind: 'day', estimated: false },
    { date: '2027-03-21', hours: '8', kind: 'day', estimated: true },
  ],
  nights: [{ receipt: null }],
  carKm: 120,
  shuttle: false,
  participants: 6,
  invoiceDate: '2027-04-01',
  rates: {
    tour: { short: '25', long: '40' },
    course: { '2': ['9', '30', '55'], '4': ['13', '50', '85'] },
    levels: { '2': 'II (KB, FGL, WL, JL)', '4': 'IV (TB, BGF)' },
    preliminary: '10',
    nightFlat: '25',
    nightMax: '50',
    kmCar: '0.20',
    kmBike: '0.15',
    kmPassenger: '0.07',
    leitfaden: 'Leitfaden',
  },
};

const SUBMISSION: ClaimSubmission = {
  id: 3,
  kind: 'course',
  blank: false,
  eventId: 5,
  reference: 'GKS-701',
  title: 'Grundkurs Skitour',
  trainerId: 7,
  trainerName: 'Anna Alpin',
  version: 1,
  status: 'submitted',
  total: '166.50',
  confirmed: '2027-04-01T10:00:00+02:00',
  sha256: 'ab',
  approved: null,
  approvedBy: '',
  paid: null,
  paidBy: '',
  stage: 'submitted',
  query: '',
  handlerName: '',
};

const RECEIPT: ClaimReceipt = {
  id: 11,
  label: 'Hütte',
  filename: 'huette.jpg',
  pages: 1,
  size: 60_000,
  thumb: 'data:image/jpeg;base64,AA==',
};

const RESULT: ClaimResult = {
  dayAmounts: ['32.50', '85.00'],
  nightAmounts: ['25.00'],
  compensation: [],
  travel: [],
  expenses: [],
  subtotals: { compensation: '142.50', travel: '24.00', expenses: '0.00' },
  total: '166.50',
};

/**
 * Mounts the opened dialog. Rendering its template (some 20 PrimeNG fields in
 * jsdom) takes 0.5-0.9 s per test and made the suite time out now and then, so
 * only `render` draws it; the logic tests run the component on an empty
 * template, as they never look at the DOM.
 */
function setup(office = false, render = false, me = 7, kind = 'instructions', defaults = DEFAULTS) {
  const previews: ClaimInput[] = [];
  const downloads: ClaimInput[] = [];
  const codeRequests: ClaimInput[] = [];
  const confirms: string[] = [];
  const filters: unknown[] = [];
  const deleted: number[] = [];
  let confirmFails = false;
  let nextReceipt = 20;
  TestBed.configureTestingModule({
    providers: [
      MessageService,
      {
        provide: AuthService,
        useValue: { isOfficeOrAbove: signal(office), permission: signal({ permissionLevel: 1, guideId: me }) },
      },
      {
        provide: ClaimService,
        useValue: {
          defaults: () => of(structuredClone(defaults)),
          preview: (_kind: string, _id: number, input: ClaimInput) => {
            previews.push(input);
            return of(RESULT);
          },
          download: (_kind: string, _id: number, input: ClaimInput, done?: () => void) => {
            downloads.push(input);
            done?.();
          },
          submissions: (filter: unknown) => {
            filters.push(filter);
            return of([] as ClaimSubmission[]);
          },
          requestCode: (_kind: string, _id: number, input: ClaimInput) => {
            codeRequests.push(input);
            return of({ id: 3, email: 'a***@example.org', minutes: 15 });
          },
          uploadReceipt: (_file: Blob, filename: string, label: string) =>
            of({ ...RECEIPT, id: nextReceipt++, filename, label }),
          renameReceipt: (id: number, label: string) => of({ ...RECEIPT, id, label }),
          deleteReceipt: (id: number) => {
            deleted.push(id);
            return of(undefined);
          },
          confirm: (_id: number, code: string) => {
            confirms.push(code);
            return confirmFails
              ? throwError(() => new HttpErrorResponse({ status: 400, error: { code: ['Der Code stimmt nicht.'] } }))
              : of({ ...SUBMISSION, version: 2 });
          },
        },
      },
    ],
  });
  if (!render) {
    TestBed.overrideComponent(ClaimDialog, { set: { template: '', imports: [] } });
  }
  const fixture = TestBed.createComponent(ClaimDialog);
  fixture.componentRef.setInput('kind', kind);
  fixture.componentRef.setInput('eventId', 5);
  fixture.componentRef.setInput('visible', true);
  fixture.detectChanges();
  return {
    fixture,
    dialog: fixture.componentInstance,
    previews,
    downloads,
    codeRequests,
    confirms,
    failConfirm: () => (confirmFails = true),
    filters,
    deleted,
  };
}

describe('ClaimDialog', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  // The only test that draws the PrimeNG fields: 1 s alone, 4-4.7 s in the
  // full suite (parallel files, PrimeNG's first-use setup), so it gets 15 s.
  it('renders the opened dialog with the amounts per day and night and the result', { timeout: 15_000 }, () => {
    const { fixture } = setup(false, true);
    vi.advanceTimersByTime(400);
    fixture.detectChanges();
    // p-dialog may move its content to the body, so look there.
    const amounts = [...document.body.querySelectorAll('.avk-claim-amount')].map((el) => el.textContent?.trim());
    expect(amounts).toEqual(['32,50 €', '85,00 €', '25,00 €']);
    expect(document.body.querySelector('.avk-claim-sum')?.textContent).toContain('166,50 €');
  });

  it('loads the defaults when opened and previews them', () => {
    const { fixture, dialog, previews } = setup();
    vi.advanceTimersByTime(400);
    fixture.detectChanges();
    const claim = dialog.claim()!;
    expect(claim.days.map((d) => d.hours)).toEqual([2.5, 8]);
    expect(claim).toMatchObject({ carKm: 120, passengerKm: 0, travelTo: 'Oberstdorf', phone: '0170 1' });
    expect(dialog.hasEstimatedDays()).toBe(true);
    expect(previews).toHaveLength(1);
    expect(previews[0].days[1]).not.toHaveProperty('estimated');
    expect(dialog.dayAmount(0)).toBe('32,50 €');
    expect(dialog.result()?.total).toBe('166.50');
  });

  it('sends corrections and drops the estimate once hours are touched', () => {
    const { fixture, dialog, previews } = setup();
    vi.advanceTimersByTime(400);
    dialog.setDay(1, { hours: 6.5 });
    dialog.patch({ carKm: 95, passengerKm: 40 });
    // toObservable() hängt an einem Effekt; der läuft erst mit der Change Detection.
    fixture.detectChanges();
    vi.advanceTimersByTime(400);
    expect(dialog.hasEstimatedDays()).toBe(false);
    expect(previews.at(-1)).toMatchObject({ carKm: 95, passengerKm: 40 });
    expect(previews.at(-1)?.days[1].hours).toBe(6.5);
  });

  it('adds and removes days, nights and expenses', () => {
    const { dialog } = setup();
    dialog.addDay();
    dialog.addNight();
    dialog.setNight(1, 42);
    dialog.addExpense();
    dialog.setExpense(0, { label: 'Liftkarte', amount: 38 });
    dialog.removeDay(0);
    dialog.removeNight(0);
    const claim = dialog.claim()!;
    expect(claim.days.map((d) => d.date)).toEqual(['2027-03-21', '2027-03-21']);
    expect(claim.nights).toEqual([{ receipt: 42 }]);
    expect(claim.expenses).toEqual([{ label: 'Liftkarte', amount: 38 }]);
  });
  it('asks for the receipt once a night costs more than the flat rate', () => {
    const { dialog } = setup();
    dialog.addNight();
    expect(dialog.nightNeedsReceipt()).toBe(false);
    dialog.setNight(0, 25);
    expect(dialog.nightNeedsReceipt()).toBe(false);
    dialog.setNight(0, 38);
    expect(dialog.nightNeedsReceipt()).toBe(true);
  });


  it('lets only the office choose another trainer, taking over their data', () => {
    expect(setup(false).dialog.canChooseTrainer()).toBe(false);
    TestBed.resetTestingModule();
    const { dialog } = setup(true);
    expect(dialog.canChooseTrainer()).toBe(true);
    dialog.chooseTrainer(8);
    expect(dialog.claim()).toMatchObject({
      trainerId: 8, name: 'Hans Helfer', level: 2, phone: '0170 2', memberId: '008-2', qualification: 'JL',
    });
  });

  it('checks the IBAN, tidies a valid one and blocks the PDF for an invalid one', () => {
    const { dialog, downloads, previews, fixture } = setup(true);
    dialog.patch({ iban: 'DE02 1203 0000 0000 2020 52' });
    expect(dialog.ibanInvalid()).toBe(true);
    dialog.download();
    expect(downloads).toHaveLength(0);
    // Die Vorschau rechnet trotzdem, nur ohne die ungültige IBAN.
    fixture.detectChanges();
    vi.advanceTimersByTime(400);
    expect(previews.at(-1)?.iban).toBe('');

    dialog.patch({ iban: 'de02120300000000202051' });
    dialog.tidyIban();
    expect(dialog.claim()?.iban).toBe('DE02 1203 0000 0000 2020 51');
    dialog.download();
    expect(downloads).toHaveLength(1);
    expect(downloads[0].days.every((d) => !('estimated' in d))).toBe(true);
    expect(dialog.downloading()).toBe(false);
  });

  it('groups the IBAN while typing and wants it for the PDF and the code', () => {
    // Die Geschäftsstelle, die selbst die Tour geleitet hat: PDF und Einreichen.
    const { dialog, downloads, codeRequests } = setup(true);
    expect(dialog.ibanMissing()).toBe(true);
    dialog.download();
    dialog.assured.set(true);
    dialog.requestCode();
    expect(downloads).toHaveLength(0);
    expect(codeRequests).toHaveLength(0);

    dialog.setIban('de0212030000');
    expect(dialog.claim()?.iban).toBe('DE02 1203 0000');
    dialog.setIban('DE02 1203 0000 0000 2020 51');
    expect(dialog.ibanOk()).toBe(true);
    dialog.download();
    expect(downloads).toHaveLength(1);
  });

  it('submits only for oneself', () => {
    expect(setup(false, false, 7).dialog.canSubmit()).toBe(true);
    TestBed.resetTestingModule();
    const { dialog } = setup(true, false, 99);
    expect(dialog.canSubmit()).toBe(false);
    dialog.chooseTrainer(8);
    expect(dialog.canSubmit()).toBe(false);
  });

  it('asks for the assurance, then a code, then submits with it', () => {
    const { dialog, codeRequests, confirms } = setup();
    dialog.requestCode();
    expect(codeRequests).toHaveLength(0);

    dialog.setIban('DE02120300000000202051');
    dialog.assured.set(true);
    dialog.requestCode();
    expect(codeRequests).toHaveLength(1);
    expect(codeRequests[0].days.every((d) => !('estimated' in d))).toBe(true);
    expect(dialog.submitStep()).toBe('code');
    expect(dialog.codeSent()?.email).toBe('a***@example.org');

    dialog.code.set('12 34 5');
    expect(dialog.codeReady()).toBe(false);
    dialog.code.set('123 456');
    expect(dialog.codeReady()).toBe(true);
    dialog.confirmCode();
    expect(confirms).toEqual(['123456']);
    expect(dialog.submitStep()).toBe('done');
    expect(dialog.submitted()?.version).toBe(2);
  });

  it('wants receipts for receipt-bound items before a code, and sends them along', async () => {
    const { dialog, codeRequests, downloads, deleted } = setup();
    dialog.setIban('DE02120300000000202051');
    dialog.assured.set(true);
    dialog.patch({ publicTransport: 24.9 });
    expect(dialog.receiptsMissing()).toBe(true);
    dialog.requestCode();
    expect(codeRequests).toHaveLength(0);

    // Trainer erstellen kein PDF: sie bekommen es nach dem Einreichen per Mail.
    dialog.download();
    expect(downloads).toHaveLength(0);

    await dialog.addReceipts([new File(['x'], 'ticket.jpg', { type: 'image/jpeg' })] as unknown as FileList);
    expect(dialog.receipts().map((r) => r.label)).toEqual(['ticket']);
    expect(dialog.receiptsMissing()).toBe(false);
    dialog.requestCode();
    expect(codeRequests[0].receipts).toEqual([20]);

    // Ein neuer Beleg macht den Code ungültig.
    await dialog.addReceipts([new File(['x'], 'quittung.pdf', { type: 'application/pdf' })] as unknown as FileList);
    expect(dialog.submitStep()).toBe('idle');
    dialog.removeReceipt(dialog.receipts()[0]);
    expect(deleted).toEqual([20]);
    expect(dialog.receipts().map((r) => r.id)).toEqual([21]);
  });

  it('refuses other files and takes over the receipts of the submitted version', async () => {
    const { dialog } = setup(false, false, 7, 'instructions', { ...DEFAULTS, receipts: [RECEIPT] });
    expect(dialog.receipts()).toEqual([RECEIPT]);
    expect(dialog.receiptSpace().state).toBe('ok');

    await dialog.addReceipts([new File(['x'], 'bild.gif', { type: 'image/gif' })] as unknown as FileList);
    expect(dialog.receipts()).toHaveLength(1);
    expect(dialog.receiptError()).toContain('bild.gif');

    dialog.receipts.set([{ ...RECEIPT, size: 400_000 }]);
    expect(dialog.receiptSpace().state).toBe('shrink');
    dialog.receipts.set([{ ...RECEIPT, size: 900_000 }]);
    expect(dialog.receiptSpace().state).toBe('full');
  });

  it('starts a correction from the submitted version and says so', () => {
    const previous = {
      id: 3,
      version: 1,
      stage: 'working' as const,
      confirmed: '2027-04-01T10:00:00+02:00',
      paid: false,
      data: {
        trainerId: 7, name: 'Anna Alpin', iban: 'DE02 1203 0000 0000 2020 51', level: 4, carKm: 99,
        days: [{ date: '2027-03-14', hours: '3.00', kind: 'day' }], nights: [{ receipt: '38.50' }],
        publicTransport: '12.40', expenses: [{ label: 'Maut', amount: '9.60' }], note: 'erste Fassung',
      },
    };
    const { dialog } = setup(false, false, 7, 'instructions', { ...DEFAULTS, previous, receipts: [RECEIPT] });
    const claim = dialog.claim()!;
    expect(claim.carKm).toBe(99);
    expect(claim.days).toEqual([{ date: '2027-03-14', hours: 3, kind: 'day' }]);
    expect(claim.nights).toEqual([{ receipt: 38.5 }]);
    expect(claim.publicTransport).toBe(12.4);
    expect(claim.expenses).toEqual([{ label: 'Maut', amount: 9.6 }]);
    expect(claim.iban).toBe('DE02 1203 0000 0000 2020 51');
    // Das Rechnungsdatum ist das der Korrektur.
    expect(claim.invoiceDate).toBe(DEFAULTS.invoiceDate);
    expect(dialog.receipts()).toEqual([RECEIPT]);
    expect(dialog.isCorrection()).toBe(true);
    expect(dialog.stageLabel(previous)).toBe('In Bearbeitung');
  });

  it('is no correction for someone else, nor before anything was submitted', () => {
    expect(setup().dialog.isCorrection()).toBe(false);
    const previous = { id: 3, version: 1, stage: 'submitted' as const, confirmed: '', paid: false, data: {} };
    // Die Geschäftsstelle, die für jemand anderen abrechnet.
    TestBed.resetTestingModule();
    expect(setup(true, false, 99, 'instructions', { ...DEFAULTS, previous }).dialog.isCorrection()).toBe(false);
  });

  it('takes over data and receipts of a blank claim being corrected', () => {
    const blank: ClaimDefaults = {
      ...DEFAULTS,
      blank: true,
      replaceable: [{
        id: 12, version: 2, stage: 'query', confirmed: '2027-04-01T10:00:00+02:00', paid: false,
        title: 'Jugendklettern', reference: '', total: '50.00', receipts: [RECEIPT],
        data: { eventKind: 'course', eventTitle: 'Jugendklettern', eventBegin: '2027-03-01', leaders: 2, carKm: 40 },
      }],
    };
    const { dialog, fixture } = setup(false, false, 7, 'blank', blank);
    expect(dialog.isCorrection()).toBe(false);

    fixture.componentRef.setInput('visible', false);
    fixture.componentRef.setInput('correct', 12);
    fixture.componentRef.setInput('visible', true);
    fixture.detectChanges();

    const claim = dialog.claim()!;
    expect(claim.replaces).toBe(12);
    expect(claim.eventTitle).toBe('Jugendklettern');
    expect(claim.eventKind).toBe('course');
    expect(claim.leaders).toBe(2);
    expect(claim.carKm).toBe(40);
    expect(dialog.receipts()).toEqual([RECEIPT]);
    expect(dialog.isCorrection()).toBe(true);

    dialog.chooseReplaces(null);
    expect(dialog.claim()!.replaces).toBeNull();
    expect(dialog.isCorrection()).toBe(false);
  });

  it('shows a refused code and lets the trainer try again', () => {
    const { dialog, failConfirm } = setup();
    failConfirm();
    dialog.setIban('DE02120300000000202051');
    dialog.assured.set(true);
    dialog.requestCode();
    dialog.code.set('000000');
    dialog.confirmCode();
    expect(dialog.submitStep()).toBe('code');
    expect(dialog.submitError()).toBe('Der Code stimmt nicht.');
  });

  it('wants a new code once the data change after it was sent', () => {
    const { dialog } = setup();
    dialog.setIban('DE02120300000000202051');
    dialog.assured.set(true);
    dialog.requestCode();
    dialog.patch({ carKm: 10 });
    expect(dialog.submitStep()).toBe('idle');
    expect(dialog.codeSent()).toBeNull();
    expect(dialog.submitError()).toContain('neuen Code');
  });

  describe('blank form', () => {
    const BLANK: ClaimDefaults = {
      ...DEFAULTS,
      kind: 'tour',
      blank: true,
      reference: '',
      title: '',
      trainers: [DEFAULTS.trainers[0]],
      days: [],
      nights: [],
      carKm: 0,
      replaceable: [
        { id: 4, title: 'Kletterkurs', reference: '', version: 1, confirmed: '2027-04-01', total: '30.00',
          stage: 'submitted', paid: false, data: {}, receipts: [] },
      ],
    };

    it('asks for the event itself and switches the rates with its kind', () => {
      const { dialog, filters } = setup(false, false, 7, 'blank', BLANK);
      expect(dialog.isBlank()).toBe(true);
      expect(dialog.claim()).toMatchObject({ eventKind: 'tour', eventTitle: '', leaders: 1, replaces: null });
      expect(dialog.isCourse()).toBe(false);
      dialog.patch({ eventKind: 'course' });
      expect(dialog.isCourse()).toBe(true);
      expect(filters).toEqual([{ blank: true }]);

      // Gruppentermine rechnen wie Touren.
      dialog.patch({ eventKind: 'session' });
      expect(dialog.isCourse()).toBe(false);
      expect(dialog.isSession()).toBe(true);
      expect(dialog.kindText()).toContain('Gruppentermin');
    });

    it('shows the rates of the event day once the preview brings them', () => {
      const { fixture, dialog } = setup(false, false, 7, 'blank', BLANK);
      expect(dialog.bahncards()[1].label).toBe('BahnCard 25 (× 105 %)');
      // Die Vorschau nennt einen neueren Stand der Sätze.
      const service = TestBed.inject(ClaimService) as unknown as { preview: unknown };
      service.preview = () => of({ ...RESULT, rates: { ...BLANK.rates, tour: { short: '27', long: '45' }, bahncard25: '1.08' } });
      dialog.patch({ eventTitle: 'Klettertreff' });
      vi.advanceTimersByTime(400);
      fixture.detectChanges();
      expect(dialog.defaults()?.rates.tour.short).toBe('27');
      expect(dialog.bahncards()[1].label).toBe('BahnCard 25 (× 108 %)');
    });

    it('submits only with a title and a begin', () => {
      const { dialog, codeRequests } = setup(false, false, 7, 'blank', BLANK);
      dialog.setIban('DE02120300000000202051');
      dialog.assured.set(true);
      expect(dialog.blankIncomplete()).toBe(true);
      dialog.requestCode();
      expect(codeRequests).toHaveLength(0);

      dialog.patch({ eventTitle: 'Kletterkurs', eventBegin: '2027-02-01' });
      expect(dialog.blankIncomplete()).toBe(false);
      dialog.requestCode();
      expect(codeRequests[0]).toMatchObject({ eventTitle: 'Kletterkurs', eventBegin: '2027-02-01' });
    });

    it('claims the climbing school by the price list', () => {
      const CLIMBING: ClaimDefaults = {
        ...BLANK,
        kind: 'climbing',
        climbing: true,
        prices: {
          name: 'Abrechnung Kletterschule, Version 11/2026',
          items: [
            { label: 'Technikmodul 2', amount: '80.00', unit: 'flat', requirement: 'mind. JL' },
            { label: 'sonstige Kurse nach Aufwand', amount: '12.00', unit: 'hour', requirement: '' },
            { label: 'Master Class', amount: '300.00', unit: 'flat', requirement: 'mind. TB' },
          ],
        },
      };
      const { dialog, filters, codeRequests } = setup(false, false, 7, 'climbing', CLIMBING);
      expect(dialog.isBlank()).toBe(true);
      expect(dialog.isClimbing()).toBe(true);
      expect(dialog.title()).toBe('Abrechnung Kletterschule');
      expect(dialog.claim()).toMatchObject({ eventKind: 'climbing', items: [] });
      expect(filters).toEqual([{ climbing: true }]);
      expect([...dialog.requirementMarks()]).toEqual([['mind. JL', '*'], ['mind. TB', '**']]);

      dialog.setItem('Technikmodul 2', 1);
      dialog.setItem('sonstige Kurse nach Aufwand', 2.5);
      dialog.setItemNote(dialog.climbingRows()[1], 'Vorbereitung');
      expect(dialog.claim()!.items).toEqual([
        { label: 'Technikmodul 2', quantity: 1, note: '' },
        { label: 'sonstige Kurse nach Aufwand', quantity: 2.5, note: 'Vorbereitung' },
      ]);
      expect(dialog.itemAmount(CLIMBING.prices!.items[1], dialog.climbingRows()[1].entry)).toBe('30,00 €');
      // Abgewählt verschwindet der Posten wieder.
      dialog.setItem('Technikmodul 2', 0);
      expect(dialog.claim()!.items!.map((i) => i.label)).toEqual(['sonstige Kurse nach Aufwand']);
      expect(dialog.unknownItems()).toEqual([]);

      dialog.setIban('DE02120300000000202051');
      dialog.assured.set(true);
      dialog.patch({ eventBegin: null });
      expect(dialog.blankIncomplete()).toBe(true);
      dialog.patch({ eventBegin: '2027-02-01' });
      expect(dialog.blankIncomplete()).toBe(false);
      dialog.requestCode();
      expect(codeRequests[0]).toMatchObject({ eventKind: 'climbing', items: [{ label: 'sonstige Kurse nach Aufwand' }] });
    });

    it('offers earlier blank claims for a correction', () => {
      const { dialog } = setup(false, false, 7, 'blank', BLANK);
      expect(dialog.replaceOptions().map((o) => o.value)).toEqual([null, 4]);
    });
  });

  describe('emission balance', () => {
    const PROPOSED = { ...emptyEmission(), place: 'Oberstdorf', persons: 8, nights: 8 };
    const WITH_EMISSION: ClaimDefaults = { ...DEFAULTS, emission: PROPOSED, emissionFrom: null };
    const PREVIOUS = { id: 2, version: 1, stage: 'submitted' as const, confirmed: '2027-04-01T10:00:00+02:00', paid: false, data: {} };
    const FILLED: Partial<ClaimEmission> = { carsFossil: 2, kmFossil: 240, mealsVegetarian: 3, mealsMeat: 5 };

    function ready(dialog: ClaimDialog): void {
      dialog.setIban('DE02120300000000202051');
      dialog.assured.set(true);
    }

    it('locks the claim until the balance is accepted, with people and kilometres', () => {
      const { dialog, codeRequests } = setup(false, false, 7, 'instructions', WITH_EMISSION);
      expect(dialog.emission()).toMatchObject({ place: 'Oberstdorf', persons: 8, kmFossil: null });
      expect(dialog.claimLocked()).toBe(true);
      expect(dialog.emissionProblems()).toEqual(['Bitte die Kilometer der Anreise angeben (zusammen mehr als 0).']);
      dialog.acceptEmission();
      expect(dialog.emissionAccepted()).toBe(false);
      ready(dialog);
      dialog.requestCode();
      expect(codeRequests).toHaveLength(0);

      dialog.setEmission({ persons: null, ...FILLED });
      expect(dialog.emissionProblems()).toEqual(['Bitte die Anzahl der Personen angeben (mindestens 1).']);
      dialog.setEmission({ persons: 8 });
      dialog.acceptEmission();
      expect(dialog.claimLocked()).toBe(false);
      // Leere Felder sind jetzt 0.
      expect(dialog.emission()).toMatchObject({ busKm: 0, publicKm: 0, mealsVegan: 0, kmFossil: 240 });
      expect(dialog.emissionSummary()).toContain('2 PKW Benzin/Diesel 240 km');

      dialog.requestCode();
      expect(codeRequests).toHaveLength(1);
      expect(codeRequests[0].emission).toMatchObject({ kmFossil: 240, otherKm: 0, mealsMeat: 5, place: 'Oberstdorf' });
    });

    it('locks the claim again while the balance is being changed', () => {
      const { dialog } = setup(false, false, 7, 'instructions', WITH_EMISSION);
      dialog.setEmission(FILLED);
      dialog.acceptEmission();
      dialog.editEmission();
      expect(dialog.claimLocked()).toBe(true);
    });

    it('sends empty numbers as zero', () => {
      expect(emissionForServer({ ...PROPOSED, busKm: 30 })).toMatchObject({ busKm: 30, kmFossil: 0, mealsMeat: 0, nights: 8 });
    });

    it('wants kilometres with cars and cars with kilometres', () => {
      const { dialog } = setup(false, false, 7, 'instructions', WITH_EMISSION);
      dialog.setEmission({ busKm: 50, carsFossil: 2 });
      expect(dialog.emissionProblems()).toEqual(['Kilometer PKW fossil fehlen.']);
      dialog.setEmission({ kmFossil: 240, kmElectric: 30 });
      expect(dialog.emissionProblems()).toEqual(['Anzahl PKW elektrisch fehlt.']);
    });

    it('counts meals per kind, so the shares always add up to a hundred', () => {
      const { dialog } = setup(false, false, 7, 'instructions', WITH_EMISSION);
      expect(dialog.mealShares()).toBeNull();
      dialog.setEmission({ mealsVegan: 3, mealsVegetarian: 3, mealsMeat: 3 });
      const shares = dialog.mealShares()!;
      expect(shares.total).toBe(9);
      expect(shares.vegan + shares.vegetarian + shares.meat).toBeCloseTo(100);
      expect(dialog.percent(shares.vegan)).toBe('33,33');
    });

    it('drops the hut once there are no nights', () => {
      const { dialog } = setup(false, false, 7, 'instructions', WITH_EMISSION);
      dialog.setEmission({ alpineHut: true });
      expect(dialog.emission()?.alpineHut).toBe(true);
      dialog.setEmission({ nights: 0 });
      expect(dialog.emission()?.alpineHut).toBe(false);
    });

    it('counts ones own submitted balance as accepted, not that of a colleague', () => {
      const own = { ...DEFAULTS, emission: { ...PROPOSED, ...FILLED }, emissionFrom: null, previous: PREVIOUS };
      expect(setup(false, false, 7, 'instructions', own).dialog.claimLocked()).toBe(false);
      TestBed.resetTestingModule();
      const colleague = { ...own, previous: null, emissionFrom: 'Hans Helfer' };
      expect(setup(false, false, 7, 'instructions', colleague).dialog.claimLocked()).toBe(true);
    });

    it('does not lock the office making the PDF for someone else', () => {
      const { dialog } = setup(true, false, 99, 'instructions', WITH_EMISSION);
      expect(dialog.claimLocked()).toBe(false);
    });

    it('takes over the balance of a blank claim being corrected', () => {
      const blank: ClaimDefaults = {
        ...DEFAULTS, blank: true, emission: emptyEmission(),
        replaceable: [{
          ...PREVIOUS, id: 4, title: 'Kletterkurs', reference: '', total: '10.00', receipts: [],
          data: { eventTitle: 'Kletterkurs' }, emission: { ...PROPOSED, ...FILLED },
        }],
      };
      const { dialog } = setup(false, false, 7, 'blank', blank);
      expect(dialog.claimLocked()).toBe(true);
      dialog.chooseReplaces(4);
      expect(dialog.emission()).toMatchObject({ persons: 8, kmFossil: 240 });
      expect(dialog.claimLocked()).toBe(false);
    });
  });
});
