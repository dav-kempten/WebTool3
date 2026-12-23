import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { of } from 'rxjs';
import { vi } from 'vitest';
import { RequirementPanel } from './requirement-panel';
import { RequirementsStore } from '../../../core/stores/requirements.store';
import { RequirementService } from '../../../core/services/requirement.service';
import { AuthService } from '../../../core/services/auth.service';
import { PermissionLevel } from '../../../core/services/permission';
import { ToursStore } from '../../../core/stores/tours.store';
import { InstructionsStore } from '../../../core/stores/instructions.store';
import { SessionsStore } from '../../../core/stores/sessions.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { TourCreateDialog } from '../../../shared/dialogs/tour-create-dialog/tour-create-dialog';
import { InstructionCreateDialog } from '../../../shared/dialogs/instruction-create-dialog/instruction-create-dialog';
import { Category, Collective, Topic } from '../../../models/value';
import { RequirementEntry, RequirementGroup, RequirementOverview } from '../../../models/requirement';

function entry(partial: Partial<RequirementEntry>): RequirementEntry {
  return {
    id: 1,
    categoryId: 1,
    code: 'SKT',
    name: 'Skitour',
    minimum: 0,
    maximum: 0,
    actual: 0,
    comment: '',
    ...partial,
  };
}

function overview(entries: RequirementEntry[], unplanned: RequirementEntry[] = []) {
  const sum = (key: 'minimum' | 'maximum' | 'actual') =>
    entries.reduce((total, row) => total + row[key], 0);
  const group = {
    kind: 'tour' as const,
    label: 'Touren',
    minimum: sum('minimum'),
    maximum: sum('maximum'),
    actual: sum('actual'),
    entries,
    unplanned,
  };
  return {
    season: '2027',
    periodStart: '2026-12-01',
    periodEnd: '2027-11-30',
    sections: [
      {
        part: 'winter' as const,
        label: 'Winter 2026/27',
        minimum: group.minimum,
        maximum: group.maximum,
        actual: group.actual,
        groups: [group],
      },
    ],
  } satisfies RequirementOverview;
}

/** The first group of the first section — what most of these tests look at. */
function group(data: RequirementOverview) {
  return panel(data).sections()[0].groups[0];
}

function panel(data: RequirementOverview) {
  return fixture(data).componentInstance;
}

const categories = [
  { id: 1, code: 'SKT', name: 'Skitour', tour: true, winter: true },
] as Category[];
const topics = [{ id: 7, code: 'YGA', title: 'Yoga' }] as Topic[];
const collectives = [
  { id: 99, code: 'EVT', title: 'Event', managers: [5] },
  { id: 147, code: 'JEV', title: 'Jugend Event', managers: [5] },
] as Collective[];

function fixture(data: RequirementOverview, level = PermissionLevel.guide, guideId = 5) {
  TestBed.configureTestingModule({
    providers: [
      { provide: RequirementService, useValue: { getOverview: () => of(data) } },
      {
        provide: AuthService,
        useValue: {
          permission: signal({ permissionLevel: level, guideId }),
          isGuideOnly: signal(level === PermissionLevel.guide),
          isGuideOrAbove: signal(level >= PermissionLevel.guide),
          isCoordinatorOrAbove: signal(level >= PermissionLevel.coordinator),
          isOfficeOrAbove: signal(level >= PermissionLevel.staff),
        },
      },
      {
        provide: ValuesStore,
        useValue: {
          loadValues: () => undefined,
          categories: signal(categories),
          categoryById: signal(new Map(categories.map((c) => [c.id, c]))),
          topics: signal(topics),
          topicById: signal(new Map(topics.map((t) => [t.id, t]))),
          collectives: signal(collectives),
        },
      },
      { provide: ToursStore, useValue: { create: vi.fn() } },
      { provide: InstructionsStore, useValue: { create: vi.fn() } },
      { provide: SessionsStore, useValue: { create: vi.fn() } },
    ],
  });
  TestBed.inject(RequirementsStore).load();
  return TestBed.createComponent(RequirementPanel);
}

