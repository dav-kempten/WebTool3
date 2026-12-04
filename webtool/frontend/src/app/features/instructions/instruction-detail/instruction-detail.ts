import {
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterModule } from '@angular/router';
import {
  FormBuilder,
  FormGroup,
  FormsModule,
  ReactiveFormsModule,
} from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { CardModule } from 'primeng/card';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { TableModule } from 'primeng/table';
import { SelectModule } from 'primeng/select';
import { MultiSelectModule } from 'primeng/multiselect';
import { DatePickerModule } from 'primeng/datepicker';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { TextareaModule } from 'primeng/textarea';
import { TooltipModule } from 'primeng/tooltip';
import { ResponsiveTooltip } from '../../../shared/directives/responsive-tooltip';
import {
  EventFields,
  EventFieldsConfig,
} from '../../../shared/components/event-fields/event-fields';
import { ReadyChecklistDialog } from '../../../shared/dialogs/ready-checklist-dialog/ready-checklist-dialog';
import { guardReadyState, spansSeveralDays } from '../../../shared/util/ready-guard';
import { MessageModule } from 'primeng/message';
import { ConfirmationService } from 'primeng/api';

import { InstructionsStore } from '../../../core/stores/instructions.store';
import { InstructionService } from '../../../core/services/instruction.service';
import { ActivityPreview } from '../../../models/preview';
import { HomepagePreviewDialog } from '../../../shared/dialogs/homepage-preview-dialog/homepage-preview-dialog';
import { ClaimDialog } from '../../../shared/dialogs/claim-dialog/claim-dialog';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { EventsStore } from '../../../core/stores/events.store';
import { AuthService } from '../../../core/services/auth.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import { AutoSaveService } from '../../../core/services/auto-save.service';
import { BreadcrumbService } from '../../../core/layout/breadcrumb.service';
import { Instruction } from '../../../models/instruction';
import { Event } from '../../../models/event';
import { States, isSpecialTopic } from '../../../models/value';
import {
  formatIsoDateRangeDe,
  fromIsoDate,
  relaxedMinDate,
  toIsoDate,
  tomorrow,
} from '../../../shared/util/date';
import {
  endNotBeforeStartValidator,
  timeFormatValidator,
} from '../../../shared/util/validators';
import { describeSaveErrorPath } from '../../../shared/util/save-error';
import { EQUIPMENT_LIST_URL } from '../../../shared/util/links';
import { PrintoutService } from '../../../core/services/printout.service';
import { lockStartTimeOrApproximate } from '../../../shared/util/event-time';

@Component({
  selector: 'avk-instruction-detail',
  standalone: true,
  imports: [
    RouterModule,
    FormsModule,
    ReactiveFormsModule,
    DatePipe,
    CardModule,
    ButtonModule,
    DialogModule,
    TableModule,
    SelectModule,
    MultiSelectModule,
    DatePickerModule,
    CheckboxModule,
    InputTextModule,
    InputNumberModule,
    TextareaModule,
    TooltipModule,
    ResponsiveTooltip,
    EventFields,
    MessageModule,
    ReadyChecklistDialog,
    HomepagePreviewDialog,
    ClaimDialog,
  ],
  providers: [AutoSaveService],
  templateUrl: './instruction-detail.html',
  styleUrl: '../../../shared/styles/detail-page.scss',
})
export class InstructionDetail {
  readonly id = input.required<string>();

  private instructions = inject(InstructionsStore);
  private instructionService = inject(InstructionService);
  private values = inject(ValuesStore);
  private names = inject(NamesStore);
  private events = inject(EventsStore);
  private auth = inject(AuthService);
  private features = inject(FeatureService);
  private confirm = inject(ConfirmationService);
  private fb = inject(FormBuilder);
  private destroyRef = inject(DestroyRef);
  private breadcrumb = inject(BreadcrumbService);
  readonly autoSave = inject(AutoSaveService);
  private printout = inject(PrintoutService);

  private readonly instructionId = computed(() => Number(this.id()));
  readonly instruction = computed<Instruction | undefined>(
    () => this.instructions.instructionById()[this.instructionId()],
  );
  readonly topic = computed(() =>
    this.values.topicById().get(this.instruction()?.topicId ?? -1),
  );

