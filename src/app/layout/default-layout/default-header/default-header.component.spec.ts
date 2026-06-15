import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReactiveFormsModule } from '@angular/forms';
import { provideRouter } from '@angular/router';
import {
  AvatarModule,
  BadgeModule,
  BreadcrumbModule,
  ButtonGroupModule,
  ColorModeService,
  DropdownModule,
  GridModule,
  HeaderModule,
  NavModule,
  ProgressModule,
  SidebarModule
} from '@coreui/angular';
import { IconModule, IconSetService } from '@coreui/icons-angular';
import { iconSubset } from '../../../icons/icon-subset';
import { DefaultHeaderComponent } from './default-header.component';

describe('DefaultHeaderComponent', () => {
  let component: DefaultHeaderComponent;
  let fixture: ComponentFixture<DefaultHeaderComponent>;
  let iconSetService: IconSetService;
  let colorModeService: ColorModeService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
    imports: [GridModule, HeaderModule, IconModule, NavModule, BadgeModule, AvatarModule, DropdownModule, BreadcrumbModule, SidebarModule, ProgressModule, ButtonGroupModule, ReactiveFormsModule, DefaultHeaderComponent],
    providers: [IconSetService, provideRouter([])]
})
      .compileComponents();
  });

  beforeEach(() => {
    iconSetService = TestBed.inject(IconSetService);
    iconSetService.icons = { ...iconSubset };

    fixture = TestBed.createComponent(DefaultHeaderComponent);
    component = fixture.componentInstance;
    colorModeService = TestBed.inject(ColorModeService);
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  describe('theme mode label', () => {
    it('should display current mode text matching the active colorMode', () => {
      colorModeService.colorMode.set('light');
      expect(component.currentModeText()).toBe('Light');

      colorModeService.colorMode.set('dark');
      expect(component.currentModeText()).toBe('Dark');

      colorModeService.colorMode.set('auto');
      expect(component.currentModeText()).toBe('Auto');
    });

    it('should display the correct icon for the active mode', () => {
      colorModeService.colorMode.set('light');
      expect(component.icons()).toBe('cilSun');

      colorModeService.colorMode.set('dark');
      expect(component.icons()).toBe('cilMoon');

      colorModeService.colorMode.set('auto');
      expect(component.icons()).toBe('cilContrast');
    });
  });

  describe('switchTheme', () => {
    it('should update colorMode and show a toast message', () => {
      component.switchTheme('dark');
      expect(component.colorMode()).toBe('dark');
      expect(component.toastMessage()).toBe('Theme switched to Dark');
    });

    it('should clear the toast message after 2000ms', () => {
      vi.useFakeTimers();
      try {
        component.switchTheme('light');
        expect(component.toastMessage()).toBe('Theme switched to Light');

        vi.advanceTimersByTime(1999);
        expect(component.toastMessage()).toBe('Theme switched to Light');

        vi.advanceTimersByTime(1);
        expect(component.toastMessage()).toBe('');
      } finally {
        vi.useRealTimers();
      }
    });

    it('should reset the timer when switching themes rapidly', () => {
      vi.useFakeTimers();
      try {
        component.switchTheme('dark');
        vi.advanceTimersByTime(1500);
        expect(component.toastMessage()).toBe('Theme switched to Dark');

        component.switchTheme('auto');
        expect(component.toastMessage()).toBe('Theme switched to Auto');

        vi.advanceTimersByTime(1999);
        expect(component.toastMessage()).toBe('Theme switched to Auto');

        vi.advanceTimersByTime(1);
        expect(component.toastMessage()).toBe('');
      } finally {
        vi.useRealTimers();
      }
    });
  });
});
