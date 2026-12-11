import { Routes } from '@angular/router';
import { authGuard, loginGuard, officeGuard } from './core/guards/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    canActivate: [loginGuard],
    loadComponent: () => import('./features/login/login').then((m) => m.Login),
  },
  // Fragebögen für Interessierte: ohne Login, nur über ihren Link (server/interest.py).
  {
    path: 'mitmachen/:key',
    loadComponent: () =>
      import('./features/interest/interest-form/interest-form').then((m) => m.InterestFormPage),
  },
  // Alles andere nur angemeldet, siehe authGuard.
  {
    path: '',
    canActivateChild: [authGuard],
    children: [
      {
        path: 'dashboard',
        loadComponent: () =>
          import('./features/dashboard/dashboard').then((m) => m.Dashboard),
        data: { breadcrumb: 'Dashboard' },
      },
      // Abrechnungen: nur Geschäftsstelle und Administratoren (server/claim_office.py).
      {
        path: 'claims',
        canActivate: [officeGuard],
        data: { breadcrumb: 'Abrechnungen' },
        loadComponent: () =>
          import('./features/claims/claim-desk/claim-desk').then((m) => m.ClaimDesk),
      },
      {
        path: 'tours',
        data: { breadcrumb: 'Touren' },
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./features/tours/tour-list/tour-list').then((m) => m.TourList),
            pathMatch: 'full',
          },
          {
            path: ':id',
            loadComponent: () =>
              import('./features/tours/tour-detail/tour-detail').then((m) => m.TourDetail),
          },
        ],
      },
      {
        path: 'instructions',
        data: { breadcrumb: 'Kurse' },
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./features/instructions/instruction-list/instruction-list').then(
                (m) => m.InstructionList,
              ),
            pathMatch: 'full',
          },
          {
            path: ':id',
            loadComponent: () =>
              import('./features/instructions/instruction-detail/instruction-detail').then(
                (m) => m.InstructionDetail,
              ),
          },
        ],
      },
      // Jugend: Touren "Jugend on Tour", Termine der Jugendgruppen und Events
      // mit Jugendbezug in einer Liste. Bearbeitet wird in den Detailseiten
      // der jeweiligen Abschnitte.
      {
        path: 'youth',
        data: { breadcrumb: 'Jugend' },
        loadComponent: () =>
          import('./features/youth/youth-list/youth-list').then((m) => m.YouthList),
      },
      // Ported in Phase 3 — placeholder so the menu links resolve.
      {
        path: 'sessions',
        data: { breadcrumb: 'Gruppen' },
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./features/sessions/session-list/session-list').then(
                (m) => m.SessionList,
              ),
            pathMatch: 'full',
          },
          {
            path: ':id',
            loadComponent: () =>
              import('./features/sessions/session-detail/session-detail').then(
                (m) => m.SessionDetail,
              ),
          },
        ],
      },
      // Events sind die Termine der Gruppe "Events" (EVT): dieselben Daten und
      // Seiten wie die Gruppentermine, aber ein eigener Abschnitt.
      {
        path: 'events',
        data: { breadcrumb: 'Events', section: 'events' },
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./features/sessions/session-list/session-list').then(
                (m) => m.SessionList,
              ),
            pathMatch: 'full',
          },
          {
            path: ':id',
            loadComponent: () =>
              import('./features/sessions/session-detail/session-detail').then(
                (m) => m.SessionDetail,
              ),
          },
        ],
      },
      // Der frühere Platzhalter; alte Lesezeichen landen bei den Events.
      { path: 'talks', redirectTo: 'events', pathMatch: 'full' },
      {
        path: 'trainers',
        data: { breadcrumb: 'Trainer' },
        children: [
          {
            path: '',
            loadComponent: () =>
              import('./features/guides/guide-list/guide-list').then(
                (m) => m.GuideList,
              ),
            pathMatch: 'full',
          },
          {
            path: ':id',
            loadComponent: () =>
              import('./features/guides/guide-detail/guide-detail').then(
                (m) => m.GuideDetail,
              ),
          },
        ],
      },
      { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
      {
        path: '**',
        loadComponent: () =>
          import('./features/page-not-found/page-not-found').then((m) => m.PageNotFound),
      },
    ],
  },
];
