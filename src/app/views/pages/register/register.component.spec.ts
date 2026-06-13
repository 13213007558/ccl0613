import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ButtonModule, CardModule, FormModule, GridModule, ProgressModule } from '@coreui/angular';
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
    imports: [CardModule, FormModule, GridModule, ButtonModule, ProgressModule, IconModule, RegisterComponent],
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

  it('reports no strength for an empty password', () => {
    component.password.set('');
    expect(component.passwordStrength().score).toBe(0);
    expect(component.passwordStrength().label).toBe('');
  });

  it('rates a long lowercase-only password as weak', () => {
    component.password.set('abcdefgh');
    expect(component.passwordStrength().label).toBe('Weak');
    expect(component.passwordStrength().percent).toBe(25);
    expect(component.passwordStrength().color).toBe('danger');
  });

  it('rates a short mixed password as fair', () => {
    component.password.set('Abcde1');
    expect(component.passwordStrength().label).toBe('Fair');
    expect(component.passwordStrength().percent).toBe(50);
  });

  it('rates a longer mixed password with a digit as good', () => {
    component.password.set('Abcd1234');
    expect(component.passwordStrength().label).toBe('Good');
    expect(component.passwordStrength().percent).toBe(75);
  });

  it('rates a long password with mixed case, digit and symbol as strong', () => {
    component.password.set('Abcd1234!');
    expect(component.passwordStrength().label).toBe('Strong');
    expect(component.passwordStrength().percent).toBe(100);
    expect(component.passwordStrength().color).toBe('success');
  });

  it('does not flag a match or mismatch until a repeat value is entered', () => {
    component.password.set('secret');
    component.repeatPassword.set('');
    expect(component.passwordsMatch()).toBe(false);
    expect(component.showMismatch()).toBe(false);
  });

  it('flags matching passwords', () => {
    component.password.set('secret');
    component.repeatPassword.set('secret');
    expect(component.passwordsMatch()).toBe(true);
    expect(component.showMismatch()).toBe(false);
  });

  it('flags mismatched passwords', () => {
    component.password.set('secret');
    component.repeatPassword.set('secr');
    expect(component.passwordsMatch()).toBe(false);
    expect(component.showMismatch()).toBe(true);
  });
});
