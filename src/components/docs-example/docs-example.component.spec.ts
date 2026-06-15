import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { IconDirective, IconSetService } from '@coreui/icons-angular';
import { DocsExampleComponent } from './docs-example.component';
import { iconSubset } from '../../app/icons/icon-subset';

describe('DocsExampleComponent', () => {
  let component: DocsExampleComponent;
  let fixture: ComponentFixture<DocsExampleComponent>;
  let iconSetService: IconSetService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DocsExampleComponent, IconDirective],
      providers: [
        IconSetService,
        {
          provide: ActivatedRoute,
          useValue: {
            snapshot: { params: {}, queryParams: {} },
          }
        }
      ]
    }).compileComponents();

    iconSetService = TestBed.inject(IconSetService);
    iconSetService.icons = { ...iconSubset };
    fixture = TestBed.createComponent(DocsExampleComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('renders the component correctly', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled).toBeTruthy();
  });

  it('renders the copy link button', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    const copyBtn = compiled.querySelector('.copy-link-btn') as HTMLButtonElement;
    expect(copyBtn).toBeTruthy();
    expect(copyBtn.textContent?.trim()).toContain('Copy link');
  });

  it('sets copyState to success when clipboard write succeeds', async () => {
    vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    await component.copyLink();

    expect(component.copyState()).toBe('success');
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(component.href());
  });

  it('sets copyState to error when clipboard write fails', async () => {
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));

    await component.copyLink();

    expect(component.copyState()).toBe('error');
  });

  it('resets copyState to idle after 2 seconds', async () => {
    vi.useFakeTimers();
    vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    await component.copyLink();
    expect(component.copyState()).toBe('success');

    vi.advanceTimersByTime(2001);
    expect(component.copyState()).toBe('idle');
  });

  it('shows success feedback in the template', async () => {
    vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    await component.copyLink();
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const copyBtn = compiled.querySelector('.copy-link-btn') as HTMLButtonElement;
    expect(copyBtn.textContent?.trim()).toContain('Copied!');
    expect(copyBtn.classList.contains('text-success')).toBe(true);
  });

  it('shows error feedback in the template', async () => {
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));

    await component.copyLink();
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const copyBtn = compiled.querySelector('.copy-link-btn') as HTMLButtonElement;
    expect(copyBtn.textContent?.trim()).toContain('Copy failed');
    expect(copyBtn.classList.contains('text-danger')).toBe(true);
  });
});
