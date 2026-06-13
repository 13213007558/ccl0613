import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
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
    // Remove any clipboard stub we installed so the real API is restored.
    delete (navigator as unknown as { clipboard?: unknown }).clipboard;
  });

  it('renders the component correctly', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled).toBeTruthy();
  });

  describe('copyLink', () => {
    it('copies the example link and reports success', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });

      await component.copyLink();

      expect(writeText).toHaveBeenCalledWith(component.href());
      expect(component.copyState()).toBe('copied');
      expect(component.copyLabel()).toBe('Copied!');
      expect(component.copyIcon()).toBe('cilCheck');
    });

    it('reports an error when the clipboard write fails', async () => {
      const writeText = vi.fn().mockRejectedValue(new Error('denied'));
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });

      await component.copyLink();

      expect(component.copyState()).toBe('error');
      expect(component.copyLabel()).toBe('Copy failed');
    });

    it('reports an error when the clipboard API is unavailable', async () => {
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });

      await component.copyLink();

      expect(component.copyState()).toBe('error');
    });
  });
});
