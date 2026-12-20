import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { InterestFormPage, meetingText, toggle } from './interest-form';

const INFO = {
  name: 'Klettergruppe für Erwachsene',
  kind: 'climbing-group',
  active: true,
  human: 'Mit welchem Knoten bindest du dich zum Klettern ins Seil ein?',
  ticket: 'TICKET',
  options: {
    member: [{ value: 'kempten', label: 'Ja, Sektion Allgäu-Kempten' }],
    previous: [{ value: 'no', label: 'Keins von beidem' }],
    since: [{ value: '3-5', label: '3–5 Jahre' }],
    frequency: [{ value: '2', label: 'zwei- bis dreimal pro Woche' }],
    grade: [{ value: '7', label: '7' }],
    rock: [{ value: 'keen', label: 'Noch nicht, hätte aber Lust' }],
    device: [
      { value: 'tube', label: 'Tube' },
      { value: 'other', label: 'Anderes' },
    ],
    belay: [{ value: 'solid', label: 'Sicher im Vorstieg' }],
    motivation: [{ value: 'rock', label: 'Raus an den Fels' }],
  },
};

function setup() {
  TestBed.configureTestingModule({
    imports: [InterestFormPage],
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(InterestFormPage);
  fixture.componentRef.setInput('key', 'abcdefghijklmnopqrstuv');
  fixture.detectChanges();
  const http = TestBed.inject(HttpTestingController);
  return { fixture, page: fixture.componentInstance, http };
}

function fill(page: InterestFormPage) {
  page.form.patchValue({
    firstName: 'Anna', lastName: 'Alpin', email: 'anna@example.org', member: 'kempten', previous: 'no',
    since: '3-5', frequency: '2', grade: '7', rock: 'keen', belay: 'solid',
    expectations: 'Nette Leute und raus an den Fels.', consent: true, human: 'Achter',
  });
  page.setChecked('device', 'tube', true);
  page.setChecked('motivation', 'rock', true);
}

describe('InterestFormPage', () => {
  afterEach(() => TestBed.inject(HttpTestingController).verify());

  it('loads the form by its key and keeps search engines away', () => {
    const { fixture, page, http } = setup();
    http.expectOne('/api/frontend/interest/abcdefghijklmnopqrstuv/').flush(INFO);
    fixture.detectChanges();
    expect(page.state()).toBe('open');
    expect(document.querySelector('meta[name="robots"]')?.getAttribute('content')).toBe('noindex, nofollow');
    expect(fixture.nativeElement.textContent).toContain('Kletterbereich Vorstieg ab 7-');
    expect(fixture.nativeElement.textContent).toContain('Helen, Matthias, Lisl und Joo');
    const privacy = fixture.nativeElement.querySelector('.avk-interest-privacy a') as HTMLAnchorElement;
    expect(privacy.href).toBe('https://www.dav-kempten.de/datenschutz');
    expect(privacy.target).toBe('_blank');
    // Outside the consent label: clicking the link must not tick the box.
    expect(privacy.closest('label')).toBeNull();
    // The date is not on the page before sending.
    expect(fixture.nativeElement.textContent).not.toContain('Erster Termin');
  });

  it('keeps every radio group to itself', () => {
    const { fixture, http } = setup();
    http.expectOne(() => true).flush(INFO);
    fixture.detectChanges();
    const names = [...fixture.nativeElement.querySelectorAll('input[type="radio"]')].map(
      (input: HTMLInputElement) => input.name,
    );
    // Without a name PrimeNG treats all radio buttons of the page as one group.
    expect(new Set(names)).toEqual(new Set(['member', 'previous', 'since', 'frequency', 'rock', 'belay']));
  });

  it('says so when the link leads nowhere', () => {
    const { fixture, page, http } = setup();
    http.expectOne(() => true).flush({ detail: 'nicht da' }, { status: 404, statusText: 'Not Found' });
    fixture.detectChanges();
    expect(page.state()).toBe('missing');
    expect(fixture.nativeElement.textContent).toContain('Diesen Fragebogen gibt es nicht');
  });

  it('does not send an incomplete form', () => {
    const { page, http } = setup();
    http.expectOne(() => true).flush(INFO);
    page.send();
    expect(page.error()).toContain('markierten Felder');
    expect(page.problem('firstName')).toBe('Bitte ausfüllen.');
    http.expectNone(() => true);
  });

  it('asks which device "Anderes" is', () => {
    const { page, http } = setup();
    http.expectOne(() => true).flush(INFO);
    fill(page);
    page.setChecked('device', 'other', true);
    expect(page.otherDevice()).toBe(true);
    page.send();
    expect(page.problem('deviceOther')).toBe('Welches Gerät benutzt du?');
    http.expectNone(() => true);
  });

  it('sends ticket and honeypot along and then shows the first meeting', () => {
    const { fixture, page, http } = setup();
    http.expectOne(() => true).flush(INFO);
    fill(page);
    page.send();
    const request = http.expectOne('/api/frontend/interest/abcdefghijklmnopqrstuv/reply/');
    expect(request.request.body).toEqual(
      expect.objectContaining({ ticket: 'TICKET', website: '', device: ['tube'], motivation: ['rock'] }),
    );
    request.flush({ firstMeeting: '2027-02-04T19:00:00+01:00', schedule: 'Immer donnerstags, 19–21 Uhr' });
    fixture.detectChanges();
    expect(page.state()).toBe('done');
    const text = fixture.nativeElement.textContent;
    expect(text).toContain('Danke, Anna!');
    expect(text).toContain('Erster Termin: Donnerstag, 4. Februar 2027 um 19:00 Uhr');
    expect(text).toContain('Immer donnerstags, 19–21 Uhr');
  });

  it('shows the server\'s word on a field and on the whole form', () => {
    const { page, http } = setup();
    http.expectOne(() => true).flush(INFO);
    fill(page);
    page.send();
    http.expectOne(() => true).flush({ human: ['Das stimmt so nicht.'] }, { status: 400, statusText: 'Bad Request' });
    expect(page.state()).toBe('open');
    expect(page.problem('human')).toBe('Das stimmt so nicht.');
    page.edited('human');
    expect(page.fieldErrors()).toEqual({});

    page.send();
    http.expectOne(() => true).flush({ detail: 'Das ging sehr schnell.' }, { status: 400, statusText: 'Bad Request' });
    expect(page.error()).toBe('Das ging sehr schnell.');
  });
});

describe('meetingText', () => {
  it('sends a problem to support with the ticket and the address from the form', () => {
    const { fixture, page, http } = setup();
    http.expectOne(() => true).flush(INFO);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.avk-interest-support summary')?.textContent).toContain('Probleme');

    page.sendSupport();
    expect(page.supportState()).toBe('failed');

    page.form.patchValue({ email: 'anna@example.org' });
    page.supportOpened(true);
    expect(page.supportForm.controls.email.value).toBe('anna@example.org');
    page.supportForm.patchValue({ message: 'Der Knopf reagiert nicht.' });
    page.sendSupport();
    const request = http.expectOne('/api/frontend/interest/abcdefghijklmnopqrstuv/support/');
    expect(request.request.body).toEqual({
      email: 'anna@example.org', message: 'Der Knopf reagiert nicht.', website: '', ticket: 'TICKET',
    });
    request.flush({ detail: 'Deine Nachricht ist unterwegs. Wir melden uns per E-Mail.' }, { status: 201, statusText: 'Created' });
    expect(page.supportState()).toBe('sent');
    expect(page.supportFeedback()).toContain('unterwegs');
  });

  it('writes the date in German time', () => {
    expect(meetingText('2027-02-04T18:00:00Z')).toBe('Donnerstag, 4. Februar 2027 um 19:00 Uhr');
  });
});

describe('toggle', () => {
  it('adds a value once and removes it', () => {
    expect(toggle(['a'], 'b', true)).toEqual(['a', 'b']);
    expect(toggle(['a', 'b'], 'b', true)).toEqual(['a', 'b']);
    expect(toggle(['a', 'b'], 'a', false)).toEqual(['b']);
  });
});
