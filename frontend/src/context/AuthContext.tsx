import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, setStoredToken } from '@/api/client'
import type { User } from '@/api/types'

interface AuthCtx {
  user: User
  loading: boolean
  refreshUser: () => Promise<void>
}

const DEFAULT_USER: User = {
  id: 0,
  email: 'workspace@forexlens.app',
  full_name: 'ForexLens User',
  default_currency: 'USD',
  preferred_bank_id: null,
  preferred_card_id: null,
  theme: 'system',
  notify_in_app: true,
  created_at: new Date().toISOString(),
}

const AuthContext = createContext<AuthCtx | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User>(DEFAULT_USER)
  const [loading, setLoading] = useState<boolean>(true)

  const refreshUser = useCallback(async () => {
    try {
      // Clear any stale legacy JWT so open workspace mode is used cleanly.
      setStoredToken(null)
      const { data } = await api.get<User>('/users/me')
      setUser(data)
    } catch {
      setUser(DEFAULT_USER)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refreshUser()
  }, [refreshUser])

  return <AuthContext.Provider value={{ user, loading, refreshUser }}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
