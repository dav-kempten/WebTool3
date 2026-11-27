import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable, catchError, of } from 'rxjs';
import { RequirementOverview, RequirementScope } from '../../models/requirement';

const JSON_HEADERS = new HttpHeaders({
  Accept: 'application/json',
  'Accept-Language': 'de',
});

/**
 * A live view — the backend already answers "Cache-Control: no-store", and the
 * request headers keep an intermediate proxy from serving a stale count.
 */
const READ_HEADERS = JSON_HEADERS.set('Cache-Control', 'no-cache').set('Pragma', 'no-cache');

@Injectable({ providedIn: 'root' })
export class RequirementService {
  private http = inject(HttpClient);

  /** `all`: Kurse und Touren fürs Dashboard; `youth`: "Jugend on Tour". */
  getOverview(scope: RequirementScope = 'all'): Observable<RequirementOverview | null> {
    const params = scope === 'all' ? undefined : new HttpParams().set('scope', scope);
    return this.http
      .get<RequirementOverview>('/api/frontend/requirements/', { headers: READ_HEADERS, params })
      .pipe(catchError(() => of(null)));
  }
}
