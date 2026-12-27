type CoverBook = { id: string | number; cover?: string; coverSource?: string; coverManual?: boolean }
type CoverView = { cover: string; coverSource?: string; coverManual?: boolean }

function version(url = '') {
  return Number(new URLSearchParams(url.split('?')[1] || '').get('v')) || 0
}

// Both the shelf and weekly record read these same book objects.
export function applyBookCoverViews(books: CoverBook[], covers: Record<string, CoverView> = {}) {
  for (const book of books) {
    const cover = covers[String(book.id)]
    if (!cover?.cover || version(cover.cover) < version(book.cover)) continue
    book.cover = cover.cover
    book.coverSource = cover.coverSource
    book.coverManual = cover.coverManual === true
  }
}
