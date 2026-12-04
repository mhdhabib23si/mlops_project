import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { SentimentCameraModal } from '../components/chat/SentimentCameraModal'
import { SentimentBadge } from '../components/ui/SentimentBadge'
import { IconCamera, IconHeartMark } from '../components/ui/Icons'
import { apiClient, type CommentResponse, type FaceAnalysisResponse } from '../lib/api'
import type { PreviewExpression } from '../lib/photoExpression'
import { APP_ROUTES } from '../lib/routes'
import '../styles/photoSentiment.css'

type Sentiment = CommentResponse['sentiment']

const previewStyles = {
  Positif: { expression: 'smile', title: 'Pratinjau senyum digital', toggle: 'Lihat Versi Senyum' },
  Netral: { expression: 'neutral', title: 'Pratinjau ekspresi netral', toggle: 'Lihat Versi Netral' },
  Negatif: { expression: 'scowl', title: 'Pratinjau ekspresi marah', toggle: 'Lihat Versi Marah' },
} satisfies Record<Sentiment, { expression: PreviewExpression; title: string; toggle: string }>

const confettiPieces = [
  { x: 7, y: 12, angle: -28, color: '#ffe888' },
  { x: 18, y: 7, angle: 28, color: '#ff8dba' },
  { x: 26, y: 17, angle: -40, color: '#8affd6' },
  { x: 39, y: 6, angle: 26, color: '#ffe77b' },
  { x: 53, y: 11, angle: 42, color: '#ffaece' },
  { x: 66, y: 5, angle: -38, color: '#9af8dc' },
  { x: 76, y: 26, angle: 38, color: '#ff85ad' },
  { x: 91, y: 13, angle: 43, color: '#ffe886' },
  { x: 94, y: 34, angle: -32, color: '#a5ffdb' },
  { x: 86, y: 46, angle: -29, color: '#ffcf61' },
  { x: 94, y: 59, angle: 30, color: '#ff90b6' },
  { x: 89, y: 79, angle: 43, color: '#a5ffdb' },
  { x: 95, y: 91, angle: -27, color: '#fff197' },
  { x: 79, y: 93, angle: -40, color: '#ffa3c3' },
  { x: 7, y: 51, angle: 32, color: '#fff196' },
  { x: 4, y: 65, angle: -30, color: '#a8ffde' },
  { x: 11, y: 77, angle: 38, color: '#ffacd3' },
  { x: 6, y: 92, angle: -36, color: '#ffe278' },
  { x: 26, y: 87, angle: 32, color: '#a1ffdc' },
  { x: 32, y: 95, angle: -25, color: '#ff9cbb' },
]

