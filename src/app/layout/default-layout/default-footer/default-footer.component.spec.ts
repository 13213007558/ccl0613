import { ComponentFixture, TestBed } from '@angular/core/testing';

import { DefaultFooterComponent } from './default-footer.component';

describe('DefaultFooterComponent', () => {
  let component: DefaultFooterComponent;
  let fixture: ComponentFixture<DefaultFooterComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
    imports: [DefaultFooterComponent]
})
    .compileComponents();
  });

  beforeEach(() => {
    fixture = TestBed.createComponent(DefaultFooterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should display the template version', () => {
    expect(fixture.nativeElement.textContent).toContain(component.templateVersion);
  });

  it('should link the docs version to the configured CoreUI docs URL', () => {
    const link: HTMLAnchorElement | null = fixture.nativeElement.querySelector(
      `a[href="${component.coreUiDocsUrl}"]`
    );
    expect(link).not.toBeNull();
    expect(link?.textContent).toContain(component.coreUiDocsVersion);
  });
});