  /**
   * Special courses define their own title, requirements and equipment instead
   * of inheriting them from the topic. Reads through the entity, which the form
   * mirrors on every change, so the hints react to the checkbox immediately.
   */
  readonly isSpecial = computed(() => this.instruction()?.isSpecial ?? false);

  /**
   * On a "Spezialkurs" topic the flag is not a choice: the topic carries no
   * content of its own, so unticking it would leave the course without title,
   * description and requirements. Locked in that case only — every other topic
   * stays freely toggleable.
   */
  readonly isSpecialLocked = computed(() => isSpecialTopic(this.topic()));

  /** Field labels from the most recent failed save, for an inline hint next to the auto-save status. */
  readonly saveErrorSummary = computed(() =>
    this.instructions
      .lastSaveErrors()
      .map((e) => describeSaveErrorPath(e.path))
      .join(', '),
  );
  /** Read-only view of the requirements already defined on the topic. */
  readonly topicQualificationNames = computed(() => {
    const topic = this.topic();
    if (!topic) {
      return '';
    }
    const byId = this.values.topicById();
    return topic.qualificationIds
      .map((id) => byId.get(id)?.title)
      .filter(Boolean)
      .join(', ');
  });
  readonly topicEquipmentNames = computed(() => {
    const topic = this.topic();
    if (!topic) {
      return '';
    }
    const byId = this.values.equipmentById();
    return topic.equipmentIds
      .map((id) => byId.get(id)?.name)
      .filter(Boolean)
      .join(', ');
  });
  /** Indoor follows the main category (the topic's), never the optional extra one. */
  /** Download offered once "Ausrüstungsbedarf Kurs" is ticked. */
  readonly equipmentListUrl = EQUIPMENT_LIST_URL;


  readonly isIndoor = computed(() => {
    const code = this.topic()?.code;
    return this.values.categories().some((c) => c.code === code && c.indoor);
  });

  private readonly permission = this.auth.permission;
  /** Leitung oder Team: beide bearbeiten den Kurs, solange er "In Arbeit" ist. */
  readonly isOwner = computed(() => {
    const me = this.permission().guideId;
    const course = this.instruction();
    return me != null && !!course && (course.guideId === me || course.teamIds.includes(me));
  });
  readonly canView = computed(
    () => this.auth.isCoordinatorOrAbove() || (this.auth.isGuideOnly() && this.isOwner()),
  );
  /**
   * Nur die Geschäftsstelle (und Administration) sieht TN-Gebühr und
   * KV-Verlinkung. Die Formularfelder bleiben bestehen, damit die
   * gespeicherten Werte beim Speichern unverändert durchlaufen.
   */
  readonly isOffice = this.auth.isOfficeOrAbove;

  /**
   * Abrechnen dürfen Leitung und Team sowie die Geschäftsstelle (das Backend
   * prüft es noch einmal) -- solange die Abrechnung im Beta-Test steckt, nur
   * wenn der Administrator sie freigeschaltet hat.
   */
  readonly canClaim = computed(() => {
    if (!this.features.isEnabled(FeatureKey.claim)) {
      return false;
    }
    return this.isOffice() || this.isOwner();
  });
  /**
   * Abgerechnet wird erst, was durchgeführt oder verschoben ist -- maßgeblich ist der
   * gespeicherte Status. Das Backend prüft dasselbe (claims.claimable).
   */
  readonly claimable = computed(() => {
    const stateId = this.savedStateId() ?? this.instruction()?.stateId;
    return stateId === States.FINISHED || stateId === States.POSTPONED;
  });
  readonly showClaim = signal(false);

  /**
   * Trainer bearbeiten nur "In Arbeit"; mit "Fertig" übernimmt die
   * Geschäftsstelle. Das Backend prüft dasselbe (views/frontend/locks.py).
   * Maßgeblich ist der gespeicherte Status, nicht das Formular: sonst sperrte
   * schon die Auswahl von "Fertig", bevor sie gespeichert ist.
   */
  readonly locked = computed(
    () =>
      !this.isOffice() &&
      (this.savedStateId() ?? this.instruction()?.stateId ?? States.WORKING) !== States.WORKING,
  );
  /** The state as last loaded from or saved to the backend. */
  private readonly savedStateId = signal<number | undefined>(undefined);

