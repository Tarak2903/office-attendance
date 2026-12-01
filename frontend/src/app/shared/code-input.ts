import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterNextRender,
  input,
  model,
  viewChild,
} from '@angular/core';

/** 6-digit authenticator code field: numeric keypad, OS one-time-code autofill, autofocus. */
@Component({
  selector: 'app-code-input',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <label [for]="id()">6-digit code</label>
    <input
      #field
      class="code-input"
      [id]="id()"
      [value]="value()"
      (input)="onInput(field.value)"
      inputmode="numeric"
      autocomplete="one-time-code"
      pattern="[0-9]{6}"
      maxlength="6"
      placeholder="123456"
      [attr.aria-describedby]="id() + '-hint'"
      required
    />
    <p class="muted small" [id]="id() + '-hint'">Open your authenticator app and enter the current code.</p>
  `,
})
export class CodeInput {
  readonly id = input('code');
  readonly value = model('');
  private readonly field = viewChild.required<ElementRef<HTMLInputElement>>('field');

  constructor() {
    afterNextRender(() => this.field().nativeElement.focus());
  }

  protected onInput(raw: string): void {
    const digits = raw.replace(/\D/g, '').slice(0, 6);
    this.field().nativeElement.value = digits;
    this.value.set(digits);
  }
}
