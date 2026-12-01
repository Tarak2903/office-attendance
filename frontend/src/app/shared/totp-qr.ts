import { ChangeDetectionStrategy, Component, computed, effect, input, signal } from '@angular/core';
import { toDataURL } from 'qrcode';

/** QR code for an otpauth:// URI plus the secret as text for manual entry. */
@Component({
  selector: 'app-totp-qr',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="qr-box">
      @if (dataUrl(); as src) {
        <img [src]="src" width="200" height="200" alt="QR code to scan with your authenticator app" />
      } @else {
        <div class="qr-placeholder" aria-hidden="true"></div>
      }
    </div>
    <p class="muted small">Can't scan? In the app choose "Enter a setup key" (time-based) and type:</p>
    <div class="secret-row">
      <code class="secret" aria-label="Setup key">{{ grouped() }}</code>
      <button type="button" class="btn btn-ghost" (click)="copy()">
        {{ copied() ? 'Copied' : 'Copy' }}
      </button>
    </div>
  `,
})
export class TotpQr {
  readonly uri = input.required<string>();
  readonly secret = input.required<string>();

  protected readonly dataUrl = signal<string>('');
  protected readonly copied = signal(false);
  protected readonly grouped = computed(() => this.secret().replace(/(.{4})(?=.)/g, '$1 '));

  constructor() {
    effect(() => {
      const uri = this.uri();
      this.dataUrl.set('');
      toDataURL(uri, { margin: 1, width: 200, errorCorrectionLevel: 'M' })
        .then((url) => this.dataUrl.set(url))
        .catch(() => this.dataUrl.set(''));
    });
  }

  protected async copy(): Promise<void> {
    const ok = await copyText(this.secret());
    this.copied.set(ok);
    if (ok) setTimeout(() => this.copied.set(false), 2000);
  }
}

/**
 * Copy text to the clipboard. navigator.clipboard only exists on HTTPS pages, and the site is
 * served over plain HTTP (S3 website), so fall back to a hidden textarea + execCommand.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through to the legacy path
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  try {
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    area.remove();
  }
}
