import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import type { ServiceCategory, Sentiment } from '../types'
import type { ChatMessage, ChatSession, MessageSender } from '../types/chat'
import { apiClient, type ChatHistorySession } from '../lib/api'

interface ChatState {
  cameraPhoto: string | null
  setCameraPhoto: (photo: string) => void
  sessions: ChatSession[]
  historyLoading: boolean
  historyError: string | null
  activeSessionId: string | null
  activeSession: ChatSession | null
  messages: ChatMessage[]
  createSession: () => Promise<void>
  setActiveSession: (id: string) => void
  addMessage: (content: string, sender: MessageSender, summaryCard?: { title: string; description: string }) => string | null
  updateMessageAnalysis: (messageId: string, sentiment: Sentiment, category: ServiceCategory) => void
  clearCurrentChat: () => Promise<void>
}

const ChatContext = createContext<ChatState | null>(null)

function createWelcomeMessage(sessionId: string, role: 'admin' | 'user'): ChatMessage {
  const timestamp = new Date()
  return {
    id: `msg-${sessionId}`,
    sessionId,
    sender: 'bot',
    content:
      role === 'user'
        ? 'Halo! Silakan ceritakan pengalaman Anda tentang layanan pendidikan. Saya akan menganalisis sentimen dari teks yang Anda kirim.'
        : 'Halo! Saya adalah asisten AI Analisis Umpan Balik PCR. Ada yang bisa saya bantu terkait data umpan balik mahasiswa?',
    timestamp,
  }
}

function createWelcomeSession(role: 'admin' | 'user'): ChatSession {
  const now = new Date()
  const id = `session-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
  return {
    id,
    title: 'Percakapan Baru',
    createdAt: now,
    updatedAt: now,
    messages: [createWelcomeMessage(id, role)],
  }
}

function mapStoredSession(session: ChatHistorySession): ChatSession {
  const toDate = (value: string) =>
    new Date(value.includes('T') ? value : `${value.replace(' ', 'T')}Z`)

  return {
    id: session.id,
    title: session.title,
    createdAt: toDate(session.created_at),
    updatedAt: toDate(session.updated_at),
    messages: session.messages.map((message) => ({
      id: message.id,
      sessionId: message.session_id,
      sender: message.sender,
      content: message.content,
      timestamp: toDate(message.timestamp),
      summaryCard: message.summary_card ?? undefined,
      sentiment: message.sentiment ?? undefined,
      category: message.category ?? undefined,
    })),
  }
}

export function ChatProvider({
  children,
  role = 'admin',
}: {
  children: ReactNode
  role?: 'admin' | 'user'
}) {
  const [cameraPhoto, setCameraPhoto] = useState<string | null>(null)
  const [sessions, setSessions] = useState<ChatSession[]>(() =>
    role === 'admin' ? [] : [createWelcomeSession(role)],
  )
  const [activeSessionId, setActiveSessionId] = useState<string | null>(() =>
    role === 'admin' ? null : sessions[0]?.id ?? null,
  )
  const [historyLoading, setHistoryLoading] = useState(role === 'admin')
  const [historyError, setHistoryError] = useState<string | null>(null)

  useEffect(() => {
    if (role !== 'admin') return

    let cancelled = false
    const loadHistory = async () => {
      try {
        const storedSessions = await apiClient.getChatSessions()
        if (cancelled) return
        const loadedSessions = storedSessions.map(mapStoredSession)
        setSessions(loadedSessions)
        setActiveSessionId(loadedSessions[0]?.id ?? null)
        setHistoryError(null)
      } catch (error) {
        if (cancelled) return
        console.error('Chat history error:', error)
        setHistoryError(error instanceof Error ? error.message : 'Gagal memuat riwayat chat.')
      } finally {
        if (!cancelled) setHistoryLoading(false)
      }
    }

    void loadHistory()
    return () => {
      cancelled = true
    }
  }, [role])

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) || null,
    [sessions, activeSessionId],
  )

  const messages = useMemo(() => activeSession?.messages || [], [activeSession])

  const createSession = useCallback(async () => {
    setHistoryError(null)
    if (role === 'admin') {
      setHistoryLoading(true)
      try {
        const storedSession = await apiClient.createChatSession()
        const newSession = mapStoredSession(storedSession)
        setSessions((prev) => [newSession, ...prev])
        setActiveSessionId(newSession.id)
      } catch (error) {
        console.error('Chat session creation error:', error)
        setHistoryError(error instanceof Error ? error.message : 'Gagal membuat chat baru.')
      } finally {
        setHistoryLoading(false)
      }
      return
    }

    const newSession = createWelcomeSession(role)
    setSessions((prev) => [newSession, ...prev])
    setActiveSessionId(newSession.id)
  }, [role])

  const setActiveSession = useCallback((id: string) => {
    setActiveSessionId(id)
  }, [])

  const addMessage = useCallback(
    (
      content: string,
      sender: MessageSender,
      summaryCard?: { title: string; description: string },
    ) => {
      if (!activeSessionId) return null

      const id = `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
      const newMessage: ChatMessage = {
        id,
        sessionId: activeSessionId,
        sender,
        content,
        timestamp: new Date(),
        summaryCard,
      }

      setSessions((prev) =>
        prev.map((session) =>
          session.id === activeSessionId
            ? {
                ...session,
                messages: [...session.messages, newMessage],
                updatedAt: new Date(),
                title:
                  sender === 'user' && session.messages.length === 1
                    ? content.slice(0, 40) + (content.length > 40 ? '...' : '')
                    : session.title,
              }
            : session,
        ),
      )
      return id
    },
    [activeSessionId],
  )

  const updateMessageAnalysis = useCallback(
    (messageId: string, sentiment: Sentiment, category: ServiceCategory) => {
      setSessions((prev) =>
        prev.map((session) => ({
          ...session,
          messages: session.messages.map((message) =>
            message.id === messageId ? { ...message, sentiment, category } : message,
          ),
        })),
      )
    },
    [],
  )

  const clearCurrentChat = useCallback(async () => {
    if (!activeSessionId) return

    if (role === 'admin') {
      setHistoryError(null)
      try {
        const storedSession = await apiClient.clearChatSession(activeSessionId)
        const clearedSession = mapStoredSession(storedSession)
        setSessions((prev) =>
          prev.map((session) => session.id === activeSessionId ? clearedSession : session),
        )
      } catch (error) {
        console.error('Chat history clearing error:', error)
        setHistoryError(error instanceof Error ? error.message : 'Gagal membersihkan riwayat chat.')
      }
      return
    }

    setSessions((prev) =>
      prev.map((session) =>
        session.id === activeSessionId
          ? {
              ...session,
                messages: [createWelcomeMessage(activeSessionId, role)],
              updatedAt: new Date(),
            }
          : session,
      ),
    )
  }, [activeSessionId, role])

  const value = useMemo(
    () => ({
      cameraPhoto,
      setCameraPhoto,
      sessions,
      historyLoading,
      historyError,
      activeSessionId,
      activeSession,
      messages,
      createSession,
      setActiveSession,
      addMessage,
      updateMessageAnalysis,
      clearCurrentChat,
    }),
    [
      cameraPhoto,
      setCameraPhoto,
      sessions,
      historyLoading,
      historyError,
      activeSessionId,
      activeSession,
      messages,
      createSession,
      setActiveSession,
      addMessage,
      updateMessageAnalysis,
      clearCurrentChat,
    ],
  )

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>
}

export function useChat() {
  const ctx = useContext(ChatContext)
  if (!ctx) throw new Error('useChat harus dipakai di dalam ChatProvider')
  return ctx
}