  /** Every save goes through here, so the lock follows the stored state. */
  private store(instruction: Instruction, silent: boolean, onSaved?: () => void): void {
    this.instructions.save({
      instruction,
      silent,
      onSaved: () => {
        this.savedStateId.set(this.instruction()?.stateId);
        onSaved?.();
      },
    });
  }

  readonly stateOptions = computed(() => {
    const states = this.values.states();
    if (!this.isOwner()) {
      return states;
    }
    // Owners may only pick In Arbeit; "Fertig" is reached through "Speichern +
    // Fertig" and its checklist only. The current state must stay in the list,
    // so the select can still display e.g. "Fertig" (and switch back) or the
    // locked "Veröffentlicht".
    const currentId = this.instruction()?.stateId;
    return states.filter((s) => s.id === States.WORKING || s.id === currentId);
  });
  /** Course categories for the optional extra category, minus the topic's own one. */
  readonly categoryOptions = computed(() => {
    const ownCode = this.topic()?.code;
    return this.values.categories().filter((c) => c.instruction && c.code !== ownCode);
  });
  readonly equipmentOptions = this.values.equipments;
  readonly qualificationOptions = this.values.topics;
  readonly approximateOptions = this.values.approximates;
  readonly nameOptions = computed(() =>
    Array.from(this.names.nameById().values()).map((n) => ({
      id: n.id,
      label: `${n.firstName} ${n.lastName}`,
    })),
  );

  form = signal<FormGroup | undefined>(undefined);
  /** Id of the course the form was last built for; rebuilds when navigating to a different course. */
  private builtId: number | null = null;

  /**
   * Whether the extra-category picker is shown. Pure UI state, as on the tour
   * form: derived from the stored category whenever a course is loaded.
   */
  readonly needsExtraCategory = signal(false);

  /** See tour-detail: relaxed for events that already lie in the past. */
  readonly minDate = signal<Date>(tomorrow());
  readonly showEvent = signal(false);
  readonly selectedIsMain = signal(false);

  /**
   * Felder des Termin-Dialogs, siehe EventFields. Anreise, Fahrstrecke und
   * Beschreibung gehören zum Haupttermin; die Homepage-Hinweise unter den
   * Ortsfeldern sieht nur die Geschäftsstelle.
   */
  readonly eventFields = computed<EventFieldsConfig>(() => {
    const main = this.selectedIsMain();
    return {
      titles: {
        title: 'Kurztitel (z.B. Praxistag 1, max. 30 Zeichen) für die Ansicht im Kursprogramm auf der Homepage',
        name: 'Langtitel (max. 125 Zeichen) für die Detailansicht auf der Homepage',
      },
      approximate: true,
      endDate: 'Enddatum',
      sourceLabel: 'Kursort',
      sourceTooltip: 'Treffpunkt vor Ort',
      locationLabel: 'Übernachtungsort',
      placeHint: this.isOffice() ? (label: string) => this.homepagePlace(label) : undefined,
      checkboxes: main ? ['lea', 'distal', 'publicTransport', 'shuttleService'] : [],
      distance: main
        ? 'Gesamtfahrstrecke der Veranstaltung – Fahrten innerhalb des Kurses bitte mitrechnen, auch wenn nur geschätzt'
        : undefined,
      // Beim Sonderkurs ist dieser Text die Kursbeschreibung — daher doppelt so viel Platz.
      link: true,
      map: true,
      description: main ? { rows: this.isSpecial() ? 6 : 3 } : undefined,
    };
  });
  selectedEventForm = signal<FormGroup | undefined>(undefined);
  private selectedEventId: number | null = null;

