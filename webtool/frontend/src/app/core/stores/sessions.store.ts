import { inject } from '@angular/core';
import { Router } from '@angular/router';
import {
  signalStore,
  withState,
  withComputed,
  withMethods,
  patchState,
} from '@ngrx/signals';
import {
  withEntities,
  setEntity,
  updateEntity,
  removeEntity,
} from '@ngrx/signals/entities';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { EMPTY, pipe, switchMap, tap } from 'rxjs';
import { MessageService } from 'primeng/api';
import { SessionService, CreateSessionPayload } from '../services/session.service';
import { EventsStore } from './events.store';
import { ValuesStore } from './values.store';
import { sessionSection } from '../../models/value';
import { Session, SessionSummary, RawSession } from '../../models/session';
import { Event } from '../../models/event';
import { SaveError, describeSaveError, describeSaveErrors } from '../../shared/util/save-error';

interface SessionsState {
  summaries: SessionSummary[];
  summariesLoaded: boolean;
  lastSaveErrors: SaveError[];
}

const initial: SessionsState = { summaries: [], summariesLoaded: false, lastSaveErrors: [] };

export const SessionsStore = signalStore(
  { providedIn: 'root' },
  withState<SessionsState>(initial),
  withEntities<Session>(),
  withComputed((store) => ({
    sessionById: store.entityMap,
  })),
  withMethods((store) => {
    // Events (Gruppe EVT) haben ihren eigenen Abschnitt /events.
    const values = inject(ValuesStore);
    const sectionOf = (collectiveId: number | undefined) =>
      sessionSection(collectiveId, values.collectives());
    const service = inject(SessionService);
    const eventsStore = inject(EventsStore);
    const router = inject(Router);
    const messages = inject(MessageService);

    function rawToEntity(raw: RawSession): Session {
      eventsStore.addEvent(raw.session);
      const { session, ...rest } = raw as RawSession & Record<string, unknown>;
      return {
        ...(rest as Omit<Session, 'sessionId'>),
        sessionId: raw.session.id,
      };
    }

    function buildSaveBody(session: Session): unknown {
      const [event] = eventsStore.eventsByIds([session.sessionId]);
      return { ...session, session: event };
    }

    function buildCloneBody(raw: RawSession): unknown {
      const session = { ...raw.session };
      delete (session as Record<string, unknown>)['id'];
      const flat = { ...raw } as Record<string, unknown>;
      delete flat['session'];
      delete flat['id'];
      delete flat['reference'];
      flat['stateId'] = 1;
      // Das Öffnungsdatum gehört zum alten Termin; der Haken "Gruppe on Tour" bleibt.
      flat['openFrom'] = null;
      return { ...flat, session };
    }

    /**
     * Mirrors the summary-visible subset of a local edit into the list row,
     * so the list views update immediately instead of after the next save.
     */
    function syncSummary(id: number, changes: Partial<SessionSummary>): void {
      const defined = Object.fromEntries(
        Object.entries(changes).filter(([, value]) => value !== undefined),
      );
      if (Object.keys(defined).length === 0) {
        return;
      }
      patchState(store, {
        summaries: store
          .summaries()
          .map((s) => (s.id === id ? { ...s, ...defined } : s)),
      });
    }

    const loadSummaries = rxMethod<void>(
      pipe(
        switchMap(() =>
          service.getSessionSummaries().pipe(
            tap((summaries) =>
              patchState(store, { summaries, summariesLoaded: true }),
            ),
          ),
        ),
      ),
    );

    const loadSession = rxMethod<number>(
      pipe(
        switchMap((id) =>
          service.getSession(id).pipe(
            tap((raw) => {
              if (raw) {
                patchState(store, setEntity(rawToEntity(raw)));
              }
            }),
          ),
        ),
      ),
    );

    const create = rxMethod<CreateSessionPayload>(
      pipe(
        switchMap((payload) =>
          service.createSession(payload).pipe(
            tap((created) => {
              if (created.id !== 0) {
                loadSummaries();
                void router.navigate([sectionOf(created.collectiveId), created.id]);
              } else {
                messages.add({
                  severity: 'error',
                  summary: 'Erstellung fehlgeschlagen',
                  detail: 'Der Gruppentermin konnte nicht angelegt werden.',
                });
              }
            }),
          ),
        ),
      ),
    );

    const cloneById = rxMethod<number>(
      pipe(
        switchMap((id) =>
          service.getSession(id).pipe(
            switchMap((raw) => {
              if (!raw) {
                return EMPTY;
              }
              return service.cloneSession(buildCloneBody(raw)).pipe(
                tap((created) => {
                  if (created.id !== 0) {
                    loadSummaries();
                    void router.navigate([sectionOf(created.collectiveId), created.id]);
                  } else {
                    messages.add({
                      severity: 'error',
                      summary: 'Klonen fehlgeschlagen',
                      detail: 'Der Gruppentermin konnte nicht kopiert werden.',
                    });
                  }
                }),
              );
            }),
          ),
        ),
      ),
    );

    const remove = rxMethod<number>(
      pipe(
        switchMap((id) =>
          service.deleteSession(id).pipe(
            tap((ok) => {
              if (ok) {
                const section = sectionOf(
                  store.entityMap()[id]?.collectiveId ??
                    store.summaries().find((s) => s.id === id)?.collectiveId,
                );
                patchState(store, removeEntity(id));
                loadSummaries();
                void router.navigate([section]);
              }
            }),
          ),
        ),
      ),
    );

    const save = rxMethod<{ session: Session; silent?: boolean; onSaved?: () => void }>(
      pipe(
        switchMap(({ session, silent, onSaved }) =>
          service.upsertSession(session.id, buildSaveBody(session)).pipe(
            tap(({ data, errors }) => {
              if (data) {
                patchState(store, setEntity(rawToEntity(data)), { lastSaveErrors: [] });
                // Runs only after a successful save, e.g. to open the homepage preview.
                onSaved?.();
                loadSummaries();
                if (!silent) {
                  messages.add({
                    severity: 'success',
                    summary: 'Gespeichert',
                    detail: 'Der Gruppentermin wurde gespeichert.',
                  });
                }
              } else {
                patchState(store, { lastSaveErrors: errors });
                messages.add({
                  severity: 'error',
                  summary: 'Speichern fehlgeschlagen',
                  detail: errors.length
                    ? `Fehlerhafte Felder: ${errors.map((e) => describeSaveError(e)).join(', ')}`
                    : 'Bitte erneut versuchen oder die Seite neu laden.',
                  life: 10000,
                });
              }
            }),
          ),
        ),
      ),
    );

    /** Fertig → In Arbeit, so the guide can edit again; `onDone` runs after success. */
    const reopen = rxMethod<{ id: number; onDone?: () => void }>(
      pipe(
        switchMap(({ id, onDone }) =>
          service.reopenSession(id).pipe(
            tap(({ data, errors }) => {
              if (data) {
                patchState(store, setEntity(rawToEntity(data)), { lastSaveErrors: [] });
                loadSummaries();
                onDone?.();
                messages.add({
                  severity: 'success',
                  summary: 'Wieder in Arbeit',
                  detail: 'Der Gruppentermin kann wieder bearbeitet werden.',
                });
              } else {
                messages.add({
                  severity: 'error',
                  summary: 'Zurücksetzen fehlgeschlagen',
                  detail: describeSaveErrors(errors, 'Bitte die Seite neu laden.'),
                  life: 10000,
                });
              }
            }),
          ),
        ),
      ),
    );

    return {
      loadSummaries,
      reopen,
      ensureSummaries(): void {
        if (!store.summariesLoaded()) {
          loadSummaries();
        }
      },
      loadSession,
      updateLocal(id: number, changes: Partial<Session>): void {
        patchState(store, updateEntity({ id, changes }));
        syncSummary(id, {
          guideId: changes.guideId,
          speaker: changes.speaker,
          ladiesOnly: changes.ladiesOnly,
          youth: changes.youth,
          stateId: changes.stateId,
        } as Partial<SessionSummary>);
      },
      updateEventLocal(id: number, changes: Partial<Event>): void {
        eventsStore.updateEvent(id, changes);
        // The event carries the title column of the list, so mirror it into
        // the summary instead of waiting for the next save.
        const session = store.entities().find((s) => s.sessionId === id);
        if (session) {
          syncSummary(session.id, {
            title: changes.title,
            startDate: changes.startDate,
          } as Partial<SessionSummary>);
        }
      },
      create,
      cloneById,
      remove,
      save,
    };
  }),
);