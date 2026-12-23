import { Component, computed, inject, input, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { CardModule } from 'primeng/card';
import { ButtonModule } from 'primeng/button';
import {
  RequirementsStore,
  YouthRequirementsStore,
} from '../../../core/stores/requirements.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { AuthService } from '../../../core/services/auth.service';
import { EVENTS_COLLECTIVE_CODE } from '../../../models/value';
import { TourCreateDialog } from '../../../shared/dialogs/tour-create-dialog/tour-create-dialog';
import { InstructionCreateDialog } from '../../../shared/dialogs/instruction-create-dialog/instruction-create-dialog';
import {
  SessionCreateDialog,
  creatableCollectives,
} from '../../../shared/dialogs/session-create-dialog/session-create-dialog';
import {
  RequirementEntry,
  RequirementGroup,
  RequirementScope,
  RequirementSection,
} from '../../../models/requirement';

/**
 * Where one kind of event stands against its target. Carried as data rather
 * than derived in the template, because it drives the colour, the icon and the
 * wording together — a status is never signalled by colour alone.
 */
export type RequirementStatus = 'met' | 'short' | 'open';

export interface RequirementRow {
  kind: RequirementGroup['kind'];
  categoryId: number;
  code: string;
  name: string;
  actual: number;
  minimum: number;
  maximum: number;
  status: RequirementStatus;
  /** Share of the track the bar fills, 0-100. */
  fill: number;
  /** Where the lower bound sits on the track, or null when the target is exact. */
  tick: number | null;
  /** "10–12" or "4". */
  target: string;
  /** "noch 5" or "erfüllt". */
  note: string;
  icon: string;
  hint: string;
  comment: string;
  /** Whether this person may create events of this kind at all. */
  canCreate: boolean;
  createHint: string;
}

export interface RequirementGroupView {
  kind: string;
  label: string;
  actual: number;
  minimum: number;
  maximum: number;
  /** Progress towards the lower bound, capped at 100 for the donut. */
  percent: number;
  status: RequirementStatus;
  missing: number;
  rows: RequirementRow[];
  unplanned: RequirementEntry[];
  /** "3 Veranstaltungen in 2 Arten ohne Bedarfsvorgabe", correctly declined. */
  unplannedLabel: string;
}

export interface RequirementSectionView {
  part: string;
  label: string;
  actual: number;
  minimum: number;
  missing: number;
  status: RequirementStatus;
  /** "Kurse 22/49 · Touren 5/68" — readable while the block is collapsed. */
  summary: string;
  groups: RequirementGroupView[];
}

/** What a row's "Anlegen" button creates, for its tooltip. */
const CREATE_LABELS: Record<RequirementGroup['kind'], string> = {
  instruction: 'Kurs',
  tour: 'Tour',
  youth: 'Tour „Jugend on Tour“',
  event: 'Event',
};

const STATUS_ICONS: Record<RequirementStatus, string> = {
  met: 'pi pi-check-circle',
  short: 'pi pi-exclamation-circle',
  open: 'pi pi-times-circle',
};

const STATUS_LABELS: Record<RequirementStatus, string> = {
  met: 'Bedarf gedeckt',
  short: 'noch offen',
  open: 'nichts eingestellt',
};

function statusOf(actual: number, minimum: number): RequirementStatus {
  if (actual >= minimum) {
    return 'met';
  }
  return actual === 0 ? 'open' : 'short';
}

function unplannedLabel(entries: RequirementEntry[]): string {
  const events = entries.reduce((sum, entry) => sum + entry.actual, 0);
  const kinds = entries.length;
  return (
    `${events} ${events === 1 ? 'Veranstaltung' : 'Veranstaltungen'}` +
    ` in ${kinds} ${kinds === 1 ? 'Art' : 'Arten'} ohne Bedarfsvorgabe`
  );
}

function percentOf(actual: number, target: number): number {
  if (target <= 0) {
    return actual > 0 ? 100 : 0;
  }
  return Math.min(100, Math.round((actual / target) * 100));
}

@Component({
  selector: 'avk-requirement-panel',
  standalone: true,
  imports: [
    CardModule,
    ButtonModule,
    DatePipe,
    TourCreateDialog,
    InstructionCreateDialog,
    SessionCreateDialog,
  ],
  templateUrl: './requirement-panel.html',
  styleUrl: './requirement-panel.scss',
})
export class RequirementPanel {
  /** `all` on the dashboard, `youth` in the youth section ("Jugend on Tour"). */
  readonly scope = input<RequirementScope>('all');

  private allStore = inject(RequirementsStore);
  private youthStore = inject(YouthRequirementsStore);
  private values = inject(ValuesStore);
  private auth = inject(AuthService);
  private readonly store = computed(() =>
    this.scope() === 'youth' ? this.youthStore : this.allStore,
  );

  readonly youth = computed(() => this.scope() === 'youth');
  readonly season = computed(() => this.store().season());
  readonly periodStart = computed(() => this.store().periodStart());
  readonly periodEnd = computed(() => this.store().periodEnd());
  readonly loading = computed(() => this.store().loading());
  readonly loaded = computed(() => this.store().loaded());
  readonly failed = computed(() => this.store().failed());

  readonly statusLabels = STATUS_LABELS;
  readonly statusIcons = STATUS_ICONS;
  readonly legend: RequirementStatus[] = ['open', 'short', 'met'];

  readonly sections = computed<RequirementSectionView[]>(() =>
    this.store().sections().map((section) => this.toSection(section)),
  );

  /** True once there is a target to show — an empty season says so instead. */
  readonly hasTargets = computed(() =>
    this.sections().some((section) =>
      section.groups.some((group) => group.rows.length > 0),
    ),
  );

  /** The row whose "Anlegen" was pressed; presets the dialogs below. */
  readonly creating = signal<RequirementRow | null>(null);
  readonly showTour = signal(false);
  readonly showInstruction = signal(false);
  readonly showSession = signal(false);

  readonly presetId = computed(() => this.creating()?.categoryId ?? null);
  readonly createsYouth = computed(() => this.creating()?.kind === 'youth');
  /** EVT has its own dialog variant; JEV is created like any group date. */
  readonly createsEvent = computed(() => this.creating()?.code === EVENTS_COLLECTIVE_CODE);

  create(row: RequirementRow): void {
    this.creating.set(row);
    if (row.kind === 'instruction') {
      this.showInstruction.set(true);
    } else if (row.kind === 'event') {
      this.showSession.set(true);
    } else {
      this.showTour.set(true);
    }
  }

  /** The same rules the backend applies when the event is posted. */
  private canCreate(
    kind: RequirementGroup['kind'],
    part: RequirementSection['part'],
    entry: RequirementEntry,
  ): boolean {
    if (kind === 'event') {
      return entry.code === EVENTS_COLLECTIVE_CODE
        ? this.auth.isOfficeOrAbove()
        : creatableCollectives(this.values.collectives(), this.auth.permission()).some(
            (collective) => collective.id === entry.categoryId,
          );
    }
    // Trainers only lead summer and winter courses themselves.
    return kind === 'instruction' && part === 'other'
      ? this.auth.isCoordinatorOrAbove()
      : this.auth.isGuideOrAbove();
  }

  refresh(): void {
    this.store().load();
  }

  private toSection(section: RequirementSection): RequirementSectionView {
    const groups = section.groups.map((group) => this.toView(group, section.part));
    return {
      part: section.part,
      label: section.label,
      actual: section.actual,
      minimum: section.minimum,
      missing: Math.max(0, section.minimum - section.actual),
      status: statusOf(section.actual, section.minimum),
      summary: groups
        .filter((group) => group.rows.length > 0)
        .map((group) => `${group.label} ${group.actual}/${group.minimum}`)
        .join(' · '),
      groups,
    };
  }

  private toView(
    group: RequirementGroup,
    part: RequirementSection['part'],
  ): RequirementGroupView {
    const missing = Math.max(0, group.minimum - group.actual);
    return {
      kind: group.kind,
      label: group.label,
      actual: group.actual,
      minimum: group.minimum,
      maximum: group.maximum,
      percent: percentOf(group.actual, group.minimum),
      status: statusOf(group.actual, group.minimum),
      missing,
      rows: group.entries.map((entry) =>
        this.toRow(entry, group.kind, this.canCreate(group.kind, part, entry)),
      ),
      unplanned: group.unplanned,
      unplannedLabel: unplannedLabel(group.unplanned),
    };
  }

  private toRow(
    entry: RequirementEntry,
    kind: RequirementGroup['kind'],
    canCreate: boolean,
  ): RequirementRow {
    const { actual, minimum, maximum, name, code } = entry;
    const status = statusOf(actual, minimum);
    // The track runs to the upper bound, so a span shows its headroom; the tick
    // marks where the target is actually met.
    const track = Math.max(maximum, 1);
    const missing = minimum - actual;
    const target = maximum > minimum ? `${minimum}–${maximum}` : `${minimum}`;

    return {
      kind,
      categoryId: entry.categoryId,
      code,
      name,
      actual,
      minimum,
      maximum,
      status,
      fill: percentOf(actual, track),
      tick: maximum > minimum ? Math.round((minimum / track) * 100) : null,
      target,
      note: missing > 0 ? `noch ${missing}` : 'erfüllt',
      icon: STATUS_ICONS[status],
      hint:
        missing > 0
          ? `${name}: ${actual} von ${target} eingestellt, ${missing} fehlen noch`
          : `${name}: ${actual} von ${target} eingestellt, Bedarf gedeckt`,
      comment: entry.comment,
      canCreate,
      createHint:
        status === 'met'
          ? `${name}: Bedarf gedeckt`
          : `${CREATE_LABELS[kind]} anlegen: ${name}`,
    };
  }
}
