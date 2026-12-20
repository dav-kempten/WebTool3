import { Component, OnDestroy, OnInit, computed, inject, input, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { Meta, Title } from '@angular/platform-browser';
import { FormBuilder, FormsModule, ReactiveFormsModule, Validators } from '@angular/forms';
import { CardModule } from 'primeng/card';
import { InputTextModule } from 'primeng/inputtext';
import { TextareaModule } from 'primeng/textarea';
import { SelectModule } from 'primeng/select';
import { RadioButtonModule } from 'primeng/radiobutton';
import { CheckboxModule } from 'primeng/checkbox';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import {
  InterestDone,
  InterestFormInfo,
  InterestOption,
  InterestService,
} from '../../../core/services/interest.service';

/** Texts of the climbing group's page; the choices come from the server. */
export const CLIMBING_GROUP = {
  title: 'Klettergruppe für Erwachsene',
  intro:
    'Wir starten eine neue Klettergruppe für Erwachsene in der Sektion Allgäu-Kempten und suchen Leute, die dabei sein wollen.',
  wanted: [
    'ambitionierte Sportkletter*innen',
    'Kletterbereich Vorstieg ab 7-',
    'Gute Sicherungskompetenz',
    'Lust auf oder Erfahrung im Felsklettern',
    'du hast Bock dich selber einzubringen und in einer Gruppe zu sein',
  ],
  leaders: 'Helen, Matthias, Lisl und Joo',
};

/** The section's privacy policy, as linked in the footer of dav-kempten.de. */
export const PRIVACY_URL = 'https://www.dav-kempten.de/datenschutz';

type State = 'loading' | 'missing' | 'closed' | 'open' | 'sending' | 'done';
type SupportState = 'idle' | 'sending' | 'sent' | 'failed';

/** "Donnerstag, 4. Februar 2027 um 19:00 Uhr", in German time wherever the browser is. */
export function meetingText(iso: string): string {
  const when = new Date(iso);
  const zone = { timeZone: 'Europe/Berlin' } as const;
  const day = when.toLocaleDateString('de-DE', { ...zone, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const time = when.toLocaleTimeString('de-DE', { ...zone, hour: '2-digit', minute: '2-digit' });
  return `${day} um ${time} Uhr`;
}

/** Adds or removes a value of a checkbox group. */
export function toggle(values: string[], value: string, on: boolean): string[] {
  return on ? [...new Set([...values, value])] : values.filter((v) => v !== value);
}

/**
 * The public questionnaire at /mitmachen/:key — no login, reachable only by
 * its link, listed nowhere. Bot protection lives on the server (ticket,
 * honeypot, question, limits); the page only carries the ticket and the
 * hidden "website" field along.
 */
@Component({
  selector: 'avk-interest-form',
  standalone: true,
  imports: [
    FormsModule,
    ReactiveFormsModule,
    CardModule,
    InputTextModule,
    TextareaModule,
    SelectModule,
    RadioButtonModule,
    CheckboxModule,
    ButtonModule,
    MessageModule,
  ],
  templateUrl: './interest-form.html',
  styleUrl: './interest-form.scss',
})
export class InterestFormPage implements OnInit, OnDestroy {
  private service = inject(InterestService);
  private fb = inject(FormBuilder);
  private meta = inject(Meta);
  private title = inject(Title);

  /** From the route (withComponentInputBinding). */
  readonly key = input.required<string>();

  readonly texts = CLIMBING_GROUP;
  readonly privacyUrl = PRIVACY_URL;
  readonly state = signal<State>('loading');
  readonly info = signal<InterestFormInfo | null>(null);
  readonly done = signal<InterestDone | null>(null);
  readonly error = signal('');
  /** Field messages from the server, by form control name. */
  readonly fieldErrors = signal<Record<string, string>>({});
  readonly submitted = signal(false);

  readonly form = this.fb.nonNullable.group({
    firstName: ['', [Validators.required, Validators.maxLength(60)]],
    lastName: ['', [Validators.required, Validators.maxLength(60)]],
    email: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
    phone: ['', Validators.maxLength(40)],
    member: ['', Validators.required],
    previous: ['', Validators.required],
    since: ['', Validators.required],
    frequency: ['', Validators.required],
    grade: ['', Validators.required],
    rock: ['', Validators.required],
    device: [[] as string[], Validators.required],
    deviceOther: ['', Validators.maxLength(100)],
    belay: ['', Validators.required],
    motivation: [[] as string[], Validators.required],
    expectations: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(2000)]],
    consent: [false, Validators.requiredTrue],
    human: ['', [Validators.required, Validators.maxLength(60)]],
    // Honeypot: hidden from people, filled in by form-filling bots.
    website: [''],
  });

  /** The small help form at the bottom, for when the questionnaire itself fails. */
  readonly supportForm = this.fb.nonNullable.group({
    email: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
    message: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(2000)]],
    website: [''],
  });
  readonly supportState = signal<SupportState>('idle');
  readonly supportFeedback = signal('');

  readonly firstName = signal('');
  readonly meeting = computed(() => {
    const first = this.done()?.firstMeeting;
    return first ? meetingText(first) : '';
  });

  ngOnInit(): void {
    this.title.setTitle(`${this.texts.title} · DAV Allgäu-Kempten`);
    // Only reachable by its link: keep it out of search engines.
    this.meta.updateTag({ name: 'robots', content: 'noindex, nofollow' });
    this.load();
  }

  ngOnDestroy(): void {
    this.meta.removeTag("name='robots'");
  }

  options(name: string): InterestOption[] {
    return this.info()?.options?.[name] ?? [];
  }

  readonly otherDevice = computed(() => this.deviceValues().includes('other'));
  private readonly deviceValues = signal<string[]>([]);

  load(): void {
    this.state.set('loading');
    this.service.load(this.key()).subscribe({
      next: (info) => {
        this.info.set(info);
        this.state.set(info.active ? 'open' : 'closed');
      },
      error: () => this.state.set('missing'),
    });
  }

  isChecked(name: 'device' | 'motivation', value: string): boolean {
    return this.form.controls[name].value.includes(value);
  }

  setChecked(name: 'device' | 'motivation', value: string, on: boolean): void {
    const control = this.form.controls[name];
    control.setValue(toggle(control.value, value, on));
    control.markAsTouched();
    if (name === 'device') {
      this.deviceValues.set(control.value);
    }
  }

  /** A field's problem, once the user tried to send or left the field. */
  problem(name: keyof typeof this.form.controls): string {
    const server = this.fieldErrors()[name];
    if (server) {
      return server;
    }
    const control = this.form.controls[name];
    if (!control.invalid || !(control.touched || this.submitted())) {
      return '';
    }
    if (control.hasError('email')) {
      return 'Bitte eine gültige E-Mail-Adresse.';
    }
    if (control.hasError('minlength')) {
      return 'Ein, zwei Sätze mehr, bitte.';
    }
    if (control.hasError('requiredTrue')) {
      return 'Ohne dein Einverständnis können wir deine Angaben nicht verwenden.';
    }
    return 'Bitte ausfüllen.';
  }

  send(): void {
    this.submitted.set(true);
    this.error.set('');
    this.fieldErrors.set({});
    const value = this.form.getRawValue();
    if (this.form.invalid || (value.device.includes('other') && !value.deviceOther.trim())) {
      if (value.device.includes('other') && !value.deviceOther.trim()) {
        this.fieldErrors.set({ deviceOther: 'Welches Gerät benutzt du?' });
      }
      this.error.set('Bitte fülle die markierten Felder aus.');
      return;
    }
    this.state.set('sending');
    this.service.send(this.key(), { ...value, ticket: this.info()?.ticket ?? '' }).subscribe({
      next: (done) => {
        this.firstName.set(value.firstName.trim());
        this.done.set(done);
        this.state.set('done');
        window.scrollTo?.({ top: 0 });
      },
      error: (response: HttpErrorResponse) => {
        this.state.set('open');
        const body = response.error ?? {};
        const fields: Record<string, string> = {};
        for (const [name, messages] of Object.entries(body)) {
          if (name !== 'detail' && name in this.form.controls) {
            fields[name] = Array.isArray(messages) ? String(messages[0]) : String(messages);
          }
        }
        this.fieldErrors.set(fields);
        this.error.set(
          typeof body.detail === 'string'
            ? body.detail
            : Object.keys(fields).length
              ? 'Bitte prüf die markierten Felder.'
              : 'Das hat nicht geklappt. Bitte versuch es gleich noch einmal.',
        );
      },
    });
  }

  /** Takes over the address from the questionnaire when the help form opens. */
  supportOpened(open: boolean): void {
    const email = this.supportForm.controls.email;
    if (open && !email.value && this.form.controls.email.valid) {
      email.setValue(this.form.controls.email.value);
    }
  }

  sendSupport(): void {
    if (this.supportForm.invalid) {
      this.supportState.set('failed');
      this.supportFeedback.set('Bitte gib deine E-Mail-Adresse an und beschreib das Problem in ein paar Worten.');
      return;
    }
    this.supportState.set('sending');
    this.supportFeedback.set('');
    this.service.support(this.key(), { ...this.supportForm.getRawValue(), ticket: this.info()?.ticket ?? '' }).subscribe({
      next: (body) => {
        this.supportState.set('sent');
        this.supportFeedback.set(body?.detail ?? 'Deine Nachricht ist unterwegs.');
      },
      error: (response: HttpErrorResponse) => {
        const body = response.error ?? {};
        const first = (value: unknown) => (Array.isArray(value) ? String(value[0]) : String(value));
        this.supportState.set('failed');
        this.supportFeedback.set(
          typeof body.detail === 'string'
            ? body.detail
            : body.email
              ? first(body.email)
              : body.message
                ? first(body.message)
                : 'Das hat nicht geklappt. Bitte versuch es gleich noch einmal.',
        );
      },
    });
  }

  /** Clears a server message once the field is edited. */
  edited(name: string): void {
    if (this.fieldErrors()[name]) {
      const { [name]: _, ...rest } = this.fieldErrors();
      this.fieldErrors.set(rest);
    }
  }
}
