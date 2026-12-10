import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "DocsAssistant",
  description: "Posez vos questions sur les documents de l'entreprise, réponses sourcées.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="fr" className="h-full antialiased">
      <body className="flex h-full flex-col bg-slate-50 font-sans text-slate-900">
        <header className="border-b border-slate-200 bg-white">
          <nav className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
            <Link href="/" className="font-semibold tracking-tight">
              Docs<span className="text-indigo-600">Assistant</span>
            </Link>
            <Link href="/" className="text-sm text-slate-600 hover:text-slate-900">
              Chat
            </Link>
            <Link href="/documents" className="text-sm text-slate-600 hover:text-slate-900">
              Documents
            </Link>
          </nav>
        </header>
        <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-6">{children}</main>
      </body>
    </html>
  );
}
