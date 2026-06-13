import { Component, signal } from '@angular/core';
import {
  AlignDirective,
  BorderDirective,
  ButtonDirective,
  ButtonGroupComponent,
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
  imports: [RowComponent, ColComponent, CardComponent, CardHeaderComponent, CardBodyComponent, DocsExampleComponent, TableDirective, TableColorDirective, TableActiveDirective, BorderDirective, AlignDirective, ButtonGroupComponent, ButtonDirective, DocsComponentsComponent]
})
export class TablesComponent {
  /** Density of the main (basic) table example. `true` renders a compact table. */
  readonly compact = signal(false);
}
