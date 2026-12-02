import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IoT Guardian | 센서 장애 진단",
  description: "근거와 규칙을 함께 보여주는 IoT 센서 장애 진단 워크스페이스",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  );
}
