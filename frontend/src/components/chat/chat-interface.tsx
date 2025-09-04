"use client"

import * as React from "react"
import { motion, AnimatePresence } from "framer-motion"
import { Bot } from "lucide-react"

import { Message, MessageRole, Conversation } from "@/types"
import { generateId } from "@/lib/utils"
import { ScrollArea } from "@/components/ui/scroll-area"
import { MessageBubble } from "./message-bubble"
import { MessageInput } from "./message-input"
import { TypingIndicator } from "./typing-indicator"
import { WelcomeScreen } from "./welcome-screen"

interface ChatInterfaceProps {
  conversation?: Conversation | null
  className?: string
}

export function ChatInterface({ conversation, className }: ChatInterfaceProps) {
  const [messages, setMessages] = React.useState<Message[]>([])
  const [isLoading, setIsLoading] = React.useState(false)
  const [inputValue, setInputValue] = React.useState("")
  const scrollAreaRef = React.useRef<HTMLDivElement>(null)
  const messagesEndRef = React.useRef<HTMLDivElement>(null)

  // Load conversation messages
  React.useEffect(() => {
    if (conversation) {
      setMessages(conversation.messages)
    } else {
      setMessages([])
    }
  }, [conversation])

  // Auto scroll to bottom
  React.useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
  }, [messages, isLoading])

  const handleSendMessage = async (content: string, files?: File[]) => {
    if (!content.trim() && (!files || files.length === 0)) return

    const userMessage: Message = {
      id: generateId(),
      content,
      role: MessageRole.USER,
      timestamp: new Date().toISOString(),
      conversationId: conversation?.id || generateId(),
      ...(files && files.length > 0 && { 
        metadata: { 
          attachments: files.map(file => ({
            name: file.name,
            size: file.size,
            type: file.type
          }))
        }
      })
    }

    setMessages(prev => [...prev, userMessage])
    setIsLoading(true)

    try {
      // TODO: Implement API call to backend
      // const response = await sendChatMessage(content, conversation?.id, files)
      
      // Simulate API response for now
      await new Promise(resolve => setTimeout(resolve, 1500))

      const assistantMessage: Message = {
        id: generateId(),
        content: `안녕하세요! "${content}"에 대한 답변입니다.\n\n이는 현재 개발 중인 데모 응답입니다. 실제 AI 서비스가 연결되면 더 정확하고 유용한 답변을 제공할 것입니다.\n\n### 주요 기능\n- **멀티 LLM 지원**: 다양한 AI 모델 활용\n- **RAG 검색**: 문서 기반 정확한 답변\n- **한국어 최적화**: KURE-v1 임베딩 모델 사용\n\n더 궁금한 점이 있으시면 언제든 물어보세요!`,
        role: MessageRole.ASSISTANT,
        timestamp: new Date().toISOString(),
        conversationId: conversation?.id || generateId(),
        metadata: {
          model: "demo-model",
          processingTime: 1.2,
          confidence: 0.95,
          tokens: {
            prompt: 50,
            completion: 150,
            total: 200
          }
        },
        sources: [
          {
            id: "doc1",
            title: "SDC 프로젝트 문서",
            type: "pdf" as any,
            relevance: 0.92,
            snippet: "멀티 LLM 기반 대화형 AI 서비스의 핵심 기능과 특징에 대한 설명...",
            page: 1
          },
          {
            id: "doc2", 
            title: "기술 아키텍처 가이드",
            type: "md" as any,
            relevance: 0.88,
            snippet: "5계층 아키텍처 설계와 각 계층의 역할 및 기술 스택...",
          }
        ]
      }

      setMessages(prev => [...prev, assistantMessage])
    } catch (error) {
      console.error("Failed to send message:", error)
      
      const errorMessage: Message = {
        id: generateId(),
        content: "죄송합니다. 메시지를 처리하는 중에 오류가 발생했습니다.",
        role: MessageRole.ASSISTANT,
        timestamp: new Date().toISOString(),
        conversationId: conversation?.id || generateId(),
        error: "네트워크 오류가 발생했습니다. 잠시 후 다시 시도해주세요."
      }

      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsLoading(false)
    }
  }

  const hasMessages = messages.length > 0

  return (
    <div className={`flex flex-col h-full ${className}`}>
      {/* Messages Area */}
      <div className="flex-1 overflow-hidden">
        <ScrollArea ref={scrollAreaRef} className="h-full">
          <div className="flex flex-col">
            {/* Welcome Screen */}
            {!hasMessages && !isLoading && (
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.5 }}
                className="flex-1"
              >
                <WelcomeScreen onSendMessage={handleSendMessage} />
              </motion.div>
            )}

            {/* Messages */}
            <AnimatePresence>
              {messages.map((message, index) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  showAvatar={true}
                  isLast={index === messages.length - 1}
                />
              ))}
            </AnimatePresence>

            {/* Typing Indicator */}
            {isLoading && (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 10 }}
                className="flex items-start gap-3 px-4 py-3"
              >
                <div className="h-8 w-8 shrink-0 rounded-full bg-primary flex items-center justify-center">
                  <Bot className="h-4 w-4 text-primary-foreground" />
                </div>
                <TypingIndicator />
              </motion.div>
            )}

            {/* Scroll anchor */}
            <div ref={messagesEndRef} />
          </div>
        </ScrollArea>
      </div>

      {/* Input Area */}
      <div className="shrink-0 border-t bg-background/80 backdrop-blur-sm p-4">
        <MessageInput
          value={inputValue}
          onChange={setInputValue}
          onSend={handleSendMessage}
          disabled={isLoading}
          isLoading={isLoading}
          placeholder={
            hasMessages 
              ? "메시지를 입력하세요..." 
              : "SDC AI에게 무엇이든 물어보세요..."
          }
          enableFileUpload={true}
          enableVoiceInput={false}
        />
      </div>
    </div>
  )
}