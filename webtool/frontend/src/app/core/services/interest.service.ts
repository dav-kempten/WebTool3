import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable } from 'rxjs';

const JSON_HEADERS = new HttpHeaders({ Accept: 'application/json', 'Accept-Language': 'de' });

export interface InterestOption {
  value: string;
  label: string;
}

/** A questionnaire as GET /api/frontend/interest/<key>/ returns it (server/interest.py). */
export interface InterestFormInfo {
  name: string;
  kind: string;
  active: boolean;
  /** Only while the form is open. */
  options?: Record<string, InterestOption[]>;
  human?: string;
  ticket?: string;
}

/** What only those who sent the form get to see. */
export interface InterestDone {
  firstMeeting: string | null;
  schedule: string;
}

@Injectable({ providedIn: 'root' })
export class InterestService {
  private http = inject(HttpClient);

  load(key: string): Observable<InterestFormInfo> {
    return this.http.get<InterestFormInfo>(`/api/frontend/interest/${encodeURIComponent(key)}/`, {
      headers: JSON_HEADERS,
    });
  }

  send(key: string, body: Record<string, unknown>): Observable<InterestDone> {
    return this.http.post<InterestDone>(`/api/frontend/interest/${encodeURIComponent(key)}/reply/`, body, {
      headers: JSON_HEADERS,
    });
  }
}
