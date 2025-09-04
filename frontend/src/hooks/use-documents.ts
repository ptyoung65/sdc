import { useCallback } from 'react'
import { useDocumentStore } from '@/store/document-store'
import { documentsApi, type UploadDocumentRequest, type SearchDocumentsRequest } from '@/lib/api'
import { useApi } from './use-api'
import type { DocumentType, DocumentStatus } from '@/types'

export function useDocuments() {
  const {
    documents,
    isLoading,
    error,
    searchHistory,
    uploadDocument: storeUploadDocument,
    deleteDocument: storeDeleteDocument,
    updateDocument: storeUpdateDocument,
    clearDocuments,
    addSearchQuery,
    clearSearchHistory,
  } = useDocumentStore()

  // Get documents API hook
  const [documentsState, executeGetDocuments] = useApi(documentsApi.getDocuments)

  // Upload document API hook
  const [uploadState, executeUploadDocument] = useApi(documentsApi.uploadDocument, {
    onSuccess: (document) => {
      // Document is already added to store by the store action
    },
  })

  // Search documents API hook
  const [searchState, executeSearchDocuments] = useApi(documentsApi.searchDocuments)

  // Load documents
  const loadDocuments = useCallback(async (
    page = 1,
    limit = 20,
    status?: DocumentStatus,
    type?: DocumentType
  ) => {
    return executeGetDocuments(page, limit, status, type)
  }, [executeGetDocuments])

  // Upload single document
  const uploadDocument = useCallback(async (data: UploadDocumentRequest) => {
    try {
      // Use store method which handles API call and state updates
      const metadata: any = {
        ...data.metadata,
      }
      if (data.title) {
        metadata.title = data.title
      }
      return await storeUploadDocument(data.file, metadata)
    } catch (error) {
      console.error('Failed to upload document:', error)
      throw error
    }
  }, [storeUploadDocument])

  // Upload document with progress
  const uploadDocumentWithProgress = useCallback(async (
    data: UploadDocumentRequest,
    onProgress: (progress: number) => void
  ) => {
    try {
      return await documentsApi.uploadDocumentWithProgress(data, onProgress)
    } catch (error) {
      console.error('Failed to upload document with progress:', error)
      throw error
    }
  }, [])

  // Upload multiple documents
  const uploadMultipleDocuments = useCallback(async (files: File[]) => {
    try {
      return await documentsApi.bulkUpload(files)
    } catch (error) {
      console.error('Failed to upload multiple documents:', error)
      throw error
    }
  }, [])

  // Delete document
  const deleteDocument = useCallback(async (documentId: string) => {
    try {
      await documentsApi.deleteDocument(documentId)
      storeDeleteDocument(documentId)
    } catch (error) {
      console.error('Failed to delete document:', error)
      throw error
    }
  }, [storeDeleteDocument])

  // Update document
  const updateDocument = useCallback(async (
    documentId: string,
    updates: Parameters<typeof documentsApi.updateDocument>[1]
  ) => {
    try {
      const updatedDocument = await documentsApi.updateDocument(documentId, updates)
      storeUpdateDocument(documentId, updatedDocument)
      return updatedDocument
    } catch (error) {
      console.error('Failed to update document:', error)
      throw error
    }
  }, [storeUpdateDocument])

  // Search documents
  const searchDocuments = useCallback(async (query: SearchDocumentsRequest) => {
    try {
      const results = await executeSearchDocuments(query)
      if (query.query.trim()) {
        addSearchQuery(query.query)
      }
      return results
    } catch (error) {
      console.error('Failed to search documents:', error)
      throw error
    }
  }, [executeSearchDocuments, addSearchQuery])

  // Semantic search
  const semanticSearch = useCallback(async (
    query: string,
    options?: Parameters<typeof documentsApi.semanticSearch>[1]
  ) => {
    try {
      const results = await documentsApi.semanticSearch(query, options)
      addSearchQuery(query)
      return results
    } catch (error) {
      console.error('Failed to perform semantic search:', error)
      throw error
    }
  }, [addSearchQuery])

  // Hybrid search
  const hybridSearch = useCallback(async (
    query: string,
    options?: Parameters<typeof documentsApi.hybridSearch>[1]
  ) => {
    try {
      const results = await documentsApi.hybridSearch(query, options)
      addSearchQuery(query)
      return results
    } catch (error) {
      console.error('Failed to perform hybrid search:', error)
      throw error
    }
  }, [addSearchQuery])

  // Get document processing status
  const getProcessingStatus = useCallback(async (documentId: string) => {
    try {
      return await documentsApi.getProcessingStatus(documentId)
    } catch (error) {
      console.error('Failed to get processing status:', error)
      throw error
    }
  }, [])

  // Retry document processing
  const retryProcessing = useCallback(async (documentId: string) => {
    try {
      const document = await documentsApi.retryProcessing(documentId)
      storeUpdateDocument(documentId, document)
      return document
    } catch (error) {
      console.error('Failed to retry processing:', error)
      throw error
    }
  }, [storeUpdateDocument])

  // Analyze document
  const analyzeDocument = useCallback(async (documentId: string) => {
    try {
      return await documentsApi.analyzeDocument(documentId)
    } catch (error) {
      console.error('Failed to analyze document:', error)
      throw error
    }
  }, [])

  // Export document
  const exportDocument = useCallback(async (
    documentId: string,
    format: 'txt' | 'markdown' | 'json' | 'pdf'
  ) => {
    try {
      const blob = await documentsApi.exportDocument(documentId, format)
      
      // Create download link
      const document = documents.find(d => d.id === documentId)
      const filename = `${document?.title || 'document'}.${format}`
      
      const url = URL.createObjectURL(blob)
      const a = window.document.createElement('a')
      a.href = url
      a.download = filename
      window.document.body.appendChild(a)
      a.click()
      window.document.body.removeChild(a)
      URL.revokeObjectURL(url)
      
      return blob
    } catch (error) {
      console.error('Failed to export document:', error)
      throw error
    }
  }, [documents])

  // Get document statistics
  const getDocumentStats = useCallback(async () => {
    try {
      return await documentsApi.getDocumentStats()
    } catch (error) {
      console.error('Failed to get document stats:', error)
      throw error
    }
  }, [])

  // Share document
  const shareDocument = useCallback(async (
    documentId: string,
    options?: Parameters<typeof documentsApi.shareDocument>[1]
  ) => {
    try {
      return await documentsApi.shareDocument(documentId, options)
    } catch (error) {
      console.error('Failed to share document:', error)
      throw error
    }
  }, [])

  return {
    // State
    documents,
    isLoading: isLoading || uploadState.loading,
    error,
    searchHistory,
    
    // Loading states
    isLoadingDocuments: documentsState.loading,
    isUploading: uploadState.loading,
    isSearching: searchState.loading,
    
    // Actions
    loadDocuments,
    uploadDocument,
    uploadDocumentWithProgress,
    uploadMultipleDocuments,
    deleteDocument,
    updateDocument,
    searchDocuments,
    semanticSearch,
    hybridSearch,
    getProcessingStatus,
    retryProcessing,
    analyzeDocument,
    exportDocument,
    getDocumentStats,
    shareDocument,
    clearDocuments,
    clearSearchHistory,
  }
}

export function useDocument(documentId?: string) {
  const { documents } = useDocumentStore()
  
  const document = documentId 
    ? documents.find(d => d.id === documentId)
    : null

  // Get document details
  const [documentState, executeGetDocument] = useApi(
    (id: string) => documentsApi.getDocument(id),
    { throwOnError: false }
  )

  // Get document chunks
  const [chunksState, executeGetChunks] = useApi(
    (id: string) => documentsApi.getDocumentChunks(id),
    { throwOnError: false }
  )

  const loadDocument = useCallback(async () => {
    if (!documentId) return
    return executeGetDocument(documentId)
  }, [documentId, executeGetDocument])

  const loadChunks = useCallback(async () => {
    if (!documentId) return
    return executeGetChunks(documentId)
  }, [documentId, executeGetChunks])

  return {
    document: document || documentState.data,
    chunks: chunksState.data?.chunks || [],
    totalChunks: chunksState.data?.total || 0,
    isLoadingDocument: documentState.loading,
    isLoadingChunks: chunksState.loading,
    documentError: documentState.error,
    chunksError: chunksState.error,
    loadDocument,
    loadChunks,
  }
}