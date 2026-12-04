import { Component, OnInit, computed, effect, inject, signal, untracked } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Router, ActivatedRoute, RouterModule } from '@angular/router';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, FormsModule, ReactiveFormsModule } from '@angular/forms';

import { TableModule } from 'primeng/table';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { SelectModule } from 'primeng/select';
import { SelectButtonModule } from 'primeng/selectbutton';
import { DatePickerModule } from 'primeng/datepicker';
import { InputTextModule } from 'primeng/inputtext';
import { IconFieldModule } from 'primeng/iconfield';
import { InputIconModule } from 'primeng/inputicon';
import { TooltipModule } from 'primeng/tooltip';
import { ConfirmationService } from 'primeng/api';

import { InstructionsStore } from '../../../core/stores/instructions.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { AuthService } from '../../../core/services/auth.service';
import { ClaimService } from '../../../core/services/claim.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import { States, StatesGroup, getStatesOfGroup } from '../../../models/value';
import { InstructionSummary } from '../../../models/instruction';
import { toIsoDate } from '../../../shared/util/date';
import { endNotBeforeStartValidator } from '../../../shared/util/validators';
import { InstructionCreateDialog } from '../../../shared/dialogs/instruction-create-dialog/instruction-create-dialog';
import { ClaimDialog } from '../../../shared/dialogs/claim-dialog/claim-dialog';
import { ClaimButton, claimButton, claimStages, claimableState } from '../../../shared/util/claim-list';
import { ClaimStage } from '../../../models/claim';

interface InstructionRow extends InstructionSummary {
  stateName: string;
  /** Another trainer's course — greyed out and listed below one's own. */
  foreign: boolean;
}

/** Leitung oder Team -- beide bearbeiten den Termin. */
function leads(guideId: number | undefined, item: { guideId: number; teamIds?: number[] }): boolean {
  return guideId != null && (item.guideId === guideId || (item.teamIds ?? []).includes(guideId));
}

