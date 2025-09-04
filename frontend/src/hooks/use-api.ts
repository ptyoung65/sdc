import { useCallback, useState } from 'react'
import { ApiError } from '@/lib/api'

interface UseApiState<T> {
  data: T | null
  loading: boolean
  error: ApiError | null
}

interface UseApiOptions {
  onSuccess?: (data: any) => void
  onError?: (error: ApiError) => void
  throwOnError?: boolean
}

export function useApi<T = any>(
  apiFunction: (...args: any[]) => Promise<T>,
  options: UseApiOptions = {}
): [UseApiState<T>, (...args: any[]) => Promise<T | void>] {
  const [state, setState] = useState<UseApiState<T>>({
    data: null,
    loading: false,
    error: null,
  })

  const execute = useCallback(
    async (...args: any[]): Promise<T | void> => {
      try {
        setState(prev => ({ ...prev, loading: true, error: null }))
        
        const result = await apiFunction(...args)
        
        setState(prev => ({ 
          ...prev, 
          data: result, 
          loading: false 
        }))
        
        options.onSuccess?.(result)
        return result
        
      } catch (error) {
        const apiError = error as ApiError
        
        setState(prev => ({ 
          ...prev, 
          error: apiError, 
          loading: false 
        }))
        
        options.onError?.(apiError)
        
        if (options.throwOnError !== false) {
          throw error
        }
      }
    },
    [apiFunction, options]
  )

  return [state, execute]
}

export function useAsyncApi<T = any>(
  options: UseApiOptions = {}
): [UseApiState<T>, (apiFunction: () => Promise<T>) => Promise<T | void>] {
  const [state, setState] = useState<UseApiState<T>>({
    data: null,
    loading: false,
    error: null,
  })

  const execute = useCallback(
    async (apiFunction: () => Promise<T>): Promise<T | void> => {
      try {
        setState(prev => ({ ...prev, loading: true, error: null }))
        
        const result = await apiFunction()
        
        setState(prev => ({ 
          ...prev, 
          data: result, 
          loading: false 
        }))
        
        options.onSuccess?.(result)
        return result
        
      } catch (error) {
        const apiError = error as ApiError
        
        setState(prev => ({ 
          ...prev, 
          error: apiError, 
          loading: false 
        }))
        
        options.onError?.(apiError)
        
        if (options.throwOnError !== false) {
          throw error
        }
      }
    },
    [options]
  )

  return [state, execute]
}