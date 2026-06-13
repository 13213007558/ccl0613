import { Component } from '@angular/core';
import { FooterComponent } from '@coreui/angular';

import { environment } from '../../../../environments/environment';

@Component({
  selector: 'app-default-footer',
  templateUrl: './default-footer.component.html',
  styleUrls: ['./default-footer.component.scss']
})
export class DefaultFooterComponent extends FooterComponent {
  readonly templateVersion = environment.templateVersion;
  readonly coreUiDocsVersion = environment.coreUiDocsVersion;
  readonly coreUiDocsUrl = environment.coreUiDocsUrl;

  constructor() {
    super();
  }
}
