import { inject, Injectable, signal } from '@angular/core';
import { Title } from '@angular/platform-browser';
import { ActivatedRoute, NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs/operators';

@Injectable({ providedIn: 'root' })
export class PageTitleService {
  readonly #router = inject(Router);
  readonly #activatedRoute = inject(ActivatedRoute);
  readonly #titleService = inject(Title);

  readonly current = signal('');

  constructor() {
    this.#router.events
      .pipe(filter((evt): evt is NavigationEnd => evt instanceof NavigationEnd))
      .subscribe(() => {
        const title = this.#resolveTitle();
        this.current.set(title);
        if (title) {
          this.#titleService.setTitle(title);
        }
      });
  }

  #resolveTitle(): string {
    let route = this.#activatedRoute.snapshot;
    while (route.firstChild) {
      route = route.firstChild;
    }
    return (route.data['title'] as string) ?? '';
  }
}
