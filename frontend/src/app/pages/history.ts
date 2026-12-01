import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AttendanceApi, AttendanceRecord, apiErrorMessage } from '../core/attendance-api';
import { ConfigService } from '../core/config.service';
import { formatMinutes, formatTime, isoDateInTz } from '../core/time';

@Component({
  selector: 'app-history',
  imports: [FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="page" aria-labelledby="hist-title">
      <header class="page-head">
        <h1 id="hist-title">My history</h1>
        <p class="muted">Up to 62 days at a time. Times shown in {{ tz }}.</p>
      </header>

      <form class="toolbar" (ngSubmit)="load()">
        <div>
          <label for="from">From</label>
          <input id="from" type="date" name="from" [(ngModel)]="from" [max]="to" required />
        </div>
        <div>
          <label for="to">To</label>
          <input id="to" type="date" name="to" [(ngModel)]="to" [min]="from" required />
        </div>
        <button class="btn btn-primary" type="submit" [disabled]="loading()">Show</button>
      </form>

      @if (error()) {
        <p class="alert alert-error" role="alert">{{ error() }}</p>
      }

      <div class="card table-wrap">
        <table>
          <caption class="sr-only">Attendance from {{ from }} to {{ to }}</caption>
          <thead>
            <tr><th scope="col">Date</th><th scope="col">In</th><th scope="col">Out</th><th scope="col" class="num">Hours</th></tr>
          </thead>
          <tbody>
            @for (r of items(); track r.workDate) {
              <tr>
                <td>{{ r.workDate }}</td>
                <td>{{ fmt(r.signInAt) }}</td>
                <td>{{ fmt(r.signOutAt) }}</td>
                <td class="num">{{ mins(r.workedMinutes) }}</td>
              </tr>
            } @empty {
              <tr><td colspan="4" class="muted">{{ loading() ? 'Loading…' : 'No records in this range.' }}</td></tr>
            }
          </tbody>
          @if (items().length) {
            <tfoot>
              <tr><th scope="row" colspan="3">Total ({{ items().length }} days)</th><td class="num">{{ total() }}</td></tr>
            </tfoot>
          }
        </table>
      </div>
    </section>
  `,
})
export class History implements OnInit {
  private readonly api = inject(AttendanceApi);
  protected readonly tz = inject(ConfigService).config.officeTz;
  protected to = isoDateInTz(new Date(), this.tz);
  protected from = `${this.to.slice(0, 8)}01`;
  protected readonly items = signal<AttendanceRecord[]>([]);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly total = computed(() =>
    formatMinutes(this.items().reduce((sum, r) => sum + (r.workedMinutes ?? 0), 0)),
  );

  ngOnInit(): void {
    void this.load();
  }

  protected fmt(iso: string | null | undefined): string {
    return formatTime(iso, this.tz);
  }

  protected mins(m: number | null | undefined): string {
    return formatMinutes(m);
  }

  protected async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const res = await this.api.history(this.from, this.to);
      this.items.set(res.items);
    } catch (err) {
      this.error.set(apiErrorMessage(err));
    } finally {
      this.loading.set(false);
    }
  }
}
