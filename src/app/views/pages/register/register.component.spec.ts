import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ButtonModule, CardModule, FormModule, GridModule } from '@coreui/angular';
import { IconModule } from '@coreui/icons-angular';
import { IconSetService } from '@coreui/icons-angular';
import { iconSubset } from '../../../icons/icon-subset';
import { RegisterComponent } from './register.component';

describe('RegisterComponent', () => {
  let component: RegisterComponent;
  let fixture: ComponentFixture<RegisterComponent>;
  let iconSetService: IconSetService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
    imports: [CardModule, FormModule, GridModule, ButtonModule, IconModule, RegisterComponent],
    providers: [IconSetService]
})
    .compileComponents();
  });

  beforeEach(() => {
    iconSetService = TestBed.inject(IconSetService);
    iconSetService.icons = { ...iconSubset };

    fixture = TestBed.createComponent(RegisterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  describe('calculateStrength', () => {
    it('should return score 0 for empty password', () => {
      const result = component.calculateStrength('');
      expect(result.score).toBe(0);
      expect(result.label).toBe('');
    });

    it('should return "Very Weak" for a short lowercase password', () => {
      const result = component.calculateStrength('abc');
      expect(result.score).toBe(0);
      expect(result.label).toBe('Very Weak');
      expect(result.color).toBe('danger');
    });

    it('should return "Weak" for 8+ char lowercase password', () => {
      const result = component.calculateStrength('abcdefgh');
      expect(result.score).toBe(1);
      expect(result.label).toBe('Weak');
    });

    it('should score higher with mixed case', () => {
      const result = component.calculateStrength('Abcdefgh');
      expect(result.score).toBe(2);
      expect(result.label).toBe('Fair');
    });

    it('should score higher with digits', () => {
      const result = component.calculateStrength('Abcdefg1');
      expect(result.score).toBe(3);
      expect(result.label).toBe('Strong');
    });

    it('should return "Very Strong" for long mixed password with special chars', () => {
      const result = component.calculateStrength('Abcdefgh1!');
      expect(result.score).toBe(4);
      expect(result.label).toBe('Very Strong');
      expect(result.color).toBe('success');
    });
  });

  describe('password strength UI', () => {
    it('should show strength indicator when password is entered', () => {
      const input = fixture.nativeElement.querySelector('input[placeholder="Password"]') as HTMLInputElement;
      input.value = 'Test1234';
      input.dispatchEvent(new Event('input'));
      fixture.detectChanges();

      const progressBar = fixture.nativeElement.querySelector('.progress-bar');
      expect(progressBar).toBeTruthy();
      expect(component.strength.label).toBeTruthy();
    });

    it('should not show strength indicator initially', () => {
      const progressBar = fixture.nativeElement.querySelector('.progress-bar');
      expect(progressBar).toBeFalsy();
    });
  });

  describe('password match', () => {
    it('should detect mismatched passwords', () => {
      component.password = 'Test1234';
      component.repeatPassword = 'Test1235';
      component.repeatPasswordTouched = true;
      fixture.detectChanges();

      expect(component.passwordsMismatch).toBe(true);
      expect(component.passwordsMatch).toBe(false);

      const feedback = fixture.nativeElement.querySelector('.invalid-feedback');
      expect(feedback).toBeTruthy();
      expect(feedback.textContent).toContain('Passwords do not match');
    });

    it('should detect matching passwords', () => {
      component.password = 'Test1234';
      component.repeatPassword = 'Test1234';
      component.repeatPasswordTouched = true;
      fixture.detectChanges();

      expect(component.passwordsMismatch).toBe(false);
      expect(component.passwordsMatch).toBe(true);

      const feedback = fixture.nativeElement.querySelector('.valid-feedback');
      expect(feedback).toBeTruthy();
      expect(feedback.textContent).toContain('Passwords match');
    });

    it('should not show mismatch feedback when repeat password is empty', () => {
      component.password = 'Test1234';
      component.repeatPassword = '';
      component.repeatPasswordTouched = true;
      fixture.detectChanges();

      expect(component.passwordsMismatch).toBe(false);
      expect(component.passwordsMatch).toBe(false);
    });

    it('should not show mismatch feedback before repeat password is touched', () => {
      component.password = 'Test1234';
      component.repeatPassword = 'Test1235';
      component.repeatPasswordTouched = false;

      expect(component.passwordsMismatch).toBe(false);
    });
  });
});
