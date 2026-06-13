import { Component, OnInit } from '@angular/core';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import {
  AlertComponent,
  ButtonDirective,
  CardBodyComponent,
  CardComponent,
  CardHeaderComponent,
  ColComponent,
  FormCheckComponent,
  FormCheckInputDirective,
  FormCheckLabelDirective,
  FormControlDirective,
  FormDirective,
  FormFeedbackComponent,
  FormLabelDirective,
  FormSelectDirective,
  InputGroupComponent,
  InputGroupTextDirective,
  ListGroupDirective,
  ListGroupItemDirective,
  RowComponent
} from '@coreui/angular';
import { DocsComponentsComponent, DocsExampleComponent } from '@docs-components/public-api';

@Component({
  selector: 'app-validation',
  templateUrl: './validation.component.html',
  imports: [RowComponent, ColComponent, CardComponent, CardHeaderComponent, CardBodyComponent, DocsExampleComponent, ReactiveFormsModule, FormsModule, FormDirective, FormLabelDirective, FormControlDirective, FormFeedbackComponent, InputGroupComponent, InputGroupTextDirective, FormSelectDirective, FormCheckComponent, FormCheckInputDirective, FormCheckLabelDirective, AlertComponent, ButtonDirective, ListGroupDirective, ListGroupItemDirective, DocsComponentsComponent]
})
export class ValidationComponent implements OnInit {

  customStylesValidated = false;
  browserDefaultsValidated = false;
  tooltipValidated = false;

  customStylesSubmitted = false;
  browserDefaultsSubmitted = false;
  tooltipSubmitted = false;

  ngOnInit(): void { }

  onSubmit1(event: Event) {
    this.customStylesValidated = true;
    this.customStylesSubmitted = (event.target as HTMLFormElement).checkValidity();
  }

  onReset1() {
    this.customStylesValidated = false;
    this.customStylesSubmitted = false;
  }

  onSubmit2(event: Event) {
    this.browserDefaultsValidated = true;
    this.browserDefaultsSubmitted = (event.target as HTMLFormElement).checkValidity();
  }

  onReset2() {
    this.browserDefaultsValidated = false;
    this.browserDefaultsSubmitted = false;
  }

  onSubmit3(event: Event) {
    this.tooltipValidated = true;
    this.tooltipSubmitted = (event.target as HTMLFormElement).checkValidity();
  }

  onReset3() {
    this.tooltipValidated = false;
    this.tooltipSubmitted = false;
  }

}
