import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';

import { IconSetService } from '@coreui/icons-angular';

import { iconSubset } from '../../icons/icon-subset';
import { DefaultLayoutComponent } from './default-layout.component';

describe('DefaultLayoutComponent', () => {
  let component: DefaultLayoutComponent;
  let fixture: ComponentFixture<DefaultLayoutComponent>;
  let iconSetService: IconSetService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DefaultLayoutComponent],
      providers: [IconSetService, provideRouter([]), provideNoopAnimations()]
    }).compileComponents();
  });

  beforeEach(() => {
    iconSetService = TestBed.inject(IconSetService);
    iconSetService.icons = { ...iconSubset };

    fixture = TestBed.createComponent(DefaultLayoutComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should render a skip link pointing at the main content', () => {
    const link: HTMLAnchorElement | null =
      fixture.nativeElement.querySelector('a.skip-link');
    expect(link).toBeTruthy();
    expect(link?.textContent?.trim()).toBe('Skip to main content');
    expect(link?.getAttribute('href')).toBe('#main-content');
  });

  it('should render the skip link as the first focusable element', () => {
    const firstChild = fixture.nativeElement.firstElementChild as HTMLElement;
    expect(firstChild?.classList.contains('skip-link')).toBe(true);
  });

  it('should expose the main content region as the skip target', () => {
    const main: HTMLElement | null =
      fixture.nativeElement.querySelector('#main-content');
    expect(main).toBeTruthy();
    expect(main?.getAttribute('tabindex')).toBe('-1');
    expect(main?.getAttribute('role')).toBe('main');
  });

  it('should move focus to the main content when the skip link is activated', () => {
    document.body.appendChild(fixture.nativeElement);
    fixture.detectChanges();

    const link: HTMLAnchorElement =
      fixture.nativeElement.querySelector('a.skip-link');
    const main: HTMLElement = fixture.nativeElement.querySelector('#main-content');

    link.click();

    expect(document.activeElement).toBe(main);

    document.body.removeChild(fixture.nativeElement);
  });
});
