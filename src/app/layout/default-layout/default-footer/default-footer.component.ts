import { Component } from '@angular/core';
import { FooterComponent } from '@coreui/angular';

import packageJson from '../../../../../package.json';

@Component({
  selector: 'app-default-footer',
  templateUrl: './default-footer.component.html',
  styleUrls: ['./default-footer.component.scss']
})
export class DefaultFooterComponent extends FooterComponent {

  readonly templateVersion: string = packageJson?.version ?? '';
  readonly docsVersion: string = packageJson?.config?.coreui_library_short_version ?? '';
  readonly docsUrl: string = packageJson?.config?.coreui_library_docs_url ?? '';

  constructor() {
    super();
  }
}