  constructor() {
    effect(() => {
      const id = this.instructionId();
      this.values.loadValues();
      this.names.loadNames();
      if (id && !this.instruction()) {
        this.instructions.loadInstruction(id);
      }
    });

    effect(() => {
      const instruction = this.instruction();
      if (!instruction || this.builtId === instruction.id) {
        return;
      }
      const main = this.events.entityMap()[instruction.instructionId];
      if (!main) {
        return;
      }
      this.builtId = instruction.id;
      this.buildForm(instruction);
      this.autoSave.start({
        form: () => this.form(),
        save: () => this.persist(true),
      });
    });

    // Show the course's reference code (e.g. "VHF-601") instead of "#id" in the breadcrumb.
    effect(() => {
      this.breadcrumb.setDetailTitle(this.instruction()?.reference || null);
    });

    // A locked course is read-only: every field greys out, and a disabled
    // form is never valid, so the auto-save rests too. The meeting dialog
    // builds its own form, see selectEvent().
    effect(() => {
      const form = this.form();
      if (!form) {
        return;
      }
      if (this.locked()) {
        form.disable({ emitEvent: false });
      } else {
        form.enable({ emitEvent: false });
      }
    });
  }

  private buildForm(instruction: Instruction): void {
    const group = this.fb.group({
      id: [instruction.id],
      reference: [instruction.reference],
      guideId: [instruction.guideId],
      teamIds: [instruction.teamIds],
      topicId: [instruction.topicId],
      categoryId: [instruction.categoryId],
      kvLink: [instruction.kvLink],
      ladiesOnly: [instruction.ladiesOnly],
      isSpecial: [instruction.isSpecial],
      qualificationIds: [instruction.qualificationIds],
      preconditions: [instruction.preconditions],
      equipmentIds: [instruction.equipmentIds],
      miscEquipment: [instruction.miscEquipment],
      equipmentService: [instruction.equipmentService],
      admission: [instruction.admission],
      advances: [instruction.advances],
      advancesInfo: [instruction.advancesInfo],
      extraCharges: [instruction.extraCharges],
      extraChargesInfo: [instruction.extraChargesInfo],
      minQuantity: [instruction.minQuantity],
      maxQuantity: [instruction.maxQuantity],
      curQuantity: [instruction.curQuantity],
      stateId: [instruction.stateId],
      comment: [instruction.comment],
      message: [instruction.message],
    });

    this.needsExtraCategory.set(instruction.categoryId != null);
    this.savedStateId.set(instruction.stateId);

    guardReadyState(group.get('stateId')!, {
      current: () => this.instruction()?.stateId,
      allowed: () => this.readyConfirmed,
      onBlocked: () => this.showReadyChecklist.set(true),
      destroyRef: this.destroyRef,
    });

    group.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((value) => {
      this.instructions.updateLocal(instruction.id, value as Partial<Instruction>);
    });

    this.form.set(group);
  }

  /**
   * Unticking clears the category so the stored data matches what the form
   * shows; otherwise it would stay saved but invisible.
   */
  toggleExtraCategory(checked: boolean): void {
    if (this.locked()) {
      return;
    }
    this.needsExtraCategory.set(checked);
    if (!checked) {
      this.form()?.get('categoryId')?.setValue(null);
    }
  }

  // --- meetings table ---
  readonly eventRows = computed(() => {
    const instruction = this.instruction();
    if (!instruction) {
      return [];
    }
    return this.events.eventsByIds([
      instruction.instructionId,
      ...instruction.meetingIds,
    ]);
  });

  /**
   * Das Alpin-Shuttle wird am Haupttermin angehakt, gebraucht wird der
   * Hinweis aber bei der Nachricht an die Geschäftsstelle.
   */
  readonly wantsShuttle = computed(() => this.eventRows()[0]?.shuttleService ?? false);

  /**
   * "Kurs mit Übernachtung" gehört zum Haupttermin, steht aber bei den
   * Kursspezifika. Dessen Formular entsteht erst mit dem Termin-Dialog, also
   * geht der Haken wie applyEvent() direkt in den Store.
   */
  readonly overnight = computed(() => this.eventRows()[0]?.overnight ?? false);

