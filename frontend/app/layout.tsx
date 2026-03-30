import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Market Dashboard",
  description: "台股/美股即時監控儀表板",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-TW">
      <body>{children}</body>
    </html>
  );
}
