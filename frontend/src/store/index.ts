// Re-export all stores for easy importing
export { useAuthStore } from './auth-store'
export { useChatStore } from './chat-store'
export { useUIStore, useNotifications, useTheme } from './ui-store'
export { useDocumentStore } from './document-store'

// Store types
export type { AuthStore } from './auth-store'
export type { ChatStore } from './chat-store'  
export type { UIStore } from './ui-store'
export type { DocumentStore } from './document-store'

// Combined store hook for accessing all stores
export const useStores = () => ({
  auth: useAuthStore(),
  chat: useChatStore(), 
  ui: useUIStore(),
  document: useDocumentStore(),
})