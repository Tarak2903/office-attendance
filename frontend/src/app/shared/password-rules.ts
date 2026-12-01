import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export interface PasswordRule {
  label: string;
  ok: boolean;
}

/** Mirrors the Cognito password policy in infra/template.yaml. */
export function checkPassword(pw: string, confirm: string): PasswordRule[] {
  return [
    { label: 'At least 12 characters', ok: pw.length >= 12 },
    { label: 'A lowercase letter', ok: /[a-z]/.test(pw) },
    { label: 'An uppercase letter', ok: /[A-Z]/.test(pw) },
    { label: 'A number', ok: /\d/.test(pw) },
    { label: 'A symbol (e.g. ! @ # $)', ok: /[^A-Za-z0-9\s]/.test(pw) },
    { label: 'Both passwords match', ok: pw.length > 0 && pw === confirm },
  ];
}

@Component({
  selector: 'app-password-rules',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <ul class="rules" aria-label="Password rules">
      @for (rule of rules(); track rule.label) {
        <li [class.ok]="rule.ok">
          <span aria-hidden="true">{{ rule.ok ? '✓' : '•' }}</span>
          {{ rule.label }}<span class="sr-only">{{ rule.ok ? ' (met)' : ' (not met)' }}</span>
        </li>
      }
    </ul>
  `,
})
export class PasswordRules {
  readonly password = input('');
  readonly confirm = input('');
  protected readonly rules = computed(() => checkPassword(this.password(), this.confirm()));
}
