import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AdminReport, AttendanceApi, apiErrorMessage } from '../core/attendance-api';
import { ConfigService } from '../core/config.service';
import { formatMinutes, formatTime, isoDateInTz } from '../core/time';

/** CSV cell: quoted, and neutralised against spreadsheet formula injection. */
export function csvCell(value: unknown): string {
  let s = value === null || value === undefined ? '' : String(value);
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return `"${s.replace(/"/g, '""')}"`;
}

export function toCsv(report: AdminReport, fmt: (iso?: string | null) => string): string {
  const header = ['Date', 'User', 'Signed in', 'Signed out', 'Minutes worked', 'Status'];
  const rows = report.items.map((r) => [
    report.date,
    r.username,
    fmt(r.signInAt),
    fmt(r.signOutAt),
    r.workedMinutes ?? '',
    r.status,
  ]);
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

@Component({
  selector: 'app-admin',
  imports: [FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="page" aria-labelledby="admin-title">
      <header class="page-head">
        <h1 id="admin-title">Daily report</h1>
        <p class="muted">Everyone who signed in on a given day. Times in {{ tz }}.</p>
      </header>

      <form class="toolbar" (ngSubmit)="load()">
        <div>
          <label for="day">Date</label>
          <input id="day" type="date" name="day" [(ngModel)]="day" required />
        </div>
        <button class="btn btn-primary" type="submit" [disabled]="loading()">Show</button>
        <button class="btn btn-ghost" type="button" (click)="download()" [disabled]="!report()?.items?.length">
          Download CSV
        </button>
      </form>

      @if (error()) {
        <p class="alert alert-error" role="alert">{{ error() }}</p>
      }

      @if (report(); as r) {
        <div class="summary">
          <div class="card stat"><span class="stat-num">{{ r.present }}</span><span class="muted">present</span></div>
          <div class="card stat"><span class="stat-num">{{ r.signedOut }}</span><span class="muted">signed out</span></div>
          <div class="card stat"><span class="stat-num">{{ r.present - r.signedOut }}</span><span class="muted">still at work</span></div>
        </div>
      }

      <div class="card table-wrap">
        <table>
          <caption class="sr-only">Attendance on {{ day }}</caption>
          <thead>
            <tr><th scope="col">User</th><th scope="col">In</th><th scope="col">Out</th><th scope="col" class="num">Hours</th></tr>
          </thead>
          <tbody>
            @for (row of report()?.items ?? []; track row.userId) {
              <tr>
                <td>{{ row.username }}</td>
                <td>{{ fmt(row.signInAt) }}</td>
                <td>{{ fmt(row.signOutAt) }}</td>
                <td class="num">{{ mins(row.workedMinutes) }}</td>
              </tr>
            } @empty {
              <tr><td colspan="4" class="muted">{{ loading() ? 'Loading…' : 'Nobody signed in on this day.' }}</td></tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Admin implements OnInit {
  private readonly api = inject(AttendanceApi);
  protected readonly tz = inject(ConfigService).config.officeTz;
  protected day = isoDateInTz(new Date(), this.tz);
  protected readonly report = signal<AdminReport | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal('');

  ngOnInit(): void {
    void this.load();
  }

  protected fmt = (iso?: string | null): string => formatTime(iso, this.tz);

  protected mins(m: number | null | undefined): string {
    return formatMinutes(m);
  }

  protected async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      this.report.set(await this.api.adminReport(this.day));
    } catch (err) {
      this.report.set(null);
      this.error.set(apiErrorMessage(err));
    } finally {
      this.loading.set(false);
    }
  }

  protected download(): void {
    const r = this.report();
    if (!r) return;
    const blob = new Blob([toCsv(r, this.fmt)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `attendance-${r.date}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
