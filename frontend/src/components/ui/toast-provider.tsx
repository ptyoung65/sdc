"use client"

import * as React from "react"
import { ToastProvider as RadixToastProvider } from "@radix-ui/react-toast"

interface ToastProviderProps {
  children: React.ReactNode
}

export function ToastProvider({ children }: ToastProviderProps) {
  return <RadixToastProvider>{children}</RadixToastProvider>
}