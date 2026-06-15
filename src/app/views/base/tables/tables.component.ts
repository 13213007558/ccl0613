import { Component, signal } from '@angular/core';
import {
  AlignDirective,
  BorderDirective,
  ButtonDirective,
  CardBodyComponent,
  CardComponent,
  CardHeaderComponent,
  ColComponent,
  RowComponent,
  TableActiveDirective,
  TableColorDirective,
  TableDirective
} from '@coreui/angular';
import { DocsComponentsComponent, DocsExampleComponent } from '@docs-components/public-api';

@Component({
  selector: 'app-tables',
  templateUrl: './tables.component.html',
  imports: [RowComponent, ColComponent, CardComponent, CardHeaderComponent, CardBodyComponent, DocsExampleComponent, TableDirective, TableColorDirective, TableActiveDirective, BorderDirective, AlignDirective, DocsComponentsComponent, ButtonDirective]
})
export class TablesComponent {
  compact = signal(false);

  toggleDensity(): void {
    this.compact.update(value => !value);
  }
}
