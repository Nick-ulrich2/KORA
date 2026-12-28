import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800", "900"],
  variable: "--font-inter",
});

export const metadata: Metadata = {
  title: "Kora V3 — Assistant Marketing IA",
  description: "Plateforme IA marketing multi-marques pour les sites de paris sportifs.",
  icons: {
    icon: "/kora_favicon.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="fr" data-theme="dark" suppressHydrationWarning>
      <body className={inter.variable}>{children}</body>
    </html>
  );
}
