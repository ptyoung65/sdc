import { useCallback, useRef } from 'react'
import { useChatStore } from '@/store/chat-store'
import { chatApi, type SendMessageRequest } from '@/lib/api'
import { useApi } from './use-api'
import type { StreamingMessage } from '@/types'

export function useChat() {
  const {
    conversations,
    currentConversation,
    isLoading,
    error,
    createConversation,
    selectConversation,
    sendMessage: storeSendMessage,
    deleteConversation: storeDeleteConversation,
    archiveConversation: storeArchiveConversation,
    clearError,
    setLoading,
  } = useChatStore()
  
  const messages = currentConversation?.messages || []

  const streamControllerRef = useRef<AbortController | null>(null)

  // Get conversations API hook
  const [conversationsState, executeGetConversations] = useApi(chatApi.getConversations)

  // Create conversation API hook
  const [createState, executeCreateConversation] = useApi(chatApi.createConversation, {
    onSuccess: (conversation) => {
      createConversation()
      selectConversation(conversation.id)
    },
  })

  // Send message with streaming support
  const sendMessage = useCallback(async (content: string, files?: File[]) => {
    if (!content.trim() && (!files || files.length === 0)) return
    
    if (!currentConversation?.id) {
      console.error('No conversation selected')
      return
    }

    const messageData: SendMessageRequest = {
      conversation_id: currentConversation.id,
      message: content,
      files: files || [],
      options: {
        stream: true,
      }
    }

    try {
      clearError()
      
      // Add user message to store immediately
      await storeSendMessage(content, files)
      
      // Start streaming
      setLoading(true)
      
      // Create abort controller for stream
      streamControllerRef.current = new AbortController()
      
      await chatApi.sendMessageStream(
        messageData,
        // onChunk - handle streaming message chunks
        (chunk: StreamingMessage) => {
          if (chunk.type === 'content') {
            // TODO: Add streaming message handling to store
            console.log('Streaming chunk:', chunk.content)
          } else if (chunk.type === 'metadata') {
            // Handle metadata like sources, citations, etc.
            if (chunk.sources) {
              console.log('Streaming sources:', chunk.sources)
            }
          }
        },
        // onError - handle streaming errors
        (error: Error) => {
          setLoading(false)
          console.error('Streaming error:', error)
        },
        // onComplete - finalize streaming
        () => {
          setLoading(false)
          // TODO: Finalize streaming message in store
        }
      )
      
    } catch (error) {
      setLoading(false)
      console.error('Failed to send message:', error)
      throw error
    }
  }, [
    currentConversation?.id,
    clearError,
    storeSendMessage,
    setLoading
  ])

  // Stop streaming
  const stopStreaming = useCallback(() => {
    if (streamControllerRef.current) {
      streamControllerRef.current.abort()
      streamControllerRef.current = null
    }
    setLoading(false)
  }, [setLoading])

  // Load conversations
  const loadConversations = useCallback(async () => {
    return executeGetConversations()
  }, [executeGetConversations])

  // Create new conversation
  const createNewConversation = useCallback(async (title?: string) => {
    return executeCreateConversation({ title })
  }, [executeCreateConversation])

  // Delete conversation
  const deleteConversation = useCallback(async (conversationId: string) => {
    try {
      await chatApi.deleteConversation(conversationId)
      storeDeleteConversation(conversationId)
    } catch (error) {
      console.error('Failed to delete conversation:', error)
      throw error
    }
  }, [storeDeleteConversation])

  // Archive conversation
  const archiveConversation = useCallback(async (conversationId: string) => {
    try {
      await chatApi.archiveConversation(conversationId)
      storeArchiveConversation(conversationId)
    } catch (error) {
      console.error('Failed to archive conversation:', error)
      throw error
    }
  }, [storeArchiveConversation])

  // Update conversation
  const updateConversation = useCallback(async (
    conversationId: string,
    updates: Parameters<typeof chatApi.updateConversation>[1]
  ) => {
    try {
      const updatedConversation = await chatApi.updateConversation(conversationId, updates)
      // Update in store
      // TODO: Add updateConversation to store
      return updatedConversation
    } catch (error) {
      console.error('Failed to update conversation:', error)
      throw error
    }
  }, [])

  // Search conversations
  const searchConversations = useCallback(async (query: string) => {
    try {
      const results = await chatApi.searchConversations(query)
      return results
    } catch (error) {
      console.error('Failed to search conversations:', error)
      throw error
    }
  }, [])

  // Search messages
  const searchMessages = useCallback(async (query: string, conversationId?: string) => {
    try {
      const results = await chatApi.searchMessages(query, conversationId)
      return results
    } catch (error) {
      console.error('Failed to search messages:', error)
      throw error
    }
  }, [])

  // Export conversation
  const exportConversation = useCallback(async (
    conversationId: string,
    format: 'json' | 'markdown' | 'pdf' = 'json'
  ) => {
    try {
      const blob = await chatApi.exportConversation(conversationId, format)
      
      // Create download link
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `conversation-${conversationId}.${format}`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
      
      return blob
    } catch (error) {
      console.error('Failed to export conversation:', error)
      throw error
    }
  }, [])

  return {
    // State
    conversations,
    currentConversation,
    messages,
    isLoading,
    error,
    
    // Loading states from API hooks
    isLoadingConversations: conversationsState.loading,
    isCreatingConversation: createState.loading,
    
    // Actions
    sendMessage,
    stopStreaming,
    loadConversations,
    createNewConversation,
    selectConversation,
    deleteConversation,
    archiveConversation,
    updateConversation,
    searchConversations,
    searchMessages,
    exportConversation,
    clearError,
  }
}

export function useConversation(conversationId?: string) {
  const { conversations, selectConversation } = useChatStore()
  
  const conversation = conversationId 
    ? conversations.find(c => c.id === conversationId)
    : null

  // Get messages for specific conversation
  const [messagesState, executeGetMessages] = useApi(
    (id: string) => chatApi.getMessages(id),
    {
      throwOnError: false,
    }
  )

  const loadMessages = useCallback(async () => {
    if (!conversationId) return
    return executeGetMessages(conversationId)
  }, [conversationId, executeGetMessages])

  return {
    conversation,
    messages: messagesState.data?.messages || [],
    totalMessages: messagesState.data?.total || 0,
    isLoadingMessages: messagesState.loading,
    messagesError: messagesState.error,
    loadMessages,
    selectConversation,
  }
}