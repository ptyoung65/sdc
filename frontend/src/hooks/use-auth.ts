import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { useAuthStore } from '@/store/auth-store'
import { authApi, type LoginRequest, type RegisterRequest } from '@/lib/api'
import { useApi } from './use-api'

export function useAuth() {
  const router = useRouter()
  const { user, isAuthenticated, logout: clearUser } = useAuthStore()
  const store = useAuthStore()

  // Login API hook
  const [loginState, executeLogin] = useApi(authApi.login, {
    onSuccess: (response) => {
      // Store tokens in localStorage
      localStorage.setItem('access_token', response.access_token)
      localStorage.setItem('refresh_token', response.refresh_token)
      // Update store with user data
      store.updateProfile(response.user)
      router.push('/chat')
    },
  })

  // Register API hook
  const [registerState, executeRegister] = useApi(authApi.register, {
    onSuccess: (response) => {
      // Store tokens in localStorage
      localStorage.setItem('access_token', response.access_token)
      localStorage.setItem('refresh_token', response.refresh_token)
      // Update store with user data
      store.updateProfile(response.user)
      router.push('/chat')
    },
  })

  // Logout function
  const logout = async () => {
    try {
      await authApi.logout()
    } catch (error) {
      console.warn('Logout API failed, but clearing local session')
    } finally {
      clearUser()
      router.push('/login')
    }
  }

  // Login function
  const login = async (credentials: LoginRequest) => {
    return executeLogin(credentials)
  }

  // Register function
  const register = async (data: RegisterRequest) => {
    return executeRegister(data)
  }

  // Check authentication status on mount
  useEffect(() => {
    const checkAuth = async () => {
      if (!isAuthenticated) return

      try {
        const isValid = await authApi.validateSession()
        if (!isValid) {
          clearUser()
          router.push('/login')
        }
      } catch (error) {
        clearUser()
        router.push('/login')
      }
    }

    checkAuth()
  }, [isAuthenticated, clearUser, router])

  return {
    // State
    user,
    isAuthenticated,
    isLoggingIn: loginState.loading,
    isRegistering: registerState.loading,
    loginError: loginState.error,
    registerError: registerState.error,
    
    // Actions
    login,
    register,
    logout,
  }
}

export function useRequireAuth() {
  const router = useRouter()
  const { isAuthenticated, user } = useAuthStore()

  useEffect(() => {
    if (!isAuthenticated) {
      router.push('/login')
    }
  }, [isAuthenticated, router])

  return { isAuthenticated, user }
}

export function useProfile() {
  const { user, updateProfile: updateUser } = useAuthStore()

  // Get profile API hook
  const [profileState, executeGetProfile] = useApi(authApi.getProfile, {
    onSuccess: (userData) => {
      updateUser(userData)
    },
  })

  // Update profile API hook  
  const [updateState, executeUpdateProfile] = useApi(authApi.updateProfile, {
    onSuccess: (userData) => {
      updateUser(userData)
    },
  })

  // Change password API hook
  const [passwordState, executeChangePassword] = useApi(authApi.changePassword)

  // Delete account API hook
  const [deleteState, executeDeleteAccount] = useApi(authApi.deleteAccount, {
    onSuccess: () => {
      useAuthStore.getState().logout()
    },
  })

  const refreshProfile = async () => {
    return executeGetProfile()
  }

  const updateProfile = async (updates: Parameters<typeof authApi.updateProfile>[0]) => {
    return executeUpdateProfile(updates)
  }

  const changePassword = async (data: Parameters<typeof authApi.changePassword>[0]) => {
    return executeChangePassword(data)
  }

  const deleteAccount = async () => {
    return executeDeleteAccount()
  }

  return {
    // State
    user,
    isLoading: profileState.loading || updateState.loading,
    isUpdating: updateState.loading,
    isChangingPassword: passwordState.loading,
    isDeleting: deleteState.loading,
    error: profileState.error || updateState.error || passwordState.error || deleteState.error,
    
    // Actions
    refreshProfile,
    updateProfile,
    changePassword,
    deleteAccount,
  }
}