/** The same overview with its one group turned into another kind and season. */
function as(
  data: RequirementOverview,
  kind: RequirementGroup['kind'],
  part: 'winter' | 'other' = 'winter',
): RequirementOverview {
  const [section] = data.sections;
  return { ...data, sections: [{ ...section, part, groups: [{ ...section.groups[0], kind }] }] };
}

describe('RequirementPanel', () => {
  afterEach(() => TestBed.inject(RequirementsStore).reset());

  it('keeps a span as its two bounds and scales the bar to the upper one', () => {
    const [row] = group(overview([entry({ minimum: 10, maximum: 12, actual: 6 })])).rows;

    expect(row.target).toBe('10–12');
    expect(row.fill).toBe(50); // 6 von 12
    expect(row.tick).toBe(83); // die 10 auf einer Skala bis 12
    expect(row.note).toBe('noch 4');
  });

  it('shows an exact target without a tick', () => {
    const [row] = group(overview([entry({ minimum: 4, maximum: 4, actual: 1 })])).rows;

    expect(row.target).toBe('4');
    expect(row.tick).toBeNull();
    expect(row.fill).toBe(25);
  });

  it('separates nothing entered from partly entered from met', () => {
    const { rows } = group(
      overview([
        entry({ code: 'A', minimum: 4, maximum: 4, actual: 0 }),
        entry({ code: 'B', minimum: 4, maximum: 4, actual: 2 }),
        entry({ code: 'C', minimum: 4, maximum: 4, actual: 4 }),
      ]),
    );

    expect(rows.map((row) => row.status)).toEqual(['open', 'short', 'met']);
    expect(rows.map((row) => row.note)).toEqual(['noch 4', 'noch 2', 'erfüllt']);
  });

  it('counts a surplus as met and never fills past the track', () => {
    const [row] = group(overview([entry({ minimum: 2, maximum: 2, actual: 5 })])).rows;

    expect(row.status).toBe('met');
    expect(row.fill).toBe(100);
    expect(row.note).toBe('erfüllt');
  });

  it('measures the donut against the lower bound of the whole group', () => {
    const tours = group(
      overview([
        entry({ code: 'A', minimum: 10, maximum: 12, actual: 5 }),
        entry({ code: 'B', minimum: 10, maximum: 10, actual: 5 }),
      ]),
    );

    expect(tours.percent).toBe(50);
    expect(tours.missing).toBe(10);
    expect(tours.status).toBe('short');
  });

  it('pairs every status with an icon, so colour never carries it alone', () => {
    const { rows } = group(
      overview([
        entry({ code: 'A', minimum: 1, maximum: 1, actual: 0 }),
        entry({ code: 'B', minimum: 1, maximum: 1, actual: 1 }),
      ]),
    );

    expect(rows.every((row) => row.icon.startsWith('pi pi-'))).toBe(true);
    expect(new Set(rows.map((row) => row.icon)).size).toBe(2);
  });

  it('keeps kinds without a target out of the rows but reports their total', () => {
    const tours = group(
      overview(
        [entry({ code: 'SKT', minimum: 5, maximum: 5, actual: 2 })],
        [
          entry({ id: null, code: 'BGT', name: 'Bergtour', actual: 32 }),
          entry({ id: null, code: 'KSG', name: 'Klettersteig', actual: 2 }),
        ],
      ),
    );

    expect(tours.rows.map((row) => row.code)).toEqual(['SKT']);
    expect(tours.unplannedLabel).toBe('34 Veranstaltungen in 2 Arten ohne Bedarfsvorgabe');
    expect(tours.actual).toBe(2);
  });

  it('declines the note for a single event of a single kind', () => {
    const tours = group(
      overview(
        [entry({ code: 'SKT', minimum: 5, maximum: 5, actual: 2 })],
        [entry({ id: null, code: 'BGT', name: 'Bergtour', actual: 1 })],
      ),
    );

    expect(tours.unplannedLabel).toBe('1 Veranstaltung in 1 Art ohne Bedarfsvorgabe');
  });

  it('says so when a season has no targets at all', () => {
    const view = panel(overview([]));

    expect(view.hasTargets()).toBe(false);
    expect(view.season()).toBe('2027');
  });

  it('carries the counted program year, which is not the calendar year', () => {
    const view = panel(overview([entry({ minimum: 1, maximum: 1, actual: 0 })]));

    expect(view.periodStart()).toBe('2026-12-01');
    expect(view.periodEnd()).toBe('2027-11-30');
  });

  it('sums a section and spells its stand out for the collapsed header', () => {
    const [section] = panel(
      overview([
        entry({ code: 'A', minimum: 10, maximum: 10, actual: 4 }),
        entry({ code: 'B', minimum: 5, maximum: 5, actual: 1 }),
      ]),
    ).sections();

    expect(section.label).toBe('Winter 2026/27');
    expect(section.summary).toBe('Touren 5/15');
    expect(section.missing).toBe(10);
    expect(section.status).toBe('short');
  });

  it('offers "Anlegen" only while the target is not met, and shows a comment', () => {
    const view = fixture(
      overview([
        entry({ code: 'A', minimum: 2, maximum: 4, actual: 1, comment: 'Bitte unter der Woche' }),
        entry({ code: 'B', minimum: 2, maximum: 4, actual: 2 }),
      ]),
    );
    view.detectChanges();
    const element = view.nativeElement as HTMLElement;

    const buttons = [...element.querySelectorAll<HTMLButtonElement>('.avk-req-create')];
    expect(buttons.map((button) => button.disabled)).toEqual([false, true]);
    const comments = [...element.querySelectorAll('.avk-req-comment')];
    expect(comments.map((comment) => comment.textContent)).toEqual(['Bitte unter der Woche']);
  });

  it('opens the tour dialog on the kind and marks youth tours as such', async () => {
    const view = fixture(as(overview([entry({ minimum: 2, maximum: 2 })]), 'youth'));
    view.detectChanges();
    (view.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.avk-req-create')!.click();
    view.detectChanges();

    const dialog = view.debugElement.query(By.directive(TourCreateDialog))
      .componentInstance as TourCreateDialog;
    expect(dialog.visible()).toBe(true);
    dialog.onOpen();
    expect(dialog.form.value.categoryId).toBe(1);

    dialog.form.patchValue({ startDate: new Date(2027, 1, 10), deadline: new Date(2027, 1, 1) });
    dialog.create();
    expect(TestBed.inject(ToursStore).create).toHaveBeenCalledWith(
      expect.objectContaining({ categoryId: 1, youthOnTour: true, guideId: 5 }),
    );
  });

  it('offers a year-round topic in the course dialog when it is the one asked for', () => {
    const data = as(overview([entry({ categoryId: 7, minimum: 1, maximum: 1 })]), 'instruction', 'other');
    const view = fixture(data, PermissionLevel.coordinator);
    view.detectChanges();
    const component = view.componentInstance;
    component.create(component.sections()[0].groups[0].rows[0]);
    view.detectChanges();

    const dialog = view.debugElement.query(By.directive(InstructionCreateDialog))
      .componentInstance as InstructionCreateDialog;
    dialog.onOpen();
    expect(dialog.form.value.topicId).toBe(7);
    expect(dialog.topicGroups().map((g) => g.label)).toEqual(['Ganzjährig']);
  });

  it.each([
    ['tour', 'winter', 1, 'SKT', PermissionLevel.guide, true],
    ['tour', 'winter', 1, 'SKT', PermissionLevel.unknown, false],
    ['instruction', 'other', 7, 'YGA', PermissionLevel.guide, false],
    ['instruction', 'other', 7, 'YGA', PermissionLevel.coordinator, true],
    ['event', 'other', 99, 'EVT', PermissionLevel.coordinator, false],
    ['event', 'other', 99, 'EVT', PermissionLevel.staff, true],
    ['event', 'other', 147, 'JEV', PermissionLevel.guide, true],
  ] as const)('%s in %s (%i %s) for level %i: %s', (kind, part, categoryId, code, level, allowed) => {
    const data = as(overview([entry({ categoryId, code, minimum: 1, maximum: 1 })]), kind, part);
    const [row] = fixture(data, level).componentInstance.sections()[0].groups[0].rows;
    expect(row.canCreate).toBe(allowed);
  });
});
