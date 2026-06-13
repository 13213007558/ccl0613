import { ChangeDetectionStrategy, ChangeDetectorRef, Component, computed, inject, input, signal } from '@angular/core';

import packageJson from '../../../package.json';
import { IconDirective } from '@coreui/icons-angular';
import { RouterLink } from '@angular/router';
import { NavComponent, NavItemComponent, NavLinkDirective } from '@coreui/angular';

@Component({
    selector: 'app-docs-example',
    templateUrl: './docs-example.component.html',
    styleUrls: ['./docs-example.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush,
    imports: [NavComponent, NavItemComponent, NavLinkDirective, RouterLink, IconDirective],
    host: {
      'class': 'example',
    }
})
export class DocsExampleComponent {
  readonly #changeDetectorRef = inject(ChangeDetectorRef);

  readonly hrefInput = input<string>('https://coreui.io/angular/docs/', { alias: 'href' });
  readonly fragment = input<string>();

  readonly href = computed(() => {
    const version = packageJson?.config?.coreui_library_short_version;
    const docsUrl = packageJson?.config?.coreui_library_docs_url ?? 'https://coreui.io/angular/';
    const href = this.hrefInput();
    // const path: string = version ? `${version}/${href}` : `${href}`;
    const path: string = href;
    this.#changeDetectorRef.markForCheck();
    return `${docsUrl}${path}`;
  });

  readonly copyState = signal<'idle' | 'copied' | 'error'>('idle');

  readonly copyLabel = computed(() => {
    switch (this.copyState()) {
      case 'copied':
        return 'Copied!';
      case 'error':
        return 'Copy failed';
      default:
        return 'Copy link';
    }
  });

  readonly copyIcon = computed(() => (this.copyState() === 'copied' ? 'cilCheck' : 'cilShareBoxed'));

  #resetTimer?: ReturnType<typeof setTimeout>;

  async copyLink(): Promise<void> {
    const link = this.href();
    try {
      if (!navigator?.clipboard?.writeText) {
        throw new Error('Clipboard API is not available');
      }
      await navigator.clipboard.writeText(link);
      this.#setCopyState('copied');
    } catch {
      this.#setCopyState('error');
    }
  }

  #setCopyState(state: 'idle' | 'copied' | 'error'): void {
    this.copyState.set(state);
    clearTimeout(this.#resetTimer);
    this.#resetTimer = setTimeout(() => this.copyState.set('idle'), 2000);
  }
}
