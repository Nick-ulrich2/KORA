import type { Metadata } from "next";
import { Newsreader, Plus_Jakarta_Sans } from "next/font/google";
import { CookieBanner } from "@/components/CookieBanner";
import "./globals.css";

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
  variable: "--font-sans",
});

const newsreader = Newsreader({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  style: ["normal", "italic"],
  variable: "--font-display",
});

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://kora.vercel.app";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: {
    default: "Kora V3 — Assistant Marketing iGaming",
    template: "%s · Kora V3",
  },
  description:
    "Espace multi-plateformes pour interroger vos données joueurs en lecture seule et préparer vos campagnes marketing.",
  icons: {
    icon: "/kora_favicon.png",
    apple: "/kora_favicon.png",
  },
  openGraph: {
    type: "website",
    locale: "fr_FR",
    siteName: "Kora V3",
    title: "Kora V3 — Assistant Marketing iGaming",
    description:
      "Espace multi-plateformes pour interroger vos données joueurs en lecture seule et préparer vos campagnes marketing.",
    images: [
      {
        url: "/og-preview.png",
        width: 1200,
        height: 630,
        alt: "Kora V3 — Assistant Marketing iGaming",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "Kora V3 — Assistant Marketing iGaming",
    description:
      "Espace multi-plateformes pour interroger vos données joueurs en lecture seule et préparer vos campagnes marketing.",
    images: ["/og-preview.png"],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="fr" data-theme="dark" suppressHydrationWarning>
      <body className={`${plusJakartaSans.variable} ${newsreader.variable}`}>
        {children}
        <CookieBanner />
      </body>
    </html>
  );
}
