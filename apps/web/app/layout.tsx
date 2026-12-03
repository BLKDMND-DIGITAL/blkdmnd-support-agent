import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "BLKDMND Support Agent — Greg Dukes",
  description: "Customer support AI agent demo: streaming chat, voice, tools, RAG guardrails, observability.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
