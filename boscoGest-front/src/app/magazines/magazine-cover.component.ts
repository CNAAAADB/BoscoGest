import { ChangeDetectionStrategy, Component, DestroyRef, ElementRef, inject, input, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import type { PDFDocumentLoadingTask } from 'pdfjs-dist';
import { first, Observable, Subscription, timeout } from 'rxjs';

// Shared on the page: scrolling over gallery tiles must not open many PDFs at once.
let running = 0;
const waiting = new Set<() => void>();
function drain(): void {
  while (running < 2 && waiting.size) {
    const start = waiting.values().next().value!;
    waiting.delete(start);
    start();
  }
}

@Component({
  selector: 'app-magazine-cover',
  standalone: true,
  imports: [MatIconModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (image(); as src) {
      <img [src]="src" alt="" decoding="async">
    } @else {
      <mat-icon aria-hidden="true">menu_book</mat-icon>
    }
  `,
  styles: `
    :host { display: grid; width: 100%; height: 100%; place-items: center; overflow: hidden;
      background: var(--mat-sys-surface-container, #f1f3f5); color: var(--mat-sys-on-surface-variant, #616975); }
    img { width: 100%; height: 100%; min-height: 0; object-fit: contain; }
  `,
})
export class MagazineCoverComponent implements OnInit {
  readonly load = input.required<() => Observable<Blob>>();
  readonly pdf = input(false);
  readonly image = signal<string | null>(null);
  private readonly host = inject(ElementRef<HTMLElement>);
  private readonly destroy = inject(DestroyRef);
  private request?: Subscription;
  private observer?: IntersectionObserver;
  private pdfLoading?: PDFDocumentLoadingTask;
  private objectUrl?: string;
  private inProgress = false;

  ngOnInit(): void {
    this.destroy.onDestroy(() => {
      this.observer?.disconnect();
      waiting.delete(this.start);
      this.request?.unsubscribe();
      this.closePdf();
      if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
      this.finish();
    });
    if (typeof IntersectionObserver === 'undefined') {
      this.enqueue();
      return;
    }
    this.observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      this.observer?.disconnect();
      this.enqueue();
    }, { rootMargin: '100px' });
    this.observer.observe(this.host.nativeElement);
  }

  private enqueue(): void {
    waiting.add(this.start);
    drain();
  }

  private start = (): void => {
    this.inProgress = true;
    running++;
    this.request = this.load()().pipe(first(), timeout(12000), takeUntilDestroyed(this.destroy)).subscribe({
      next: blob => void this.show(blob),
      error: () => this.finish(),
    });
  };

  private async show(blob: Blob): Promise<void> {
    try {
      if (!this.pdf()) {
        this.objectUrl = URL.createObjectURL(blob);
        this.image.set(this.objectUrl);
        return;
      }
      if (blob.size > 30 * 1024 * 1024) return;
      const [{ getDocument, GlobalWorkerOptions }, data] = await Promise.all([
        import('pdfjs-dist'), blob.arrayBuffer(),
      ]);
      if (this.destroy.destroyed) return;
      GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs';
      this.pdfLoading = getDocument({ data, isEvalSupported: false });
      const doc = await this.pdfLoading.promise;
      const page = await doc.getPage(1);
      const natural = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: Math.min(1, 320 / Math.max(natural.width, natural.height)) });
      const canvas = document.createElement('canvas');
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      await page.render({ canvas, viewport }).promise;
      if (!this.destroy.destroyed) this.image.set(canvas.toDataURL('image/jpeg', 0.72));
    } catch {
      // Keep the placeholder. One cover failure must not affect other titles.
    } finally {
      this.closePdf();
      this.finish();
    }
  }

  private closePdf(): void {
    const task = this.pdfLoading;
    this.pdfLoading = undefined;
    if (task) void task.destroy().catch(() => undefined);
  }

  private finish(): void {
    if (!this.inProgress) return;
    this.inProgress = false;
    running--;
    drain();
  }
}
