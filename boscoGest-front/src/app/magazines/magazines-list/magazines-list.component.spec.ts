import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, Subject } from 'rxjs';
import { AuthService } from '../../auth/auth.service';
import { ArchiveCatalog, MagazinesService } from '../magazines.service';
import { MagazinesListComponent } from './magazines-list.component';

describe('MagazinesListComponent archive sources', () => {
  it('restarts pagination and discards a previous source response', async () => {
    const oldRequest = new Subject<ArchiveCatalog>();
    const boletinPage = new Subject<ArchiveCatalog>();
    const boletinMore = new Subject<ArchiveCatalog>();
    const catalog = jasmine.createSpy('getArchiveCatalog').and.returnValues(oldRequest, boletinPage, boletinMore);
    await TestBed.configureTestingModule({
      imports: [MagazinesListComponent],
      providers: [
        provideRouter([]),
        { provide: MagazinesService, useValue: { getArchiveCatalog: catalog, getMagazines: () => of([]) } },
        { provide: AuthService, useValue: { hasPermission: () => false } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(MagazinesListComponent);
    fixture.detectChanges();
    const select: HTMLSelectElement = fixture.nativeElement.querySelector('#archive-publication');
    expect(select.value).toBe('');
    select.value = 'Boletín Salesiano';
    select.dispatchEvent(new Event('change'));
    oldRequest.next({ issues: [{ id: 1, publication: 'Don Bosco en España', publication_year: 2025, first_page: 1 }], has_more: false });
    boletinPage.next({ issues: [{ id: 2, publication: 'Boletín Salesiano', publication_year: 2008, first_page: 1 }], has_more: true });
    fixture.detectChanges();
    const issueList: HTMLElement = fixture.nativeElement.querySelector('.archive-issues');
    expect(issueList.textContent).toContain('Boletín Salesiano');
    expect(issueList.textContent).not.toContain('Don Bosco en España');
    fixture.componentInstance.loadArchive();
    expect(catalog.calls.allArgs()).toEqual([[1, ''], [1, 'Boletín Salesiano'], [2, 'Boletín Salesiano']]);
  });

  it('shows titles without waiting for cover or PDF requests', async () => {
    const cover = jasmine.createSpy('getArchiveCover').and.returnValue(new Subject<Blob>());
    const pdf = jasmine.createSpy('getMagazineFileBlob').and.returnValue(new Subject<Blob>());
    await TestBed.configureTestingModule({
      imports: [MagazinesListComponent],
      providers: [
        provideRouter([]),
        { provide: MagazinesService, useValue: {
          getArchiveCatalog: () => of({ issues: [{
            id: 2, publication: 'Boletín Salesiano', publication_year: 2008, first_page: 1, has_cover: true, month: 2, issue_number: 2,
          }], has_more: false }),
          getArchiveCover: cover,
          getMagazines: () => of([{ id: 3, title: 'Revista local', created_at: '2026-01-01' }]),
          getMagazineFileBlob: pdf,
        } },
        { provide: AuthService, useValue: { hasPermission: () => false } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(MagazinesListComponent);
    fixture.detectChanges();
    const screen: HTMLElement = fixture.nativeElement;
    expect(screen.querySelector('.archive-title')?.textContent).toContain('Boletín Salesiano · feb. 2008 · n.º 2');
    expect(screen.querySelector('.magazine-title')?.textContent).toContain('Revista local');
    expect(screen.querySelector('.loading-container')).toBeNull();
    const base = { publication: 'Boletín Salesiano', publication_year: 1969, first_page: 1 };
    const title = (id: number, month?: number, issue_number?: number) =>
      fixture.componentInstance.archiveTitle({ ...base, id, month, issue_number });
    expect(title(4, 6, 6)).toBe('Boletín Salesiano · jun. 1969 · n.º 6');
    expect(title(5, 6, 7)).not.toBe(title(4, 6, 6));
    expect(title(6)).toBe('Boletín Salesiano · 1969 · ref. 6');
    expect(title(7)).not.toBe(title(6));
    expect(fixture.componentInstance.archiveTitle({ ...base, id: 8, publication: 'Don Bosco en España' }))
      .toBe('Don Bosco en España · 1969');
    expect(screen.querySelectorAll('app-magazine-cover').length).toBe(2);
  });
});
