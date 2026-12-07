import type { Metadata } from "next";
import { IBM_Plex_Sans_KR } from "next/font/google";
import { AppFrame } from "@/components/ui/app-shell";
import { QueryProvider } from "@/lib/query-provider";
import "./globals.css";

const plex = IBM_Plex_Sans_KR({
  variable: "--font-kr",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  fallback: ["system-ui", "sans-serif"],
});

export const metadata: Metadata = {
  title: "MAMA",
  description: "셀러 광고 기획·검수·성과 관리",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`${plex.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col"><QueryProvider><AppFrame>{children}</AppFrame></QueryProvider></body>
    </html>
  );
}
