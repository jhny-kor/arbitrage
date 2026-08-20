import type { Metadata } from "next"
import { Inter } from "next/font/google"
import type { ReactNode } from "react"

import { QueryProvider } from "@/components/QueryProvider"

import "./globals.css"

// The CSS asked for Inter but nothing ever loaded it. next/font self-hosts it,
// so there is no runtime request and no layout shift while it swaps in.
const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
})

export const metadata: Metadata = {
  title: "ArbiScope",
  description: "Read-only arbitrage market dashboard",
}

type RootLayoutProps = {
  readonly children: ReactNode
}

export default function RootLayout({ children }: RootLayoutProps) {
  return (
    <html lang="ko" className={inter.variable}>
      <body>
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  )
}
