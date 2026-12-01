import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { ConfigService } from './config.service';

export type AttendanceStatus = 'NOT_SIGNED_IN' | 'SIGNED_IN' | 'SIGNED_OUT';

export interface AttendanceRecord {
  userId?: string;
  workDate: string;
  username?: string | null;
  signInAt?: string | null;
  signOutAt?: string | null;
  workedMinutes?: number | null;
  tz?: string;
  status: AttendanceStatus;
}

export interface HistoryResponse {
  from: string;
  to: string;
  items: AttendanceRecord[];
}

export interface AdminReport {
  date: string;
  present: number;
  signedOut: number;
  items: AttendanceRecord[];
}

/** Pulls the `{error:{message}}` envelope out of an API error, with a fallback. */
export function apiErrorMessage(err: unknown): string {
  if (err instanceof HttpErrorResponse) {
    const msg = (err.error as { error?: { message?: string } } | null)?.error?.message;
    if (msg) return msg;
    if (err.status === 0) return 'Network problem. Check your connection and try again.';
  }
  return 'Something went wrong. Please try again.';
}

@Injectable({ providedIn: 'root' })
export class AttendanceApi {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ConfigService);
  private get base(): string {
    return this.config.config.apiUrl.replace(/\/+$/, '');
  }

  today(): Promise<AttendanceRecord> {
    return firstValueFrom(this.http.get<AttendanceRecord>(`${this.base}/attendance/today`));
  }

  signIn(): Promise<AttendanceRecord> {
    return firstValueFrom(this.http.post<AttendanceRecord>(`${this.base}/attendance/sign-in`, {}));
  }

  signOut(): Promise<AttendanceRecord> {
    return firstValueFrom(this.http.post<AttendanceRecord>(`${this.base}/attendance/sign-out`, {}));
  }

  history(from: string, to: string): Promise<HistoryResponse> {
    const params = new HttpParams().set('from', from).set('to', to);
    return firstValueFrom(
      this.http.get<HistoryResponse>(`${this.base}/attendance/history`, { params }),
    );
  }

  adminReport(date: string): Promise<AdminReport> {
    const params = new HttpParams().set('date', date);
    return firstValueFrom(this.http.get<AdminReport>(`${this.base}/admin/attendance`, { params }));
  }
}
