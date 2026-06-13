import { Component } from '@angular/core';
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
  RowComponent
} from '@coreui/angular';

export interface PasswordStrength {
  score: number;      // 0–4
  label: string;
  color: string;
  percent: number;
}

@Component({
  selector: 'app-register',
  templateUrl: './register.component.html',
  imports: [ContainerComponent, RowComponent, ColComponent, CardComponent, CardBodyComponent, FormDirective, InputGroupComponent, InputGroupTextDirective, IconDirective, FormControlDirective, ButtonDirective]
})
export class RegisterComponent {
  password = '';
  repeatPassword = '';
  strength: PasswordStrength = { score: 0, label: '', color: '', percent: 0 };
  passwordTouched = false;
  repeatPasswordTouched = false;

  onPasswordInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.password = value;
    this.passwordTouched = true;
    this.strength = this.calculateStrength(value);
  }

  onRepeatPasswordInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.repeatPassword = value;
    this.repeatPasswordTouched = true;
  }

  get passwordsMismatch(): boolean {
    return this.repeatPasswordTouched && this.repeatPassword.length > 0 && this.password !== this.repeatPassword;
  }

  get passwordsMatch(): boolean {
    return this.repeatPasswordTouched && this.repeatPassword.length > 0 && this.password === this.repeatPassword;
  }

  calculateStrength(pwd: string): PasswordStrength {
    if (!pwd) {
      return { score: 0, label: '', color: '', percent: 0 };
    }

    let score = 0;

    // Length checks
    if (pwd.length >= 8) score++;
    if (pwd.length >= 12) score++;

    // Character variety
    if (/[A-Z]/.test(pwd) && /[a-z]/.test(pwd)) score++;
    if (/\d/.test(pwd)) score++;
    if (/[^A-Za-z0-9]/.test(pwd)) score++;

    // Cap at 4
    score = Math.min(score, 4);

    const levels: Record<number, { label: string; color: string; percent: number }> = {
      0: { label: 'Very Weak', color: 'danger', percent: 20 },
      1: { label: 'Weak', color: 'warning', percent: 40 },
      2: { label: 'Fair', color: 'warning', percent: 60 },
      3: { label: 'Strong', color: 'success', percent: 80 },
      4: { label: 'Very Strong', color: 'success', percent: 100 }
    };

    const level = levels[score];
    return { score, ...level };
  }
}
