import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { AuthService } from './auth.service';
import { FeatureKey, FeatureService } from './feature.service';

const CLAIM = { key: 'claim', name: 'Abrechnung', description: 'PDF', enabled: false };

function setup(loggedIn = true) {
  const isLoggedIn = signal(loggedIn);
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(),
      provideHttpClientTesting(),
      { provide: AuthService, useValue: { isLoggedIn } },
    ],
  });
  const service = TestBed.inject(FeatureService);
  const http = TestBed.inject(HttpTestingController);
  TestBed.tick();
  return { service, http, isLoggedIn };
}

describe('FeatureService', () => {
  it('treats every feature as off until the server says otherwise', () => {
    const { service, http } = setup(false);
    expect(service.isEnabled(FeatureKey.claim)).toBe(false);
    http.expectNone('/api/frontend/features/');
  });

  it('loads the switches after login', () => {
    const { service, http } = setup();
    http.expectOne('/api/frontend/features/').flush([{ ...CLAIM, enabled: true }]);
    expect(service.isEnabled(FeatureKey.claim)).toBe(true);
  });

  it('forgets the switches on logout', () => {
    const { service, http, isLoggedIn } = setup();
    http.expectOne('/api/frontend/features/').flush([{ ...CLAIM, enabled: true }]);
    isLoggedIn.set(false);
    TestBed.tick();
    expect(service.isEnabled(FeatureKey.claim)).toBe(false);
  });

  it('takes the server answer after switching', () => {
    const { service, http } = setup();
    http.expectOne('/api/frontend/features/').flush([CLAIM]);

    service.switch('claim', true);
    expect(service.saving()).toBe('claim');
    const request = http.expectOne('/api/frontend/features/claim/');
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual({ enabled: true });
    request.flush({ ...CLAIM, enabled: true });

    expect(service.saving()).toBeNull();
    expect(service.isEnabled(FeatureKey.claim)).toBe(true);
  });

  it('reports a refused switch and reloads what the server holds', () => {
    const { service, http } = setup();
    http.expectOne('/api/frontend/features/').flush([CLAIM]);

    service.switch('claim', true);
    http.expectOne('/api/frontend/features/claim/').flush({}, { status: 403, statusText: 'Forbidden' });

    expect(service.failed()).not.toBe('');
    http.expectOne('/api/frontend/features/').flush([CLAIM]);
    expect(service.isEnabled(FeatureKey.claim)).toBe(false);
  });
});
