import { Component, computed, signal } from '@angular/core';
import { IconDirective } from '@coreui/icons-angular';
import {
  ButtonDirective,
  CardBodyComponent,
  CardComponent,
  ColComponent,
  ContainerComponent,
  FormControlDirective,
  FormDirective,
  InputGroupComponent,
  InputGroupTextDirective,
  ProgressComponent,
  RowComponent
} from '@coreui/angular';

type StrengthColor = 'danger' | 'warning' | 'info' | 'success';

export interface PasswordStrength {
  /** 0 = empty, 1 = weak ... 4 = strong */
  score: number;
  label: string;
  color: StrengthColor;
  /** progress bar width, 0-100 */
  percent: number;
}

@Component({
  selector: 'app-register',
  templateUrl: './register.component.html',
  imports: [ContainerComponent, RowComponent, ColComponent, CardComponent, CardBodyComponent, FormDirective, InputGroupComponent, InputGroupTextDirective, ProgressComponent, IconDirective, FormControlDirective, ButtonDirective]
})
export class RegisterComponent {

  readonly password = signal('');
  readonly repeatPassword = signal('');

  readonly passwordStrength = computed<PasswordStrength>(() => this.evaluateStrength(this.password()));

  /** true only once a repeat value has been entered and it equals the password */
  readonly passwordsMatch = computed(() => this.repeatPassword().length > 0 && this.password() === this.repeatPassword());

  /** true only once a repeat value has been entered and it differs from the password */
  readonly showMismatch = computed(() => this.repeatPassword().length > 0 && this.password() !== this.repeatPassword());

  onPasswordInput(event: Event): void {
    this.password.set((event.target as HTMLInputElement).value);
  }

  onRepeatPasswordInput(event: Event): void {
    this.repeatPassword.set((event.target as HTMLInputElement).value);
  }

  private evaluateStrength(value: string): PasswordStrength {
    if (!value) {
      return { score: 0, label: '', color: 'danger', percent: 0 };
    }

    let score = 0;
    if (value.length >= 8) score++;
    if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score++;
    if (/\d/.test(value)) score++;
    if (/[^A-Za-z0-9]/.test(value)) score++;

    // Short passwords can never read as strong, regardless of variety.
    if (value.length < 6) {
      score = Math.min(score, 1);
    } else if (value.length < 8) {
      score = Math.min(score, 2);
    }

    score = Math.max(score, 1);

    const levels: Record<number, PasswordStrength> = {
      1: { score: 1, label: 'Weak', color: 'danger', percent: 25 },
      2: { score: 2, label: 'Fair', color: 'warning', percent: 50 },
      3: { score: 3, label: 'Good', color: 'info', percent: 75 },
      4: { score: 4, label: 'Strong', color: 'success', percent: 100 }
    };

    return levels[score];
  }
}
