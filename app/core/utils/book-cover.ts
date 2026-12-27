/** Normalize a user-selected raster cover before upload; never persist an object URL. */
export async function prepareBookCover(file: File): Promise<string> {
  if (!file.size || file.size > 10 * 1024 * 1024) throw new Error('请选择非空且不超过 10 MB 的封面图片')
  const bytes = new Uint8Array(await file.arrayBuffer())
  const jpeg = bytes[0] === 255 && bytes[1] === 216
  const png = bytes[0] === 137 && bytes[1] === 80 && bytes[2] === 78 && bytes[3] === 71
  const webp =
    String.fromCharCode(...bytes.slice(0, 4)) === 'RIFF' && String.fromCharCode(...bytes.slice(8, 12)) === 'WEBP'
  if (!jpeg && !png && !webp) throw new Error('封面支持 JPG、PNG、WebP 图片，请先转换其他格式')
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve()
      image.onerror = () => reject(new Error('无法读取这张图片，请选择其他图片'))
      image.src = url
    })
    if (!image.naturalWidth || !image.naturalHeight || image.naturalWidth * image.naturalHeight > 48000000)
      throw new Error('图片分辨率过高，请缩小后重试')
    const ratio = Math.min(360 / image.naturalWidth, 540 / image.naturalHeight, 1)
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio))
    canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('当前浏览器无法处理图片，请更换浏览器后重试')
    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const result = canvas.toDataURL('image/jpeg', 0.85)
    if (!result.startsWith('data:image/jpeg;base64,') || result.length > (512 * 1024 * 4) / 3)
      throw new Error('图片压缩失败，请选择其他图片')
    return result
  } finally {
    URL.revokeObjectURL(url)
  }
}