  setOvernight(checked: boolean): void {
    const id = this.instruction()?.instructionId;
    if (id == null || this.locked()) {
      return;
    }
    this.instructions.updateEventLocal(id, { overnight: checked });
    // Mark the main form dirty so the next save/auto-save persists it.
    this.form()?.markAsDirty();
  }

  approximateName(id: number | null): string {
    return id == null ? '' : (this.values.approximateById().get(id)?.name ?? '');
  }

  /**
   * Sagt unter einem Ortsfeld im Termin-Dialog, wo es auf der Homepage landet.
   * Muss zu `Instruction.details()` bzw. `Event.places()` im Backend passen:
   * beim Haupttermin eine eigene Zeile unter "Termin:", bei den weiteren
   * Terminen beschriftet in der Terminzeile.
   */
  homepagePlace(label: string): string {
    return this.selectedIsMain()
      ? `Homepage: eigene Zeile „${label}:“ unter dem Termin`
      : `Homepage: „${label}: …“ in der Zeile unter „Weitere Termine“`;
  }

  /** Date column: multi-day events are shown as a range. */
  eventDate(event: Event): string {
    return formatIsoDateRangeDe(event.startDate, event.endDate);
  }

  selectEvent(event: Event, index: number): void {
    this.selectedIsMain.set(index === 0);
    this.selectedEventId = event.id;
    this.minDate.set(relaxedMinDate(fromIsoDate(event.startDate)));
    const group = this.fb.group({
      title: [event.title],
      name: [event.name],
      description: [event.description],
      startDate: [fromIsoDate(event.startDate)],
      startTime: [event.startTime, timeFormatValidator()],
      approximateId: [event.approximateId],
      endDate: [fromIsoDate(event.endDate), endNotBeforeStartValidator()],
      endTime: [event.endTime, timeFormatValidator()],
      rendezvous: [event.rendezvous],
      source: [event.source],
      location: [event.location],
      distance: [event.distance],
      lea: [event.lea],
      distal: [event.distal],
      publicTransport: [event.publicTransport],
      shuttleService: [event.shuttleService],
      link: [event.link],
      map: [event.map],
    });

    // The end-date validator reads the start date, so moving the start has to
    // re-run it — otherwise a newly created overlap would go unflagged. The
    // group is discarded with the dialog, so no explicit teardown is needed.
    group
      .get('startDate')!
      .valueChanges.pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() =>
        group.get('endDate')!.updateValueAndValidity({ emitEvent: false }),
      );
    lockStartTimeOrApproximate(group, this.destroyRef);
    // A locked course shows its meetings read-only.
    if (this.locked()) {
      group.disable({ emitEvent: false });
    }

