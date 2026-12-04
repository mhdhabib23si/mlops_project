import { FaceLandmarker, type NormalizedLandmark } from '@mediapipe/tasks-vision'
import visionLoader from '@mediapipe/tasks-vision/vision_wasm_internal.js?url'
import visionWasm from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url'

type Point = Pick<NormalizedLandmark, 'x' | 'y'>
export type PreviewExpression = 'smile' | 'neutral' | 'scowl'

const innerUpperLip = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]
const innerLowerLip = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308]

let landmarker: Promise<FaceLandmarker> | undefined

function loadLandmarker() {
  landmarker ??= FaceLandmarker.createFromOptions(
    { wasmLoaderPath: visionLoader, wasmBinaryPath: visionWasm },
    {
      baseOptions: {
        modelAssetPath: `${import.meta.env.BASE_URL}models/face_landmarker.task`,
        delegate: 'CPU',
      },
      runningMode: 'IMAGE',
      numFaces: 3,
    },
  ).catch((error) => {
    landmarker = undefined
    throw error
  })
  return landmarker
}

function faceArea(points: Point[]) {
  const xs = points.map(({ x }) => x)
  const ys = points.map(({ y }) => y)
  return (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys))
}

function copyInterpolatedPixel(source: ImageData, output: ImageData, index: number, x: number, y: number) {
  const sampleX = Math.max(0, Math.min(source.width - 1, x))
  const sampleY = Math.max(0, Math.min(source.height - 1, y))
  const left = Math.floor(sampleX)
  const top = Math.floor(sampleY)
  const right = Math.min(left + 1, source.width - 1)
  const bottom = Math.min(top + 1, source.height - 1)
  const tx = sampleX - left
  const ty = sampleY - top

  for (let channel = 0; channel < 3; channel++) {
    const topLeft = source.data[(top * source.width + left) * 4 + channel]
    const topRight = source.data[(top * source.width + right) * 4 + channel]
    const bottomLeft = source.data[(bottom * source.width + left) * 4 + channel]
    const bottomRight = source.data[(bottom * source.width + right) * 4 + channel]
    const upper = topLeft + tx * (topRight - topLeft)
    const lower = bottomLeft + tx * (bottomRight - bottomLeft)
    output.data[index + channel] = upper + ty * (lower - upper)
  }
}

function sourceMouthHeight(height: number, halfOpening: number, limit: number) {
  const distance = Math.abs(height)
  if (halfOpening <= 0 || distance >= limit) return height

  // Meet at the lip edges so the teeth from the original smile do not cross the seam.
  const lipEdge = halfOpening + Math.min(0.8, halfOpening * 0.25)
  const sourceDistance = lipEdge + (distance / limit) * (limit - lipEdge)
  return height < 0 ? -sourceDistance : sourceDistance
}

function lipHeightAt(contour: Point[], x: number) {
  for (let index = 1; index < contour.length; index++) {
    const left = contour[index - 1]
    const right = contour[index]
    if (x <= right.x) {
      const amount = (x - left.x) / Math.max(0.001, right.x - left.x)
      return left.y + amount * (right.y - left.y)
    }
  }
  return contour[contour.length - 1].y
}

