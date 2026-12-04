import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { YouthList } from './youth-list';
import { ToursStore } from '../../../core/stores/tours.store';
import { SessionsStore } from '../../../core/stores/sessions.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { YouthRequirementsStore } from '../../../core/stores/requirements.store';
import { AuthService } from '../../../core/services/auth.service';
import { FeatureService } from '../../../core/services/feature.service';
import { PermissionLevel } from '../../../core/services/permission';
import { Collective, States } from '../../../models/value';
import { TourSummary } from '../../../models/tour';
import { SessionSummary } from '../../../models/session';

function tour(id: number, startDate: string, youthOnTour: boolean): TourSummary {
  return {
    id,
    reference: `T-${id}`,
    title: `Tour ${id}`,
    startDate,
    endDate: null,
    guideId: 1,
    teamIds: [],
    guide: '',
    ladiesOnly: false,
    winter: true,
    summer: false,
    youthOnTour,
    minQuantity: 0,
    maxQuantity: 0,
    curQuantity: 0,
    stateId: States.WORKING,
    url: '',
  };
}

function session(id: number, collectiveId: number, startDate: string, youth: boolean): SessionSummary {
  return {
    id,
    reference: `S-${id}`,
    title: `Termin ${id}`,
    startDate,
    guideId: 1,
    speaker: '',
    collectiveId,
    ladiesOnly: false,
    youth,
    stateId: States.WORKING,
    url: '',
  };
}

function collective(id: number, code: string, youth: boolean): Collective {
  return { id, code, title: code, name: code, managers: [], description: '', youth };
}

function setup(tours: TourSummary[], sessions: SessionSummary[], collectives: Collective[]) {
  const noop = () => undefined;
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: ToursStore, useValue: { summaries: signal(tours), ensureSummaries: noop } },
      { provide: SessionsStore, useValue: { summaries: signal(sessions), ensureSummaries: noop } },
      {
        provide: ValuesStore,
        useValue: {
          collectives: signal(collectives),
          stateById: signal(new Map()),
          loadValues: noop,
        },
      },
      { provide: NamesStore, useValue: { nameById: signal(new Map()), loadNames: noop } },
      { provide: YouthRequirementsStore, useValue: { load: noop } },
      { provide: FeatureService, useValue: { isEnabled: () => true } },
      {
        provide: AuthService,
        useValue: {
          permission: signal({ guideId: 1, permissionLevel: PermissionLevel.coordinator }),
          isCoordinatorOrAbove: signal(true),
        },
      },
    ],
  });
  return TestBed.createComponent(YouthList).componentInstance;
}

describe('YouthList', () => {
  it('collects youth tours, youth group dates and marked events, by date', () => {
    const list = setup(
      [tour(1, '2027-03-01', true), tour(2, '2027-01-01', false)],
      [
        session(10, 100, '2027-02-01', false), // Jugendgruppe, Termin noch ohne Häkchen
        session(11, 200, '2027-01-15', true), // Event mit Jugendbezug
        session(12, 200, '2027-01-20', false), // Event ohne
        session(13, 300, '2027-01-10', false), // andere Gruppe
      ],
      [collective(100, 'JUG', true), collective(200, 'EVT', false), collective(300, 'GRE', false)],
    );

    expect(list.rows().map((row) => [row.reference, row.kind])).toEqual([
      ['S-11', 'events'],
      ['S-10', 'sessions'],
      ['T-1', 'tours'],
    ]);
    expect(list.rows().map((row) => row.link)).toEqual([
      ['/events', '11'],
      ['/sessions', '10'],
      ['/tours', '1'],
    ]);
  });
});