    this.selectedEventForm.set(group);
    this.showEvent.set(true);
  }

  applyEvent(): void {
    const form = this.selectedEventForm();
    if (!form || this.selectedEventId == null || this.locked()) {
      return;
    }
    const value = form.getRawValue();
    // Route through the store so the list summary updates immediately too.
    this.instructions.updateEventLocal(this.selectedEventId, {
      ...value,
      startDate: toIsoDate(value.startDate) ?? '',
      endDate: toIsoDate(value.endDate),
    });
    // Mark the main form dirty so the next save/auto-save persists meeting edits.
    this.form()?.markAsDirty();
  }

  addMeeting(): void {
    const instruction = this.instruction();
    if (instruction && !this.locked()) {
      this.instructions.addMeeting({ instruction, isIndoor: this.isIndoor() });
    }
  }

  removeMeeting(eventId: number): void {
    const instruction = this.instruction();
    if (!instruction || this.locked()) {
      return;
    }
    this.confirm.confirm({
      header: 'Termin entfernen',
      message: 'Diesen Termin entfernen?',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Entfernen',
      rejectLabel: 'Abbrechen',
      accept: () => this.instructions.removeMeeting({ instruction, eventId }),
    });
  }

  persist(silent = false): void {
    const instruction = this.instruction();
    if (instruction && !this.locked()) {
      this.store(instruction, silent);
    }
  }

  readonly showPreview = signal(false);
  readonly homepagePreview = signal<ActivityPreview | null>(null);
  readonly previewLoading = signal(false);

  /**
   * Saves first, so the preview shows the current state, then opens what the
   * homepage would show. A failed save reports its errors and opens nothing.
   * A locked course cannot be saved by its guide, so it is previewed as stored.
   */
  openPreview(): void {
    const instruction = this.instruction();
    if (!instruction) {
      return;
    }
    const load = () => {
      this.homepagePreview.set(null);
      this.previewLoading.set(true);
      this.showPreview.set(true);
      this.instructionService.getPreview(instruction.id).subscribe((preview) => {
        this.homepagePreview.set(preview);
        this.previewLoading.set(false);
      });
    };
    if (this.locked()) {
      load();
      return;
    }
    this.store(instruction, true, load);
    this.form()?.markAsPristine();
  }

  readonly printing = signal(false);

  /**
   * The trainer printout for filing. Saved first like the preview, so the PDF
   * shows what is in the form; a locked course is printed as stored.
   */
  /**
   * Öffnet die Abrechnung. Wie beim Ausdruck wird vorher gespeichert, damit
   * die Vorbelegung (Zeiten, km …) dem Formular entspricht.
   */
  openClaim(): void {
    const item = this.instruction();
    if (!item) {
      return;
    }
    if (this.locked()) {
      this.showClaim.set(true);
      return;
    }
    this.store(item, true, () => this.showClaim.set(true));
    this.form()?.markAsPristine();
  }

  print(): void {
    const instruction = this.instruction();
    if (!instruction || this.printing()) {
      return;
    }
    const load = () => {
      this.printing.set(true);
      this.printout.download('instructions', instruction.id, () => this.printing.set(false));
    };
    if (this.locked()) {
      load();
      return;
    }
    this.store(instruction, true, load);
    this.form()?.markAsPristine();
  }

  save(): void {
    this.persist(false);
    this.form()?.markAsPristine();
  }

  /** "Speichern + Fertig" is only offered while the course is still In Arbeit. */
  readonly isWorking = computed(() => this.instruction()?.stateId === States.WORKING);

  /**
   * Solange die Geschäftsstelle einen abgegebenen Kurs noch nicht freigegeben
   * hat, holt der Trainer ihn zurück auf "In Arbeit" (reopen im Backend).
   */
  readonly canReopen = computed(() => !this.isOffice() && this.savedStateId() === States.READY);

  reopen(): void {
    const instruction = this.instruction();
    if (!instruction || !this.canReopen()) {
      return;
    }
    this.instructions.reopen({
      id: instruction.id,
      onDone: () => {
        // The store holds the reloaded course; bring the form's state along
        // without firing the ready guard or the store mirror.
        this.form()?.get('stateId')?.setValue(States.WORKING, { emitEvent: false });
        this.savedStateId.set(States.WORKING);
      },
    });
  }

  readonly showReadyChecklist = signal(false);
  /** Set only while the confirmed checklist hands the course in, see guardReadyState(). */
  private readyConfirmed = false;

  /** Accommodation and advance items of the checklist only apply then (main event or any meeting). */
  readonly isMultiDay = computed(() => this.eventRows().some((event) => spansSeveralDays(event)));

  /** "Speichern + Fertig" goes through the checklist first. */
  saveAsReady(): void {
    this.showReadyChecklist.set(true);
  }

  /**
   * Hands the course in for review once the checklist is ticked off: sets the
   * state to Fertig and saves. The form mirrors the change into the store
   * synchronously, so the save carries it, and the backend sends its
   * In Arbeit → Fertig notification as usual.
   */
  completeReady(): void {
    this.readyConfirmed = true;
    this.form()?.get('stateId')?.setValue(States.READY);
    this.readyConfirmed = false;
    this.save();
  }

  confirmDelete(): void {
    const instruction = this.instruction();
    if (!instruction) {
      return;
    }
    this.confirm.confirm({
      header: `Kurs #${instruction.id}`,
      message: 'Kurs endgültig löschen?',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Kurs löschen',
      rejectLabel: 'Abbrechen',
      accept: () => this.instructions.remove(instruction.id),
    });
  }
}
