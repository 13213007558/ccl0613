import { describe, expect, it } from 'vitest';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ChartsComponent } from './charts.component';

describe('ChartsComponent', () => {
  let component: ChartsComponent;
  let fixture: ComponentFixture<ChartsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ChartsComponent]
    }).compileComponents();

    fixture = TestBed.createComponent(ChartsComponent);
    component = fixture.componentInstance;
  });

  it('creates component instance', () => {
    expect(component).toBeTruthy();
  });

  it('renders component template', () => {
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled).toBeTruthy();
  });

  it('handles component lifecycle hooks correctly', () => {
    expect(() => {
      fixture.detectChanges();
      fixture.destroy();
    }).not.toThrow();
  });
});

describe('ChartsComponent legend toggle', () => {
  it('defaults to showing legends', () => {
    const component = new ChartsComponent();
    expect(component.legendVisible).toBe(true);
    expect((component.options as any).plugins.legend.display).toBe(true);
  });

  it('regenerates a new options reference reflecting the legend state', () => {
    const component = new ChartsComponent();
    const initialOptions = component.options;

    component.setLegendVisible(false);

    expect(component.legendVisible).toBe(false);
    expect(component.options).not.toBe(initialOptions);
    expect((component.options as any).plugins.legend.display).toBe(false);
  });

  it('refreshes each chart data reference without changing its content', () => {
    const component = new ChartsComponent();
    const before = {
      bar: component.chartBarData,
      line: component.chartLineData,
      doughnut: component.chartDoughnutData,
      pie: component.chartPieData,
      polarArea: component.chartPolarAreaData,
      radar: component.chartRadarData
    };

    component.setLegendVisible(false);

    // New container references trigger the chartjs wrapper's data-driven re-render...
    expect(component.chartBarData).not.toBe(before.bar);
    expect(component.chartLineData).not.toBe(before.line);
    expect(component.chartDoughnutData).not.toBe(before.doughnut);
    expect(component.chartPieData).not.toBe(before.pie);
    expect(component.chartPolarAreaData).not.toBe(before.polarArea);
    expect(component.chartRadarData).not.toBe(before.radar);

    // ...while the underlying data (datasets) stays identical.
    expect(component.chartBarData.datasets).toBe(before.bar.datasets);
    expect(component.chartRadarData.datasets).toBe(before.radar.datasets);
  });
});
