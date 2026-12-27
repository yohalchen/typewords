export interface ImportedChapter {
  title: string
  text: string
}
export interface ImportedBook {
  name: string
  chapters: ImportedChapter[]
  cover?: string
  author?: string
  isbn?: string
}
const MAX_FILE = 20 * 1024 * 1024
const MAX_TEXT = 12 * 1024 * 1024
const MAX_CHAPTER = 6000

export function splitText(text: string, title: string): ImportedChapter[] {
  text = text
    .replace(/^\uFEFF/, '')
    .replace(/\r\n?/g, '\n')
    .replace(/\u0000/g, '')
    .trim()
  if (!text) return []
  if (text.length > MAX_TEXT) throw new Error('书籍正文过长，请拆分后导入（上限 1200 万字符）')
  const heading =
    /^(?:第[零〇一二三四五六七八九十百千万\d]+[章节卷部回].*|(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b.*|(?:prologue|epilogue|preface|introduction|序言|前言|后记))$/i
  const chapters: ImportedChapter[] = []
  let name = title,
    lines: string[] = []
  const flush = () => {
    const body = lines.join('\n').trim()
    if (body) chapters.push({ title: name, text: body })
    lines = []
  }
  for (const line of text.split('\n')) {
    if (line.trim().length < 120 && heading.test(line.trim())) {
      flush()
      name = line.trim()
    } else lines.push(line)
  }
  flush()
  // Bound each practice article so whole novels do not freeze sentence generation.
  return chapters.flatMap(chapter => {
    const chunks: string[] = []
    let rest = chapter.text
    while (rest.length > MAX_CHAPTER) {
      let end = rest.lastIndexOf('\n', MAX_CHAPTER)
      if (end < MAX_CHAPTER / 2) end = rest.lastIndexOf(' ', MAX_CHAPTER)
      if (end < MAX_CHAPTER / 2) end = MAX_CHAPTER
      chunks.push(rest.slice(0, end).trim())
      rest = rest.slice(end).trim()
    }
    if (rest) chunks.push(rest)
    return chunks.map((text, i) => ({
      title: chapter.title + (chunks.length > 1 ? ` (${i + 1}/${chunks.length})` : ''),
      text,
    }))
  })
}

function xml(text: string): Document {
  const doc = new DOMParser().parseFromString(text, 'application/xml')
  if (doc.querySelector('parsererror')) throw new Error('EPUB 文件结构损坏，无法读取')
  return doc
}
function elements(doc: Document, name: string): Element[] {
  return Array.from(doc.getElementsByTagNameNS('*', name))
}
function resolvePath(base: string, href: string): string {
  const url = new URL(href, 'https://epub.local/' + base)
  if (url.origin !== 'https://epub.local') throw new Error('EPUB 包含不支持的外部章节')
  return decodeURIComponent(url.pathname.slice(1))
}

export interface ImportProgress {
  percent: number
  message: string
}
export type BookSource = File | File[]
export type ProgressCallback = (progress: ImportProgress) => void
const repaint = () => new Promise<void>(resolve => setTimeout(resolve, 0))

export async function importBook(
  source: BookSource,
  encoding = 'utf-8',
  onProgress?: ProgressCallback
): Promise<ImportedBook> {
  const progress = (percent: number, message: string) => onProgress?.({ percent, message })
  const folder = Array.isArray(source) ? source : null
  const file = folder ? null : (source as File)
  const rootName = folder?.[0]?.webkitRelativePath?.split('/')[0]
  const name = (file?.name || rootName || '导入书籍').replace(/\.(txt|epub)$/i, '')
  progress(0, '正在检查已选择的文件…')
  await repaint()
  if (file) {
    if (!/\.(txt|epub)$/i.test(file.name)) {
      throw new Error(
        `已选文件“${file.name}”不是 TXT 或 EPUB 压缩文件。如果原路径是以 .epub 结尾的文件夹，请使用“选择 EPUB 文件夹”。`
      )
    }
    if (!file.size || file.size > MAX_FILE) throw new Error('请选择非空且不超过 20 MB 的书籍')
    if (/\.txt$/i.test(file.name)) {
      progress(15, '正在读取 TXT 正文…')
      const bytes = await file.arrayBuffer()
      let text: string
      try {
        text = new TextDecoder(encoding, { fatal: true }).decode(bytes)
      } catch {
        throw new Error('文字编码不匹配，请切换为 GB18030 或 UTF-16 后重试')
      }
      progress(50, '正在识别标题并拆分章节…')
      await repaint()
      const chapters = splitText(text, name)
      if (!chapters.length) throw new Error('文件中没有可导入的正文')
      progress(100, `解析完成：${chapters.length} 个练习章节`)
      return { name, chapters }
    }
  }
  let readEntry: (path: string) => Promise<string>
  let hasEntry: (path: string) => boolean
  let readBytes: (path: string) => Promise<Uint8Array>
  if (folder) {
    if (!folder.length || !rootName) throw new Error('请选择包含 META-INF 和正文文件的 EPUB 文件夹')
    if (folder.length > 5000) throw new Error('EPUB 文件夹内部文件过多')
    const total = folder.reduce((n, entry) => n + entry.size, 0)
    if (!total || total > MAX_FILE) throw new Error('请选择非空且总大小不超过 20 MB 的 EPUB 文件夹')
    const entries = new Map<string, File>()
    for (const entry of folder) {
      const path = entry.webkitRelativePath
      if (!path.startsWith(rootName + '/')) throw new Error('请选择一个完整的 EPUB 根文件夹')
      const relative = path.slice(rootName.length + 1)
      if (relative.split('/').some(part => !part || part === '..' || part === '.'))
        throw new Error('EPUB 文件夹路径无效')
      if (entries.has(relative)) throw new Error('EPUB 文件夹包含重复文件')
      entries.set(relative, entry)
    }
    hasEntry = path => entries.has(path)
    readBytes = async path => {
      const entry = entries.get(path)
      if (!entry || entry.size > 4 * 1024 * 1024) throw new Error('封面过大或不存在')
      return new Uint8Array(await entry.arrayBuffer())
    }
    readEntry = async path => {
      const entry = entries.get(path)
      if (!entry) throw new Error('EPUB 缺少文件：' + path)
      return entry.text()
    }
    progress(15, `已识别 EPUB 文件夹，共 ${folder.length} 个文件`)
  } else {
    progress(10, '正在打开 EPUB 压缩文件…')
    const { loadJsLib } = await import('@/core/utils')
    const { LIB_JS_URL } = await import('@/core/config/env')
    const JSZip: any = await loadJsLib('JSZip', LIB_JS_URL.JSZIP)
    let zip: any
    try {
      zip = await JSZip.loadAsync(file)
    } catch {
      throw new Error('所选 EPUB 不是有效压缩文件；如果它实际是文件夹，请使用“选择 EPUB 文件夹”')
    }
    const entries: any[] = Object.values(zip.files)
    if (entries.length > 5000) throw new Error('EPUB 内部文件过多')
    const expanded = entries.reduce((n, entry) => n + (entry._data?.uncompressedSize ?? 0), 0)
    if (expanded > 80 * 1024 * 1024) throw new Error('EPUB 解压体积过大（上限 80 MB）')
    hasEntry = path => !!zip.file(path)
    readBytes = async path => {
      const entry = zip.file(path)
      if (!entry || (entry._data?.uncompressedSize || 0) > 4 * 1024 * 1024) throw new Error('封面过大或不存在')
      return entry.async('uint8array')
    }
    readEntry = async path => {
      const entry = zip.file(path)
      if (!entry) throw new Error('EPUB 缺少文件：' + path)
      return entry.async('string')
    }
  }
  let readSize = 0
  const encrypted = new Set<string>()
  async function read(path: string) {
    // Obfuscated font entries are never read; actual encrypted text remains unsupported.
    if (encrypted.has(path)) throw new Error('EPUB 正文或目录已加密，暂不支持此类 DRM 书籍')
    const text = await readEntry(path)
    readSize += text.length
    if (readSize > MAX_TEXT) throw new Error('EPUB 正文过大，请拆分后导入')
    return text
  }
  if (hasEntry('META-INF/encryption.xml')) {
    const encryption = xml(await read('META-INF/encryption.xml'))
    elements(encryption, 'CipherReference').forEach(ref => {
      const uri = ref.getAttribute('URI')
      if (uri) encrypted.add(resolvePath('', uri))
    })
  }
  progress(20, '正在读取书籍目录…')
  const container = xml(await read('META-INF/container.xml'))
  const opfPath = elements(container, 'rootfile')[0]?.getAttribute('full-path')
  if (!opfPath) throw new Error('EPUB 缺少书籍目录')
  const opf = xml(await read(opfPath))
  const manifest = new Map(elements(opf, 'item').map(e => [e.getAttribute('id'), e]))
  const bookName = elements(opf, 'title')[0]?.textContent?.trim() || name
  const author = elements(opf, 'creator')
    .map(e => e.textContent?.trim())
    .filter(Boolean)
    .join(', ')
    .slice(0, 160)
  const isbn = elements(opf, 'identifier')
    .map(e => (e.textContent?.trim() || '').replace(/^(?:urn:)?isbn[:\s]*/i, '').replace(/[\s-]/g, ''))
    .find(value => /^(?:\d{9}[\dXx]|\d{13})$/.test(value))
  const cover = await extractEpubCover(opf, opfPath, hasEntry, readBytes, read, encrypted)
  const chapters: ImportedChapter[] = []
  const spine = elements(opf, 'itemref')
  for (let i = 0; i < spine.length; i++) {
    const ref = spine[i]
    progress(25 + Math.round((70 * i) / Math.max(spine.length, 1)), `正在读取正文 ${i + 1} / ${spine.length}…`)
    await repaint()
    if (ref.getAttribute('linear') === 'no') continue
    const item = manifest.get(ref.getAttribute('idref'))
    if (!item || !/html/.test(item.getAttribute('media-type') || '')) continue
    if (item.getAttribute('properties')?.split(/\s+/).includes('nav')) continue
    const doc = xml(await read(resolvePath(opfPath, item.getAttribute('href') || '')))
    for (const tag of ['script', 'style', 'nav', 'iframe', 'svg', 'noscript'])
      elements(doc, tag).forEach(e => e.remove())
    const title =
      ['h1', 'h2', 'title'].flatMap(tag => elements(doc, tag))[0]?.textContent?.trim() || `章节 ${chapters.length + 1}`
    const body = elements(doc, 'body')[0]
    if (!body) continue
    for (const tag of ['p', 'div', 'br', 'h1', 'h2', 'h3', 'li', 'blockquote']) {
      elements(doc, tag).forEach(e => e.appendChild(doc.createTextNode('\n')))
    }
    chapters.push(...splitText(body.textContent || '', title))
  }
  if (!chapters.length) throw new Error('EPUB 没有可读取的文字章节')
  progress(100, `解析完成：${chapters.length} 个练习章节`)
  return { name: bookName, chapters, cover, author, isbn }
}

export function epubCoverCandidates(opf: Document): string[] {
  const items = elements(opf, 'item')
  const coverId = elements(opf, 'meta')
    .find(e => e.getAttribute('name')?.toLowerCase() === 'cover')
    ?.getAttribute('content')
  const chosen = [
    ...items.filter(e => e.getAttribute('properties')?.split(/\s+/).includes('cover-image')),
    ...items.filter(e => e.getAttribute('id') === coverId),
    ...items.filter(
      e =>
        /cover/i.test((e.getAttribute('id') || '') + ' ' + (e.getAttribute('href') || '')) &&
        /^image\//.test(e.getAttribute('media-type') || '')
    ),
    ...elements(opf, 'reference').filter(e => /(?:^|\s)cover(?:$|\s)/i.test(e.getAttribute('type') || '')),
  ]
  return [...new Set(chosen.map(e => e.getAttribute('href') || '').filter(Boolean))]
}
async function extractEpubCover(
  opf: Document,
  base: string,
  exists: (path: string) => boolean,
  bytes: (path: string) => Promise<Uint8Array>,
  read: (path: string) => Promise<string>,
  encrypted: Set<string>
): Promise<string | undefined> {
  for (const href of epubCoverCandidates(opf)) {
    try {
      let path = resolvePath(base, href)
      if (!exists(path) || encrypted.has(path)) continue
      if (/\.(?:x?html?|svg)(?:#.*)?$/i.test(path)) {
        const doc = xml(await read(path))
        const image = [...elements(doc, 'img'), ...elements(doc, 'image')][0]
        const src =
          image?.getAttribute('src') ||
          image?.getAttribute('href') ||
          image?.getAttributeNS('http://www.w3.org/1999/xlink', 'href')
        if (!src) continue
        path = resolvePath(path, src)
      }
      if (!/\.(?:jpe?g|png|webp|gif)$/i.test(path) || !exists(path) || encrypted.has(path)) continue
      const data = await bytes(path)
      if (!data.length || data.length > 4 * 1024 * 1024) continue
      const url = URL.createObjectURL(new Blob([data as BlobPart]))
      try {
        const image = new Image()
        await new Promise<void>((resolve, reject) => {
          image.onload = () => resolve()
          image.onerror = reject
          image.src = url
        })
        if (!image.naturalWidth || image.naturalWidth * image.naturalHeight > 24000000) continue
        const ratio = Math.min(360 / image.naturalWidth, 540 / image.naturalHeight, 1)
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio))
        canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio))
        const context = canvas.getContext('2d')
        if (!context) continue
        context.fillStyle = '#ffffff'
        context.fillRect(0, 0, canvas.width, canvas.height)
        context.drawImage(image, 0, 0, canvas.width, canvas.height)
        const result = canvas.toDataURL('image/jpeg', 0.85)
        if (result.length < (512 * 1024 * 4) / 3) return result
      } finally {
        URL.revokeObjectURL(url)
      }
    } catch {
      /* A missing cover must not prevent importing readable chapters. */
    }
  }
}