@Component({
  selector: 'avk-instruction-list',
  standalone: true,
  imports: [
    RouterModule,
    ReactiveFormsModule,
    FormsModule,
    DatePipe,
    TableModule,
    ButtonModule,
    DialogModule,
    SelectModule,
    SelectButtonModule,
    DatePickerModule,
    InputTextModule,
    IconFieldModule,
    InputIconModule,
    TooltipModule,
    ClaimDialog,
    InstructionCreateDialog,
  ],
  templateUrl: './instruction-list.html',
  styleUrl: '../../../shared/styles/list-page.scss',
})
export class InstructionList implements OnInit {
  private instructions = inject(InstructionsStore);
  private values = inject(ValuesStore);
  private names = inject(NamesStore);
  private auth = inject(AuthService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private fb = inject(FormBuilder);
  private confirm = inject(ConfirmationService);
  private features = inject(FeatureService);
  private claims = inject(ClaimService);

  readonly part = toSignal(this.route.fragment, { initialValue: null });
  readonly stateGroup = signal<StatesGroup>(StatesGroup.Active);

  readonly partOptions = [
    { label: 'Alle', value: null },
    { label: 'Sommer', value: 'summer' },
    { label: 'Winter', value: 'winter' },
    { label: 'Indoor', value: 'indoor' },
  ];

  readonly stateGroupOptions = [
    { label: 'Aktive Kurse', value: StatesGroup.Active },
    { label: 'Alle Kurse', value: StatesGroup.All },
    { label: 'Fertige Kurse', value: StatesGroup.Ready },
    { label: 'Durchgeführte Kurse', value: StatesGroup.Done },
  ];

  private readonly permission = this.auth.permission;

  readonly canAdd = this.auth.isCoordinatorOrAbove;

  readonly rows = computed<InstructionRow[]>(() => {
    const part = this.part();
    const group = getStatesOfGroup(this.stateGroup());
    const stateMap = this.values.stateById();
    const nameMap = this.names.nameById();
    const perm = this.permission();
    const isGuide = this.auth.isGuideOnly();

    const rows = this.instructions
      .summaries()
      .filter(
        (t) =>
          (part === 'winter' && t.winter) ||
          (part === 'summer' && t.summer) ||
          (part === 'indoor' && t.indoor) ||
          !part,
      )
      .filter((t) => group.includes(t.stateId))
      .map((t) => {
        const name = nameMap.get(t.guideId);
        return {
          ...t,
          stateName: stateMap.get(t.stateId)?.state ?? '',
          guide: name ? `${name.firstName} ${name.lastName}` : '',
          // Only trainers get the own/foreign split; for everyone else the
          // list stays a plain, uniformly styled list.
          foreign: isGuide && !leads(perm.guideId, t),
        };
      });

    // Trainers see their own courses first, the rest greyed out below. Both
    // partitions keep the incoming order.
    return isGuide
      ? [...rows.filter((r) => !r.foreign), ...rows.filter((r) => r.foreign)]
      : rows;
  });

  // create dialog (shared component)
  readonly showCreate = signal(false);

  // clone dialog
  readonly showClone = signal(false);
  readonly cloneForm = this.fb.group({
    instructionId: this.fb.control<number | null>(null),
    startDate: this.fb.control<Date | null>(null),
    endDate: this.fb.control<Date | null>(null, endNotBeforeStartValidator()),
  });

  // --- Abrechnung (Beta-Schalter "claim") ---
  readonly claimEnabled = computed(() => this.features.isEnabled(FeatureKey.claim));
  /** Wozu der Nutzer selbst schon eine Abrechnung eingereicht hat, und wie weit sie ist. */
  readonly claimed = signal<ReadonlyMap<number, ClaimStage>>(new Map());
  readonly claimEventId = signal<number | null>(null);
  readonly showClaim = signal(false);

  constructor() {
    // Erst laden, wenn der Schalter an ist -- die Schalter kommen nach dem Login.
    effect(() => {
      if (this.claimEnabled()) {
        untracked(() => this.loadClaimed());
      }
    });
    // The end-date validator reads the start date, so moving the start has to
    // re-run it — otherwise a newly created overlap would go unflagged.
    this.cloneForm.controls.startDate.valueChanges
      .pipe(takeUntilDestroyed())
      .subscribe(() =>
        this.cloneForm.controls.endDate.updateValueAndValidity({ emitEvent: false }),
      );
  }

  ngOnInit(): void {
    // ensureSummaries: a hard reload here would overwrite locally synced,
    // not-yet-saved detail edits; every save refreshes the summaries anyway.
    this.instructions.ensureSummaries();
    this.values.loadValues();
    this.names.loadNames();
  }

  setPart(value: string | null): void {
    void this.router.navigate(['/instructions'], { fragment: value ?? undefined });
  }

  canModify(row: InstructionSummary): boolean {
    const perm = this.permission();
    return (
      this.auth.isCoordinatorOrAbove() ||
      leads(perm.guideId, row)
    );
  }

  canDelete(row: InstructionSummary): boolean {
    return (
      this.auth.isCoordinatorOrAbove() &&
      !getStatesOfGroup(StatesGroup.Finished).includes(row.stateId as States)
    );
  }

  select(row: InstructionSummary): void {
    if (this.canModify(row)) {
      void this.router.navigate(['/instructions', row.id]);
    }
  }

  /**
   * Abrechnen dürfen Leitung, Team und Geschäftsstelle, sobald der Termin
   * durchgeführt oder verschoben ist; das Backend prüft dasselbe noch einmal.
   */
  canClaim(item: InstructionSummary): boolean {
    return (
      this.claimEnabled() &&
      claimableState(item.stateId) &&
      (this.auth.isOfficeOrAbove() || leads(this.permission().guideId, item))
    );
  }

  claimButton(id: number): ClaimButton {
    return claimButton(this.claimed().get(id));
  }

  openClaim(item: InstructionSummary): void {
    this.claimEventId.set(item.id);
    this.showClaim.set(true);
  }

  /** Nach dem Schließen neu laden: vielleicht wurde gerade eingereicht. */
  claimVisibleChange(visible: boolean): void {
    this.showClaim.set(visible);
    if (!visible) {
      this.loadClaimed();
    }
  }

  private loadClaimed(): void {
    this.claims.submissions({ mine: true }).subscribe({
      next: (list) => this.claimed.set(claimStages(list, 'course')),
      error: () => this.claimed.set(new Map()),
    });
  }

  openClone(row: InstructionSummary): void {
    this.cloneForm.reset();
    this.cloneForm.patchValue({ instructionId: row.id });
    this.showClone.set(true);
  }

  clone(): void {
    const value = this.cloneForm.getRawValue();
    if (!value.instructionId || !value.startDate) {
      return;
    }
    this.instructions.cloneById({
      id: value.instructionId,
      startDate: toIsoDate(value.startDate)!,
      endDate: toIsoDate(value.endDate),
    });
    this.showClone.set(false);
  }

  confirmDelete(row: InstructionSummary): void {
    this.confirm.confirm({
      header: 'Kursaktion',
      message: `Kurs ${row.reference} endgültig löschen?`,
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Kurs löschen',
      rejectLabel: 'Abbrechen',
      accept: () => this.instructions.remove(row.id),
    });
  }
}