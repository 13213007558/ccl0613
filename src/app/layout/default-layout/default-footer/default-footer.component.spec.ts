import { ComponentFixture, TestBed } from '@angular/core/testing';

import packageJson from '../../../../../package.json';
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

  it('should expose the template version from package.json', () => {
    expect(component.templateVersion).toBe(packageJson.version);
  });

  it('should expose the CoreUI docs short version from package.json config', () => {
    expect(component.docsVersion).toBe(packageJson.config.coreui_library_short_version);
  });

  it('should expose the CoreUI docs URL from package.json config', () => {
    expect(component.docsUrl).toBe(packageJson.config.coreui_library_docs_url);
  });

  it('should render the template version in the footer', () => {
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain(`v${packageJson.version}`);
  });

  it('should render the docs version in the footer', () => {
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain(`Docs v${packageJson.config.coreui_library_short_version}`);
  });

  it('should link the docs URL with the correct href', () => {
    const el: HTMLElement = fixture.nativeElement;
    const docsLink = el.querySelector(`a[href="${packageJson.config.coreui_library_docs_url}"]`);
    expect(docsLink).toBeTruthy();
    expect(docsLink?.textContent).toContain('CoreUI for Angular');
  });
});
