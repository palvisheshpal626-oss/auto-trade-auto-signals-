import type { Metadata } from "next";
import { TerminalPreferencesProvider } from "@/lib/preferences";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Autonomous Trading Terminal — Localhost Workstation",
  description:
    "Personal AI-Powered Quantitative & Autonomous Trading Platform (M01–M24, Localhost Workstation)",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen antialiased selection:bg-cyan-500/30 selection:text-cyan-200">
        <TerminalPreferencesProvider>{children}</TerminalPreferencesProvider>
      </body>
    </html>
  );
}
