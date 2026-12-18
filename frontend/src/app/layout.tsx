import type { Metadata } from "next";
import { Inter, Newsreader, Schibsted_Grotesk } from "next/font/google";
import "./globals.css";

const text = Inter({ subsets: ["latin"], variable: "--font-text", display: "swap" });
const display = Schibsted_Grotesk({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-display",
  display: "swap",
});
const quote = Newsreader({
  subsets: ["latin"],
  style: ["normal", "italic"],
  variable: "--font-quote",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Verbatim — Customer Discovery Evidence Dossier",
  description:
    "Turn customer-discovery interviews into graded, quote-verified evidence with blind founder checkpoints.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${text.variable} ${display.variable} ${quote.variable}`}>
      <body className="min-h-screen bg-ivory font-sans text-ink antialiased">{children}</body>
    </html>
  );
}
