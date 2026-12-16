import type { Metadata } from "next";
import "./globals.css";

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
    <html lang="en">
      <body className="min-h-screen bg-[#faf8f5] text-[#1c1917] antialiased">
        {children}
      </body>
    </html>
  );
}