export function UserFeedbackPage() {
  const [cameraPhoto, setCameraPhoto] = useState<string | null>(null)
  const [cameraOpen, setCameraOpen] = useState(false)
  const [faceAnalysis, setFaceAnalysis] = useState<FaceAnalysisResponse | null>(null)
  const [faceLoading, setFaceLoading] = useState(false)
  const [faceError, setFaceError] = useState('')
  const [comment, setComment] = useState('')
  const [textAnalysis, setTextAnalysis] = useState<CommentResponse | null>(null)
  const [textLoading, setTextLoading] = useState(false)
  const [textError, setTextError] = useState('')
  const [photoPreview, setPhotoPreview] = useState<{ url: string | null; sentiment: Sentiment } | null>(null)
  const [showOriginal, setShowOriginal] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const feedbackRequest = useRef<AbortController | null>(null)

  useEffect(() => () => feedbackRequest.current?.abort(), [])

  const resetFeedbackResult = () => {
    feedbackRequest.current?.abort()
    setTextAnalysis(null)
    setTextLoading(false)
    setTextError('')
    setPhotoPreview(null)
    setShowOriginal(false)
    setPreviewError('')
  }

  const analyzePhoto = async (photo: string) => {
    setFaceAnalysis(null)
    setFaceError('')
    setFaceLoading(true)

    try {
      const image = await fetch(photo).then((response) => response.blob())
      setFaceAnalysis(await apiClient.analyzeFace(image))
    } catch (error) {
      setFaceError(error instanceof Error ? error.message : 'Gagal menganalisis foto.')
    } finally {
      setFaceLoading(false)
    }
  }

  const handlePhotoCaptured = (photo: string) => {
    resetFeedbackResult()
    setCameraPhoto(photo)
    setCameraOpen(false)
    void analyzePhoto(photo)
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const feedback = comment.trim()
    if (!feedback || !cameraPhoto || !faceAnalysis || textLoading) return

    resetFeedbackResult()
    const controller = new AbortController()
    feedbackRequest.current = controller
    const { signal } = controller
    setTextLoading(true)
    try {
      const result = await apiClient.analyzeComment(feedback, signal)
      signal.throwIfAborted()
      setTextAnalysis(result)

      const { sentiment } = result
      let url: string | null = null
      try {
        const { createExpressionPreview } = await import('../lib/photoExpression')
        url = await createExpressionPreview(cameraPhoto, previewStyles[sentiment].expression, signal)
      } catch {
        signal.throwIfAborted()
      }
      signal.throwIfAborted()
      setPhotoPreview({ url, sentiment })
      if (!url) setPreviewError('Ekspresi sulit disesuaikan pada foto ini. Efek sentimen tetap ditampilkan.')
    } catch (error) {
      if (!signal.aborted) {
        setTextError(error instanceof Error ? error.message : 'Gagal menganalisis umpan balik.')
      }
    } finally {
      if (!signal.aborted) setTextLoading(false)
    }
  }

  const editedPhoto = showOriginal ? null : photoPreview
  const previewLoading = textLoading && textAnalysis !== null
  const previewTitle = editedPhoto && (editedPhoto.url
    ? previewStyles[editedPhoto.sentiment].title
    : `Efek visual · ${editedPhoto.sentiment}`)

  return (
    <div className="user-chat-page">
      <header className="user-chat-header">
        <Link to={APP_ROUTES.user} className="user-chat-brand">
          <IconHeartMark size={30} />
          <span>Suara Mahasiswa PCR</span>
        </Link>
        <Link to={APP_ROUTES.adminLogin} className="user-admin-link">Masuk Admin</Link>
      </header>

      <main className="user-chat-main">
        <div className="user-chat-intro">
          <p className="crumb">Politeknik Caltex Riau · Umpan Balik Mahasiswa</p>
          <h1>Sampaikan umpan balik Anda</h1>
          <p>Ambil foto terlebih dahulu, lalu tulis pengalaman Anda untuk dianalisis.</p>
        </div>

        {!cameraPhoto ? (
          <section className="chat-access-gate user-camera-gate">
            <div className="chat-access-icon"><IconCamera size={28} /></div>
            <h2>Ambil foto untuk memulai</h2>
            <p>
              Kamera dan analisis ekspresi wajah diperlukan sebelum Anda dapat mengirim umpan balik.
            </p>
            <button type="button" className="primary-btn" onClick={() => setCameraOpen(true)}>
              <IconCamera size={18} /> Buka Kamera
            </button>
          </section>
        ) : (
          <div className="user-feedback-flow">
            <section className="user-feedback-card">
              <h2>Analisis ekspresi wajah</h2>
              <div className="sentiment-camera-stage feedback-photo-stage">
                <img
                  className="sentiment-photo"
                  src={editedPhoto?.url ?? cameraPhoto}
                  alt={editedPhoto?.url && previewTitle ? previewTitle : 'Foto asli dari kamera'}
                />
                {editedPhoto && (
                  <div className="feedback-photo-effects" data-sentiment={editedPhoto.sentiment} aria-hidden="true">
                    <span className="feedback-photo-motif feedback-photo-motif-top" />
                    <span className="feedback-photo-motif feedback-photo-motif-bottom" />
                    <span className="feedback-photo-accent feedback-photo-accent-top" />
                    <span className="feedback-photo-accent feedback-photo-accent-bottom" />
                    {editedPhoto.sentiment === 'Positif' && confettiPieces.map(({ x, y, angle, color }) => (
                      <span
                        key={`${x}-${y}`}
                        className="feedback-photo-confetti"
                        style={{ left: `${x}%`, top: `${y}%`, rotate: `${angle}deg`, backgroundColor: color }}
                      />
                    ))}
                  </div>
                )}
              </div>

              {previewLoading && <p className="user-feedback-status" role="status">Membuat pratinjau ekspresi...</p>}
              {previewTitle && <p className="user-feedback-status" role="status">{previewTitle}</p>}
              {editedPhoto && previewError && <p className="sentiment-camera-error" role="alert">{previewError}</p>}
              {faceLoading && <p className="user-feedback-status" role="status">Sedang menganalisis ekspresi wajah...</p>}
              {faceError && <p className="sentiment-camera-error" role="alert">{faceError}</p>}
              {faceAnalysis && (
                <div className={`sentiment-analysis-result ${faceAnalysis.sentiment.toLowerCase()}`}>
                  <strong>Foto asli · {faceAnalysis.sentiment}</strong>
                  <small>Skor model {Math.round(faceAnalysis.confidence * 100)}%</small>
                </div>
              )}

              <div className="user-feedback-actions">
                {photoPreview && (
                  <button type="button" className="ghost-btn" onClick={() => setShowOriginal(!showOriginal)}>
                    {showOriginal ? previewStyles[photoPreview.sentiment].toggle : 'Lihat Foto Asli'}
                  </button>
                )}
                {faceError && (
                  <button
                    type="button"
                    className="ghost-btn"
                    disabled={faceLoading}
                    onClick={() => void analyzePhoto(cameraPhoto)}
                  >
                    Coba Analisis Lagi
                  </button>
                )}
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={faceLoading}
                  onClick={() => setCameraOpen(true)}
                >
                  <IconCamera size={16} /> Ambil Foto Ulang
                </button>
              </div>
            </section>

            {faceAnalysis && (
              <section className="user-feedback-card">
                <h2>Umpan balik Anda</h2>
                <form className="user-feedback-form" onSubmit={handleSubmit}>
                  <label className="field">
                    <span>Ceritakan pengalaman Anda</span>
                    <textarea
                      className="user-feedback-textarea"
                      value={comment}
                      onChange={(event) => {
                        resetFeedbackResult()
                        setComment(event.target.value)
                      }}
                      placeholder="Tulis pendapat tentang layanan kampus..."
                      rows={6}
                      maxLength={2000}
                      required
                    />
                  </label>
                  <button type="submit" className="primary-btn" disabled={!comment.trim() || textLoading}>
                    {textLoading ? 'Memproses...' : 'Analisis Umpan Balik'}
                  </button>
                </form>

                {textError && <p className="sentiment-camera-error" role="alert">{textError}</p>}
                {textAnalysis && (
                  <div className={`sentiment-analysis-result ${textAnalysis.sentiment.toLowerCase()}`} aria-live="polite">
                    <strong>Sentimen teks: <SentimentBadge sentiment={textAnalysis.sentiment} /></strong>
                    <small>Kategori: {textAnalysis.category}</small>
                    <small>Keyakinan analisis: {Math.round(textAnalysis.confidence * 100)}%</small>
                  </div>
                )}
              </section>
            )}
          </div>
        )}
      </main>

      <footer className="user-chat-footer">
        Foto diproses sementara untuk analisis ekspresi. Hasil analisis saat ini hanya ditampilkan dan belum disimpan.
      </footer>

      {cameraOpen && (
        <SentimentCameraModal
          onClose={() => setCameraOpen(false)}
          onPhotoCaptured={handlePhotoCaptured}
        />
      )}
    </div>
  )
}