function reshapeExpression(context: CanvasRenderingContext2D, face: Point[], expression: PreviewExpression) {
  const { width, height } = context.canvas
  const point = (index: number) => ({ x: face[index].x * width, y: face[index].y * height })
  const [left, right] = [point(61), point(291)].sort((a, b) => a.x - b.x)
  const [leftEye, rightEye] = [point(33), point(263)].sort((a, b) => a.x - b.x)
  const mouthWidth = Math.hypot(right.x - left.x, right.y - left.y)
  const eyeWidth = Math.hypot(rightEye.x - leftEye.x, rightEye.y - leftEye.y)
  if (mouthWidth < 14 || eyeWidth < 20) return false

  // Use the eye line to keep the upward direction consistent on a tilted face.
  const acrossX = (rightEye.x - leftEye.x) / eyeWidth
  const acrossY = (rightEye.y - leftEye.y) / eyeWidth
  const upperLip = point(13)
  const lowerLip = point(14)
  const mouthCenter = { x: (upperLip.x + lowerLip.x) / 2, y: (upperLip.y + lowerLip.y) / 2 }
  const cornersX = (left.x + right.x) / 2
  const cornersY = (left.y + right.y) / 2
  const cornerLift = (mouthCenter.y - cornersY) * acrossX - (mouthCenter.x - cornersX) * acrossY
  const smiling = expression === 'smile'
  const mouthHeight = (lowerLip.y - upperLip.y) * acrossX - (lowerLip.x - upperLip.x) * acrossY
  const neutral = expression === 'neutral'
  const existingSmile = Math.max(0, Math.min(1, cornerLift / (mouthWidth * 0.22)))
  const shifts = {
    smile: -mouthWidth * (0.25 - existingSmile * 0.19),
    neutral: Math.max(-mouthWidth * 0.12, Math.min(mouthWidth * 0.22, cornerLift - mouthWidth * 0.015)),
    scowl: Math.max(-mouthWidth * 0.025, Math.min(mouthWidth * 0.22, cornerLift + mouthWidth * 0.045)),
  }
  const verticalShift = shifts[expression]
  const spreads = { smile: 0.14 - existingSmile * 0.075, neutral: -0.025, scowl: -0.065 }
  const spread = mouthWidth * spreads[expression]
  if (neutral && Math.abs(verticalShift) < mouthWidth * 0.025 && mouthHeight <= 2) return true
  const projectLip = (index: number) => {
    const landmark = point(index)
    const x = landmark.x - mouthCenter.x
    const y = landmark.y - mouthCenter.y
    return { x: x * acrossX + y * acrossY, y: y * acrossX - x * acrossY }
  }
  const lipContours = !smiling && mouthHeight > 2
    ? [innerUpperLip, innerLowerLip].map((line) => line.map(projectLip).sort((a, b) => a.x - b.x))
    : null
  const closureLimit = Math.max(mouthWidth * 0.33, mouthHeight / 2 + 3)

  const control = (origin: Point, horizontal: number, vertical: number, radiusX: number, radiusY: number) => {
    const dx = horizontal * acrossX - vertical * acrossY
    const dy = horizontal * acrossY + vertical * acrossX
    return { x: origin.x + dx, y: origin.y + dy, dx, dy, radiusX, radiusY }
  }
  const controls = [
    control(left, -spread, verticalShift, mouthWidth * 0.62, mouthWidth * (smiling ? 0.57 : 0.62)),
    control(right, spread, verticalShift, mouthWidth * 0.62, mouthWidth * (smiling ? 0.57 : 0.62)),
  ]
  if (smiling) {
    const [leftCheek, rightCheek] = [point(205), point(425)].sort((a, b) => a.x - b.x)
    const cheekLift = -mouthWidth * (0.10 - existingSmile * 0.045)
    controls.push(
      control(leftCheek, -spread * 0.30, cheekLift, mouthWidth * 0.42, mouthWidth * 0.35),
      control(rightCheek, spread * 0.30, cheekLift, mouthWidth * 0.42, mouthWidth * 0.35),
    )
  } else if (expression === 'scowl') {
    // Draw the inner brows down and toward each other for a scowl.
    const [leftBrow, rightBrow] = [point(107), point(336)].sort((a, b) => a.x - b.x)
    const browShift = mouthWidth * 0.11
    const browPinch = mouthWidth * 0.045
    controls.push(
      control(leftBrow, browPinch, browShift, mouthWidth * 0.36, mouthWidth * 0.27),
      control(rightBrow, -browPinch, browShift, mouthWidth * 0.36, mouthWidth * 0.27),
    )
  } else if (neutral) {
    for (const [inner, middle] of [[107, 105], [336, 334]]) {
      const origin = point(inner)
      const reference = point(middle)
      const slope = (reference.y - origin.y) * acrossX - (reference.x - origin.x) * acrossY
      const shift = Math.max(-mouthWidth * 0.045, Math.min(mouthWidth * 0.045, slope * 0.30))
      controls.push(control(origin, 0, shift, mouthWidth * 0.27, mouthWidth * 0.22))
    }
  }

  const margin = mouthWidth * 0.9
  const x0 = Math.max(0, Math.floor(Math.min(...controls.map(({ x }) => x)) - margin))
  const y0 = Math.max(0, Math.floor(Math.min(...controls.map(({ y }) => y)) - margin))
  const x1 = Math.min(width, Math.ceil(Math.max(...controls.map(({ x }) => x)) + margin))
  const y1 = Math.min(height, Math.ceil(Math.max(...controls.map(({ y }) => y)) + margin))
  if (x1 <= x0 || y1 <= y0) return false

  const original = context.getImageData(x0, y0, x1 - x0, y1 - y0)
  const adjusted = context.createImageData(original.width, original.height)
  adjusted.data.set(original.data)

  // Inverse sampling moves the existing lip and cheek pixels with a smooth falloff.
  for (let y = 0; y < original.height; y++) {
    for (let x = 0; x < original.width; x++) {
      let shiftX = 0
      let shiftY = 0
      for (const control of controls) {
        const offsetX = x + x0 - control.x
        const offsetY = y + y0 - control.y
        const u = (offsetX * acrossX + offsetY * acrossY) / control.radiusX
        const v = (offsetY * acrossX - offsetX * acrossY) / control.radiusY
        const influence = Math.max(0, 1 - u * u - v * v) ** 2
        shiftX += control.dx * influence
        shiftY += control.dy * influence
      }
      if (lipContours) {
        const offsetX = x + x0 - shiftX - mouthCenter.x
        const offsetY = y + y0 - shiftY - mouthCenter.y
        const across = offsetX * acrossX + offsetY * acrossY
        const down = offsetY * acrossX - offsetX * acrossY
        const [top, bottom] = lipContours
        if (across >= top[0].x && across <= top[top.length - 1].x && Math.abs(down) < closureLimit * 1.5) {
          const upper = lipHeightAt(top, across)
          const lower = lipHeightAt(bottom, across)
          const gapCenter = (upper + lower) / 2
          const halfOpening = (lower - upper) / 2
          const height = down - gapCenter
          const expansion = sourceMouthHeight(height, halfOpening, Math.max(closureLimit, halfOpening + 1)) - height
          shiftX += expansion * acrossY
          shiftY -= expansion * acrossX
        }
      }
      if (shiftX !== 0 || shiftY !== 0) {
        const index = (y * original.width + x) * 4
        copyInterpolatedPixel(original, adjusted, index, x - shiftX, y - shiftY)
      }
    }
  }

  context.putImageData(adjusted, x0, y0)
  return true
}

export async function createExpressionPreview(photo: string, expression: PreviewExpression, signal: AbortSignal) {
  signal.throwIfAborted()
  const image = new Image()
  image.src = photo
  const [detector] = await Promise.all([loadLandmarker(), image.decode()])
  signal.throwIfAborted()

  const canvas = document.createElement('canvas')
  const scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight))
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
  const context = canvas.getContext('2d', { alpha: false, willReadFrequently: true })
  if (!context) throw new Error('Canvas 2D tidak tersedia.')
  context.drawImage(image, 0, 0, canvas.width, canvas.height)

  const faces = detector.detect(canvas).faceLandmarks
  const face = faces.sort((a, b) => faceArea(b) - faceArea(a))[0]
  if (!face || !reshapeExpression(context, face, expression)) return null

  return canvas.toDataURL('image/png')
}
